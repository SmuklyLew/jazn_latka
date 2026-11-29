"""Stage 05: daemon-owned public phase-2 authority, settlement and no replay."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import threading
from typing import Any, Iterator

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import chat_command_contract as bridge
from latka_jazn.core import chatgpt_host_pending_store as store
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.version import PACKAGE_VERSION_FULL
from latka_jazn.tools.chatgpt_host_bridge_helper import build_chatgpt_host_visible_reply_payload
from test_stage05_f01_execution_settlement_fence import _server
from test_stage05_f01_phase2_settlement_fence import _pending
from test_stage05_f01_daemon_execution_generation_fence import _wait_for


@pytest.fixture
def phase2_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[daemon.JaznDaemonServer, daemon.DaemonChatJob]]:
    # Real constructor, admission, pickup, pending store, ledger and witness.
    # Only the existing synthetic inference boundary is substituted.
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch, runtime_version=PACKAGE_VERSION_FULL)
        assert job.host_turn_id and job.host_trace_id and job.host_request_contract_hash
        lifecycle = store.host_request_lifecycle_state(tmp_path, turn_id=job.host_turn_id)
        assert lifecycle["found"] is True and lifecycle["state"] == "pending"
        assert lifecycle["request_contract_hash"] == job.host_request_contract_hash
        binding = lifecycle["binding"]
        assert binding["runtime_version"] == PACKAGE_VERSION_FULL
        assert binding["daemon_request_id"] == job.request_id
        assert binding["daemon_instance_id"] == server.daemon_instance_id
        assert binding["turn_id"] == job.host_turn_id
        assert binding["trace_id"] == job.host_trace_id
        assert binding["user_text_sha256"] == job.user_text_sha256
        assert server._chat_authority_claimed is True
        assert server._chat_state_path.is_file()
        assert server._chat_ledger_guard_path.is_file()
        yield server, job


def _candidate_binding(
    server: daemon.JaznDaemonServer, job: daemon.DaemonChatJob,
) -> tuple[dict[str, Any], dict[str, Any]]:
    candidate = {"turn_id": job.host_turn_id, "trace_id": job.host_trace_id,
                 "host_request_contract_hash": job.host_request_contract_hash}
    authority = {**candidate, "request_id": job.request_id,
                 "daemon_instance_id": server.daemon_instance_id}
    return authority, candidate


@pytest.mark.parametrize("damage", [
    "none", "shutdown", "wrong_instance", "old_binding", "wrong_request",
    "wrong_trace", "wrong_hash", "claimed", "ack_failed",
])
def test_daemon_serializes_public_phase2(
    phase2_server: tuple[daemon.JaznDaemonServer, daemon.DaemonChatJob],
    monkeypatch: pytest.MonkeyPatch, damage: str,
) -> None:
    server, job = phase2_server
    digest = job.host_request_contract_hash
    binding = {"daemon_request_id": job.request_id, "daemon_instance_id": server.daemon_instance_id,
               "turn_id": job.host_turn_id, "trace_id": job.host_trace_id,
               "runtime_version": PACKAGE_VERSION_FULL}
    lifecycle: dict[str, Any] = {"found": True, "state": "pending",
                                "binding": binding, "request_contract_hash": digest}
    authority, candidate = _candidate_binding(server, job)
    if damage == "shutdown":
        server.shutdown_requested.set()
    elif damage == "wrong_instance":
        authority["daemon_instance_id"] = "other"
    elif damage == "old_binding":
        binding["daemon_instance_id"] = "old"
    elif damage == "wrong_request":
        binding["daemon_request_id"] = "other"
    elif damage == "wrong_trace":
        candidate["trace_id"] = "other"
    elif damage == "wrong_hash":
        lifecycle["request_contract_hash"] = "b" * 64
    elif damage == "claimed":
        lifecycle["state"] = "claimed"
    calls: list[str] = []

    def persist(**_k: Any) -> tuple[dict[str, Any], list[str]]:
        calls.append("persist")
        # Another thread cannot enter the job/lifecycle transition while the
        # canonical persistence call is running.
        acquired: list[bool] = []
        def competitor() -> None:
            entered = server._chat_jobs_lock.acquire(timeout=0.05)
            acquired.append(entered)
            if entered:
                server._chat_jobs_lock.release()
        worker = threading.Thread(target=competitor)
        worker.start()
        worker.join(2)
        assert acquired == [False]
        return {"ok": True, "final_visible_text": "synthetic"}, []

    def ack(**_k: Any) -> tuple[daemon.DaemonChatJob, dict[str, Any] | None]:
        calls.append("ack")
        if damage == "ack_failed":
            return job, {"ok": False}
        job.status = "completed"
        return job, None

    monkeypatch.setattr(store, "host_request_lifecycle_state", lambda *_a, **_k: lifecycle)
    monkeypatch.setattr(bridge, "persist_chatgpt_host_visible_reply", persist)
    monkeypatch.setattr(bridge, "build_chatgpt_host_presentation_packet", lambda _p: {"action": "display_exact"})
    monkeypatch.setattr(server, "note_public_host_finalization", ack)
    monkeypatch.setattr(store, "mark_daemon_finalization_notification",
                        lambda *_a, **_k: {"state": "consumed", "delivered": True})
    outcome = server.finalize_public_host_candidate(
        authority=authority, candidate=candidate, chat_bridge_meta={}, contract={},
        host_action_evidence=[],
    )["result"]
    if damage == "none":
        assert outcome["accepted"] is True
        assert outcome["host_finalization_lifecycle_complete"] is True
        assert calls == ["persist", "ack"]
        replay = server.finalize_public_host_candidate(
            authority=authority, candidate=candidate, chat_bridge_meta={}, contract={},
            host_action_evidence=[],
        )["result"]
        assert replay["accepted"] is False
        assert calls == ["persist", "ack"]
    else:
        assert outcome["accepted"] is False
        assert "final_visible_text" not in outcome
        assert outcome["must_not_replay"] is True
        assert calls == (["persist", "ack"] if damage == "ack_failed" else [])


def test_public_phase2_lost_post_does_not_fall_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def authorize(*_a: Any, **kwargs: Any) -> None:
        kwargs["authority"].update(request_id="r", daemon_instance_id="instance")
        return None

    def lost(*_a: Any, **_k: Any) -> dict[str, Any]:
        calls.append("POST")
        raise TimeoutError("synthetic lost response")

    monkeypatch.setattr(bridge, "authorize_public_host_finalization", authorize)
    monkeypatch.setattr(daemon, "submit_daemon_host_finalization", lost)
    monkeypatch.setattr(bridge, "persist_chatgpt_host_visible_reply",
                        lambda **_k: pytest.fail("local fallback"))
    result, errors = bridge.persist_public_host_visible_reply(
        config=JaznConfig(root=tmp_path), payload={"turn_id": "t", "trace_id": "x"},
        chat_bridge_meta={}, contract={},
    )
    assert not errors
    assert result is not None
    assert result["accepted"] is False
    assert result["request_id"] == "r"
    assert result["recovery_required"] is True
    assert result["must_not_replay"] is True
    assert calls == ["POST"]


def test_instance_is_part_of_phase1_contract_hash() -> None:
    first = {"daemon_request_id": "r", "daemon_instance_id": "first", "turn_id": "t"}
    second = {**first, "daemon_instance_id": "second"}
    assert store.calculate_host_request_contract_hash(first) != store.calculate_host_request_contract_hash(second)

@pytest.mark.parametrize("damage", [
    "unclaimed", "missing_path", "missing_ledger", "unreadable_ledger",
    "invalid_ledger", "missing_witness", "invalid_witness", "wrong_lineage",
])
def test_phase2_missing_durable_authority_fails_closed(
    phase2_server: tuple[daemon.JaznDaemonServer, daemon.DaemonChatJob],
    monkeypatch: pytest.MonkeyPatch, damage: str,
) -> None:
    server, job = phase2_server
    ledger, witness = server._chat_state_path, server._chat_ledger_guard_path
    authority, candidate = _candidate_binding(server, job)

    def contents(path: Path) -> bytes | None:
        return path.read_bytes() if path.is_file() else None

    with monkeypatch.context() as injection:
        if damage == "unclaimed":
            injection.setattr(server, "_chat_authority_claimed", False)
        elif damage == "missing_path":
            injection.delattr(server, "_chat_state_path")
        elif damage == "missing_ledger":
            ledger.unlink()
        elif damage == "invalid_ledger":
            ledger.write_text("{", encoding="utf-8")
        elif damage == "missing_witness":
            witness.unlink()
        elif damage == "invalid_witness":
            witness.write_text("{}", encoding="utf-8")
        elif damage == "wrong_lineage":
            payload = json.loads(ledger.read_text(encoding="utf-8"))
            row = next(item for item in payload["jobs"] if item["request_id"] == job.request_id)
            row["host_trace_id"] = "different-trace"
            daemon.write_json_atomic(ledger, payload, durable=True)
        elif damage == "unreadable_ledger":
            original = Path.read_text

            def read(path: Path, *args: Any, **kwargs: Any) -> str:
                if path == ledger:
                    raise PermissionError("synthetic read denial")
                return original(path, *args, **kwargs)

            injection.setattr(Path, "read_text", read)
        before = (contents(ledger), contents(witness))
        injection.setattr(store, "host_request_lifecycle_state",
                          lambda *_a, **_k: pytest.fail("unverified owner entered host store"))
        injection.setattr(bridge, "persist_chatgpt_host_visible_reply",
                          lambda **_k: pytest.fail("unverified owner finalized"))
        outcome = server.finalize_public_host_candidate(
            authority=authority, candidate=candidate, chat_bridge_meta={}, contract={},
            host_action_evidence=[],
        )["result"]
        assert outcome["ok"] is False
        assert outcome["accepted"] is False
        assert outcome["error_code"] == "phase2_durable_owner_unverified"
        assert outcome["recovery_required"] is True
        assert outcome["must_not_replay"] is True
        assert outcome["must_not_claim_runtime_voice"] is True
        assert "final_visible_text" not in outcome
        assert server._chat_execution_recovery_required
        assert (contents(ledger), contents(witness)) == before


# Fresh interpreter on both Linux and Windows; no inherited in-process RLock.
# Probe the actual OS sidecar fence at two phase-2 boundaries, then construct
# a real successor using the canonical startup recovery after release.
_OWNER_PROBE = """
import json
import sqlite3
import sys
import time
from pathlib import Path
from latka_jazn.config import JaznConfig
from latka_jazn.core.runtime_daemon import JaznDaemonServer, JaznDaemonHandler
from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard

root, mode = Path(sys.argv[1]), sys.argv[2]
ledger = root / "workspace_runtime" / "daemon_chat_jobs.json"
fence = ledger.with_name("daemon_chat_jobs.phase2-owner")

def wait(name):
    deadline = time.monotonic() + 30
    while not (root / name).exists():
        if time.monotonic() > deadline:
            raise TimeoutError(name)
        time.sleep(0.01)

(root / "owner-probe-ready").touch()
if mode == "during":
    for stage in ("commit", "ack"):
        wait("probe-" + stage)
        try:
            with runtime_sqlite_write_guard(fence, timeout_ms=200):
                raise AssertionError("owner fence was not held during " + stage)
        except sqlite3.OperationalError as exc:
            if "timeout" not in str(exc).lower():
                raise
            (root / ("blocked-" + stage)).touch()
    wait("owner-probe-release")

server = JaznDaemonServer(
    ("127.0.0.1", 0), JaznDaemonHandler,
    config=JaznConfig(root=root, memory_mode="off"),
    marker_path=root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json",
    hard_worker_process_isolation=False,
)
try:
    payload = json.loads(ledger.read_text(encoding="utf-8"))
    assert server._chat_authority_claimed
    assert payload["execution_daemon_instance_id"] == server.daemon_instance_id
    assert server._chat_queue.empty()
    (root / "replacement-owner.json").write_text(
        json.dumps({"instance": server.daemon_instance_id, "jobs": payload["jobs"]}),
        encoding="utf-8",
    )
finally:
    server.close_sessions()
    server.server_close()
"""


@pytest.mark.parametrize("takeover", ["before", "during"])
def test_spawned_phase2_owner_transfer_is_serialized(
    phase2_server: tuple[daemon.JaznDaemonServer, daemon.DaemonChatJob],
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, takeover: str,
) -> None:
    server, job = phase2_server
    authority, _ = _candidate_binding(server, job)
    assert job.result is not None and job.host_turn_id is not None
    candidate, missing = build_chatgpt_host_visible_reply_payload(
        job.result, final_text="Rozumiem Twoją wiadomość.",
    )
    assert candidate is not None and not missing
    before: bytes | None = None
    child = subprocess.Popen([sys.executable, "-X", "utf8", "-c",
                              _OWNER_PROBE, str(tmp_path), takeover])
    try:
        _wait_for(tmp_path / "owner-probe-ready")
        if takeover == "before":
            assert child.wait(timeout=40) == 0
            before = server._chat_state_path.read_bytes()
            monkeypatch.setattr(store, "host_request_lifecycle_state",
                                lambda *_a, **_k: pytest.fail("superseded owner entered host store"))
        else:
            original_persist = bridge.persist_chatgpt_host_visible_reply
            original_ack = server.note_public_host_finalization

            def persist(**kwargs: Any) -> Any:
                (tmp_path / "probe-commit").touch()
                _wait_for(tmp_path / "blocked-commit")
                return original_persist(**kwargs)

            def ack(**kwargs: Any) -> Any:
                (tmp_path / "probe-ack").touch()
                _wait_for(tmp_path / "blocked-ack")
                return original_ack(**kwargs)

            monkeypatch.setattr(bridge, "persist_chatgpt_host_visible_reply", persist)
            monkeypatch.setattr(server, "note_public_host_finalization", ack)
        result = server.finalize_public_host_candidate(
            authority=authority, candidate=candidate, chat_bridge_meta={}, contract={},
            host_action_evidence=[],
        )["result"]
        if takeover == "before":
            assert result["accepted"] is False
            assert result["error_code"] == "phase2_durable_owner_unverified"
            assert result["must_not_replay"] is True
            assert "final_visible_text" not in result
            assert before is not None
            assert server._chat_state_path.read_bytes() == before
            assert not list(tmp_path.rglob("consumed/*.json"))
        else:
            assert result["accepted"] is True, result
            assert result["host_finalization_lifecycle_complete"] is True
            assert (tmp_path / "blocked-commit").is_file()
            assert (tmp_path / "blocked-ack").is_file()
            assert child.poll() is None
            record = store.read_committed_host_request(tmp_path, turn_id=job.host_turn_id)
            assert record["binding"]["daemon_request_id"] == job.request_id
            assert record["binding"]["daemon_instance_id"] == server.daemon_instance_id
            assert len(list(tmp_path.rglob("consumed/*.json"))) == 1
            (tmp_path / "owner-probe-release").touch()
            assert child.wait(timeout=40) == 0
        replacement = json.loads((tmp_path / "replacement-owner.json").read_text(encoding="utf-8"))
        assert replacement["instance"] != server.daemon_instance_id
        ledger = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        assert ledger["execution_daemon_instance_id"] == replacement["instance"]
        assert len([r for r in ledger["jobs"] if r["request_id"] == job.request_id]) == 1
        if takeover == "during":
            row = next(r for r in ledger["jobs"] if r["request_id"] == job.request_id)
            assert row["status"] in {"completed", "recovered_after_restart"}
            assert len(list(tmp_path.rglob("consumed/*.json"))) == 1
            replay = server.finalize_public_host_candidate(
                authority=authority, candidate=candidate, chat_bridge_meta={}, contract={},
                host_action_evidence=[],
            )["result"]
            assert replay["accepted"] is False and replay["must_not_replay"] is True
    finally:
        if child.poll() is None:
            (tmp_path / "owner-probe-release").touch()
            child.terminate()
            child.wait(timeout=15)

def test_phase2_rejects_real_pending_binding_with_wrong_runtime_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch, runtime_version="different-runtime-version")
        assert job.host_turn_id is not None and job.result is not None
        authority, _ = _candidate_binding(server, job)
        lifecycle = store.host_request_lifecycle_state(tmp_path, turn_id=job.host_turn_id)
        assert lifecycle["state"] == "pending"
        assert lifecycle["binding"]["runtime_version"] == "different-runtime-version"
        assert lifecycle["request_contract_hash"] == job.host_request_contract_hash
        before = server._chat_state_path.read_bytes()
        candidate, missing = build_chatgpt_host_visible_reply_payload(
            job.result, final_text="Rozumiem Twoją wiadomość.",
        )
        assert candidate is not None and not missing
        monkeypatch.setattr(bridge, "persist_chatgpt_host_visible_reply",
                            lambda **_k: pytest.fail("wrong version reached finalizer"))
        result = server.finalize_public_host_candidate(
            authority=authority, candidate=candidate, chat_bridge_meta={}, contract={},
            host_action_evidence=[],
        )["result"]
        assert result["accepted"] is False
        assert result["error_code"] == "phase2_durable_binding_not_verified"
        assert result["must_not_replay"] is True
        assert "final_visible_text" not in result
        assert server._chat_state_path.read_bytes() == before
        assert store.host_request_lifecycle_state(tmp_path, turn_id=job.host_turn_id) == lifecycle
        assert not list(tmp_path.rglob("consumed/*.json"))


@pytest.mark.parametrize("operation", ["public_ack", "projection", "notification"])
def test_superseded_daemon_cannot_repair_committed_host_record(
    phase2_server: tuple[daemon.JaznDaemonServer, daemon.DaemonChatJob],
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str,
) -> None:
    from test_finalization_crash_atomicity import _finalize
    from test_stage05_f01_phase2_settlement_fence import _notify
    from latka_jazn.core.conversation_turn_api import RunnerOperations

    server, job = phase2_server
    assert job.result is not None and job.host_turn_id is not None
    candidate, missing = build_chatgpt_host_visible_reply_payload(
        job.result, final_text="Rozumiem Twoją wiadomość.",
    )
    assert candidate is not None and not missing
    result, errors = _finalize(tmp_path, candidate)
    assert result is not None and not errors
    settled, error = _notify(server, job, "accepted")
    assert settled is job and error is None and job.status == "completed"
    record = store.read_committed_host_request(tmp_path, turn_id=job.host_turn_id)
    assert record["binding"]["daemon_request_id"] == job.request_id
    child = subprocess.Popen([sys.executable, "-X", "utf8", "-c",
                              _OWNER_PROBE, str(tmp_path), "before"])
    try:
        assert child.wait(timeout=40) == 0
        ledger = server._chat_state_path.read_bytes()
        witness = server._chat_ledger_guard_path.read_bytes()
        assert json.loads(ledger)["execution_daemon_instance_id"] != server.daemon_instance_id
        before_count = job.host_finalization_attempt_count
        with monkeypatch.context() as injection:
            injection.setattr(store, "read_committed_host_request",
                              lambda *_a, **_k: pytest.fail("stale owner read repair capture"))
            injection.setattr(store, "mark_daemon_finalization_notification",
                              lambda *_a, **_k: pytest.fail("stale owner published notification"))
            injection.setattr(RunnerOperations, "recover_projection",
                              staticmethod(lambda **_k: pytest.fail("stale owner repaired projection")))
            with server._chat_jobs_lock:
                if operation == "public_ack":
                    _, error = server.note_public_host_finalization(
                        request_id=job.request_id, turn_id=job.host_turn_id,
                        trace_id=str(job.host_trace_id),
                        request_contract_hash=str(job.host_request_contract_hash),
                        outcome="accepted", reason="host_visible_reply_finalized", terminal=True,
                    )
                    assert error is not None
                    assert error["error_code"] == "host_finalization_durable_owner_unverified"
                    assert error["must_not_replay"] is True
                elif operation == "projection":
                    server._recover_committed_job_projections_locked(job)
                    assert job.host_projection_recovery_status != "published"
                else:
                    assert server._reconcile_committed_notification_locked(job) is False
        assert server._chat_execution_recovery_required
        assert job.host_finalization_attempt_count == before_count
        assert server._chat_state_path.read_bytes() == ledger
        assert server._chat_ledger_guard_path.read_bytes() == witness
        assert store.read_committed_host_request(tmp_path, turn_id=job.host_turn_id) == record
        assert len(list(tmp_path.rglob("consumed/*.json"))) == 1
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
