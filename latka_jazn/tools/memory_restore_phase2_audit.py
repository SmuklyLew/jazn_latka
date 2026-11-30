"""Read-only cross-store Admission/Phase-2 evidence, not a finalizer.

Every observed host record and ledger binding is checked in both directions.
No private text or raw identifiers leave this module. A valid consumed capture
is historical accepted speech evidence, not proof of all MEMORY effects.
Nothing here may replay, repair, expire, or promote an operation.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import Any

from latka_jazn.core.chatgpt_host_pending_store import calculate_host_request_contract_hash
from latka_jazn.core.dedicated_private_context import private_child
from latka_jazn.core.runtime_root import workspace_runtime_path
from latka_jazn.core.turn_settlement import resolve_durable_turn_settlement
from latka_jazn.tools.memory_generation_baseline import _read_file


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def audit_phase2_bindings(root: Path, workspace: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Observe exact record identities; unresolved evidence is never replayable.

    Caller owns the existing canonical offline fences. Unknown or legacy
    host records without daemon binding are retained as unresolved, not
    asserted to be corrupt or safe to remove.
    """
    # Never audit a marker-relative alternate directory against the canonical
    # settlement resolver: a missing record in the wrong workspace is not
    # evidence of a missing finalization.
    if workspace != workspace_runtime_path(root):
        raise ValueError("memory_restore_phase2_workspace_mismatch")
    by_id = {row["request_id"]: row for row in rows}
    if len(by_id) != len(rows):
        raise ValueError("memory_restore_duplicate_admission")
    seen: Counter[str] = Counter()
    turns: Counter[str] = Counter()
    records: list[tuple[str, str, dict[str, Any] | None]] = []
    counts: Counter[str] = Counter()
    evidence: list[dict[str, str]] = []
    for state in ("pending", "claimed", "consumed", "expired"):
        directory = private_child(workspace, workspace / "chatgpt_host_bridge" / state, directory=True)
        if not directory.exists():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix != ".json":
                raise ValueError("memory_restore_phase2_inventory_unverified")
            entry, raw = _read_file(workspace, path, include_bytes=True)
            record: dict[str, Any] | None = None
            try:
                payload = json.loads(raw)
                if isinstance(payload, dict):
                    record = payload
            except (ValueError, UnicodeError, RecursionError):
                pass
            records.append((state, entry.sha256, record))
            binding = record.get("binding") if record is not None else None
            if isinstance(binding, dict):
                request_id, turn_id = binding.get("daemon_request_id"), binding.get("turn_id")
                if isinstance(request_id, str) and request_id:
                    seen[request_id] += 1
                if isinstance(turn_id, str) and turn_id:
                    turns[turn_id] += 1
                # A valid record must occupy the exact canonical filename.
                if not isinstance(turn_id, str) or path.name != _hash(turn_id) + ".json":
                    records[-1] = (state, entry.sha256, None)
    for state, digest, record in records:
        outcome = "malformed_host_record"
        if record is not None:
            binding = record.get("binding")
            if isinstance(binding, dict):
                request_id, turn_id = binding.get("daemon_request_id"), binding.get("turn_id")
                contract = record.get("request_contract_hash")
                if not isinstance(request_id, str) or not request_id:
                    outcome = "unbound_host_record"
                elif not isinstance(turn_id, str) or not turn_id:
                    outcome = "malformed_host_record"
                elif seen[request_id] != 1 or turns[turn_id] != 1:
                    outcome = "duplicate_host_binding"
                elif request_id not in by_id:
                    outcome = "orphan_host_record"
                else:
                    row = by_id[request_id]
                    if (not isinstance(contract, str)
                            or calculate_host_request_contract_hash(binding) != contract
                            or row.get("host_request_contract_hash") != contract
                            or row.get("host_turn_id") != turn_id
                            or row.get("host_trace_id") != binding.get("trace_id")
                            or row.get("user_text_sha256") != binding.get("user_text_sha256")
                            or (binding.get("daemon_instance_id") is not None
                                and row.get("execution_daemon_instance_id") != binding["daemon_instance_id"])):
                        outcome = "conflicting_host_binding"
                    elif record.get("state") not in ((state, "indeterminate") if state == "claimed" else (state,)):
                        outcome = "conflicting_host_state"
                    else:
                        settlement = resolve_durable_turn_settlement(
                            root, daemon_request_id=request_id,
                            expected_user_text_sha256=row.get("user_text_sha256"),
                        )
                        if settlement.get("valid") is not True:
                            outcome = "unverified_host_settlement"
                        elif settlement.get("settlement_state") == "accepted_final_committed":
                            # The canonical resolver checks immutable final
                            # capture, envelope and text hash; never replay it.
                            outcome = ("accepted_capture_acknowledged"
                                       if settlement.get("daemon_projection_confirmed") is True
                                       and row.get("status") == "completed"
                                       else "accepted_capture_projection_unresolved")
                        else:
                            outcome = "unresolved_or_nonaccepted_host_settlement"
        counts[outcome] += 1
        evidence.append({"record_sha256": digest, "directory_state": state, "outcome": outcome,
                         "replay_policy": "never_replay_during_restore"})
    for request_id, row in by_id.items():
        fields = (row.get("host_turn_id"), row.get("host_trace_id"), row.get("host_request_contract_hash"))
        expected = any(value is not None for value in fields) or row.get("status") == "awaiting_host_finalization"
        if expected and seen[request_id] == 0:
            counts["missing_host_record"] += 1
            evidence.append({"admission_id_sha256": _hash(request_id), "outcome": "missing_host_record",
                             "replay_policy": "never_replay_during_restore"})
        elif not expected and seen[request_id] == 0:
            # Non-host jobs require their own domain settlement evidence.
            counts["admission_without_host_binding"] += 1
    return {"counts": dict(counts), "records": evidence, "reconciliation_complete": False,
            "publication_allowed": False}
