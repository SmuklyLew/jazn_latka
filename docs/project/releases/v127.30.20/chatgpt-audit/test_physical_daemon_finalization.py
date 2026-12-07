"""Exercise authenticated loopback finalization using the canonical .86 daemon."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.request
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from latka_jazn.bridge.secure_host_runtime_gateway import GatewayConfig, SecureHostRuntimeGateway
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core.chatgpt_host_pending_store import host_request_lifecycle_state, read_committed_host_request
from latka_jazn.mcp.tools import jazn_finalize_reply, jazn_resume_visible_reply
import test_physical_multiroot_handoff as physical
from test_physical_multiroot_candidate import source
from test_physical_finalization_persistence import projection_records


@contextmanager
def drop_response(monkeypatch, address, path):
    """Close the real connection after HTTP headers and before any response body read."""
    opened = urllib.request.OpenerDirector.open
    observed = []

    def disconnect(opener, request, *args, **kwargs):
        response = opened(opener, request, *args, **kwargs)
        url = urlsplit(request.full_url)
        if url.netloc == address and url.path == path:
            observed.append(response.status)
            response.close()
            raise ConnectionResetError("test client disconnected before response body")
        return response

    with monkeypatch.context() as patch:
        patch.setattr(urllib.request.OpenerDirector, "open", disconnect)
        yield observed


def test_daemon_finalization_lost_ack(source, monkeypatch):
    root, commit, metadata_commit = source
    for name in tuple(os.environ):
        if name.startswith("JAZN_") or name in {"OPENAI_API_KEY", "TUNNEL_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"}:
            monkeypatch.delenv(name)
    for name, value in {
        "JAZN_RUNTIME_WORKSPACE_DIR": "$ROOT/workspace_runtime", "JAZN_MEMORY_ROOT": "memory",
        "JAZN_MEMORY_MODE": "off", "JAZN_MEMORY_SYNC_MODE": "off", "JAZN_REST_CYCLE_ENABLED": "0",
        "JAZN_MODEL_ADAPTER": "null", "JAZN_ALLOW_NETWORK": "0",
        "JAZN_DAEMON_STATUS_NETWORK_TIME": "0", "JAZN_NETWORK_TIME_FIRST": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
    }.items():
        monkeypatch.setenv(name, value)
    cfg = physical.config(root)
    assert physical.workspace_runtime_path(root) == root / "workspace_runtime"
    assert cfg.memory_root == root / "memory"
    port = physical.port_number()
    address = f"127.0.0.1:{port}"
    url = "http://" + address
    session, request = ("cp10-" + uuid4().hex for _ in range(2))
    marker = root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json"
    assert not marker.exists() and daemon._probe_daemon_status(physical.HOST, port)[0] is None
    evidence = Path(os.environ["CP10_EVIDENCE_DIR"]).resolve(strict=True)
    assert not evidence.is_relative_to(physical.REPO)
    path = evidence / "daemon-finalization.json"
    state = {"source": commit, "metadata_commit": metadata_commit, "session_id": session,
             "request_id": request, "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    with path.open("x", encoding="utf-8") as stream:
        json.dump(state, stream)
    try:
        start = daemon.start_daemon(cfg, host=physical.HOST, port=port, marker_output=marker,
                                    heartbeat_interval=0.5, startup_timeout=75)
        status = physical.observe(root, marker, port)
        state["start"] = physical.compact(start)
        state["status"] = physical.compact(status)
        physical.save(path, state)
        physical.assert_live(root, status, start)
        instance = status["daemon_instance_id"]
        gateway = SecureHostRuntimeGateway(GatewayConfig(runtime_root=root, daemon_url=url))
        submitted = daemon.chat_daemon_submit(cfg, "Podaj nazwę koloru nieba w pogodny dzień.",
            port=port, command="--chat-gpt", request_id=request, session_id=session,
            expected_daemon_instance_id=instance)
        assert submitted.get("accepted") is True, submitted.get("error_code")
        assert submitted["request_id"] == request and submitted["daemon_instance_id"] == instance
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            job = daemon.chat_daemon_result(cfg, request, port=port)
            if job.get("phase_result_ready") or job.get("done"):
                break
            time.sleep(0.2)
        state["job"] = {k:job.get(k) for k in ("request_id","session_id","daemon_instance_id","job_status","error_code",
                                                "phase_result_ready","awaiting_host_finalization","host_turn_id","host_trace_id","host_request_contract_hash")}
        physical.save(path, state)
        assert job.get("awaiting_host_finalization") is True, state["job"]
        turn, trace, digest = job["host_turn_id"], job["host_trace_id"], job["host_request_contract_hash"]
        pending = host_request_lifecycle_state(root, turn_id=turn)
        assert pending["state"] == "pending" and pending["request_contract_hash"] == digest
        binding = pending["binding"]
        assert (binding["daemon_request_id"], binding["daemon_instance_id"], binding["trace_id"]) == (request, instance, trace)
        resume_args = dict(root=root, gateway=gateway, daemon_url=url, daemon_request_id=request,
                           turn_id=turn, host_request_contract_hash=digest)
        with drop_response(monkeypatch, address, "/chat-result") as dropped:
            lost = jazn_resume_visible_reply.run_public(**resume_args)["structuredContent"]
        assert dropped and all(code == 200 for code in dropped)
        assert lost.get("action") in ("poll_runtime", "host_diagnostic")
        phase = jazn_resume_visible_reply.run_public(**resume_args)["structuredContent"]
        assert phase.get("action") == "generate_then_finalize", phase.get("reason")
        assert (phase["turn_id"],phase["trace_id"],phase["host_request_contract_hash"]) == (turn, trace, digest)
        final = phase["required_visible_prefix"] + "W pogodny dzień niebo jest niebieskie."
        finalize_args = dict(root=root, daemon_url=url, lifecycle_gateway=gateway,
                             continuation_token=phase["continuation_token"], final_text=final,
                             final_text_sha256=hashlib.sha256(final.encode()).hexdigest())
        with drop_response(monkeypatch, address, "/host-finalize") as acks:
            uncertain = jazn_finalize_reply.run_public(**finalize_args)["structuredContent"]
        state["lost_ack"] = {"status":acks, "action":uncertain.get("action"), "reason":uncertain.get("reason")}
        physical.save(path, state)
        assert acks == [200] and uncertain.get("action") == "host_diagnostic"
        record = read_committed_host_request(root, turn_id=turn)
        assert record["final_visible_capture"]["final_visible_text"] == final
        for _ in range(2):
            recovered = jazn_resume_visible_reply.run_public(**resume_args)["structuredContent"]
            assert recovered.get("action") == "display_exact" and recovered["final_visible_text"] == final
        assistant, events = projection_records(physical.workspace_runtime_path(root))
        assert len([r for r in assistant if r["metadata"].get("turn_id") == turn]) == 1
        assert len([r for r in events if r["payload"].get("turn_id") == turn]) == 1
        state["recovered_text_sha256"] = finalize_args["final_text_sha256"]
    finally:
        ping, _, _ = daemon._probe_daemon_status(physical.HOST, port)
        if ping is not None:
            current = physical.observe(root, marker, port)
            assert Path(current["endpoint_reported_active_root"]).resolve() == root
            assert current["process_identity_confirmed"] is True
            stop = daemon.stop_daemon(cfg, port=port, marker_output=marker, timeout=45)
            physical.assert_stopped(stop, current)
            state["confirmed_stop"] = physical.compact(stop["after"])
        physical.save(path, state)
        assert daemon._probe_daemon_status(physical.HOST, port)[0] is None
        assert not daemon.daemon_pid_path(root).exists()
