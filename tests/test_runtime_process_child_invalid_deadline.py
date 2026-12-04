from __future__ import annotations

import math
import threading
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


MISSING = object()


@pytest.mark.parametrize(
    "invalid_deadline",
    [
        MISSING,
        None,
        True,
        "1009.5",
        math.inf,
        -math.inf,
        math.nan,
        1e300,
    ],
    ids=[
        "missing",
        "none",
        "boolean",
        "string",
        "positive_infinity",
        "negative_infinity",
        "nan",
        "oversized",
    ],
)
def test_invalid_ipc_deadline_never_enters_execution(
    invalid_deadline,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_time = SimpleNamespace(
        monotonic=lambda: 1004.0
    )

    monkeypatch.setattr(te, "time", fake_time)
    monkeypatch.setattr(tt, "time", fake_time)

    monkeypatch.setattr(
        tt,
        "_verify_worker_private_scope",
        lambda *args, **kwargs: None,
    )

    monkeypatch.setattr(
        tt,
        "threading",
        SimpleNamespace(
            TIMEOUT_MAX=threading.TIMEOUT_MAX,
            Event=threading.Event,
            Thread=lambda **kwargs: SimpleNamespace(
                start=lambda: None,
                join=lambda **kwargs: None,
            ),
        ),
    )

    observed = []
    emitted = []
    closed = []

    message = {
        "op": "process_user_text",
        "user_text": "invalid deadline regression",
        "kwargs": {},
        "request_id": "cp10-a33-invalid-request",
        "turn_id": "cp10-a33-invalid-turn",
        "trace_id": "cp10-a33-invalid-trace",
        "session_id": "cp10-a33-invalid-session",
        "daemon_execution_authority": None,
        "timeout_seconds": 9.5,
        "timeout_profile": "default",
        "audit_db_path": "",
    }

    if invalid_deadline is not MISSING:
        message["deadline_monotonic"] = invalid_deadline

    message["lineage"] = tt._ipc_lineage(
        "fixture-worker", 1, "process_user_text", message["session_id"], None,
        {**message, "deadline_monotonic": message.get("deadline_monotonic")},
    )
    incoming = iter([message])

    class Connection:
        def recv(self):
            try:
                return next(incoming)
            except StopIteration:
                raise EOFError from None

        def send(self, value):
            emitted.append(dict(value))

        def close(self):
            closed.append(True)

    def process_user_text(*args, **kwargs):
        observed.append(True)
        return {"ok": True}

    session = SimpleNamespace(
        state=SimpleNamespace(
            session_id=message["session_id"]
        ),
        process_user_text=process_user_text,
    )

    tt._hard_worker_child_main(
        Connection(),
        threading.Event(),
        lambda *args, **kwargs: session,
        SimpleNamespace(),
        message["session_id"],
        True,
        "test", worker_id="fixture-worker",
    )

    assert not observed
    assert closed == [True]

    assert len(emitted) == 2
    assert emitted[0]["kind"] == "ready"
    assert emitted[1]["kind"] == "error"
    assert emitted[1]["error_code"] == (
        "runtime_worker_process_invalid_deadline"
    )
