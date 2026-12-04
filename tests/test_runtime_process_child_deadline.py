from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


@pytest.mark.parametrize(
    "receive_at, execution_expected",
    [
        (1004.0, True),
        (1009.4995, True),
        (1009.5, False),
        (1010.0, False),
    ],
    ids=[
        "delayed_ipc",
        "submillisecond_remaining",
        "exact_deadline",
        "expired_deadline",
    ],
)
def test_child_does_not_restart_parent_execution_budget(
    receive_at: float,
    execution_expected: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "turn_timeout.py"
    )

    assert Path(tt.__file__).resolve() == expected_source

    clock = [1000.0]
    deadline = 1009.5
    observed = []
    emitted = []

    fake_time = SimpleNamespace(
        monotonic=lambda: clock[0]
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

    message = {
        "op": "process_user_text",
        "user_text": "deadline regression",
        "kwargs": {},
        "request_id": "cp10-a33-request",
        "turn_id": "cp10-a33-turn",
        "trace_id": "cp10-a33-trace",
        "session_id": "cp10-a33-session",
        "daemon_execution_authority": None,
        "timeout_seconds": 9.5,
        "deadline_monotonic": deadline,
        "timeout_profile": "default",
        "audit_db_path": "",
    }

    message["lineage"] = tt._ipc_lineage(
        "fixture-worker", 1, "process_user_text", message["session_id"], None,
        {**message, "deadline_monotonic": message.get("deadline_monotonic")},
    )
    incoming = iter([message])

    class Connection:
        def recv(self):
            try:
                item = next(incoming)
            except StopIteration:
                raise EOFError from None

            clock[0] = receive_at
            return item

        def send(self, value):
            emitted.append(dict(value))

        def close(self):
            pass

    def process_user_text(text, *, _turn_context, **kwargs):
        observed.append(
            {
                "deadline": _turn_context.deadline_monotonic,
                "remaining": _turn_context.remaining_seconds(),
                "request_id": _turn_context.request_id,
                "turn_id": _turn_context.turn_id,
                "trace_id": _turn_context.trace_id,
                "session_id": _turn_context.session_id,
            }
        )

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

    assert emitted[0]["kind"] == "ready"

    responses = emitted[1:]

    assert len(responses) == 1

    if execution_expected:
        assert len(observed) == 1
        context = observed[0]

        assert context["deadline"] == deadline
        assert context["remaining"] == pytest.approx(
            deadline - receive_at,
            rel=0,
            abs=1e-9,
        )

        for key in (
            "request_id",
            "turn_id",
            "trace_id",
            "session_id",
        ):
            assert context[key] == message[key]

        assert responses[0]["kind"] == "result"
    else:
        assert not observed, (
            "Expired IPC request entered session execution"
        )
        assert responses[0]["kind"] == "error"
        assert responses[0]["error_code"]
