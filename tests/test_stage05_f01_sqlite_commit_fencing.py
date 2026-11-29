"""Stage 05: cooperative semantic authority at the real memory SQLite sink."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any

import pytest

from latka_jazn.core.turn_execution import TurnExecutionContext
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.turn_memory_transaction import TurnMemoryTransaction


def _context() -> TurnExecutionContext:
    return TurnExecutionContext.create(
        request_id="sqlite-fence-request", turn_id="sqlite-fence-turn",
        session_id="sqlite-fence-session", trace_id="sqlite-fence-trace",
        timeout_seconds=60,
    )


def _result() -> dict[str, Any]:
    return {
        "ok": True, "final_visible_text": "synthetic",
        "final_visible_integrity": {"valid": True, "consensus": True},
        "final_visible_integrity_consensus": {"mismatch": False},
        "runtime_truth_gate": {"ok": True, "normal_response_allowed": True},
    }


def _stage_event(store: MemoryTierStore, key: str) -> TurnMemoryTransaction:
    transaction = TurnMemoryTransaction(store)
    transaction.stage_outbox(
        event_type="synthetic.fencing", aggregate_id=key,
        payload={"synthetic": True}, idempotency_key=key,
    )
    return transaction


def _assert_database(path: Path, *, expected: int) -> None:
    with MemoryTierStore(path) as store:
        assert store.stats()["memory_outbox"] == expected
        assert store.validate()["ok"] is True


def test_authorized_staged_transaction_and_unscoped_caller(tmp_path: Path) -> None:
    path = tmp_path / "tiers.sqlite3"
    context = _context()

    def callback() -> None:
        with MemoryTierStore(path) as store:
            result = _stage_event(store, "authorized").commit()
            assert result.committed is True and result.outbox_written == 1

    assert context.stage_semantic_write(data_type="memory", stage="test", commit=callback)
    outcome = context.commit_if_allowed(_result(), job_status="completed")
    assert outcome["committed"] is True and outcome["committed_count"] == 1
    _assert_database(path, expected=1)
    context.cancel(reason="after settlement")
    # Scoped authority must not leak into unrelated later maintenance.
    with MemoryTierStore(path) as store:
        assert _stage_event(store, "maintenance").commit().committed is True
    _assert_database(path, expected=2)


@pytest.mark.parametrize("revocation", ["cancel", "deadline", "reject"])
def test_open_memory_transaction_rolls_back_on_revocation(
    tmp_path: Path, revocation: str,
) -> None:
    path = tmp_path / "tiers.sqlite3"
    context = _context()
    reached: list[str] = []

    def revoke() -> None:
        reached.append("inside_transaction")
        if revocation == "cancel":
            context.cancel(reason="synthetic cancellation")
        elif revocation == "deadline":
            context.deadline_monotonic = time.monotonic() - 1
        else:
            context.reject_staging(reason="synthetic_rejection")

    def callback() -> None:
        with MemoryTierStore(path) as store:
            tx = _stage_event(store, "must_not_persist")
            tx.stage_before_commit_hook(revoke)
            tx.commit()

    assert context.stage_semantic_write(data_type="memory", stage="test", commit=callback)
    outcome = context.commit_if_allowed(_result(), job_status="completed")
    assert reached == ["inside_transaction"]
    assert outcome["committed"] is False
    assert outcome["authority_revoked"] is True
    assert outcome["committed_count"] == 0
    assert context.commit_if_allowed(_result(), job_status="completed")["committed"] is False
    _assert_database(path, expected=0)


def test_other_thread_cancels_open_sqlite_transaction(tmp_path: Path) -> None:
    path = tmp_path / "tiers.sqlite3"
    context = _context()
    entered, release = threading.Event(), threading.Event()

    def hook() -> None:
        entered.set()
        assert release.wait(10)

    def callback() -> None:
        with MemoryTierStore(path) as store:
            tx = _stage_event(store, "concurrent-cancel")
            tx.stage_before_commit_hook(hook)
            tx.commit()

    assert context.stage_semantic_write(data_type="memory", stage="test", commit=callback)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(context.commit_if_allowed, _result(), job_status="completed")
        try:
            assert entered.wait(10)
            pool.submit(context.cancel, reason="concurrent cancellation").result(timeout=5)
            assert not future.done()
        finally:
            release.set()
        outcome = future.result(timeout=10)
    assert outcome["committed"] is False and outcome["authority_revoked"] is True
    _assert_database(path, expected=0)


def test_failed_commit_rolls_back_and_connection_can_be_reused(tmp_path: Path) -> None:
    path = tmp_path / "tiers.sqlite3"
    with MemoryTierStore(path) as store:
        # Deferred foreign key failure happens at COMMIT, not at INSERT.
        store.con.execute("CREATE TABLE synthetic_parent(id INTEGER PRIMARY KEY)")
        store.con.execute(
            "CREATE TABLE synthetic_child(parent_id INTEGER REFERENCES "
            "synthetic_parent(id) DEFERRABLE INITIALLY DEFERRED)"
        )
        with pytest.raises(sqlite3.IntegrityError):
            with store.transaction():
                store.con.execute("INSERT INTO synthetic_child VALUES(42)")
        assert not store.con.in_transaction
        assert store.con.execute("SELECT COUNT(*) FROM synthetic_child").fetchone()[0] == 0
        with store.transaction():
            store.con.execute("INSERT INTO synthetic_parent VALUES(42)")
            store.con.execute("INSERT INTO synthetic_child VALUES(42)")
        assert store.con.execute("SELECT COUNT(*) FROM synthetic_child").fetchone()[0] == 1
        assert store.validate()["ok"] is True
