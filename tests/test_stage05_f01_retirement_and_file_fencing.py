"""Stage 05: strict lineage, resource-only retirement and real legacy file fences."""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core.chatgpt_host_pending_store import (
    calculate_host_request_contract_hash, persist_pending_host_request,
)
from latka_jazn.core.daemon_execution_authority import DaemonExecutionAuthority, admission_identity_witness
from latka_jazn.core.process_identity import process_fingerprint
from latka_jazn.core.runtime_daemon import write_json_atomic
from latka_jazn.core.runtime_session import JaznRuntimeSession
from latka_jazn.core.session_cleanup import discard_session_persistence_active, session_cleanup_scope
from latka_jazn.core.turn_checkpoint_writer import TurnCheckpointWriter
from latka_jazn.core.turn_execution import TurnExecutionContext, TurnPublicationDenied
from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker, RuntimeSessionWorker
from latka_jazn.memory.dziennik import DziennikRawJournal
from latka_jazn.memory.event_ledger import RuntimeEventLedger
from latka_jazn.memory.runtime_persistence import JsonlLayerAppender
from latka_jazn.memory.session_continuity import SessionContinuityManager
from latka_jazn.memory.store import MemoryStore


def _context() -> TurnExecutionContext:
    return TurnExecutionContext.create(
        request_id="synthetic-request", turn_id="synthetic-turn",
        trace_id="distinct-synthetic-trace", session_id="synthetic-session",
        timeout_seconds=180,
    )


def _result() -> dict[str, Any]:
    return {
        "ok": True, "final_visible_text": "synthetic",
        "final_visible_integrity": {"valid": True, "consensus": True},
        "final_visible_integrity_consensus": {"mismatch": False},
        "runtime_truth_gate": {"ok": True, "normal_response_allowed": True},
    }


def _commit(context: TurnExecutionContext, callback: Callable[[], Any]) -> dict[str, Any]:
    assert context.stage_semantic_write(data_type="synthetic", stage="test", commit=callback)
    return context.commit_if_allowed(_result(), job_status="completed")


def _isolated_environment(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "JAZN_NETWORK_TIME_FIRST": "0", "JAZN_NETWORK_TIME_IN_TURN": "0",
        "JAZN_ALLOW_NETWORK": "0", "JAZN_DICTIONARY_ALLOW_NETWORK": "0",
        "JAZN_MODEL_ADAPTER": "null", "JAZN_LLM_ROUTE": "off",
        "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS": "180",
        "JAZN_MEMORY_ROOT": str(root / "memory"),
        "JAZN_MEMORY_MODE": "optional",
    }.items():
        monkeypatch.setenv(name, value)
    (root / "main.py").write_text("# isolated runtime root\n", encoding="utf-8")
    (root / "memory" / "raw").mkdir(parents=True, exist_ok=True)
    (root / "memory" / "raw" / "dziennik.json").write_text("[]", encoding="utf-8")


def _bind_authority(root: Path, context: TurnExecutionContext) -> DaemonExecutionAuthority:
    identity = process_fingerprint(os.getpid())
    assert identity["available"] is True
    authority = DaemonExecutionAuthority(
        ledger_path=root / "authority.json", witness_path=root / "authority.witness",
        request_id=context.request_id, request_fingerprint="a" * 64,
        daemon_instance_id="synthetic-instance", worker_generation=7,
        turn_id=context.turn_id, trace_id=context.trace_id, session_id=context.session_id,
        daemon_pid=os.getpid(), daemon_identity_token=str(identity["identity_token"]),
    )
    rows = [{
        "request_id": context.request_id, "request_fingerprint": authority.request_fingerprint,
        "execution_daemon_instance_id": authority.daemon_instance_id,
        "worker_generation": authority.worker_generation, "status": "running",
        "execution_turn_id": context.turn_id, "execution_trace_id": context.trace_id,
        "execution_session_id": context.session_id,
    }]
    write_json_atomic(authority.witness_path, admission_identity_witness(rows), durable=True)
    write_json_atomic(authority.ledger_path, {
        "persistence_contract": "daemon_chat_recovery_metadata/v2",
        "admission_identity_witness_required": True,
        "execution_daemon_instance_id": authority.daemon_instance_id,
        "active_worker_generation": authority.worker_generation, "jobs": rows,
    }, durable=True)
    context.bind_daemon_execution_authority(authority)
    return authority


def test_actual_runtime_preserves_distinct_trace_and_close_cannot_overwrite_successor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _isolated_environment(tmp_path, monkeypatch)
    context = _context()
    authority = _bind_authority(tmp_path, context)
    session = JaznRuntimeSession(
        JaznConfig(root=tmp_path), session_id=context.session_id,
        no_carryover=True, source_client="test",
    )
    closed = False
    try:
        result = session.process_user_text("Jaka jest godzina?", _turn_context=context)
        assert result["trace"]["turn_id"] == context.turn_id
        assert result["trace"]["trace_id"] == context.trace_id
        assert result["trace"]["trace_id"] != context.request_id
        # A newer owner may publish the checkpoint before old cleanup executes.
        session.state.update(user_text="newer checkpoint", visible_text="newer response")
        assert session.state_store.save(session.state, turn_count=2)["session_state_saved"]
        checkpoint = session.state_store.path
        expected = checkpoint.read_bytes()
        runtime_path = session.engine.runtime_state_path
        runtime_path.parent.mkdir(parents=True, exist_ok=True)
        runtime_path.write_text('{"new_owner": true}', encoding="utf-8")
        state_bytes = runtime_path.read_bytes()
        ended: list[str] = []
        monkeypatch.setattr(session.wake_state_bridge, "end_session", lambda sid: ended.append(sid) or 0)
        with authority.serialization_guard():
            ledger = json.loads(authority.ledger_path.read_text(encoding="utf-8"))
            ledger["active_worker_generation"] += 1
            write_json_atomic(authority.ledger_path, ledger, durable=True)
        # Make the old in-memory state observably different from the successor.
        session.state.update(user_text="stale", visible_text="stale")
        session.close()
        closed = True
        assert checkpoint.read_bytes() == expected
        assert runtime_path.read_bytes() == state_bytes
        assert ended == []
    finally:
        if not closed:
            with session_cleanup_scope(discard=True):
                session.close()


@pytest.mark.parametrize("kind", ["checkpoint", "event", "layer", "journal", "continuity"])
def test_revoked_callback_cannot_publish_legacy_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    _isolated_environment(tmp_path, monkeypatch)
    context = _context()

    def checkpoint() -> Any:
        return TurnCheckpointWriter(tmp_path).build_and_append(
            turn_id=context.turn_id, trace_id=context.trace_id,
            timestamp_header="synthetic", user_text="synthetic", runtime_text="synthetic",
            visible_text="synthetic", detected_intent="synthetic", route="test",
            response_generation_mode="test", template_origin=None, validator=None, source_origin=None,
        )

    if kind == "checkpoint":
        write: Callable[[], Any] = checkpoint
        write()
        watched = list((TurnCheckpointWriter(tmp_path).base).rglob("*.json*"))
    elif kind == "event":
        ledger = RuntimeEventLedger(tmp_path, version="test")
        write = lambda: ledger.append_event("synthetic", actor="test", source="test")
        write()
        watched = [ledger.runtime_events_path, ledger.errors_path, ledger.conversation_turns_path]
    elif kind == "layer":
        layer = JsonlLayerAppender(tmp_path, "layered/synthetic.jsonl")
        write = lambda: layer.append_once({"id": "synthetic"}, fingerprint="new")
        layer.append_once({"id": "old"}, fingerprint="old")
        watched = [layer.path]
    elif kind == "journal":
        journal = DziennikRawJournal(tmp_path, storage_root=tmp_path / "synthetic-memory")
        journal.save({"meta": {}, "entries": []})
        write = lambda: journal.append_entry({"typ": "test"}, version="test", marker="test")
        watched = [journal.path]
    else:
        continuity = SessionContinuityManager(tmp_path, version="test")
        write = lambda: continuity.update_index(reason="synthetic", source="test")
        write()
        watched = [continuity.index_path, continuity.layer_path]
    before = {path: path.read_bytes() for path in watched}
    assert before

    def callback() -> None:
        context.cancel(reason="revoked inside callback")
        write()

    outcome = _commit(context, callback)
    assert outcome["committed"] is False
    assert outcome["authority_revoked"] is True
    assert {path: path.read_bytes() for path in watched} == before
    assert not list(tmp_path.rglob("*.tmp"))


def test_scoped_checkpoint_rejects_foreign_trace_before_append(tmp_path: Path) -> None:
    context = _context()
    writer = TurnCheckpointWriter(tmp_path)
    outcome = _commit(context, lambda: writer.build_and_append(
        turn_id=context.turn_id, trace_id="foreign-trace", timestamp_header="synthetic",
        user_text="synthetic", runtime_text="synthetic", visible_text="synthetic",
        detected_intent="test", route="test", response_generation_mode="test",
        template_origin=None, validator=None, source_origin=None,
    ))
    assert outcome["committed"] is False
    assert not list(writer.base.rglob("*.json*"))


def test_retired_legacy_store_close_rolls_back_unowned_transaction(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "legacy.sqlite3")
    store.con.execute("INSERT INTO meta VALUES('pending','forbidden')")
    with session_cleanup_scope(discard=True):
        store.close()
    reopened = MemoryStore(tmp_path / "legacy.sqlite3")
    try:
        assert reopened.get_meta("pending") is None
        assert reopened.con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        reopened.close()
    assert not discard_session_persistence_active()


class _CloseProbe:
    """Spawn-pickleable probe, recording scope and count outside semantic state."""

    def __init__(
        self, config: JaznConfig, *, session_id: str | None,
        no_carryover: bool, source_client: str,
    ) -> None:
        self.config = config
        self.state = SimpleNamespace(session_id=session_id)

    def close(self) -> None:
        with (self.config.root / "close-probe.txt").open("a", encoding="utf-8") as handle:
            handle.write("discard\n" if discard_session_persistence_active() else "normal\n")


@pytest.mark.parametrize("hard", [False, True])
@pytest.mark.parametrize("discard", [False, True])
def test_worker_closes_once_with_correct_cleanup_scope(
    tmp_path: Path, hard: bool, discard: bool,
) -> None:
    config = JaznConfig(root=tmp_path, memory_mode="off")
    worker: RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker
    if hard:
        worker = HardIsolatedRuntimeSessionWorker(
            session_factory=_CloseProbe, config=config, session_id="synthetic",
            no_carryover=True, source_client="test", command="--chat",
            timeout_seconds=30, startup_timeout_seconds=45, cancel_grace_seconds=2,
        )
    else:
        worker = RuntimeSessionWorker(
            session_factory=_CloseProbe, config=config, session_id="synthetic",
            no_carryover=True, source_client="test", command="--chat",
            timeout_seconds=30,
        )
    try:
        if discard:
            worker.discard_close()
        else:
            worker.close()
    finally:
        worker.close()
    assert (tmp_path / "close-probe.txt").read_text(encoding="utf-8").splitlines() == [
        "discard" if discard else "normal",
    ]


@pytest.mark.parametrize("revocation", ["cancel", "wrong_request", "wrong_trace"])
def test_pending_idempotent_reuse_cannot_bypass_authority(tmp_path: Path, revocation: str) -> None:
    context = _context()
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
    if revocation == "wrong_request":
        bridge["daemon_request_id"] = "other-request"
    elif revocation == "wrong_trace":
        bridge["trace_id"] = "other-trace"
    bridge["host_request_contract_hash"] = calculate_host_request_contract_hash(bridge)
    persist_pending_host_request(tmp_path, bridge)
    pending = next(tmp_path.rglob("pending/*.json"))
    original = pending.read_bytes()
    if revocation == "cancel":
        context.cancel(reason="revoked")
    with context.publication_scope(), pytest.raises(TurnPublicationDenied):
        persist_pending_host_request(tmp_path, bridge)
    assert pending.read_bytes() == original
