"""F01-D.3: actual local JSON publication is gated by live turn authority."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from latka_jazn.core import conversation_state_store as history
from latka_jazn.core import runtime_session_state as checkpoints
from latka_jazn.core.turn_execution import TurnExecutionContext, TurnPublicationDenied


def _context() -> TurnExecutionContext:
    return TurnExecutionContext.create(
        request_id="synthetic-request", turn_id="synthetic-turn",
        trace_id="synthetic-trace", session_id="synthetic-session", timeout_seconds=60,
    )


def _cancel(context: TurnExecutionContext) -> None:
    context.cancel(reason="synthetic cancellation before publication", error_code="execution_timeout")


def _append(store: history.ConversationStateStore, **overrides: str) -> dict[str, Any]:
    return store.append_finalized_turn(
        session_id=overrides.get("session_id", "synthetic-session"),
        turn_id=overrides.get("turn_id", "synthetic-turn"),
        trace_id=overrides.get("trace_id", "synthetic-trace"),
        user_text="synthetic input", assistant_text="synthetic output", source="test",
    )


def test_real_history_temp_prepared_but_cancelled_before_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = history.ConversationStateStore(tmp_path)
    context = _context()
    original = json.dump
    prepared: list[bool] = []

    def dump_then_cancel(*args: Any, **kwargs: Any) -> None:
        original(*args, **kwargs)
        prepared.append(True)
        _cancel(context)

    with monkeypatch.context() as fault:
        fault.setattr(history.json, "dump", dump_then_cancel)
        with context.publication_scope():
            outcome = _append(store)
    assert prepared == [True]
    assert outcome["ok"] is False
    assert outcome["status"] == "turn_publication_denied"
    assert outcome["publication_authority_error"] == "execution_timeout"
    assert store.load_context_projection(context.session_id)["total_turn_count"] == 0
    assert not list(tmp_path.rglob("*.tmp"))
    # Scope is reset even on refusal; independent canonical callers retain
    # their existing contract, not the cancelled turn's context.
    assert _append(store)["ok"] is True


@pytest.mark.parametrize("field", ["session_id", "turn_id", "trace_id"])
def test_scoped_history_refuses_wrong_lineage(tmp_path: Path, field: str) -> None:
    store = history.ConversationStateStore(tmp_path)
    with _context().publication_scope():
        outcome = _append(store, **{field: "different"})
    assert outcome["ok"] is False
    assert outcome["publication_authority_error"] == "publication_lineage_mismatch"
    assert not list(store.storage_root.rglob("*.json"))
    assert not list(tmp_path.rglob("*.tmp"))


def test_scoped_checkpoint_revocation_preserves_previous_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = checkpoints.RuntimeSessionStateStore(tmp_path)
    context = _context()
    state = store.load_or_create(context.session_id)
    assert store.save(state, turn_count=0)["session_state_saved"] is True
    previous = store.path.read_bytes()
    pointer = store.latest_path.read_bytes()
    state.update(user_text="synthetic new input", visible_text="synthetic new output")
    original = json.dump

    def dump_then_cancel(*args: Any, **kwargs: Any) -> None:
        original(*args, **kwargs)
        _cancel(context)

    with monkeypatch.context() as fault:
        fault.setattr(checkpoints.json, "dump", dump_then_cancel)
        with context.publication_scope():
            outcome = store.save(state, turn_count=1)
    assert outcome["session_state_saved"] is False
    assert outcome["continuity_checkpoint_written"] is False
    assert outcome["publication_authority_error"] == "execution_timeout"
    assert store.path.read_bytes() == previous
    assert store.latest_path.read_bytes() == pointer
    assert not list(tmp_path.rglob("*.tmp"))


def test_revocation_between_primary_and_pointer_reports_partial_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = checkpoints.RuntimeSessionStateStore(tmp_path)
    context = _context()
    state = store.load_or_create(context.session_id)
    assert store.save(state, turn_count=0)["session_state_saved"] is True
    pointer = store.latest_path.read_bytes()
    state.update(user_text="synthetic new input", visible_text="synthetic new output")
    original = checkpoints._fsync_directory

    def sync_then_cancel(path: Path) -> None:
        original(path)
        _cancel(context)

    with monkeypatch.context() as fault:
        fault.setattr(checkpoints, "_fsync_directory", sync_then_cancel)
        with context.publication_scope():
            outcome = store.save(state, turn_count=1)
    assert outcome["session_state_saved"] is False
    assert outcome["continuity_checkpoint_written"] is True
    assert outcome["latest_session_pointer_saved"] is False
    assert outcome["publication_authority_error"] == "execution_timeout"
    assert outcome["continuity_generation"] == 2
    assert json.loads(store.path.read_bytes())["last_user_text"] == "synthetic new input"
    assert store.latest_path.read_bytes() == pointer
    assert not list(tmp_path.rglob("*.tmp"))


def test_phase1_staging_rejection_does_not_revoke_scoped_pre_turn_checkpoint(tmp_path: Path) -> None:
    store = checkpoints.RuntimeSessionStateStore(tmp_path)
    context = _context()
    state = store.load_or_create(context.session_id, no_carryover=True)
    context.reject_staging(reason="awaiting_host_finalization")
    with context.publication_scope():
        outcome = store.save(state, turn_count=0)
    assert outcome["session_state_saved"] is True
    assert outcome["continuity_checkpoint_written"] is True
    assert outcome["latest_session_pointer_saved"] is False
    assert "publication_authority_error" not in outcome


def test_runner_revoked_checkpoint_cannot_be_republished_on_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from latka_jazn.config import JaznConfig
    from latka_jazn.core.runtime_session import JaznRuntimeSession

    for name, value in {
        "JAZN_NETWORK_TIME_FIRST": "0", "JAZN_NETWORK_TIME_IN_TURN": "0",
        "JAZN_ALLOW_NETWORK": "0", "JAZN_DICTIONARY_ALLOW_NETWORK": "0",
        "JAZN_MODEL_ADAPTER": "null", "JAZN_LLM_ROUTE": "off",
    }.items():
        monkeypatch.setenv(name, value)
    (tmp_path / "main.py").write_text("# isolated runtime root\n", encoding="utf-8")
    context = _context()
    session = JaznRuntimeSession(
        JaznConfig(root=tmp_path), session_id=context.session_id,
        no_carryover=True, source_client="test",
    )
    try:
        assert session.state_store.save(session.state, turn_count=0)["session_state_saved"] is True
        previous = session.state_store.path.read_bytes()
        original_write = checkpoints._atomic_write_json

        def revoke_before_write(path: Path, payload: Any) -> None:
            _cancel(context)
            original_write(path, payload)

        with monkeypatch.context() as fault:
            fault.setattr(checkpoints, "_atomic_write_json", revoke_before_write)
            outcome = session.process_user_text("Jaka jest godzina?", _turn_context=context)
        assert outcome["ok"] is False
        assert outcome["answer_ok"] is False
        assert outcome["must_not_replay"] is True
        assert outcome["session_persistence"]["publication_authority_error"] == "execution_timeout"
        assert outcome["conversation_state_persistence"]["ok"] is False
        assert session.state_store.path.read_bytes() == previous
        assert session.conversation_state_store.load_context_projection(context.session_id)["total_turn_count"] == 0
    finally:
        session.close()
    assert session.state_store.path.read_bytes() == previous


def test_conflicting_nested_publication_scope_cannot_replace_owner(tmp_path: Path) -> None:
    store = history.ConversationStateStore(tmp_path)
    owner = _context()
    foreign = TurnExecutionContext.create(
        request_id="other-request", turn_id="other-turn", trace_id="other-trace",
        session_id=owner.session_id, timeout_seconds=60,
    )
    with owner.publication_scope():
        with pytest.raises(TurnPublicationDenied, match="publication_context_conflict"):
            with foreign.publication_scope():
                pytest.fail("foreign publication scope entered")
        assert _append(store)["ok"] is True
    assert store.load_context_projection(owner.session_id)["total_turn_count"] == 1
