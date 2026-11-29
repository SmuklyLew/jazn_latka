"""Stage 05: durable ACK recovery does not regenerate or downgrade acceptance."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from types import SimpleNamespace
from pathlib import Path
from threading import RLock
from typing import Any

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import chatgpt_host_pending_store as store
from test_finalization_crash_atomicity import _request, _finalize
from test_stage05_f01_execution_settlement_fence import _server, _submit, _pickup
from latka_jazn.tools.chatgpt_host_bridge_helper import build_chatgpt_host_visible_reply_payload
from test_stage05_f01_phase2_settlement_fence import _pending, _notify


def test_delivered_outbox_is_monotonic_across_repeated_notifications(tmp_path: Path) -> None:
    reply = _request(tmp_path)
    result, errors = _finalize(tmp_path, reply)
    assert result is not None and not errors
    turn_id, digest = reply["turn_id"], reply["host_request_contract_hash"]

    def mark(delivered: bool) -> dict[str, Any]:
        return store.mark_daemon_finalization_notification(
            tmp_path, turn_id=turn_id, request_contract_hash=digest, delivered=delivered,
        )

    first = mark(True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        repeated = list(pool.map(mark, (False, True, False)))
    for value in repeated:
        assert value["daemon_finalization_notification_state"] == "delivered"
        assert value["daemon_finalization_notification_attempts"] == first["daemon_finalization_notification_attempts"]
    committed = store.read_committed_host_request(tmp_path, turn_id=turn_id)
    assert committed["final_visible_capture"]["final_visible_text"] == result["final_visible_text"]


@pytest.mark.parametrize("damage", ["none", "write_failed", "wrong_hash", "wrong_request", "wrong_user_hash", "already_delivered", "historical_tombstone"])
def test_ack_reconciliation_requires_exact_durable_capture_and_job_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str,
) -> None:
    server = object.__new__(daemon.JaznDaemonServer)
    server.config = JaznConfig(root=tmp_path)
    server._chat_jobs_lock = RLock()
    job = daemon.DaemonChatJob(
        request_id="r", user_text="", input_field="message", session_id="s",
        no_carryover=False, client="chatgpt_daemon_bridge", status="completed",
        user_text_sha256="b" * 64, host_turn_id="t", host_trace_id="x",
        host_request_contract_hash="a" * 64, result={"ok": True},
    )
    record: dict[str, Any] = {
        "binding": {"daemon_request_id": "r", "turn_id": "t", "trace_id": "x", "user_text_sha256": "b" * 64},
        "request_contract_hash": "a" * 64, "daemon_finalization_notification_state": "pending",
    }
    if damage == "wrong_hash":
        record["request_contract_hash"] = "c" * 64
    elif damage == "wrong_request":
        record["binding"]["daemon_request_id"] = "other"
    elif damage == "wrong_user_hash":
        record["binding"]["user_text_sha256"] = "c" * 64
    elif damage == "already_delivered":
        record["daemon_finalization_notification_state"] = "delivered"
    elif damage == "historical_tombstone":
        job.status = "recovered_after_restart"
        job.recovery_disposition = "completed_request_result_unavailable"
    calls: list[str] = []

    def persist(**_k: Any) -> bool:
        calls.append("persist")
        return damage != "write_failed"

    def mark(*_a: Any, **_k: Any) -> dict[str, Any]:
        calls.append("mark")
        return {"daemon_finalization_notification_state": "delivered"}

    monkeypatch.setattr(store, "read_committed_host_request", lambda *_a, **_k: record)
    monkeypatch.setattr(store, "mark_daemon_finalization_notification", mark)
    monkeypatch.setattr(server, "_persist_chat_jobs_locked", persist)
    result = server._reconcile_committed_notification_locked(job)
    if damage in {"none", "historical_tombstone"}:
        assert result is True
        assert calls == ["persist", "mark"]
    elif damage == "already_delivered":
        assert result is True
        assert not calls
    else:
        assert result is False
        assert calls == (["persist"] if damage == "write_failed" else [])
    assert job.result == {"ok": True}


@pytest.mark.parametrize("fault", ["before_replace", "after_replace"])
def test_accepted_ack_reports_job_persistence_failure_and_retry_only_repairs_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch)
        other, created, error = _submit(server, "unrelated")
        assert other is not None and created and error is None
        original_write = daemon.write_json_atomic
        committed: dict[str, Any] = {
            "binding": {"daemon_request_id": job.request_id,
                        "daemon_instance_id": server.daemon_instance_id,
                        "turn_id": job.host_turn_id, "trace_id": job.host_trace_id,
                        "user_text_sha256": job.user_text_sha256},
            "request_contract_hash": job.host_request_contract_hash,
            "consumed_at_utc": daemon.utc_now_iso(),
        }
        monkeypatch.setattr(store, "read_committed_host_request", lambda *_a, **_k: committed)

        def fail(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                if fault == "after_replace":
                    original_write(path, value, *args, **kwargs)
                raise OSError("synthetic ACK persistence failure")
            return original_write(path, value, *args, **kwargs)

        with monkeypatch.context() as injection:
            injection.setattr(daemon, "write_json_atomic", fail)
            first, error = _notify(server, job, "accepted")
        assert first is job and error is not None
        assert error["error_code"] == "host_finalization_job_persist_failed"
        count = server.state.chat_job_completed_count
        assert job.host_settlement_unverified
        before = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        witness = server._chat_ledger_guard_path.read_bytes()
        # A conflicting identity must not permit recovery.
        committed["binding"]["user_text_sha256"] = "0" * 64
        _, error = _notify(server, job, "accepted")
        assert error is not None
        assert json.loads(server._chat_state_path.read_text(encoding="utf-8")) == before
        committed["binding"]["user_text_sha256"] = job.user_text_sha256

        # A successful ACK repair writes the durable row, not the live cache.
        other.host_finalization_reason = "synthetic unpersisted mutation"
        monkeypatch.setattr(server, "_persist_chat_jobs_locked",
                            lambda **_k: pytest.fail("ACK retry published the entire live cache"))
        monkeypatch.setattr(server, "_advance_host_finalization_waiters_locked",
                            lambda **_k: pytest.fail("ACK retry released a successor"))
        retry, error = _notify(server, job, "accepted")
        assert retry is job and error is None
        assert server.state.chat_job_completed_count == count == 1
        after = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        assert {k: v for k, v in after.items() if k != "jobs"} == {
            k: v for k, v in before.items() if k != "jobs"
        }
        assert [r for r in after["jobs"] if r["request_id"] != job.request_id] == [
            r for r in before["jobs"] if r["request_id"] != job.request_id
        ]
        repaired = next(r for r in after["jobs"] if r["request_id"] == job.request_id)
        assert repaired["status"] == "completed"
        assert repaired["accepted_finalization_at_utc"] == committed["consumed_at_utc"]
        assert server._chat_ledger_guard_path.read_bytes() == witness
        assert job.host_ack_recovered and not job.host_settlement_unverified
        assert job.snapshot()["next_turn_acceptance_state"] == "recovery_required"
        assert job.snapshot()["must_not_claim_runtime_voice"] is True
        assert "final_visible_text" not in job.snapshot()["result"]
        assert server._chat_execution_recovery_required
        retry, error = _notify(server, job, "accepted")
        assert retry is job and error is None
        assert server.state.chat_job_completed_count == count
        # Keep the original strict no-advance and no-cache-publish sentinels.
        # Probe both admission and polling with an expired terminal receipt
        # and a failed prior persistence, which used to trigger cache flush.
        job.completed_at_utc = "2000-01-01T00:00:00+00:00"
        server.state.last_recovery_persist_error = "synthetic unresolved write"
        stable_ledger = server._chat_state_path.read_bytes()
        stable_ids = set(server.chat_jobs)
        server._cleanup_chat_jobs_locked()
        monkeypatch.setattr(server, "_cleanup_chat_jobs_locked",
                            lambda: pytest.fail("recovery lookup entered cleanup"))
        monkeypatch.setattr(server, "start_chat_worker",
                            lambda **_k: pytest.fail("recovery lookup started worker"))
        monkeypatch.setattr(server, "start_chat_watchdog",
                            lambda: pytest.fail("recovery lookup started watchdog"))
        monkeypatch.setattr(server, "rest_cycle_controller", SimpleNamespace(
            note_user_activity=lambda: pytest.fail("recovery lookup woke runtime"),
        ))
        duplicate, created, error = _submit(server, job.request_id, host=True)
        assert duplicate is job and not created and error is None
        assert server.get_chat_job(job.request_id) is job
        assert server.chat_job_summary()["execution_recovery_required"] is True
        assert set(server.chat_jobs) == stable_ids
        denied, created, error = _submit(server, "new")
        assert denied is None and not created and error is not None
        assert error["error_code"] == "daemon_chat_execution_recovery_required"
        assert server._chat_state_path.read_bytes() == stable_ledger
        assert server._chat_ledger_guard_path.read_bytes() == witness
        assert set(server.chat_jobs) == stable_ids
        assert _pickup(server) is other
        server._process_chat_job(other, worker_generation=1)
        assert other.done_event.is_set() and other.status == "failed"
        assert other.result is not None
        assert other.result["execution_started"] is False
        assert other.result["durable_revocation_verified"] is False
        assert server._chat_state_path.read_bytes() == stable_ledger
        assert server._chat_ledger_guard_path.read_bytes() == witness

@pytest.mark.parametrize("fault", ["before_replace", "after_replace"])
def test_ack_repair_reads_real_consumed_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch)
        assert job.result is not None and job.host_turn_id is not None
        reply, missing = build_chatgpt_host_visible_reply_payload(
            job.result, final_text="Rozumiem Twoją wiadomość.",
        )
        assert reply is not None and not missing
        # Use the canonical finalizer and real consumed store, not a mock of
        # read_committed_host_request. Only inference and ACK fault are synthetic.
        result, errors = _finalize(tmp_path, reply)
        assert result is not None and not errors
        record = store.read_committed_host_request(tmp_path, turn_id=job.host_turn_id)
        assert record["binding"]["daemon_request_id"] == job.request_id
        assert record["binding"]["daemon_instance_id"] == server.daemon_instance_id
        assert record["binding"]["user_text_sha256"] == job.user_text_sha256
        assert record["request_contract_hash"] == job.host_request_contract_hash
        original_write = daemon.write_json_atomic

        def fail(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                if fault == "after_replace":
                    original_write(path, value, *args, **kwargs)
                raise OSError("synthetic ACK persistence failure")
            return original_write(path, value, *args, **kwargs)

        with monkeypatch.context() as injection:
            injection.setattr(daemon, "write_json_atomic", fail)
            _, error = _notify(server, job, "accepted")
        assert error is not None and error["recovery_required"] is True
        assert job.host_settlement_unverified
        recovered, error = _notify(server, job, "accepted")
        assert recovered is job and error is None
        assert job.host_ack_recovered and server._chat_execution_recovery_required
        assert job.accepted_finalization_at_utc == record["consumed_at_utc"]
        assert store.read_committed_host_request(tmp_path, turn_id=job.host_turn_id) == record
        assert server.state.chat_job_completed_count == 1
        assert job.snapshot()["must_not_claim_runtime_voice"] is True
        assert job.snapshot()["next_turn_acceptance_state"] == "recovery_required"
