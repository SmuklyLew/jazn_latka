"""Physical owner loss even while Python cannot execute a watchdog thread."""
from __future__ import annotations

import ctypes
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker
from test_worker_physical_parent_exit import _worker_running


def _native_hold(root: Path, phase: str, turn_id: str | None = None) -> None:
    release = root / "descendant-release"
    child = subprocess.Popen([
        sys.executable, "-c",
        "import pathlib,sys,time; p=pathlib.Path(sys.argv[1]); "
        "end=time.monotonic()+20; "
        "exec('while not p.exists() and time.monotonic()<end:\\n time.sleep(.025)')",
        str(release),
    ])
    pulse = root / "native-pulse"
    stopped = threading.Event()

    def beat() -> None:
        while not stopped.wait(0.025):
            daemon.write_json_atomic(pulse, {"tick": time.monotonic()})

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        while not pulse.exists():
            time.sleep(0.01)
        daemon.write_json_atomic(root / "native-entered.json", {
            "phase": phase, "worker_pid": os.getpid(), "parent_pid": os.getppid(),
            "descendant_pid": child.pid, "turn_id": turn_id,
        })
        # PyDLL, unlike CDLL/WinDLL, keeps the GIL during the native call.
        if sys.platform == "win32":
            sleep_native = ctypes.PyDLL("kernel32").Sleep
            sleep_native.argtypes = [ctypes.c_uint32]
            sleep_native.restype = None
            sleep_native(12000)
        else:
            sleep_native = ctypes.PyDLL(None).sleep
            sleep_native.argtypes = [ctypes.c_uint]
            sleep_native.restype = ctypes.c_uint
            sleep_native(12)
    finally:
        stopped.set()
        release.touch()
        child.wait(timeout=5)


class _NativeSession:
    def __init__(self, config: Any, *, session_id: str, **kwargs: Any) -> None:
        self.root = config.root
        self.state = SimpleNamespace(session_id=session_id)
        if session_id == "startup":
            _native_hold(self.root, session_id)

    def process_user_text(self, text: str, **kwargs: Any) -> dict[str, Any]:
        _native_hold(self.root, "execution", kwargs["_turn_context"].turn_id)
        return {"ok": True}

    def close(self) -> None:
        pass


class _HealthySession:
    def __init__(self, config: Any, *, session_id: str, **kwargs: Any) -> None:
        self.state = SimpleNamespace(session_id=session_id)

    def process_user_text(self, text: str, **kwargs: Any) -> dict[str, Any]:
        return {"ok": True, "pid": os.getpid()}

    def close(self) -> None:
        pass


def _worker(root: Path, phase: str, factory: Any) -> HardIsolatedRuntimeSessionWorker:
    return HardIsolatedRuntimeSessionWorker(
        config=JaznConfig(root=root, memory_mode="off"), session_factory=factory,
        session_id=phase, source_client="crash-test", no_carryover=False,
        command="--chat", timeout_seconds=45, startup_timeout_seconds=45,
    )


def _host(root: Path, phase: str) -> None:
    worker = _worker(root, phase, _NativeSession)
    try:
        worker.process_user_text("synthetic")
    finally:
        worker.close()


@pytest.mark.parametrize("phase", ["startup", "execution"])
def test_native_worker_and_descendant_end_with_owner(tmp_path: Path, phase: str) -> None:
    host = multiprocessing.get_context("spawn").Process(target=_host, args=(tmp_path, phase))
    host.start()
    child: int | None = None
    descendant: int | None = None
    try:
        entered = tmp_path / "native-entered.json"
        deadline = time.monotonic() + 20
        while not entered.exists() and host.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        witness = json.loads(entered.read_text(encoding="utf-8"))
        assert witness["phase"] == phase and witness["parent_pid"] == host.pid
        assert phase == "startup" or witness["turn_id"]
        child = int(witness["worker_pid"])
        descendant = int(witness["descendant_pid"])
        assert len({child, descendant, os.getpid(), host.pid}) == 4
        pulse = tmp_path / "native-pulse"
        time.sleep(0.1)
        before = pulse.read_bytes()
        time.sleep(0.35)
        assert before == pulse.read_bytes(), "native GIL hold was not established"
        assert _worker_running(child) and _worker_running(descendant)
        host.kill()
        host.join(5)
        assert host.exitcode not in (None, 0)
        deadline = time.monotonic() + 3
        while (_worker_running(child) or _worker_running(descendant)) and time.monotonic() < deadline:
            time.sleep(0.025)
        assert not (_worker_running(child) or _worker_running(descendant)), (
            "owned native worker or descendant survived physical owner exit"
        )
    finally:
        (tmp_path / "descendant-release").touch()
        if host.is_alive():
            host.kill()
        host.join(5)
        host.close()
        # On RED the synthetic native call finishes by itself. Do not kill a
        # numerical PID (which could by then identify an unrelated process).
        deadline = time.monotonic() + 22
        while any(pid is not None and _worker_running(pid) for pid in (child, descendant)):
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)


def test_live_owner_keeps_worker_after_spawn_thread_exits(tmp_path: Path) -> None:
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    worker = None
    try:
        worker = _worker(tmp_path, "healthy", _HealthySession)
        first = worker.process_user_text("one")
        time.sleep(0.3)
        second = worker.process_user_text("two")
        assert first["ok"] and second["ok"]
        assert first["pid"] == second["pid"]
        worker.close()
        assert unrelated.poll() is None
    finally:
        if worker is not None:
            worker.close()
        if unrelated.poll() is None:
            unrelated.terminate()
        unrelated.wait(timeout=5)
