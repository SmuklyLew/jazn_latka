"""CP10 physical daemon crash after durable acceptance; baseline recovery diagnostic."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import re
import os
from pathlib import Path
import time
import subprocess
import urllib.request
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from latka_jazn.bridge.secure_host_runtime_gateway import GatewayConfig, SecureHostRuntimeGateway
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core.chatgpt_host_pending_store import host_request_lifecycle_state, read_committed_host_request
from latka_jazn.core.message_envelope import MessageEnvelope
from latka_jazn.core.process_identity import (
    process_fingerprint, process_fingerprint_matches,
)
from latka_jazn.core.host_visible_finalization import sha256_host_visible_text
from latka_jazn.mcp.tools import jazn_finalize_reply, jazn_resume_visible_reply
import test_physical_multiroot_handoff as physical
from test_physical_multiroot_candidate import source
from latka_jazn.memory.event_ledger import jsonl_shard_paths, RUNTIME_EVENTS_PREFIX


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


def safe_code(value):
    if value is None:
        return None
    if isinstance(value, str) and re.fullmatch(
        r"[a-zA-Z_][a-zA-Z0-9_:.-]{0,95}", value
    ):
        return value
    return "redacted"


def resume_same_request(args, state, path):
    deadline = time.monotonic() + 45
    for attempt in range(1, 5):
        result = jazn_resume_visible_reply.run_public(**args)["structuredContent"]

        state.setdefault("resume_observations", []).append({
            "attempt": attempt,
            "action": safe_code(result.get("action")),
            "reason": safe_code(result.get("reason")),
            "transport_error": safe_code(result.get("poll_transport_error")),
        })
        physical.save(path, state)

        if result.get("action") != "poll_runtime":
            return result

        assert result.get("request_id") == args["daemon_request_id"]
        assert result.get("must_not_resubmit_user_message") is True

        if time.monotonic() >= deadline or attempt == 4:
            return result

        time.sleep(0.5)

    raise AssertionError("bounded polling exhausted")


def test_daemon_crash_after_commit(source, monkeypatch):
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
    owned = []
    crash_completed = False
    original_popen = subprocess.Popen

    def capture_spawn(*args, **kwargs):
        command = args[0] if args else kwargs.get("args")
        is_test_daemon = (
            isinstance(command, (list, tuple))
            and "--daemon-run" in command
            and kwargs.get("cwd") is not None
            and Path(kwargs["cwd"]).resolve() == root
        )

        child = original_popen(*args, **kwargs)

        if is_test_daemon:
            owned.append(child)

        return child

    def start_owned():
        with monkeypatch.context() as patch:
            patch.setattr(subprocess, "Popen", capture_spawn)
            return daemon.start_daemon(
                cfg, host=physical.HOST, port=port,
                marker_output=marker,
                heartbeat_interval=0.5,
                startup_timeout=75,
            )

    try:
        start = start_owned()
        status = physical.observe(root, marker, port)
        state["start"] = physical.compact(start)
        state["status"] = physical.compact(status)
        physical.save(path, state)
        physical.assert_live(root, status, start)
        instance = status["daemon_instance_id"]

        assert len(owned) == 1
        child = owned[0]

        assert child.poll() is None
        assert child.pid == start["spawned_pid"] == status["pid"]

        fingerprint = process_fingerprint(
            child.pid, pid_is_alive=daemon.pid_is_alive
        )

        assert fingerprint["available"] is True

        state["owned_process_verified"] = True
        physical.save(path, state)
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
        phase = resume_same_request(resume_args, state, path)
        assert phase.get("action") == "generate_then_finalize", phase.get("reason")
        assert (phase["turn_id"],phase["trace_id"],phase["host_request_contract_hash"]) == (turn, trace, digest)
        assert binding["runtime_version"] == status["runtime_version"]
        assert binding["turn_id"] == turn
        assert phase["required_visible_prefix"] == binding["timestamp_header"]
        assert isinstance(binding["timestamp_trusted"], bool)

        envelope = MessageEnvelope.build(
            timestamp_header=binding["timestamp_header"],
            timezone=binding["timezone"],
            timestamp_sample_iso=binding["timestamp_sample_iso"],
            timestamp_source=binding["timestamp_source"],
            timestamp_trusted=binding["timestamp_trusted"],
            author_id=binding["author_id"],
            author_label=binding["author_label"],
            author_source=binding["author_source"],
            state_emoticon=binding["state_emoticon"],
            body='W pogodny dzie\u0144 niebo jest niebieskie.',
        )

        assert envelope.timestamp_matches_sample()
        final = envelope.render()

        state["candidate_sha256"] = sha256_host_visible_text(final)
        state["envelope_constructed"] = True
        physical.save(path, state)
        finalize_args = dict(root=root, daemon_url=url, lifecycle_gateway=gateway,
                             continuation_token=phase["continuation_token"], final_text=final,
                             final_text_sha256=sha256_host_visible_text(final))
        with drop_response(monkeypatch, address, "/host-finalize") as acks:
            uncertain = jazn_finalize_reply.run_public(**finalize_args)["structuredContent"]
        state["lost_ack"] = {"status":acks, "action":uncertain.get("action"), "reason":uncertain.get("reason")}
        physical.save(path, state)
        settlement = host_request_lifecycle_state(root, turn_id=turn)
        state["after_phase2"] = {
            "durable_state": settlement.get("state"),
            "request_contract_hash": settlement.get("request_contract_hash"),
            "recovery_required": uncertain.get("recovery_required"),
        }
        physical.save(path, state)

        assert acks == [200] and uncertain.get("action") == "host_diagnostic"
        assert settlement["state"] == "consumed"
        assert settlement["request_contract_hash"] == digest
        record = read_committed_host_request(root, turn_id=turn)
        capture = record["final_visible_capture"]
        assert capture["final_visible_text"] == final
        assert capture["final_text_sha256"] == sha256_host_visible_text(final)
        assert capture["turn_id"] == turn
        assert capture["trace_id"] == trace
        assert capture["envelope_present_in_final"] is True

        # Physical fault: committed response, before first recovery.
        current = physical.observe(root, marker, port)

        assert current["process_identity_confirmed"] is True
        assert current["daemon_instance_id"] == instance
        assert current["pid"] == child.pid
        assert Path(current["endpoint_reported_active_root"]).resolve() == root

        assert process_fingerprint_matches(
            fingerprint,
            process_fingerprint(
                child.pid, pid_is_alive=daemon.pid_is_alive
            ),
        ) is True

        assert child.poll() is None

        state["crash_boundary"] = "after_commit_before_first_resume"
        physical.save(path, state)

        child.kill()
        child.wait(timeout=15)

        assert child.returncode not in (0, None)
        assert not daemon.pid_is_alive(child.pid)
        assert daemon._probe_daemon_status(physical.HOST, port)[0] is None

        crash_completed = True

        dead = physical.observe(root, marker, port)
        assert dead["pid_alive_os_probe"] is False
        assert dead["endpoint_reachable"] is False
        assert dead["marker_daemon_instance_id"] == instance
        assert dead["stopped_confirmed"] is False

        marker_after_crash = marker.read_bytes()

        state["physical_crash"] = {
            "returncode": child.returncode,
            "old_instance": instance,
            "old_pid": child.pid,
            "process_dead": True,
            "endpoint_down": True,
            "graceful_stop_confirmed": False,
            "marker_sha256": hashlib.sha256(marker_after_crash).hexdigest(),
        }

        physical.save(path, state)

        assert read_committed_host_request(root, turn_id=turn) == record

        # Original exact recovery assertions remain below.
        # Neither the user message nor phase-2 is submitted again.
        for _ in range(2):
            recovered = resume_same_request(resume_args, state, path)
            assert recovered.get("action") == "display_exact"
            assert recovered["final_visible_text"] == final
            assert recovered["final_text_sha256"] == sha256_host_visible_text(final)
            assert recovered["turn_id"] == turn
            assert recovered["trace_id"] == trace
            assert recovered["must_not_resubmit_user_message"] is True
        memory_root = cfg.memory_root.resolve(strict=True)
        assert memory_root == (root / "memory").resolve()
        assert memory_root.is_relative_to(root.resolve())

        raw_dir = memory_root / "raw"
        conversation_path = raw_dir / "conversation_turns.jsonl"
        event_dir = raw_dir / "runtime_events"

        def read_rows(file_path):
            assert file_path.resolve().is_relative_to(memory_root)
            if not file_path.is_file():
                return []
            rows = [
                json.loads(line)
                for line in file_path.read_text(
                    encoding="utf-8"
                ).splitlines()
                if line.strip()
            ]
            assert all(isinstance(row, dict) for row in rows)
            return rows

        assistant = [
            row for row in read_rows(conversation_path)
            if row.get("role") == "assistant"
            and (row.get("metadata") or {}).get("turn_id") == turn
        ]

        assert event_dir.resolve().is_relative_to(memory_root)

        events = [
            row
            for event_path in jsonl_shard_paths(
                event_dir, RUNTIME_EVENTS_PREFIX
            )
            for row in read_rows(event_path)
            if row.get("event_type") == "final_visible_assistant_reply"
            and (row.get("payload") or {}).get("turn_id") == turn
        ]

        expected_hash = sha256_host_visible_text(final)
        expected_source = capture["prepared_projection"]["source"]

        assistant_verified = [
            row.get("metadata", {}).get("trace_id") == trace
            and row.get("metadata", {}).get("entrypoint")
                == "append_final_visible_reply"
            and row.get("text") == final
            and row.get("text_sha256") == expected_hash
            and row.get("source") == expected_source
            for row in assistant
        ]

        event_verified = [
            row.get("payload", {}).get("trace_id") == trace
            and row.get("exact_text") == final
            and row.get("payload", {}).get("final_text_sha256")
                == expected_hash
            and row.get("source") == expected_source
            for row in events
        ]

        state["projection_observation"] = {
            "assistant_count": len(assistant),
            "event_count": len(events),
            "assistant_verified": assistant_verified,
            "event_verified": event_verified,
            "final_text_sha256": expected_hash,
            "canonical_memory_root_verified": True,
        }
        physical.save(path, state)

        assert len(assistant) == 1
        assert len(events) == 1
        assert assistant_verified == [True]
        assert event_verified == [True]
        state["recovered_text_sha256"] = finalize_args["final_text_sha256"]

        state["offline_recovery_verified"] = True
        physical.save(path, state)

        assert marker.read_bytes() == marker_after_crash

        # Measure the current canonical start gate without modifying
        # the previous marker, PID file, authentication or admission ledger.
        restarted = start_owned()

        state["restart_observation"] = physical.compact(restarted)
        physical.save(path, state)

        assert restarted.get("ok") is False
        assert restarted.get("started") is False
        assert restarted.get("process_spawn_attempted") is False

        assert restarted.get("error_code") == "daemon_stop_unverified"
        assert len(owned) == 1

        assert marker.read_bytes() == marker_after_crash

        assert read_committed_host_request(root, turn_id=turn) == record

        state["restart_recovery"] = "blocked_by_predecessor_gate"

        physical.save(path, state)

        print(
            "CP10_CRASH: offline recovery verified; "
            "canonical start refused without spawning",
            flush=True,
        )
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
        if not crash_completed:
            assert not daemon.daemon_pid_path(root).exists()

        # An abnormal exit is not a successful graceful stop.
        # Preserve its stale operational evidence in the temporary root.
        state["stale_pid_file_present"] = (
            daemon.daemon_pid_path(root).exists()
        )

        assert all(proc.poll() is not None for proc in owned)

        physical.save(path, state)
