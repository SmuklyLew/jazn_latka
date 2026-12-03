from __future__ import annotations

import http.client
import json
import socket
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest


def test_http_worker_limit_returns_complete_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from latka_jazn.core import runtime_daemon

    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "runtime_daemon.py"
    )

    assert Path(runtime_daemon.__file__).resolve() == expected_source

    def unexpected_dispatch(*args: object, **kwargs: object) -> None:
        pytest.fail("Rejected request reached HTTP worker dispatch")

    monkeypatch.setattr(
        ThreadingHTTPServer,
        "process_request",
        unexpected_dispatch,
    )

    # Exercise the actual rejection method without starting a daemon.
    server = object.__new__(runtime_daemon.JaznDaemonServer)

    slots = threading.BoundedSemaphore(1)
    server._http_worker_slots = slots

    with slots:
        sender, receiver = socket.socketpair()

        with sender, receiver:
            receiver.settimeout(3)

            server.process_request(
                sender,
                ("127.0.0.1", 0),
            )

            with http.client.HTTPResponse(receiver) as response:
                response.begin()

                assert response.status == 503
                assert response.getheader("Connection") == "close"
                assert response.getheader("Content-Type") == (
                    "application/json; charset=utf-8"
                )

                declared_length = response.getheader("Content-Length")
                assert declared_length is not None

                body = response.read()

                assert int(declared_length) == len(body)
                assert json.loads(body) == {
                    "ok": False,
                    "error_code": "daemon_http_worker_limit",
                }

            assert receiver.recv(1) == b""

        # Rejection must not release another worker's slot.
        assert not slots.acquire(blocking=False)

    # The original owner can release and reuse the slot.
    assert slots.acquire(blocking=False)
    slots.release()
