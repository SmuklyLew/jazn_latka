"""Observe the unchanged physical recovery case without copying private payloads."""
from __future__ import annotations

import json
import os
from pathlib import Path

from latka_jazn.core import chat_command_contract, runtime_daemon
from latka_jazn.core.daemon_autostart import status_allows_runtime_turn
from latka_jazn.bridge.secure_host_runtime_gateway import SecureHostRuntimeGateway
import test_physical_daemon_finalization as historical
from test_physical_multiroot_candidate import source


JOB_FIELDS = (
    "accepted", "request_id", "session_id", "daemon_instance_id", "job_status",
    "awaiting_host_finalization", "phase_result_ready", "host_turn_id",
    "host_trace_id", "host_request_contract_hash",
)
BINDING_FIELDS = (
    "daemon_request_id", "daemon_instance_id", "runtime_version", "turn_id", "trace_id",
)


def select(mapping, fields):
    return {key: mapping[key] for key in fields if key in mapping}


def test_observe_physical_daemon_authority(source, monkeypatch):
    root, commit, metadata_commit = source
    directory = Path(os.environ["CP10_EVIDENCE_DIR"]).resolve(strict=True)
    assert not directory.is_relative_to(historical.physical.REPO)
    path = directory / "phase1-authority.json"
    events = []
    witness = {"source": commit, "metadata_commit": metadata_commit, "events": events}
    with path.open("x", encoding="utf-8") as stream:
        json.dump(witness, stream)

    def observe(label, data):
        events.append({"observation": label, **data})
        historical.physical.save(path, witness)

    status_read = runtime_daemon.status_daemon
    job_read = runtime_daemon.chat_daemon_result
    gateway_read = SecureHostRuntimeGateway.result
    authorize = chat_command_contract.authorize_public_host_finalization
    lifecycle = chat_command_contract.host_request_lifecycle_state

    def read_binding(*args, **kwargs):
        value = lifecycle(*args, **kwargs)
        observe("durable", {**select(value, ("state", "found", "request_contract_hash")),
                            "binding": select(value.get("binding", {}), BINDING_FIELDS)})
        return value

    def read_status(*args, **kwargs):
        value = status_read(*args, **kwargs)
        fields = ("active_state", "active_reason", "endpoint_identity_matches",
                  "endpoint_instance_matches", "heartbeat_fresh", "package_integrity_verified",
                  "source_provenance_verified", "daemon_instance_id", "runtime_version")
        observe("status", {**select(value, fields),
                           "root_matches": Path(str(value.get("active_root"))).resolve() == root,
                           "turn_allowed": status_allows_runtime_turn(value)})
        return value

    def read_job(*args, **kwargs):
        value = job_read(*args, **kwargs)
        if value.get("phase_result_ready") or value.get("done"):
            observe("daemon_job", select(value, JOB_FIELDS))
        return value

    def read_gateway(self, request_id):
        value = gateway_read(self, request_id)
        result = value.get("result", value)
        nested_job = result.get("daemon_job") if isinstance(result, dict) else None
        observe("gateway", {"envelope": select(value, JOB_FIELDS),
                            "result_daemon_job": select(nested_job or {}, JOB_FIELDS)})
        return value

    def check_authority(*args, **kwargs):
        observe("authorize_enter", select(args[1], ("turn_id", "trace_id", "host_request_contract_hash")))
        reason = authorize(*args, **kwargs)
        observe("authorize_return", {"reason": reason, "authority": select(
            kwargs.get("authority") or {}, ("request_id", "daemon_instance_id", "turn_id",
                                           "trace_id", "host_request_contract_hash"))})
        return reason

    monkeypatch.setattr(runtime_daemon, "status_daemon", read_status)
    monkeypatch.setattr(runtime_daemon, "chat_daemon_result", read_job)
    monkeypatch.setattr(SecureHostRuntimeGateway, "result", read_gateway)
    monkeypatch.setattr(chat_command_contract, "host_request_lifecycle_state", read_binding)
    monkeypatch.setattr(chat_command_contract, "authorize_public_host_finalization", check_authority)
    historical.test_daemon_finalization_lost_ack(source, monkeypatch)
