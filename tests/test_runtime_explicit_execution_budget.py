from __future__ import annotations

import math
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


INVALID_BUDGETS = [
    pytest.param(0.0, id="zero"),
    pytest.param(-0.0, id="negative_zero"),
    pytest.param(-1.0, id="negative"),
    pytest.param(-0.0005, id="negative_submillisecond"),
    pytest.param(math.inf, id="positive_infinity"),
    pytest.param(-math.inf, id="negative_infinity"),
    pytest.param(math.nan, id="nan"),
    pytest.param(1e300, id="oversized"),
    pytest.param(
        math.nextafter(threading.TIMEOUT_MAX, math.inf),
        id="above_platform_maximum",
    ),
]

WORKER_ROUTES = [
    "thread_internal",
    "thread_public",
    "process_public",
]


class DispatchObserved(BaseException):
    """Stop the test exactly at the dispatch boundary."""


@pytest.fixture(autouse=True)
def controlled_environment(monkeypatch):
    for module in (te, tt):
        source = (
            Path(__file__).resolve().parents[1]
            / "latka_jazn"
            / "core"
            / (module.__name__.split(".")[-1] + ".py")
        )

        assert module.__file__ is not None
        assert Path(module.__file__).resolve() == source

    for key in (
        "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS",
        "JAZN_TURN_TIMEOUT",
        "JAZN_DEEP_RECALL_TURN_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)

    def unexpected_sleep(seconds):
        pytest.fail("Test entered an unexpected wait loop")

    fake_time = SimpleNamespace(
        monotonic=lambda: 1000.0,
        sleep=unexpected_sleep,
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
        "_persist_turn_audit_async",
        lambda *args, **kwargs: None,
    )


@pytest.mark.parametrize("budget", INVALID_BUDGETS)
def test_invalid_context_budget_is_rejected(budget):
    with pytest.raises(ValueError):
        te.TurnExecutionContext.create(
            timeout_seconds=budget,
        )


@pytest.mark.parametrize(
    "budget",
    [0.0005, 0.001, 2.0],
    ids=["submillisecond", "one_millisecond", "ordinary"],
)
def test_context_preserves_positive_budget(budget):
    context = te.TurnExecutionContext.create(
        timeout_seconds=budget,
    )

    assert context.timeout_seconds == budget

    assert context.deadline_monotonic == pytest.approx(
        1000.0 + budget,
        rel=0,
        abs=1e-10,
    )

    assert context.remaining_seconds() == pytest.approx(
        budget,
        rel=0,
        abs=1e-10,
    )

    assert context.can_continue()


def make_dispatch_case(route):
    context = te.TurnExecutionContext.create(
        request_id="cp10-a52-request",
        session_id="cp10-a52-session",
        timeout_seconds=10.0,
    )

    dispatched = []

    def capture(message):
        dispatched.append(message)
        raise DispatchObserved

    if route.startswith("thread"):
        worker = object.__new__(
            tt.RuntimeSessionWorker
        )

        worker._lifecycle_lock = threading.Lock()
        # Deliberately inject test doubles into a constructor-free worker.
        setattr(worker, "_requests", SimpleNamespace(
            put=capture,
        ))

    else:
        worker = object.__new__(
            tt.HardIsolatedRuntimeSessionWorker
        )

        worker._turn_lock = threading.Lock()
        setattr(worker, "_cancel_event", threading.Event())
        worker._cancel_grace_seconds = 0.5

        setattr(worker, "_connection", SimpleNamespace(
            send=capture,
        ))

        setattr(worker, "_process", SimpleNamespace(
            is_alive=lambda: True,
            pid=12345,
            exitcode=None,
        ))

        worker.worker_pid = 12345
        worker._worker_id = "fixture-worker"
        worker._sequence = 0

    worker._config = SimpleNamespace(
        audit_db_path=None,
        runtime_turn_timeout_seconds=10.0,
    )

    worker._session_id = context.session_id
    worker._source_client = "test"
    worker._no_carryover = True
    setattr(worker, "_private_scope", None)
    worker._closed = False
    worker._timed_out = False
    worker._timeout_seconds = 10.0
    worker._command = "cp10-a52"

    worker.state = SimpleNamespace(
        session_id=context.session_id,
    )

    worker.last_turn_context = None

    def execute(budget):
        if route == "thread_internal":
            assert isinstance(worker, tt.RuntimeSessionWorker)
            return worker._call(
                "process_user_text",
                {
                    "user_text": "deadline probe",
                    "_turn_context": context,
                },
                turn_context=context,
                timeout_seconds=budget,
            )

        return worker.process_user_text(
            "deadline probe",
            _turn_context=context,
            _timeout_seconds_override=budget,
        )

    return worker, context, dispatched, execute


@pytest.mark.parametrize("route", WORKER_ROUTES)
@pytest.mark.parametrize("budget", INVALID_BUDGETS)
def test_invalid_worker_budget_never_dispatches(
    route,
    budget,
):
    worker, context, dispatched, execute = (
        make_dispatch_case(route)
    )

    try:
        execute(budget)

    except DispatchObserved:
        pytest.fail(
            f"{route} dispatched invalid budget {budget!r}"
        )

    except (
        ValueError,
        tt.RuntimeTurnTimeoutError,
    ):
        pass

    else:
        pytest.fail(
            f"{route} did not reject invalid budget {budget!r}"
        )

    assert not dispatched

    # An invalid undispatched request must not retire
    # an otherwise healthy worker.
    assert not worker._timed_out
    assert not worker._closed

    # The original deadline must never be extended.
    assert context.deadline_monotonic <= 1010.0


@pytest.mark.parametrize("route", WORKER_ROUTES)
@pytest.mark.parametrize(
    "budget",
    [None, 0.0005, 0.001, 2.0],
    ids=[
        "configured_default",
        "submillisecond",
        "one_millisecond",
        "ordinary",
    ],
)
def test_valid_worker_budget_is_not_extended(
    route,
    budget,
):
    worker, context, dispatched, execute = (
        make_dispatch_case(route)
    )

    effective = 10.0 if budget is None else budget

    with pytest.raises(DispatchObserved):
        execute(budget)

    assert len(dispatched) == 1

    message = dispatched[0]

    if route.startswith("thread"):
        op, payload, _ = message

        assert op == "process_user_text"
        assert payload["_turn_context"] is context

        assert payload[
            "_worker_deadline_monotonic"
        ] == pytest.approx(
            1000.0 + effective,
            rel=0,
            abs=1e-10,
        )

    else:
        # Keep the existing 10% reserve and upper cap,
        # without an artificial one-millisecond minimum.
        assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
        reserve = min(
            worker._cancel_grace_seconds,
            effective * 0.10,
        )

        execution_budget = effective - reserve

        assert message["op"] == "process_user_text"
        assert message["request_id"] == context.request_id

        assert message["timeout_seconds"] > 0

        assert message["timeout_seconds"] == pytest.approx(
            execution_budget,
            rel=0,
            abs=1e-10,
        )

        assert message["deadline_monotonic"] == pytest.approx(
            1000.0 + execution_budget,
            rel=0,
            abs=1e-10,
        )

    assert not worker._closed
    assert not worker._timed_out
    assert context.deadline_monotonic <= 1010.0
