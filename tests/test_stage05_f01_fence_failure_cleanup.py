"""F01-D.4: failed fence setup/unlock and malformed durable evidence."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock
import sqlite3

import pytest

from latka_jazn.core.daemon_execution_authority import (
    DaemonExecutionAuthorityDenied, admission_identity_witness,
)
from latka_jazn.core.runtime_daemon import write_json_atomic
from latka_jazn.db import runtime_sqlite as locks
from test_stage05_f01_daemon_execution_generation_fence import _binding


def _acquire_elsewhere(path: Path) -> bool:
    # A same-thread RLock probe would hide a leaked acquisition.
    with locks.runtime_sqlite_write_guard(path, timeout_ms=200):
        return True


@pytest.mark.parametrize("failure", ["sidecar_path", "acquire", "unlock"])
def test_failed_fence_does_not_strand_process_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    path = tmp_path / "synthetic-ledger.json"
    original_release = locks._CrossProcessFileLock.release
    entered: list[bool] = []

    def fail(*_args: object, **_kwargs: object) -> None:
        raise OSError("synthetic fence failure")

    def fail_after_unlock(self: locks._CrossProcessFileLock) -> None:
        original_release(self)
        fail()

    with monkeypatch.context() as fault:
        if failure == "sidecar_path":
            fault.setattr(locks, "_lock_file_path", fail)
        elif failure == "acquire":
            fault.setattr(locks._CrossProcessFileLock, "acquire", fail)
        else:
            fault.setattr(locks._CrossProcessFileLock, "release", fail_after_unlock)
        with pytest.raises(OSError, match="synthetic fence failure"):
            with locks.runtime_sqlite_write_guard(path, timeout_ms=200):
                entered.append(True)
    assert entered == ([True] if failure == "unlock" else [])
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(_acquire_elsewhere, path).result(timeout=5) is True


def test_failed_sidecar_initialization_closes_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    handle = Mock()
    handle.seek.side_effect = OSError("synthetic seek failure")
    monkeypatch.setattr(Path, "open", lambda *_a, **_k: handle)
    lock = locks._CrossProcessFileLock(tmp_path / "sidecar", timeout_seconds=0.1)
    with pytest.raises(OSError, match="synthetic seek failure"):
        lock.acquire()
    handle.close.assert_called_once_with()
    assert lock._handle is None


def test_lock_timeout_closes_handle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    handle = Mock()
    handle.tell.return_value = 1
    monkeypatch.setattr(Path, "open", lambda *_a, **_k: handle)
    lock = locks._CrossProcessFileLock(tmp_path / "sidecar", timeout_seconds=0.001)
    def unavailable(_handle: object) -> None:
        raise BlockingIOError("synthetic contention")
    monkeypatch.setattr(lock, "_try_lock", unavailable)
    with pytest.raises(sqlite3.OperationalError, match="write lock timeout"):
        lock.acquire()
    handle.close.assert_called_once_with()
    assert lock._handle is None


@pytest.mark.parametrize("malformed", ["bool_count", "float_count", "plaintext", "owner"])
def test_worker_rejects_malformed_admission_evidence(tmp_path: Path, malformed: str) -> None:
    _, authority, payload = _binding(tmp_path)
    with authority.guard():
        pass
    with authority.serialization_guard():
        row = payload["jobs"][0]
        if malformed == "plaintext":
            row["user_text"] = "synthetic"
        elif malformed == "owner":
            row["admission_owner_sha256"] = "not-a-digest"
        witness = admission_identity_witness(payload["jobs"])
        if malformed == "bool_count":
            witness["identity_count"] = True
        elif malformed == "float_count":
            witness["identity_count"] = 1.0
        write_json_atomic(authority.ledger_path, payload, durable=True)
        write_json_atomic(authority.witness_path, witness, durable=True)
    with pytest.raises(DaemonExecutionAuthorityDenied, match="daemon_execution_ledger_unverified"):
        with authority.guard():
            pytest.fail("malformed evidence authorized publication")
