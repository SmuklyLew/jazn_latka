"""F01-D.4: durable generation authority at real cross-process storage boundaries."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json
import os
import threading
import time
from typing import Any

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core.chatgpt_host_pending_store import (
    calculate_host_request_contract_hash, persist_pending_host_request,
)
from latka_jazn.core.daemon_execution_authority import (
    DaemonExecutionAuthority, DaemonExecutionAuthorityDenied, admission_identity_witness,
)
from latka_jazn.core.process_identity import process_fingerprint
from latka_jazn.core.runtime_daemon import JaznDaemonHandler, JaznDaemonServer, write_json_atomic
from latka_jazn.core.turn_execution import TurnExecutionContext, TurnPublicationDenied
from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.turn_memory_transaction import TurnMemoryTransaction


def _result() -> dict[str, Any]:
    return {
        "ok": True, "final_visible_text": "synthetic",
        "final_visible_integrity": {"valid": True, "consensus": True},
        "final_visible_integrity_consensus": {"mismatch": False},
        "runtime_truth_gate": {"ok": True, "normal_response_allowed": True},
    }


def _binding(root: Path) -> tuple[TurnExecutionContext, DaemonExecutionAuthority, dict[str, Any]]:
    context = TurnExecutionContext.create(
        request_id="synthetic-request", turn_id="synthetic-turn",
        trace_id="synthetic-trace", session_id="synthetic-session", timeout_seconds=90,
    )
    fingerprint = process_fingerprint(os.getpid())
    assert fingerprint["available"] is True
    authority = DaemonExecutionAuthority(
        ledger_path=root / "daemon_chat_jobs.json", witness_path=root / "admission-established",
        request_id=context.request_id, request_fingerprint="a" * 64,
        daemon_instance_id="synthetic-instance", worker_generation=7,
        turn_id=context.turn_id, trace_id=context.trace_id, session_id=context.session_id,
        daemon_pid=os.getpid(), daemon_identity_token=str(fingerprint["identity_token"]),
    )
    payload: dict[str, Any] = {
        "persistence_contract": "daemon_chat_recovery_metadata/v2",
        "admission_identity_witness_required": True,
        "execution_daemon_instance_id": authority.daemon_instance_id,
        "active_worker_generation": authority.worker_generation,
        "jobs": [{
            "request_id": authority.request_id, "request_fingerprint": authority.request_fingerprint,
            "execution_daemon_instance_id": authority.daemon_instance_id,
            "worker_generation": authority.worker_generation, "status": "running",
            "execution_turn_id": authority.turn_id, "execution_trace_id": authority.trace_id,
            "execution_session_id": authority.session_id,
        }],
    }
    write_json_atomic(authority.witness_path, admission_identity_witness(payload["jobs"]), durable=True)
    write_json_atomic(authority.ledger_path, payload, durable=True)
    context.bind_daemon_execution_authority(authority)
    return context, authority, payload


@pytest.mark.parametrize("field", [
    "status", "generation", "instance", "row_generation", "turn", "trace",
    "session", "fingerprint", "witness", "missing", "process",
])
def test_revoked_or_unverified_durable_grant_is_denied(tmp_path: Path, field: str) -> None:
    context, authority, payload = _binding(tmp_path)
    with authority.guard():
        assert context.trace_id == authority.trace_id
    with authority.serialization_guard():
        row = payload["jobs"][0]
        if field == "generation":
            payload["active_worker_generation"] += 1
        elif field == "instance":
            payload["execution_daemon_instance_id"] = "replacement"
        elif field == "witness":
            write_json_atomic(authority.witness_path, {}, durable=True)
        elif field == "process":
            authority = replace(authority, daemon_identity_token="wrong-token")
        elif field == "missing":
            authority.ledger_path.unlink()
        else:
            key = {
                "status": "status", "row_generation": "worker_generation",
                "turn": "execution_turn_id", "trace": "execution_trace_id",
                "session": "execution_session_id", "fingerprint": "request_fingerprint",
            }[field]
            row[key] = "revoked"
        if field != "missing":
            write_json_atomic(authority.ledger_path, payload, durable=True)
    with pytest.raises(DaemonExecutionAuthorityDenied):
        with authority.guard():
            pytest.fail("stale authority entered publication")


def _wait_for(path: Path, timeout: float = 25.0) -> None:
    deadline = time.monotonic() + timeout
    while not path.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError(f"synthetic barrier not reached: {path.name}")
        time.sleep(0.01)


class _SQLiteWorkerSession:
    """Spawn-pickleable synthetic worker; actual disk transactions, no model."""

    def __init__(
        self, config: JaznConfig, *, session_id: str | None,
        no_carryover: bool, source_client: str,
    ) -> None:
        self.config = config
        self.state = SimpleNamespace(session_id=session_id)

    def close(self) -> None:
        pass

    def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
        context = kwargs["_turn_context"]
        assert isinstance(context, TurnExecutionContext)
        assert context.daemon_execution_authority is not None
        assert context.trace_id == "synthetic-trace"
        root = self.config.root

        def pause() -> None:
            (root / "worker-ready").touch()
            _wait_for(root / "worker-release")

        def callback() -> None:
            with MemoryTierStore(root / "synthetic.sqlite3") as store:
                tx = TurnMemoryTransaction(store)
                tx.stage_outbox(event_type="synthetic", aggregate_id="synthetic",
                                payload={"synthetic": True}, idempotency_key="synthetic")
                if user_text == "open-transaction":
                    tx.stage_before_commit_hook(pause)
                elif user_text == "commit-entered":
                    def trace(sql: str) -> None:
                        if sql.strip().upper() == "COMMIT":
                            pause()
                    store.con.set_trace_callback(trace)
                tx.commit()

        assert context.stage_semantic_write(data_type="memory", stage="test", commit=callback)
        outcome = context.commit_if_allowed(_result(), job_status="completed")
        return {"ok": outcome["committed"], "outcome": outcome, "trace_id": context.trace_id}


def _worker(root: Path) -> HardIsolatedRuntimeSessionWorker:
    return HardIsolatedRuntimeSessionWorker(
        session_factory=_SQLiteWorkerSession, config=JaznConfig(root=root, memory_mode="off"),
        session_id="synthetic-session", no_carryover=True, source_client="test",
        command="--chat", timeout_seconds=75, startup_timeout_seconds=45,
    )


def _assert_db(root: Path, expected: int) -> None:
    with MemoryTierStore(root / "synthetic.sqlite3") as store:
        assert store.stats()["memory_outbox"] == expected
        assert store.validate()["ok"] is True


def test_spawned_worker_receives_exact_authority_and_commits(tmp_path: Path) -> None:
    context, _, _ = _binding(tmp_path)
    worker = _worker(tmp_path)
    try:
        result = worker.process_user_text("authorized", _turn_context=context)
        assert result["ok"] is True
        assert result["trace_id"] == context.trace_id
        assert result["hard_worker_process"]["worker_pid"] != os.getpid()
    finally:
        worker.close()
    _assert_db(tmp_path, 1)


def test_spawned_worker_rolls_back_after_durable_revocation(tmp_path: Path) -> None:
    context, authority, payload = _binding(tmp_path)
    worker = _worker(tmp_path)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(worker.process_user_text, "open-transaction", _turn_context=context)
            try:
                _wait_for(tmp_path / "worker-ready")
                with authority.serialization_guard():
                    payload["jobs"][0]["status"] = "execution_timeout"
                    write_json_atomic(authority.ledger_path, payload, durable=True)
            finally:
                (tmp_path / "worker-release").touch()
            response = result.result(timeout=30)
        assert response["ok"] is False
        assert response["outcome"]["authority_revoked"] is True
    finally:
        worker.close()
    _assert_db(tmp_path, 0)


def test_revocation_serializes_against_entered_commit_in_spawned_worker(tmp_path: Path) -> None:
    context, authority, payload = _binding(tmp_path)
    worker = _worker(tmp_path)
    attempting = threading.Event()

    def revoke() -> None:
        attempting.set()
        with authority.serialization_guard():
            payload["active_worker_generation"] += 1
            write_json_atomic(authority.ledger_path, payload, durable=True)

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = pool.submit(worker.process_user_text, "commit-entered", _turn_context=context)
            try:
                _wait_for(tmp_path / "worker-ready")
                revocation = pool.submit(revoke)
                assert attempting.wait(5)
                with pytest.raises(FutureTimeout):
                    revocation.result(timeout=0.15)
            finally:
                (tmp_path / "worker-release").touch()
            result.result(timeout=30)
            revocation.result(timeout=10)
        with pytest.raises(DaemonExecutionAuthorityDenied):
            with authority.guard():
                pytest.fail("old generation")
    finally:
        worker.close()
    # Already-entered COMMIT may finish before revocation linearizes.
    _assert_db(tmp_path, 1)


def test_pending_host_publication_denied_after_generation_revocation(tmp_path: Path) -> None:
    context, authority, payload = _binding(tmp_path)
    bridge: dict[str, Any] = {
        "phase": "host_visible_generation_requested",
        "turn_id": context.turn_id, "trace_id": context.trace_id,
        "timestamp_header": "synthetic", "timezone": "Europe/Warsaw",
        "timestamp_sample_iso": "2026-01-01T12:00:00+01:00",
        "timestamp_source": "synthetic", "timestamp_trusted": True,
        "author_id": "synthetic", "author_label": "synthetic",
        "author_source": "canonical", "state_emoticon": ":)",
        "user_text_sha256": "a" * 64, "finalization_contract_hash": "b" * 64,
        "runtime_context_sha256": "c" * 64, "daemon_request_id": context.request_id,
    }
    bridge["host_request_contract_hash"] = calculate_host_request_contract_hash(bridge)
    with authority.serialization_guard():
        payload["active_worker_generation"] += 1
        write_json_atomic(authority.ledger_path, payload, durable=True)
    with context.publication_scope(), pytest.raises(TurnPublicationDenied):
        persist_pending_host_request(tmp_path, bridge)
    assert not list(tmp_path.rglob("pending/*.json"))


def test_daemon_pickup_binds_exact_durable_owner_and_old_consumer_cannot_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = JaznDaemonServer(
        ("127.0.0.1", 0), JaznDaemonHandler, config=JaznConfig(root=tmp_path, memory_mode="off"),
        marker_path=tmp_path / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json",
        hard_worker_process_isolation=False,
    )
    monkeypatch.setattr(server, "start_chat_worker", lambda: None)
    monkeypatch.setattr(server, "start_chat_watchdog", lambda: None)
    try:
        job, created, error = server.submit_chat_job(
            request_id="synthetic-daemon", user_text="synthetic", session_id="synthetic-session",
            input_field="message", no_carryover=False, client="test",
        )
        assert job is not None and created and error is None
        assert server._chat_queue.get_nowait() is job
        server._chat_queue.task_done()
        server._chat_worker_generation = 2
        monkeypatch.setattr(server, "get_session", lambda *_a, **_k: pytest.fail("stale dispatch"))
        server._process_chat_job(job, worker_generation=1)
        assert job.status == "queued"
        assert server._chat_queue.get_nowait() is job
        server._chat_queue.task_done()
        observed: list[str] = []

        def probe(*_a: Any, **_k: Any) -> Any:
            context = job.turn_context
            assert context is not None
            authority = context.daemon_execution_authority
            assert authority is not None and authority.worker_generation == 2
            with authority.guard():
                observed.append(authority.request_id)
            raise RuntimeError("synthetic stop before session")

        monkeypatch.setattr(server, "get_session", probe)
        server._process_chat_job(job, worker_generation=2)
        assert observed == [job.request_id]
        assert job.terminal()
        assert job.turn_context is not None
        assert job.turn_context.check_daemon_execution_authority() is not None
    finally:
        server.close_sessions()
        server.server_close()
