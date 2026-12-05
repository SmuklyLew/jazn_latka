"""Observe a spawned runtime worker across the physical exit of its owning host."""
from __future__ import annotations

import json
import multiprocessing
import os
from pathlib import Path
import time
from types import SimpleNamespace

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker


def _hold(root: Path, phase: str, turn_id: str | None = None) -> None:
    daemon.write_json_atomic(root / "entered.json", {
        "phase": phase, "worker_pid": os.getpid(), "parent_pid": os.getppid(), "turn_id": turn_id,
    })
    deadline = time.monotonic() + 30
    while not (root / "release").exists() and time.monotonic() < deadline:
        time.sleep(0.02)


class _HeldSession:
    def __init__(self, config, *, session_id, **kwargs):
        self.root = config.root
        self.state = SimpleNamespace(session_id=session_id)
        if session_id == "startup":
            _hold(self.root, session_id)

    def process_user_text(self, text, **kwargs):
        _hold(self.root, "execution", kwargs["_turn_context"].turn_id)
        return {"ok": True}

    def close(self):
        pass


def _host(root: Path, phase: str) -> None:
    worker = HardIsolatedRuntimeSessionWorker(
        config=JaznConfig(root=root, memory_mode="off"), session_factory=_HeldSession,
        session_id=phase, source_client="crash-test", no_carryover=False,
        command="--chat", timeout_seconds=45, startup_timeout_seconds=45,
    )
    try:
        worker.process_user_text("synthetic")
    finally:
        worker.close()


def _worker_running(pid: int) -> bool:
    # On Linux a terminated orphan may await reaping by the container's init.
    stat = Path(f"/proc/{pid}/stat")
    try:
        if stat.read_text().rsplit(")", 1)[1].split()[0] == "Z":
            return False
    except FileNotFoundError:
        pass
    return daemon.pid_is_alive(pid)


@pytest.mark.parametrize("phase", ["startup", "execution"])
def test_worker_ends_when_its_owning_host_exits(tmp_path: Path, phase: str):
    host = multiprocessing.get_context("spawn").Process(target=_host, args=(tmp_path, phase))
    host.start()
    try:
        entered = tmp_path / "entered.json"
        deadline = time.monotonic() + 20
        while not entered.exists() and host.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        witness = json.loads(entered.read_text(encoding="utf-8"))
        assert witness["phase"] == phase and witness["parent_pid"] == host.pid
        assert phase == "startup" or witness["turn_id"]
        child = witness["worker_pid"]
        assert child not in (os.getpid(), host.pid) and _worker_running(child)
        host.kill()
        host.join(5)
        assert host.exitcode not in (None, 0)
        deadline = time.monotonic() + 3
        while _worker_running(child) and time.monotonic() < deadline:
            time.sleep(0.025)
        assert not _worker_running(child), "owned worker survived physical host exit"
    finally:
        (tmp_path / "release").touch()
        if host.is_alive():
            host.kill()
        host.join(5)
        host.close()
