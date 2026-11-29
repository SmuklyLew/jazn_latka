"""Resource-only cleanup scope for retired or daemon-owned sessions.

A worker close is not another accepted turn or a grant to republish state.
Technical audit and independently owned maintenance are not suppressed here.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator


_discard_session_persistence: ContextVar[bool] = ContextVar(
    "jazn_discard_session_persistence", default=False,
)


def discard_session_persistence_active() -> bool:
    return _discard_session_persistence.get()


@contextmanager
def session_cleanup_scope(*, discard: bool) -> Iterator[None]:
    token = _discard_session_persistence.set(discard or discard_session_persistence_active())
    try:
        yield
    finally:
        _discard_session_persistence.reset(token)
