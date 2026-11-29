"""Stage 05 F01-D.3b: actual legacy, Rest and initialization SQLite fences."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any, Callable

import pytest

from latka_jazn.core.turn_execution import TurnExecutionContext
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.memory.store import MemoryStore


def _context() -> TurnExecutionContext:
    return TurnExecutionContext.create(timeout_seconds=60)


def _commit(context: TurnExecutionContext, callback: Callable[[], None]) -> dict[str, Any]:
    assert context.stage_semantic_write(data_type="synthetic", stage="test", commit=callback)
    return context.commit_if_allowed({
        "ok": True, "final_visible_text": "synthetic",
        "final_visible_integrity": {"valid": True, "consensus": True},
        "final_visible_integrity_consensus": {"mismatch": False},
        "runtime_truth_gate": {"ok": True, "normal_response_allowed": True},
    }, job_status="completed")


def _assert_integrity(connection: sqlite3.Connection) -> None:
    assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert not connection.execute("PRAGMA foreign_key_check").fetchall()


@pytest.mark.parametrize("cancel", [False, True])
def test_legacy_semantic_fact_actual_sql(tmp_path: Path, cancel: bool) -> None:
    context = _context()
    store = MemoryStore(tmp_path / "legacy.sqlite3")
    seen: list[str] = []

    def trace(sql: str) -> None:
        if "INSERT OR REPLACE INTO semantic_facts" in sql:
            seen.append("insert")
            if cancel:
                context.cancel(reason="revoked inside actual SQL")

    try:
        store.con.set_trace_callback(trace)
        outcome = _commit(context, lambda: store.add_semantic_fact({
            "fact_id": "synthetic", "created_at_utc": "2026-01-01",
            "subject": "synthetic", "predicate": "is", "value": "test",
        }))
        assert seen == ["insert"]
        assert outcome["committed"] is not cancel
        assert store.stats()["semantic_facts"] == int(not cancel)
        assert not store.con.in_transaction
        _assert_integrity(store.con)
    finally:
        store.close()


@pytest.mark.parametrize("cancel", [False, True])
def test_rest_episode_actual_sql(tmp_path: Path, cancel: bool) -> None:
    context = _context()
    with RestCycleStore(tmp_path / "rest.sqlite3") as store:
        seen: list[str] = []

        def trace(sql: str) -> None:
            if "INSERT INTO rest_episodes" in sql:
                seen.append("insert")
                if cancel:
                    context.cancel(reason="revoked inside Rest SQL")

        def callback() -> None:
            store.start_episode(
                trigger="synthetic", continuity_mode="none",
                continuity_claim_allowed=False, shadow_mode=True,
                started_at_utc="2026-01-01", started_monotonic_ns=1,
            )

        store.con.set_trace_callback(trace)
        outcome = _commit(context, callback)
        assert seen == ["insert"]
        assert outcome["committed"] is not cancel
        assert (store.active_episode() is None) is cancel
        assert not store.con.in_transaction
        assert store.validate()["ok"] is True


@pytest.mark.parametrize("operation", ["commit", "script", "sql"])
def test_scoped_transaction_body_cannot_commit_early(tmp_path: Path, operation: str) -> None:
    context = _context()
    with MemoryTierStore(tmp_path / "tiers.sqlite3") as store:
        store.con.execute("CREATE TABLE synthetic_write(value TEXT)")

        def callback() -> None:
            with store.transaction():
                store.con.execute("INSERT INTO synthetic_write VALUES('forbidden')")
                if operation == "commit":
                    store.con.commit()
                elif operation == "script":
                    store.con.executescript("INSERT INTO synthetic_write VALUES('also forbidden');")
                else:
                    store.con.execute("COMMIT")

        outcome = _commit(context, callback)
        assert outcome["committed"] is False
        assert not store.con.in_transaction
        assert store.con.execute("SELECT COUNT(*) FROM synthetic_write").fetchone()[0] == 0
        # The temporary authorizer was removed on failure.
        with store.transaction():
            store.con.execute("INSERT INTO synthetic_write VALUES('allowed')")
        assert store.con.execute("SELECT COUNT(*) FROM synthetic_write").fetchone()[0] == 1
        _assert_integrity(store.con)


@pytest.mark.parametrize("kind", ["legacy", "tiers", "rest"])
def test_revoked_schema_initialization_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    from latka_jazn.memory import memory_tier_core_store, rest_cycle_store, store as legacy_store

    module, table = {
        "legacy": (legacy_store, "meta"),
        "tiers": (memory_tier_core_store, "memory_store_meta"),
        "rest": (rest_cycle_store, "rest_meta"),
    }[kind]
    path = tmp_path / "initialization.sqlite3"
    context = _context()
    original_connect = module.connect_runtime_writable
    observed: list[str] = []

    def connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        connection = original_connect(*args, **kwargs)

        def trace(sql: str) -> None:
            if f"INSERT OR REPLACE INTO {table}" in sql and not observed:
                observed.append(table)
                context.cancel(reason="revoked during schema metadata")

        connection.set_trace_callback(trace)
        return connection

    def callback() -> None:
        if kind == "legacy":
            MemoryStore(path).close()
        elif kind == "tiers":
            MemoryTierStore(path).close()
        else:
            RestCycleStore(path).close()

    monkeypatch.setattr(module, "connect_runtime_writable", connect)
    outcome = _commit(context, callback)
    assert observed == [table]
    assert outcome["committed"] is False and outcome["authority_revoked"] is True
    connection = sqlite3.connect(path)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name=?", (table,),
        ).fetchone()[0] == 0
        _assert_integrity(connection)
    finally:
        connection.close()


def test_legacy_unscoped_import_and_close_compatibility(tmp_path: Path) -> None:
    path = tmp_path / "legacy.sqlite3"
    store = MemoryStore(path)
    store.con.execute("INSERT INTO meta VALUES('pending-import','yes')")
    store.set_meta("next", "yes")
    assert not store.con.in_transaction
    store.con.execute("INSERT INTO meta VALUES('pending-close','yes')")
    store.close()
    reopened = MemoryStore(path)
    try:
        assert reopened.get_meta("pending-import") == "yes"
        assert reopened.get_meta("pending-close") == "yes"
        assert reopened.get_meta("next") == "yes"
        _assert_integrity(reopened.con)
    finally:
        reopened.close()


def test_scoped_close_cannot_commit_unowned_legacy_sql(tmp_path: Path) -> None:
    path = tmp_path / "legacy.sqlite3"
    store = MemoryStore(path)
    context = _context()

    def callback() -> None:
        store.con.execute("INSERT INTO meta VALUES('unowned','forbidden')")
        context.cancel(reason="revoked")
        store.close()

    outcome = _commit(context, callback)
    assert outcome["committed"] is False
    reopened = MemoryStore(path)
    try:
        assert reopened.get_meta("unowned") is None
        _assert_integrity(reopened.con)
    finally:
        reopened.close()


def test_process_exit_before_commit_preserves_sqlite_integrity(tmp_path: Path) -> None:
    path = tmp_path / "crash.sqlite3"
    with MemoryTierStore(path) as store:
        store.con.execute("CREATE TABLE synthetic_write(value TEXT)")
        with store.transaction():
            store.con.execute("INSERT INTO synthetic_write VALUES('accepted')")
    program = """
import os
import sys
from latka_jazn.memory.memory_tier_store import MemoryTierStore
with MemoryTierStore(sys.argv[1]) as store:
    with store.transaction():
        store.con.execute("INSERT INTO synthetic_write VALUES('uncommitted')")
        os._exit(17)
"""
    completed = subprocess.run(
        [sys.executable, "-c", program, str(path)], timeout=30,
        capture_output=True, check=False,
    )
    assert completed.returncode == 17, completed.stderr.decode(errors="replace")
    with MemoryTierStore(path) as store:
        rows = store.con.execute("SELECT value FROM synthetic_write").fetchall()
        assert [row[0] for row in rows] == ["accepted"]
        _assert_integrity(store.con)
