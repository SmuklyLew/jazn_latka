"""Physical containment for a single owned runtime worker (stdlib only)."""
from __future__ import annotations

import contextlib
import multiprocessing
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Iterator
import weakref


class WindowsWorkerJob:
    """An unnamed, non-inheritable kill-on-close job owned by the host."""

    _assign_process: Callable[[int, int], int]
    _close_handle: Callable[[int], int]
    _last_error: Callable[[], int]
    _handle: int | None
    _finalizer: weakref.finalize

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Windows job requested on another platform")
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IO(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
            )]

        class Extended(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", Basic), ("IoInfo", IO),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ]
        kernel.SetInformationJobObject.restype = wintypes.BOOL
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        self._assign_process = kernel.AssignProcessToJobObject
        self._close_handle = kernel.CloseHandle
        self._last_error = ctypes.get_last_error
        self._handle = kernel.CreateJobObjectW(None, None)
        if not self._handle:
            raise OSError(self._last_error(), "CreateJobObjectW")
        self._finalizer = weakref.finalize(self, kernel.CloseHandle, self._handle)
        info = Extended()
        info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(
            self._handle, 9, ctypes.byref(info), ctypes.sizeof(info),
        ):
            error = self._last_error()
            self.close()
            raise OSError(error, "SetInformationJobObject")

    def assign(self, process_handle: int) -> None:
        if not self._handle or not self._assign_process(
            self._handle, process_handle,
        ):
            raise OSError(self._last_error(), "AssignProcessToJobObject")

    def close(self) -> None:
        if self._handle:
            if not self._close_handle(self._handle):
                raise OSError(self._last_error(), "CloseHandle(job)")
            self._handle = None
            self._finalizer.detach()


def _kill_own_group(group: int) -> None:
    if sys.platform == "win32":
        raise RuntimeError("POSIX worker guard unavailable on Windows")
    # The observer is itself a member: it cannot target a recycled group.
    if group <= 1 or os.getpgrp() != group or os.getsid(0) != group:
        os._exit(125)
    os.killpg(group, signal.SIGKILL)
    os._exit(125)


def _observe(group: int, owner_fd: int, worker_fd: int, control_fd: int) -> None:
    if sys.platform == "win32":
        raise RuntimeError("POSIX worker guard unavailable on Windows")
    if group <= 1 or os.getpgrp() != group or os.getsid(0) != group:
        raise RuntimeError("invalid private worker group")
    control = socket.socket(fileno=control_fd)
    poller = select.poll()
    fatal = {owner_fd}
    if worker_fd >= 0:
        fatal.add(worker_fd)
    for fd in fatal | {control_fd}:
        poller.register(fd, select.POLLIN | select.POLLHUP | select.POLLERR)
    try:
        if poller.poll(0):
            _kill_own_group(group)
        control.sendall(b"R")
        while True:
            events = poller.poll()
            if any(fd in fatal for fd, _ in events):
                _kill_own_group(group)
            if any(fd == control_fd for fd, _ in events):
                if control.recv(1) == b"Q" and not any(
                    fd in fatal for fd, _ in poller.poll(0)
                ):
                    return
                _kill_own_group(group)
    except BaseException:
        _kill_own_group(group)
    finally:
        control.close()


@contextlib.contextmanager
def _posix_owner(owner: Any, deadline: float) -> Iterator[None]:
    if sys.platform == "win32":
        raise RuntimeError("POSIX worker guard unavailable on Windows")
    os.setsid()
    group = os.getpgrp()
    if group != os.getpid() or os.getsid(0) != group:
        raise RuntimeError("could not establish private worker group")
    observer: subprocess.Popen[bytes] | None = None
    local, remote = socket.socketpair()
    opened: list[int] = []
    graceful = threading.Event()
    try:
        owner_fd = owner.sentinel
        worker_fd = -1
        # A pidfd refers to the original process, not merely a reusable PID.
        if sys.platform.startswith("linux") and hasattr(os, "pidfd_open"):
            try:
                owner_fd = os.pidfd_open(owner.pid)
                opened.append(owner_fd)
                worker_fd = os.pidfd_open(os.getpid())
                opened.append(worker_fd)
            except OSError:
                # The original multiprocessing sentinel is the fallback.
                for fd in opened:
                    os.close(fd)
                opened.clear()
                owner_fd = owner.sentinel
                worker_fd = -1
        if not owner.is_alive():
            _kill_own_group(group)
        passed = [owner_fd, remote.fileno()]
        if worker_fd >= 0:
            passed.append(worker_fd)
        env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "LANG", "LC_ALL") if key in os.environ}
        observer = subprocess.Popen(
            [sys.executable, "-I", "-S", str(Path(__file__).resolve()),
             "--watch-posix-group", str(group), str(owner_fd),
             str(worker_fd), str(remote.fileno())],
            pass_fds=tuple(passed), env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        remote.close()
        for fd in opened:
            os.close(fd)
        opened.clear()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("owner guard startup expired")
        local.settimeout(remaining)
        if local.recv(1) != b"R" or not owner.is_alive():
            raise RuntimeError("owner guard did not arm")
        local.settimeout(None)

        def observe_guard_exit() -> None:
            assert observer is not None
            observer.wait()
            if not graceful.is_set():
                _kill_own_group(group)

        threading.Thread(target=observe_guard_exit, daemon=True).start()
        yield
        graceful.set()
        local.settimeout(1.0)
        local.sendall(b"Q")
        if observer.wait(timeout=2.0) != 0:
            _kill_own_group(group)
    except BaseException:
        _kill_own_group(group)
        raise
    finally:
        local.close()
        remote.close()
        for fd in opened:
            os.close(fd)


@contextlib.contextmanager
def armed_worker_owner(windows_gate: Any, deadline: float) -> Iterator[None]:
    owner = multiprocessing.parent_process()
    if owner is None or not owner.is_alive():
        raise RuntimeError("worker has no live multiprocessing owner")
    if sys.platform == "win32":
        while owner.is_alive():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if windows_gate is not None and windows_gate.wait(min(remaining, 0.05)):
                if not owner.is_alive():
                    break
                yield
                return
        raise RuntimeError("worker job not assigned before owner/deadline loss")
    if os.name != "posix":
        raise RuntimeError("worker owner containment unsupported")
    with _posix_owner(owner, deadline):
        yield


if __name__ == "__main__":
    if len(sys.argv) != 6 or sys.argv[1] != "--watch-posix-group":
        raise SystemExit(2)
    _observe(*(int(value) for value in sys.argv[2:]))
