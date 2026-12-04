from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import time

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.memory.memory_tier_store import MemoryTierStore

from test_stage05_f01_daemon_execution_generation_fence import (
    _binding,
)
from test_stage05_f01_sqlite_commit_fencing import (
    _result,
    _stage_event,
)


@pytest.fixture
def bound_execution(tmp_path):
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "turn_execution.py"
    )

    assert Path(te.__file__).resolve() == expected_source

    context, authority, _ = _binding(tmp_path)

    assert context.daemon_execution_authority is authority
    assert context.can_continue()
    assert context.check_daemon_execution_authority() is None

    return context, authority


def install_guard_boundary(
    monkeypatch,
    context,
    authority,
    *,
    expire,
):
    original_guard = type(authority).guard

    state = {
        "armed": False,
        "entered": 0,
    }

    @contextmanager
    def controlled_guard(self, *args, **kwargs):
        with original_guard(self, *args, **kwargs):
            if (
                self is authority
                and state["armed"]
                and state["entered"] == 0
            ):
                assert context.can_continue()

                state["entered"] += 1

                if expire:
                    context.restrict_execution_deadline(
                        time.monotonic()
                    )

                    assert not context.can_continue()

            yield

    monkeypatch.setattr(
        type(authority),
        "guard",
        controlled_guard,
    )

    return state


@pytest.mark.parametrize(
    "expire",
    [False, True],
    ids=["authorized", "expired_at_fence"],
)
def test_publication_rechecks_deadline_after_durable_guard(
    bound_execution,
    monkeypatch,
    expire,
):
    context, authority = bound_execution

    state = install_guard_boundary(
        monkeypatch,
        context,
        authority,
        expire=expire,
    )

    published = []

    def publish():
        with context.publication_guard(
            session_id=context.session_id,
            turn_id=context.turn_id,
            trace_id=context.trace_id,
        ):
            published.append("publication")

    state["armed"] = True

    if expire:
        with pytest.raises(
            te.TurnPublicationDenied,
            match="execution_timeout",
        ):
            publish()

        assert published == []
        assert not context.can_continue()

    else:
        publish()

        assert published == ["publication"]
        assert context.can_continue()

    assert state["entered"] == 1


@pytest.mark.parametrize(
    "expire",
    [False, True],
    ids=["authorized", "expired_at_fence"],
)
def test_sqlite_commit_rechecks_deadline_after_durable_guard(
    tmp_path,
    bound_execution,
    monkeypatch,
    expire,
):
    context, authority = bound_execution

    state = install_guard_boundary(
        monkeypatch,
        context,
        authority,
        expire=expire,
    )

    path = tmp_path / "deadline-fencing.sqlite3"

    callback_count = []
    successful_commits = []

    def before_commit():
        assert context.can_continue()
        state["armed"] = True

    def callback():
        callback_count.append(True)

        with MemoryTierStore(path) as store:
            tx = _stage_event(
                store,
                "deadline-fencing-event",
            )

            tx.stage_before_commit_hook(before_commit)

            result = tx.commit()

            assert result.committed is True
            assert result.outbox_written == 1

            successful_commits.append(True)

    assert context.stage_semantic_write(
        data_type="memory",
        stage="test",
        commit=callback,
    ) is not None

    outcome = context.commit_if_allowed(
        _result(),
        job_status="completed",
    )

    assert callback_count == [True]
    assert state["entered"] == 1

    # Read the actual committed state through a fresh
    # SQLite connection, not an in-memory receipt.
    with MemoryTierStore(path) as store:
        assert store.validate()["ok"] is True

        if expire:
            assert store.stats()["memory_outbox"] == 0
        else:
            assert store.stats()["memory_outbox"] == 1

    if expire:
        assert outcome["committed"] is False
        assert outcome["authority_revoked"] is True
        assert outcome["committed_count"] == 0

        assert not successful_commits
        assert not context.can_continue()

        again = context.commit_if_allowed(
            _result(),
            job_status="completed",
        )

        assert again["committed"] is False

    else:
        assert outcome["committed"] is True
        assert outcome["committed_count"] == 1
        assert successful_commits == [True]

        again = context.commit_if_allowed(
            _result(),
            job_status="completed",
        )

        assert again["reason"] == "already_committed"

    assert callback_count == [True]
