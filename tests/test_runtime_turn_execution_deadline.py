from __future__ import annotations

import math
import threading
from types import SimpleNamespace
from pathlib import Path

import pytest

from latka_jazn.core import turn_execution as te


@pytest.mark.parametrize(
    "budget",
    [
        math.inf,
        -math.inf,
        math.nan,
        1e300,
        math.nextafter(threading.TIMEOUT_MAX, math.inf),
    ],
    ids=[
        "positive_infinity",
        "negative_infinity",
        "nan",
        "oversized",
        "above_platform_maximum",
    ],
)
def test_invalid_execution_budget_is_rejected(
    budget: float,
) -> None:
    with pytest.raises(
        ValueError,
        match="invalid execution timeout budget",
    ):
        te.TurnExecutionContext.create(
            timeout_seconds=budget,
        )


@pytest.mark.parametrize(
    "budget",
    [0.001, 10.0, threading.TIMEOUT_MAX],
)
def test_valid_execution_budget_is_preserved(
    budget: float,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        te,
        "time",
        SimpleNamespace(monotonic=lambda: 1000.0),
    )

    context = te.TurnExecutionContext.create(
        timeout_seconds=budget,
    )

    assert context.timeout_seconds == budget
    assert context.created_monotonic == 1000.0
    assert context.deadline_monotonic == 1000.0 + budget
    assert context.can_continue()


def test_deadline_boundary_revokes_execution_and_publication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "turn_execution.py"
    )

    assert Path(te.__file__).resolve() == expected_source

    clock = [1000.0]

    monkeypatch.setattr(
        te,
        "time",
        SimpleNamespace(monotonic=lambda: clock[0]),
    )

    context = te.TurnExecutionContext.create(
        request_id="cp10-2-a2-request",
        session_id="cp10-2-a2-session",
        timeout_seconds=10.0,
    )

    assert context.deadline_monotonic == 1010.0

    lineage = {
        "session_id": context.session_id,
        "turn_id": context.turn_id,
        "trace_id": context.trace_id,
    }

    clock[0] = 1009.5

    assert context.remaining_seconds() == 0.5
    assert context.can_continue()

    with context.publication_guard(**lineage):
        pass

    for now in (1010.0, 1011.0):
        clock[0] = now

        assert context.remaining_seconds() == 1010.0 - now
        assert not context.can_continue()
        assert context.execution_revocation_reason() == (
            "execution_timeout"
        )

        with pytest.raises(
            te.TurnPublicationDenied,
            match="execution_timeout",
        ):
            with context.publication_guard(**lineage):
                pytest.fail("Expired context permitted publication")
