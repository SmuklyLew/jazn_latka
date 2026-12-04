from __future__ import annotations

import math
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_timeout as tt


class ResourceBoundaryReached(RuntimeError):
    """Stop construction before a thread or process is created."""


CASES = [
    (
        "thread",
        "timeout_seconds",
        "_timeout_seconds",
    ),
    (
        "process",
        "timeout_seconds",
        "_timeout_seconds",
    ),
    (
        "process",
        "cancel_grace_seconds",
        "_cancel_grace_seconds",
    ),
    (
        "process",
        "startup_timeout_seconds",
        "_startup_timeout_seconds",
    ),
]


@pytest.fixture
def resource_boundary(monkeypatch):
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn/core/turn_timeout.py"
    )

    assert Path(tt.__file__).resolve() == (
        expected_source
    )

    for key in (
        "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS",
        "JAZN_TURN_TIMEOUT",
        "JAZN_DEEP_RECALL_TURN_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)

    calls = []

    def stop_thread(*args, **kwargs):
        calls.append("thread")

        raise ResourceBoundaryReached(
            "thread resource boundary"
        )

    def stop_process(*args, **kwargs):
        calls.append("process")

        raise ResourceBoundaryReached(
            "process resource boundary"
        )

    monkeypatch.setattr(
        tt.threading,
        "Thread",
        stop_thread,
    )

    monkeypatch.setattr(
        tt.multiprocessing,
        "get_context",
        stop_process,
    )

    # Do not resolve real runtime storage.
    monkeypatch.setattr(
        tt,
        "_worker_private_scope",
        lambda config: None,
    )

    return calls


def make_uninitialized_worker(route):
    worker_class = (
        tt.HardIsolatedRuntimeSessionWorker
        if route == "process"
        else tt.RuntimeSessionWorker
    )

    return object.__new__(worker_class)


def unexpected_session_factory(*args, **kwargs):
    pytest.fail(
        "Constructor test reached session factory"
    )


def constructor_arguments():
    return {
        "session_factory": unexpected_session_factory,
        "config": SimpleNamespace(
            runtime_turn_timeout_seconds=23.0,
        ),
        "session_id": "cp10-constructor-probe",
        "no_carryover": True,
        "source_client": "test",
        "command": "chat-gpt",
    }


@pytest.mark.parametrize(
    "route, parameter, attribute",
    CASES,
)
@pytest.mark.parametrize(
    "budget",
    [
        math.inf,
        -math.inf,
        math.nan,
        1e300,
        math.nextafter(
            threading.TIMEOUT_MAX,
            math.inf,
        ),
    ],
    ids=[
        "positive_infinity",
        "negative_infinity",
        "nan",
        "oversized",
        "above_platform_maximum",
    ],
)
def test_invalid_constructor_budget_rejected_before_resource(
    resource_boundary,
    route,
    parameter,
    attribute,
    budget,
):
    worker = make_uninitialized_worker(route)

    arguments = constructor_arguments()
    arguments[parameter] = budget

    with pytest.raises(ValueError):
        worker.__init__(**arguments)

    assert resource_boundary == []


@pytest.mark.parametrize(
    "route, parameter, attribute",
    CASES,
)
def test_valid_constructor_budget_preserved(
    resource_boundary,
    route,
    parameter,
    attribute,
):
    worker = make_uninitialized_worker(route)

    arguments = constructor_arguments()
    arguments[parameter] = 2.5

    with pytest.raises(ResourceBoundaryReached):
        worker.__init__(**arguments)

    assert resource_boundary == [route]

    assert getattr(worker, attribute) == 2.5


@pytest.mark.parametrize(
    "route",
    ["thread", "process"],
)
def test_default_constructor_budget_uses_configuration(
    resource_boundary,
    route,
):
    worker = make_uninitialized_worker(route)

    arguments = constructor_arguments()
    arguments["timeout_seconds"] = None

    with pytest.raises(ResourceBoundaryReached):
        worker.__init__(**arguments)

    assert resource_boundary == [route]

    assert worker._timeout_seconds == 23.0
