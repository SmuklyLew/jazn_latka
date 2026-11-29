"""Managed SQLite transaction boundaries for cooperating semantic stores.

The caller holds its existing runtime_sqlite_write_guard and owns the
connection. This is not a security sandbox for arbitrary Python/SQL and
does not replace durable worker-generation authority.
"""
from __future__ import annotations

from contextlib import contextmanager
import sqlite3
from typing import Iterator


def _deny_transaction_control(
    action: int, _arg1: str | None, _arg2: str | None,
    _database: str | None, _source: str | None,
) -> int:
    # The outer owner alone may issue BEGIN/COMMIT/ROLLBACK. In particular,
    # executescript() must not implicitly commit a staged transaction.
    return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION else sqlite3.SQLITE_OK


@contextmanager
def semantic_sqlite_transaction(
    connection: sqlite3.Connection,
    *,
    schema: str | None = None,
    allow_existing_unscoped: bool = False,
) -> Iterator[None]:
    """Own BEGIN and COMMIT; rollback on denial, body or commit failure.

    schema is a trusted static store schema without transaction-control
    statements, never user SQL. executescript starts BEGIN in the script
    itself because it can otherwise commit an existing transaction.
    Scoped bodies use a connection-local authorizer (these stores own their
    connection and do not install another authorizer). Recovery/maintenance
    callers retain their existing non-turn authority.
    """
    from latka_jazn.core.turn_execution import (
        turn_semantic_commit_guard, turn_semantic_commit_scope_active,
    )

    scoped = turn_semantic_commit_scope_active()
    existing = connection.in_transaction
    if existing and (scoped or schema is not None or not allow_existing_unscoped):
        raise RuntimeError("nested or unowned SQLite transaction is forbidden")
    try:
        with turn_semantic_commit_guard():
            pass
        if not existing:
            if schema is None:
                connection.execute("BEGIN IMMEDIATE")
            else:
                connection.executescript("BEGIN IMMEDIATE;\n" + schema)
        if not connection.in_transaction:
            raise RuntimeError("SQLite transaction did not start")
        if scoped:
            connection.set_authorizer(_deny_transaction_control)
        try:
            yield
        finally:
            if scoped:
                connection.set_authorizer(None)
        if not connection.in_transaction:
            raise RuntimeError("SQLite transaction ended outside its owner")
        with turn_semantic_commit_guard():
            connection.commit()
    except BaseException:
        if connection.in_transaction:
            connection.rollback()
        raise
