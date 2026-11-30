"""Offline owner of restore quiescence and the local daemon publication fence.

No caller-supplied boolean or digest is accepted as evidence. The canonical
live stop probe and the existing OS-held lifecycle, maintenance, phase-2 and
admission locks are used. FENCED is scoped to cooperating local daemon
authority; it is NOT reconciliation, remote writer revocation or permission
to publish MEMORY. No stop/start, snapshot mutation or witness reset here.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from latka_jazn.core.dedicated_private_context import private_child
from latka_jazn.core.memory_restore_fence import (
    MemoryRestoreWriteBlocked, require_restore_write_allowed,
)
from latka_jazn.memory.memory_generation_registry import (
    LegacyEnrollmentApproval, MemoryGenerationRegistry, MemoryGenerationRegistryError,
    MemoryRestoreIntent, _epoch, _identifier,
)
from latka_jazn.tools.memory_generation_baseline import _admission_identity, _read_file
from latka_jazn.tools.verified_memory_restore import _require_quiescent_runtime


def _observe_quiescence(registry: MemoryGenerationRegistry) -> dict[str, object]:
    result = _require_quiescent_runtime(registry.root)
    daemon = result["daemon_status"]
    supervisor = result["supervisor_status"]
    # Preserve only the exact status predicates, never raw logs, auth or
    # arbitrary operator payloads. The canonical verifier owns their meaning.
    return {
        "scope": "canonical_offline_lifecycle",
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "daemon": {
            key: daemon["daemon"].get(key) for key in (
                "active_root", "active_state", "stopped_confirmed", "pid_alive_os_probe",
                "endpoint_probe_performed", "endpoint_reachable",
            )
        },
        "daemon_report_root": daemon.get("root"),
        "daemon_status_scope": daemon.get("status_scope"),
        "daemon_exit_code": daemon.get("_exit_code"),
        "supervisor": {
            key: supervisor.get(key) for key in (
                "root", "_exit_code", "supervisor_active", "supervisor_pid_alive",
                "supervisor_identity_state", "supervisor_pid", "supervisor_owner_record_present",
            )
        },
        "locks": ["daemon-lifecycle", "memory-maintenance", "phase2-owner", "admission-ledger"],
    }


def _observe_fence(registry: MemoryGenerationRegistry, pending: MemoryRestoreIntent) -> dict[str, object]:
    # Prove the same negative decision used by the real startup and commit
    # guards; an unavailable or corrupt gate is not proof of a known fence.
    try:
        require_restore_write_allowed(registry.workspace)
    except MemoryRestoreWriteBlocked as exc:
        if str(exc) != "memory_restore_recovery_required":
            raise MemoryGenerationRegistryError("memory_restore_fence_unverified") from exc
    else:
        raise MemoryGenerationRegistryError("memory_restore_fence_unverified")

    workspace = registry.workspace
    # Retain exact observed authority bytes as digests, not private content.
    # An absent/corrupt admission history cannot establish FENCED. Active or
    # unresolved records are preserved for later reconciliation, not repaired.
    ledger_file, ledger_bytes = _read_file(workspace, workspace / "daemon_chat_jobs.json", include_bytes=True)
    witness_file, witness_bytes = _read_file(
        workspace, workspace / "daemon_chat_jobs.admission-established", include_bytes=True,
    )
    ledger = json.loads(ledger_bytes)
    count, identity_sha, generation = _admission_identity(ledger, json.loads(witness_bytes))
    instance = ledger.get("execution_daemon_instance_id")
    if not isinstance(instance, str) or not instance:
        raise MemoryGenerationRegistryError("memory_restore_fence_unverified")
    background: dict[str, str | None] = {}
    for kind in ("rest", "rest_maintenance", "memory_sync"):
        path = private_child(workspace, workspace / ("daemon_chat_jobs.background-" + kind + ".json"))
        try:
            path.lstat()
        except FileNotFoundError:
            background[kind] = None
        else:
            background[kind] = _read_file(workspace, path)[0].sha256
    binding = registry._canonical_json(registry._witness_binding(pending))
    return {
        "scope": "canonical_daemon_admission_phase2_background",
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "quiescence_sha256": pending.quiescence_sha256,
        "pending_witness_sha256": hashlib.sha256(binding.encode("utf-8")).hexdigest(),
        "admission_ledger_sha256": ledger_file.sha256,
        "admission_witness_sha256": witness_file.sha256,
        "admission_identity_count": count,
        "admission_identity_sha256": identity_sha,
        "observed_daemon_instance_id": instance,
        "observed_worker_generation": generation,
        "background_record_sha256": background,
        "quiescence_rechecked": _observe_quiescence(registry),
    }


def advance_restore_authority(
    root: Path, *, expected_lineage_id: str, expected_epoch: int,
    operation_id: str, stage: str, legacy_approval: LegacyEnrollmentApproval | None = None,
) -> MemoryRestoreIntent:
    """Advance exactly one stage after independent observations under locks.

    An exact repeat returns historical evidence, not a fresh live assertion.
    The pending witness remains until a future separately verified settlement
    protocol; no subsequent authority is minted by this function.
    """
    lineage, epoch, operation = _identifier(expected_lineage_id), _epoch(expected_epoch), _identifier(operation_id)
    if stage not in ("QUIESCED", "FENCED"):
        raise MemoryGenerationRegistryError("memory_restore_stage_invalid")
    registry = MemoryGenerationRegistry(root)
    with registry._restore_transaction() as con:
        pending = registry._state(con, lineage_id=lineage, minimum_epoch=epoch,
                                  legacy_approval=legacy_approval).restore_intent
        if pending is None or pending.epoch != epoch or pending.operation_id != operation:
            raise MemoryGenerationRegistryError("memory_restore_intent_conflict")
        if pending.stage == stage:
            return pending
        if (pending.stage, stage) not in (("PREPARED", "QUIESCED"), ("QUIESCED", "FENCED")):
            raise MemoryGenerationRegistryError("memory_restore_intent_conflict")
        observation = (_observe_quiescence(registry) if stage == "QUIESCED"
                       else _observe_fence(registry, pending))
        return registry._record_authority_stage_locked(
            con, pending=pending, stage=stage, observation=observation, legacy_approval=legacy_approval,
        )
