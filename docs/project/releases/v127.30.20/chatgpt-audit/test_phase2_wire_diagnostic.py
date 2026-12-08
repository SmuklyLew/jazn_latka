"""Separate diagnostic observer; preserve the historical physical case verbatim.

The phase-2 response is read by the test observer, NOT delivered to the host.
This is a diagnostic of application outcome, not proof of unread-body ACK loss.
Only same-request GET polling is permitted; never replay POST.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import time
import urllib.request
from urllib.parse import urlsplit

from latka_jazn.core.chatgpt_host_pending_store import host_request_lifecycle_state
from latka_jazn.mcp.tools import jazn_finalize_reply, jazn_resume_visible_reply
import test_physical_daemon_finalization as historical
import test_physical_daemon_authority as authority
from test_physical_multiroot_candidate import source


def code(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str) and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_:.-]{0,95}", value):
        return value
    return "redacted"


def outcome(value):
    return {key: code(value[key]) for key in
            ("ok", "accepted", "action", "state", "reason", "error_code",
             "recovery_required", "poll_transport_error", "must_not_replay")
            if key in value}


def test_observe_phase2_wire_outcome(source, monkeypatch):
    root, commit, metadata_commit = source
    directory = Path(os.environ["CP10_EVIDENCE_DIR"]).resolve(strict=True)
    assert not directory.is_relative_to(historical.physical.REPO)
    path = directory / "phase2-wire.json"
    witness = {"source": commit, "metadata_commit": metadata_commit, "events": []}
    with path.open("x", encoding="utf-8") as stream:
        json.dump(witness, stream)

    def observe(label, data):
        witness["events"].append({"observation": label, **data})
        historical.physical.save(path, witness)
        print("CP10_WIRE", label, json.dumps(data, sort_keys=True), flush=True)

    original_drop = historical.drop_response
    original_resume = jazn_resume_visible_reply.run_public
    original_finalize = jazn_finalize_reply.run_public
    fault_active = False
    observed_posts = 0

    @contextmanager
    def diagnostic_drop(patch, address, endpoint):
        nonlocal fault_active
        if endpoint != "/host-finalize":
            fault_active = True
            try:
                with original_drop(patch, address, endpoint) as dropped:
                    yield dropped
            finally:
                fault_active = False
            return
        opened = urllib.request.OpenerDirector.open
        observed = []

        def intercept(opener, request, *args, **kwargs):
            nonlocal observed_posts
            response = opened(opener, request, *args, **kwargs)
            url = urlsplit(request.full_url)
            if url.netloc != address or url.path != endpoint:
                return response
            observed_posts += 1
            observed.append(response.status)
            try:
                raw = response.read(2_000_001)
                assert len(raw) <= 2_000_000
                envelope = json.loads(raw)
                result = envelope.get("result") or {}
                presentation = result.get("chatgpt_host_presentation") or {}
                bridge = presentation.get("chatgpt_host_bridge") or result.get("chatgpt_host_bridge") or {}
                observe("phase2_wire", {
                    "http_status": response.status,
                    "envelope": outcome(envelope),
                    "result": outcome(result),
                    "presentation": outcome(presentation),
                    "bridge_phase": code(bridge.get("phase")),
                    "regeneration_violations": [code(v) for v in bridge.get("regeneration_violations", [])],
                    "post_count": observed_posts,
                })
            finally:
                response.close()
            raise ConnectionResetError("diagnostic observer withheld phase2 response from host")

        with patch.context() as inner:
            inner.setattr(urllib.request.OpenerDirector, "open", intercept)
            yield observed

    def resume(**kwargs):
        deadline = time.monotonic() + 40
        attempts = 0
        while True:
            attempts += 1
            value = original_resume(**kwargs)
            structured = value["structuredContent"]
            observe("resume", {"fault_active": fault_active, "attempt": attempts,
                               "outcome": outcome(structured)})
            if fault_active or structured.get("action") != "poll_runtime" or time.monotonic() >= deadline:
                return value
            assert structured.get("request_id") == kwargs["daemon_request_id"]
            assert structured.get("must_not_resubmit_user_message") is True
            time.sleep(0.5)

    def finalize(**kwargs):
        value = original_finalize(**kwargs)
        structured = value["structuredContent"]
        turn = structured.get("turn_id")
        state = host_request_lifecycle_state(root, turn_id=turn) if turn else {}
        observe("after_phase2", {"outcome": outcome(structured),
                                "durable_state": code(state.get("state")),
                                "post_count": observed_posts})
        return value

    monkeypatch.setattr(historical, "drop_response", diagnostic_drop)
    monkeypatch.setattr(jazn_resume_visible_reply, "run_public", resume)
    monkeypatch.setattr(jazn_finalize_reply, "run_public", finalize)
    try:
        authority.test_observe_physical_daemon_authority(source, monkeypatch)
    finally:
        observe("terminal", {"post_count": observed_posts})
        assert observed_posts <= 1
