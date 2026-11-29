"""F01-D.2: single semantic commit owner and revocation-aware settlement."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import threading
import time
from typing import Any

import pytest

from latka_jazn.core.turn_execution import TurnExecutionContext


def _context(tmp_path: Path) -> TurnExecutionContext:
    return TurnExecutionContext.create(
        request_id="synthetic-fencing", turn_id="synthetic-turn",
        session_id="synthetic-session", trace_id="synthetic-trace",
        timeout_seconds=60, audit_db_path=tmp_path / "audit.sqlite3",
    )


def _result() -> dict[str, Any]:
    return {
        "ok": True, "final_visible_text": "synthetic",
        "final_visible_integrity": {"valid": True, "consensus": True},
        "final_visible_integrity_consensus": {"mismatch": False},
        "runtime_truth_gate": {"ok": True, "normal_response_allowed": True},
    }


@pytest.mark.parametrize("with_later_write", [False, True])
def test_cancel_during_callback_never_settles_success(
    tmp_path: Path, with_later_write: bool,
) -> None:
    context = _context(tmp_path)
    entered, release = threading.Event(), threading.Event()
    effects: list[str] = []

    def callback() -> None:
        entered.set()
        assert release.wait(10)
        effects.append("entered-effect")

    write_id = context.stage_semantic_write(
        data_type="synthetic", stage="test", commit=callback,
        compensate=lambda: effects.remove("entered-effect"),
    )
    assert write_id is not None
    if with_later_write:
        assert context.stage_semantic_write(
            data_type="later", stage="test", commit=lambda: effects.append("forbidden"),
        ) is not None

    with ThreadPoolExecutor(max_workers=2) as pool:
        owner = pool.submit(context.commit_if_allowed, _result(), job_status="completed")
        try:
            assert entered.wait(10)
            cancel = pool.submit(context.cancel, reason="synthetic timeout", error_code="execution_timeout")
            cancel.result(timeout=5)  # cancellation must not wait for callback
            assert context.cancelled
            assert not owner.done()
        finally:
            release.set()
        outcome = owner.result(timeout=10)

    assert outcome["committed"] is False
    assert outcome["authority_revoked"] is True
    assert outcome["reason"] == "execution_timeout"
    assert outcome["partial_commit_detected"] is True
    assert outcome["committed_count"] == 1
    assert outcome["rejected_count"] == int(with_later_write)
    assert outcome["compensation"]["complete"] is True
    assert effects == []
    receipt = json.loads(Path(outcome["recovery_outbox"]["path"]).read_text(encoding="utf-8"))
    assert receipt["authority_revoked"] is True
    assert receipt["committed_write_ids"] == [write_id]
    assert len(receipt["pending_write_ids"]) == int(with_later_write)
    snapshot = context.snapshot()
    assert snapshot["canonical_persistence"]["commit_complete"] is False
    assert snapshot["canonical_persistence"]["committed_total"] == 1
    assert snapshot["canonical_persistence"]["rejected_total"] == int(with_later_write)
    assert snapshot["stages"]["canonical_persistence_commit"]["status"] == "cancelled"
    assert context.commit_if_allowed(_result(), job_status="completed")["committed"] is False
    assert context.stage_semantic_write(data_type="late", stage="test", commit=lambda: None) is None


def test_expired_last_callback_with_no_compensator_reports_unresolved_effect(tmp_path: Path) -> None:
    context = _context(tmp_path)
    effects: list[str] = []

    def callback() -> None:
        effects.append("uncompensated")
        context.deadline_monotonic = time.monotonic() - 1

    write_id = context.stage_semantic_write(data_type="synthetic", stage="test", commit=callback)
    assert write_id is not None
    outcome = context.commit_if_allowed(_result(), job_status="completed")
    assert outcome["committed"] is False
    assert outcome["authority_revoked"] is True
    assert outcome["reason"] == "execution_timeout"
    assert outcome["persistence_degraded"] is True
    assert outcome["partial_commit_detected"] is True
    assert outcome["compensation"]["unavailable_write_ids"] == [write_id]
    assert outcome["compensation"]["complete"] is False
    assert outcome["recovery_outbox"]["written"] is True
    # Deliberately retain proof of the effect: no claim that arbitrary I/O
    # can be undone by this in-memory coordinator.
    assert effects == ["uncompensated"]
    assert context.snapshot()["canonical_persistence"]["commit_complete"] is False
    assert context.commit_if_allowed(_result(), job_status="completed")["committed"] is False
    assert effects == ["uncompensated"]


def test_concurrent_commit_does_not_duplicate_callbacks_or_admit_late_staging(tmp_path: Path) -> None:
    context = _context(tmp_path)
    entered, release = threading.Event(), threading.Event()
    effects: list[str] = []

    def callback() -> None:
        entered.set()
        assert release.wait(10)
        effects.append("once")

    assert context.stage_semantic_write(data_type="synthetic", stage="test", commit=callback)
    with ThreadPoolExecutor(max_workers=2) as pool:
        winner = pool.submit(context.commit_if_allowed, _result(), job_status="completed")
        try:
            assert entered.wait(10)
            loser = pool.submit(context.commit_if_allowed, _result(), job_status="completed")
            denied = loser.result(timeout=5)
            assert denied["committed"] is False
            assert denied["reason"] == "canonical_commit_in_progress"
            assert context.stage_semantic_write(
                data_type="late", stage="test", commit=lambda: effects.append("forbidden"),
            ) is None
            assert effects == []
        finally:
            release.set()
        outcome = winner.result(timeout=10)
    assert outcome["committed"] is True
    assert outcome["committed_count"] == 1
    assert effects == ["once"]
    assert context.commit_if_allowed(_result(), job_status="completed")["reason"] == "already_committed"
    assert context.stage_semantic_write(data_type="late", stage="test", commit=lambda: None) is None


def test_rejected_staging_is_terminal_even_if_next_candidate_passes_gates(tmp_path: Path) -> None:
    context = _context(tmp_path)
    effects: list[str] = []
    assert context.stage_semantic_write(data_type="synthetic", stage="test", commit=lambda: effects.append("bad"))
    denied = context.commit_if_allowed({**_result(), "ok": False}, job_status="completed")
    assert denied["reason"] == "result_not_ok"
    assert context.stage_semantic_write(data_type="new", stage="test", commit=lambda: effects.append("bad")) is None
    again = context.commit_if_allowed(_result(), job_status="completed")
    assert again["committed"] is False and again["reason"] == "result_not_ok"
    assert effects == []


def test_explicit_rejection_during_commit_revokes_last_callback(tmp_path: Path) -> None:
    context = _context(tmp_path)
    effects: list[str] = []

    def callback() -> None:
        effects.append("effect")
        context.reject_staging(reason="synthetic_rejection")

    assert context.stage_semantic_write(
        data_type="synthetic", stage="test", commit=callback,
        compensate=lambda: effects.remove("effect"),
    )
    outcome = context.commit_if_allowed(_result(), job_status="completed")
    assert outcome["committed"] is False
    assert outcome["reason"] == "synthetic_rejection"
    assert outcome["authority_revoked"] is True
    assert outcome["compensation"]["complete"] is True
    assert effects == []


def test_failed_callback_is_not_replayed_and_uncertain_effect_is_reported(tmp_path: Path) -> None:
    context = _context(tmp_path)
    effects: list[str] = []

    def callback() -> None:
        effects.append("possible partial effect")
        raise OSError("synthetic write failure")

    write_id = context.stage_semantic_write(data_type="synthetic", stage="test", commit=callback)
    assert write_id is not None
    outcome = context.commit_if_allowed(_result(), job_status="completed")
    assert outcome["committed"] is False
    assert outcome["failed_write_effect_unknown"] is True
    assert outcome["failed_write_id"] == write_id
    receipt = json.loads(Path(outcome["recovery_outbox"]["path"]).read_text(encoding="utf-8"))
    assert receipt["failed_write_effect_unknown"] is True
    assert context.commit_if_allowed(_result(), job_status="completed")["reason"] == "canonical_commit_already_attempted"
    assert effects == ["possible partial effect"]


@pytest.mark.parametrize("cancel_after_commit", [False, True])
def test_runner_rejects_revoked_commit_without_checkpoint_or_accepted_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel_after_commit: bool,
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
    session = JaznRuntimeSession(
        JaznConfig(root=tmp_path), session_id="fencing-runner",
        no_carryover=True, source_client="test",
    )
    try:
        context = TurnExecutionContext.create(
            request_id="fencing-runner-request", turn_id="fencing-runner-turn",
            session_id=session.state.session_id, timeout_seconds=60,
            audit_db_path=session.config.audit_db_path,
        )
        called: list[str] = []

        def revoke() -> None:
            called.append("callback")
            if not cancel_after_commit:
                context.cancel(reason="synthetic cancellation during commit", error_code="execution_timeout")

        original_commit = context.commit_if_allowed

        def commit_then_cancel(result: dict[str, Any], *, job_status: str) -> dict[str, Any]:
            outcome = original_commit(result, job_status=job_status)
            assert outcome["committed"] is True
            context.cancel(reason="synthetic cancellation after commit", error_code="execution_timeout")
            return outcome

        assert context.stage_semantic_write(
            data_type="synthetic", stage="test", commit=revoke,
            compensate=lambda: called.append("compensated"),
        )
        with monkeypatch.context() as guard:
            if cancel_after_commit:
                guard.setattr(context, "commit_if_allowed", commit_then_cancel)
            guard.setattr(session.state_store, "save", lambda *_a, **_k: pytest.fail("late checkpoint"))
            guard.setattr(session.conversation_state_store, "append_finalized_turn",
                          lambda *_a, **_k: pytest.fail("late accepted history"))
            result = session.process_user_text("Jaka jest godzina?", _turn_context=context)
        assert called == (["callback"] if cancel_after_commit else ["callback", "compensated"])
        assert result["ok"] is False and result["answer_ok"] is False
        assert result["execution_state"] == "rejected"
        assert result["error_code"] == "execution_timeout"
        assert result["must_not_replay"] is True
        assert result["must_not_claim_runtime_voice"] is True
        assert not result["final_visible_text"]
        # A completed semantic write is not a completed conversation.
        assert result["canonical_persistence_ok"] is cancel_after_commit
        assert result["session_persistence_ok"] is False
        assert result["conversation_state_persistence"]["ok"] is False
        assert result["persistence_degraded"] is True
        assert result["persistence_state"] == "degraded"
    finally:
        session.close()
