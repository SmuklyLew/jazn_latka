from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te


@pytest.fixture
def controlled_context(monkeypatch: pytest.MonkeyPatch):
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
        request_id="cp10-a51-request",
        session_id="cp10-a51-session",
        turn_id="cp10-a51-turn",
        trace_id="cp10-a51-trace",
        timeout_seconds=10.0,
    )

    assert context.deadline_monotonic == 1010.0

    return context, clock


def lineage(context):
    return {
        "session_id": context.session_id,
        "turn_id": context.turn_id,
        "trace_id": context.trace_id,
    }


@pytest.mark.parametrize(
    "restricted_deadline",
    [1002.0, 1000.0005],
    ids=["ordinary_budget", "submillisecond_budget"],
)
def test_deadline_restriction_controls_publication(
    controlled_context,
    restricted_deadline,
):
    context, clock = controlled_context

    assert context.restrict_execution_deadline(
        restricted_deadline
    ) == restricted_deadline

    # A longer budget must never extend the restriction.
    for attempted_deadline in (
        1008.0,
        1010.0,
        2000.0,
    ):
        assert context.restrict_execution_deadline(
            attempted_deadline
        ) == restricted_deadline

    clock[0] = math.nextafter(
        restricted_deadline,
        -math.inf,
    )

    assert context.remaining_seconds() > 0
    assert context.can_continue()

    with context.publication_guard(**lineage(context)):
        pass

    clock[0] = restricted_deadline

    assert context.remaining_seconds() == 0.0
    assert not context.can_continue()

    assert context.execution_revocation_reason() == (
        "execution_timeout"
    )

    with pytest.raises(te.TurnPublicationDenied) as denied:
        with context.publication_guard(**lineage(context)):
            pytest.fail("Expired context permitted publication")

    assert denied.value.reason == "execution_timeout"


@pytest.mark.parametrize(
    "invalid_deadline",
    [math.inf, -math.inf, math.nan],
    ids=["positive_infinity", "negative_infinity", "nan"],
)
def test_invalid_restriction_preserves_existing_deadline(
    controlled_context,
    invalid_deadline,
):
    context, _ = controlled_context

    context.restrict_execution_deadline(1002.0)

    with pytest.raises(
        ValueError,
        match="invalid execution deadline",
    ):
        context.restrict_execution_deadline(
            invalid_deadline
        )

    assert context.deadline_monotonic == 1002.0
    assert context.can_continue()


def test_expired_deadline_cannot_be_renewed(
    controlled_context,
):
    context, clock = controlled_context

    context.restrict_execution_deadline(1002.0)

    clock[0] = 1003.0

    assert not context.can_continue()

    assert context.restrict_execution_deadline(
        2000.0
    ) == 1002.0

    assert context.remaining_seconds() == -1.0
    assert not context.can_continue()

    with pytest.raises(te.TurnPublicationDenied) as denied:
        with context.publication_guard(**lineage(context)):
            pytest.fail("Expired context regained authority")

    assert denied.value.reason == "execution_timeout"


def test_restriction_does_not_clear_cancellation(
    controlled_context,
):
    context, _ = controlled_context

    context.cancel(
        reason="deterministic cancellation",
        error_code="execution_timeout",
    )

    context.restrict_execution_deadline(1002.0)
    context.restrict_execution_deadline(2000.0)

    assert context.cancelled
    assert context.deadline_monotonic == 1002.0
    assert not context.can_continue()

    with pytest.raises(te.TurnPublicationDenied) as denied:
        with context.publication_guard(**lineage(context)):
            pytest.fail("Cancelled context regained authority")

    assert denied.value.reason == "execution_timeout"


def test_deadline_restriction_preserves_turn_identity(
    controlled_context,
):
    context, _ = controlled_context

    identity = (
        context.request_id,
        context.session_id,
        context.turn_id,
        context.trace_id,
        context.root_span_id,
        context.created_monotonic,
    )

    for deadline in (
        1008.0,
        1004.0,
        1009.0,
        1002.0,
    ):
        context.restrict_execution_deadline(deadline)

    assert context.deadline_monotonic == 1002.0

    assert identity == (
        context.request_id,
        context.session_id,
        context.turn_id,
        context.trace_id,
        context.root_span_id,
        context.created_monotonic,
    )
