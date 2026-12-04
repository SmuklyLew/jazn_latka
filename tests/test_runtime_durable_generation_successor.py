from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core.daemon_execution_authority import (
    DaemonExecutionAuthorityDenied,
    admission_identity_witness,
)
from latka_jazn.core.runtime_daemon import write_json_atomic
from latka_jazn.memory.memory_tier_store import MemoryTierStore

from test_stage05_f01_daemon_execution_generation_fence import (
    _binding,
)
from test_stage05_f01_sqlite_commit_fencing import (
    _result,
    _stage_event,
)


@pytest.mark.parametrize(
    "switch_point",
    ["before_callback", "before_sqlite_commit"],
)
def test_successor_generation_can_commit_but_stale_cannot(
    tmp_path,
    switch_point,
):
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "turn_execution.py"
    )

    assert Path(te.__file__).resolve() == expected_source

    old, authority, payload = _binding(tmp_path)

    assert old.can_continue()
    assert old.check_daemon_execution_authority() is None

    successor = te.TurnExecutionContext.create(
        request_id="synthetic-successor-request",
        session_id=old.session_id,
        turn_id="synthetic-successor-turn",
        trace_id="synthetic-successor-trace",
        timeout_seconds=90.0,
    )

    new_authority = replace(
        authority,
        request_id=successor.request_id,
        request_fingerprint="b" * 64,
        worker_generation=authority.worker_generation + 1,
        turn_id=successor.turn_id,
        trace_id=successor.trace_id,
        session_id=successor.session_id,
    )

    assert successor.request_id != old.request_id
    assert successor.turn_id != old.turn_id
    assert successor.trace_id != old.trace_id

    path = tmp_path / "successor-fencing.sqlite3"

    switches = []
    old_callbacks = []
    old_successes = []
    new_callbacks = []

    def advance_generation():
        assert not switches

        with authority.serialization_guard():
            old_row = payload["jobs"][0]

            assert old_row["status"] == "running"
            assert (
                payload["active_worker_generation"]
                == authority.worker_generation
            )

            new_row = {
                **old_row,
                "request_id": new_authority.request_id,
                "request_fingerprint": (
                    new_authority.request_fingerprint
                ),
                "worker_generation": (
                    new_authority.worker_generation
                ),
                "execution_turn_id": new_authority.turn_id,
                "execution_trace_id": new_authority.trace_id,
                "execution_session_id": new_authority.session_id,
                "status": "running",
            }

            old_row["status"] = "execution_timeout"

            payload["active_worker_generation"] = (
                new_authority.worker_generation
            )

            payload["jobs"].append(new_row)

            write_json_atomic(
                authority.witness_path,
                admission_identity_witness(payload["jobs"]),
                durable=True,
            )

            write_json_atomic(
                authority.ledger_path,
                payload,
                durable=True,
            )

        switches.append(True)

        with pytest.raises(
            DaemonExecutionAuthorityDenied,
            match="daemon_execution_generation_revoked",
        ):
            with authority.guard():
                pytest.fail("Old generation regained authority")

        with new_authority.guard():
            pass

    def stale_callback():
        old_callbacks.append(True)

        with MemoryTierStore(path) as store:
            tx = _stage_event(
                store,
                "old-generation-must-not-persist",
            )

            if switch_point == "before_sqlite_commit":
                tx.stage_before_commit_hook(
                    advance_generation
                )

            result = tx.commit()

            assert result.committed is True
            old_successes.append(True)

    assert old.stage_semantic_write(
        data_type="memory",
        stage="test",
        commit=stale_callback,
    ) is not None

    if switch_point == "before_callback":
        advance_generation()

    outcome = old.commit_if_allowed(
        _result(),
        job_status="completed",
    )

    assert switches == [True]
    assert outcome["committed"] is False
    assert outcome["committed_count"] == 0
    assert old_successes == []

    if switch_point == "before_callback":
        assert old_callbacks == []
    else:
        assert old_callbacks == [True]

    with MemoryTierStore(path) as store:
        assert store.validate()["ok"] is True
        assert store.stats()["memory_outbox"] == 0

    successor.bind_daemon_execution_authority(
        new_authority
    )

    assert (
        successor.check_daemon_execution_authority()
        is None
    )

    def successor_callback():
        new_callbacks.append(True)

        with MemoryTierStore(path) as store:
            result = _stage_event(
                store,
                "successor-generation-authorized",
            ).commit()

            assert result.committed is True
            assert result.outbox_written == 1

    assert successor.stage_semantic_write(
        data_type="memory",
        stage="test",
        commit=successor_callback,
    ) is not None

    new_outcome = successor.commit_if_allowed(
        _result(),
        job_status="completed",
    )

    assert new_outcome["committed"] is True
    assert new_outcome["committed_count"] == 1
    assert new_callbacks == [True]

    # Repeated settlement must not replay old callbacks.
    previous_callbacks = list(old_callbacks)

    repeated_old = old.commit_if_allowed(
        _result(),
        job_status="completed",
    )

    assert repeated_old["committed"] is False
    assert old_callbacks == previous_callbacks
    assert old_successes == []

    repeated_new = successor.commit_if_allowed(
        _result(),
        job_status="completed",
    )

    assert repeated_new["reason"] == "already_committed"
    assert new_callbacks == [True]

    with MemoryTierStore(path) as store:
        assert store.validate()["ok"] is True
        assert store.stats()["memory_outbox"] == 1
