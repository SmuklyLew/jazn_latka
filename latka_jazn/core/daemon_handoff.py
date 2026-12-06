"""Single-use launch receipts for the canonical cross-root daemon handoff."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
from typing import Any
import uuid


CHILD_KEY_ENV = "JAZN_DAEMON_HANDOFF_CHILD_KEY"


def _encode(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


@dataclass(frozen=True)
class LaunchGrant:
    transaction: str = field(default_factory=lambda: uuid.uuid4().hex)
    instance: str = field(default_factory=lambda: str(uuid.uuid4()))
    key: str = field(default_factory=lambda: secrets.token_hex(32), repr=False)


def _receipt(path: Path, transaction: str, phase: str) -> Path:
    if len(transaction) != 32 or uuid.UUID(hex=transaction).hex != transaction:
        raise ValueError("handoff_invalid_transaction")
    return path.with_name(f"{path.name}.handoff-{transaction}.{phase}")


def _create(path: Path, content: bytes) -> None:
    # Creation is the claim. An incomplete receipt after a crash is a refusal.
    with path.open("xb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    if os.name == "posix":
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def issue(path: Path, marker: dict[str, Any], previous: bytes, observation: dict[str, Any],
          grant: LaunchGrant, host: str, port: int, expected_instance: str) -> None:
    terminal = json.loads(previous)
    if (not isinstance(terminal, dict) or not expected_instance
            or observation.get("stopped_confirmed") is not True
            or observation.get("marker") != terminal
            or terminal.get("daemon_instance_id") != expected_instance
            or observation.get("marker_daemon_instance_id") != expected_instance
            or observation.get("subject_runtime_root") != terminal.get("active_root")):
        raise ValueError("handoff_terminal_identity_unverified")
    marker["handoff"] = {
        "transaction": grant.transaction, "instance": grant.instance,
        "source": terminal["active_root"], "predecessor_instance": expected_instance,
        "host": host, "port": port,
    }
    marker["handoff_mac"] = hmac.digest(bytes.fromhex(grant.key), _encode(marker), "sha256").hex()
    _create(_receipt(path, grant.transaction, "issued"), hashlib.sha256(_encode(marker)).digest())


def validate(path: Path, marker: dict[str, Any], target: Path, host: str, port: int,
             *, grant: LaunchGrant | None, child: bool = False, rollback: bool = False) -> dict[str, Any]:
    """Check independent durable issuance, exact scope, evidence and unused phase."""
    binding = marker.get("handoff")
    if not isinstance(binding, dict):
        raise ValueError("handoff_binding_missing")
    tx = binding.get("transaction")
    if not isinstance(tx, str) or not isinstance(binding.get("instance"), str):
        raise ValueError("handoff_binding_invalid")
    if (marker.get("active_root") != str(target.resolve()) or marker.get("marker_output") != str(path)
            or binding.get("host") != host or binding.get("port") != port
            or marker.get("action") != "runtime_reload_target_prestart"):
        raise ValueError("handoff_scope_mismatch")
    if _receipt(path, tx, "issued").read_bytes() != hashlib.sha256(_encode(marker)).digest():
        raise ValueError("handoff_issuance_mismatch")
    if grant is not None:
        unsigned = dict(marker)
        mac = unsigned.pop("handoff_mac", None)
        expected = hmac.digest(bytes.fromhex(grant.key), _encode(unsigned), "sha256").hex()
        if (grant.instance != binding["instance"] or grant.transaction != tx
                or not isinstance(mac, str) or not hmac.compare_digest(mac, expected)):
            raise ValueError("handoff_capability_mismatch")
    previous = path.with_name(path.name + ".predecessor").read_bytes()
    if hashlib.sha256(previous).hexdigest() != marker.get("predecessor_sha256"):
        raise ValueError("handoff_predecessor_changed")
    terminal = json.loads(previous)
    if (not isinstance(terminal, dict) or terminal.get("active_root") != binding.get("source")
            or terminal.get("daemon_instance_id") != binding.get("predecessor_instance")):
        raise ValueError("handoff_terminal_identity_unverified")
    try:
        decision = _receipt(path, tx, "decision").read_bytes()
    except FileNotFoundError:
        decision = None
    allowed = (None, b"cancel") if rollback else ((b"spawn",) if child else (None,))
    if decision not in allowed or _receipt(path, tx, "entered").exists():
        raise ValueError("handoff_authorization_used")
    return terminal


def reserve_spawn(path: Path, grant: LaunchGrant) -> None:
    _create(_receipt(path, grant.transaction, "decision"), b"spawn")


def consume_entry(path: Path, grant: LaunchGrant) -> None:
    _create(_receipt(path, grant.transaction, "entered"), grant.instance.encode("ascii"))


def cancel_unspawned(path: Path, marker: dict[str, Any]) -> None:
    path = _receipt(path, marker["handoff"]["transaction"], "decision")
    try:
        _create(path, b"cancel")
    except FileExistsError:
        if path.read_bytes() != b"cancel":
            raise
