from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import os
import sqlite3
import time

from latka_jazn.core import daemon_handoff
from latka_jazn.config import JaznConfig
from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard
from latka_jazn.core.runtime_daemon_lifecycle_hotfix import install_runtime_daemon_lifecycle_hotfix

install_runtime_daemon_lifecycle_hotfix()
from latka_jazn.core.runtime_daemon import (
    DEFAULT_DAEMON_HOST,
    DEFAULT_DAEMON_PORT,
    DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    DEFAULT_START_TIMEOUT_SECONDS,
    DEFAULT_STOP_TIMEOUT_SECONDS,
    _handoff_start_error,
    previous_daemon_start_error,
    start_daemon,
    status_daemon,
    stop_daemon,
)
from latka_jazn.core.runtime_root import (
    RuntimeWorkspaceBusyError,
    find_start_file,
    resolve_active_runtime_marker_path,
    resolve_active_runtime_root,
    runtime_workspace_transition_lock,
)
from latka_jazn.core.source_provenance import read_source_provenance
from latka_jazn.tools.active_extraction_cache import publish_reload_target as write_active_runtime_marker
from latka_jazn.tools.package_integrity import verify_package_integrity_manifest
from latka_jazn.version import PACKAGE_VERSION_FULL, schema_version

LIFECYCLE_SCHEMA_VERSION = schema_version("runtime_reload_lifecycle", version=PACKAGE_VERSION_FULL)


def _read_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _restore_marker(path: Path, payload: bytes | None) -> dict[str, Any]:
    path = Path(path)
    result: dict[str, Any] = {"ok": False, "path": str(path), "restored": False, "removed": False, "error": None}
    try:
        if payload is None:
            path.unlink(missing_ok=True)
            result.update({"ok": True, "removed": True})
            return result
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.rollback.tmp")
        try:
            with tmp.open("wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
            if os.name == "posix":
                directory = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        result.update({"ok": True, "restored": True})
    except OSError as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def _target_preflight(root: Path) -> dict[str, Any]:
    root = Path(root).expanduser().resolve()
    start_file = find_start_file(root)
    package = verify_package_integrity_manifest(root)
    provenance = read_source_provenance(root, profile="system_smoke").to_dict()
    provenance_ok = provenance.get("status") in {
        "clean_checkout_verified",
        "development_dirty_verified",
        "verified_export_without_git_history",
    }
    ok = bool(start_file and package.get("ok") is True and provenance_ok)
    return {
        "ok": ok,
        "root": str(root),
        "start_file": str(start_file) if start_file else None,
        "package_integrity_verification": package,
        "source_provenance": provenance,
        "source_provenance_verified": provenance_ok,
        "error_code": None if ok else (
            "target_start_file_missing" if start_file is None else
            "target_package_integrity_verification_failed" if package.get("ok") is not True else
            "target_source_provenance_not_verified"
        ),
    }


def _root_matches(value: Any, root: Path) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        return Path(value).expanduser().resolve() == root.resolve()
    except (OSError, RuntimeError, ValueError):
        return False


def _started_runtime_matches(
    root: Path, start: dict[str, Any], status: dict[str, Any],
    *, previous_instance: Any = None,
) -> bool:
    """Bind the live observation to the particular successful spawn."""
    instance = start.get("daemon_instance_id")
    pid = start.get("pid")
    return bool(
        start.get("ok") is True
        and start.get("started") is True
        and start.get("already_running") is not True
        and isinstance(instance, str) and instance
        and instance != previous_instance
        and type(pid) is int and pid > 0
        and status.get("active_state") in {"active_trusted", "active_degraded"}
        and status.get("endpoint_reachable") is True
        and status.get("endpoint_probe_performed") is True
        and status.get("endpoint_root_matches") is True
        and status.get("endpoint_identity_matches") is True
        and status.get("endpoint_instance_matches") is True
        and status.get("endpoint_pid_matches") is True
        and status.get("pid_alive_os_probe") is True
        and status.get("process_identity_confirmed") is True
        and status.get("process_fingerprint_match") is not False
        and status.get("heartbeat_fresh") is True
        and status.get("pid") == pid
        and status.get("daemon_instance_id") == instance
        and status.get("marker_daemon_instance_id") == instance
        and status.get("endpoint_daemon_instance_id") == instance
        and _root_matches(status.get("subject_runtime_root"), root)
        and _root_matches(status.get("endpoint_reported_active_root"), root)
    )


def _target_rollback_evidence(
    target: Path, marker_path: Path, marker_before_start: bytes | None,
    start: dict[str, Any], *, host: str, port: int,
) -> dict[str, Any]:
    """Fail closed unless this invocation provably did not attempt a spawn.

    A terminated direct child alone is insufficient while descendant ownership
    and physical owner-death recovery are still unresolved. Never erase target
    terminal or admission evidence in order to restore the previous marker.
    """
    if _read_bytes(marker_path) != marker_before_start:
        return {"ok": False, "reason": "target_marker_changed"}
    if (
        start.get("ok") is not False or start.get("started") is not False
        or start.get("process_spawn_attempted") is not False
        or any(start.get(key) for key in (
            "pid", "spawned_pid", "endpoint_pid", "daemon_instance_id",
            "existing_pid", "existing_daemon_instance_id", "existing_status",
            "process_cleanup", "pid_file_cleanup",
        ))
    ):
        return {"ok": False, "reason": "target_no_spawn_unverified"}

    return _inactive_target_evidence(target, marker_path, marker_before_start, host=host, port=port)


def _inactive_target_evidence(
    target: Path, marker_path: Path, marker_before_start: bytes | None, *, host: str, port: int,
) -> dict[str, Any]:
    config = JaznConfig(root=target)
    observed = status_daemon(config, host=host, port=port, marker_output=marker_path)
    if (
        observed.get("active_state") != "inactive"
        or observed.get("endpoint_probe_performed") is not True
        or observed.get("endpoint_reachable") is not False
        or observed.get("pid_alive_os_probe") is not False
        or not _root_matches(observed.get("subject_runtime_root"), target)
    ):
        return {"ok": False, "reason": "target_activity_unresolved", "observation": observed}
    marker = json.loads(marker_before_start) if marker_before_start else {}
    if isinstance(marker, dict) and "handoff" in marker:
        error = _handoff_start_error(config, marker_path, marker, host, port, None, rollback=True)
    else:
        error = previous_daemon_start_error(
            config, marker_path=marker_path, host=host, port=port, observation=observed,
        )
    if error:
        return {"ok": False, "reason": error, "observation": observed}
    if _read_bytes(marker_path) != marker_before_start:
        return {"ok": False, "reason": "target_marker_changed_during_probe", "observation": observed}
    return {"ok": True, "reason": "no_spawn_and_no_active_evidence", "observation": observed}


def reload_daemon(
    config: JaznConfig,
    *,
    target_root: Path | None = None,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    marker_output: Path | None = None,
    heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    startup_timeout: float = DEFAULT_START_TIMEOUT_SECONDS,
    stop_timeout: float = DEFAULT_STOP_TIMEOUT_SECONDS,
    restart_same_root: bool = True,
) -> dict[str, Any]:
    """Transactionally restart or hand off the singleton daemon to ``target_root``.

    The marker is switched only after the current instance has been stopped and
    the target root passes structural/integrity/provenance preflight.  If target
    startup fails, the previous marker is restored and the previous runtime is
    restarted when it was active before the transaction.
    """

    operator_root = Path(config.root).expanduser().resolve()
    target = Path(target_root or operator_root).expanduser().resolve()
    marker_path = resolve_active_runtime_marker_path(target, marker_output)
    target_preflight = _target_preflight(target)
    if target_preflight.get("ok") is not True:
        return {
            "schema_version": LIFECYCLE_SCHEMA_VERSION,
            "ok": False,
            "state": "target_preflight_failed",
            "error_code": target_preflight.get("error_code"),
            "target_root": str(target),
            "marker_path": str(marker_path),
            "target_preflight": target_preflight,
        }

    try:
        with (
            runtime_sqlite_write_guard(marker_path, timeout_ms=100),
            runtime_workspace_transition_lock(target, "daemon-reload",
                stale_after_seconds=max(60.0, stop_timeout + startup_timeout + 15.0)),
        ):
            marker_before = _read_bytes(marker_path)
            resolution = resolve_active_runtime_root(operator_root, marker_path=marker_path)
            if resolution.marker_found and not resolution.marker_valid:
                return {
                    "schema_version": LIFECYCLE_SCHEMA_VERSION,
                    "ok": False,
                    "state": "current_marker_untrusted",
                    "error_code": "active_runtime_subject_unresolved",
                    "target_root": str(target),
                    "marker_path": str(marker_path),
                    "active_root_validation_error": resolution.error,
                }
            previous_root = resolution.root if resolution.marker_found and resolution.marker_valid else None
            observation_root = previous_root or operator_root
            before = status_daemon(
                JaznConfig(root=observation_root),
                host=host,
                port=port,
                marker_output=marker_path,
            )
            previous_was_active = before.get("active_state") in {"active_trusted", "active_degraded"}
            if before.get("endpoint_reachable") is True and not previous_was_active:
                return {
                    "schema_version": LIFECYCLE_SCHEMA_VERSION,
                    "ok": False,
                    "state": "current_daemon_identity_untrusted",
                    "error_code": "daemon_identity_not_confirmed",
                    "target_root": str(target),
                    "marker_path": str(marker_path),
                    "before": before,
                }
            if before.get("pid_alive_os_probe") is True and before.get("process_identity_confirmed") is not True and before.get("process_fingerprint_match") is not False:
                return {
                    "schema_version": LIFECYCLE_SCHEMA_VERSION,
                    "ok": False,
                    "state": "current_process_identity_untrusted",
                    "error_code": "daemon_process_identity_not_confirmed",
                    "target_root": str(target),
                    "marker_path": str(marker_path),
                    "before": before,
                }

            pending = before.get("marker") or {}
            binding = pending.get("handoff") if isinstance(pending, dict) else None
            if isinstance(binding, dict) and not previous_was_active and _root_matches(binding.get("source"), target):
                # The operator that issued the grant is gone (we own the marker
                # transaction lock). Only an unreserved launch may be cancelled.
                with runtime_sqlite_write_guard(marker_path.with_name(marker_path.name + ".daemon-owner"), timeout_ms=100):
                    recovery = _inactive_target_evidence(observation_root, marker_path, marker_before,
                                                         host=host, port=port)
                    if recovery.get("ok") is not True:
                        return {"ok": False, "state": "target_start_unresolved", "target_rollback_evidence": recovery}
                    previous = marker_path.with_name(marker_path.name + ".predecessor").read_bytes()
                    daemon_handoff.cancel_unspawned(marker_path, pending)
                    restored = _restore_marker(marker_path, previous)
                    if not restored["ok"]:
                        return {"ok": False, "state": "target_marker_restore_failed", "rollback": restored}
                restarted = start_daemon(JaznConfig(root=target), host=host, port=port,
                    marker_output=marker_path, startup_timeout=startup_timeout, heartbeat_interval=heartbeat_interval)
                after = status_daemon(JaznConfig(root=target), host=host, port=port, marker_output=marker_path)
                recovered = _started_runtime_matches(target, restarted, after,
                                                     previous_instance=binding.get("predecessor_instance"))
                return {"ok": recovered, "state": "unspawned_handoff_recovered" if recovered else "rollback_unverified",
                        "start": restarted, "after": after, "target_rollback_evidence": recovery}
            if not previous_was_active:
                error = previous_daemon_start_error(
                    JaznConfig(root=observation_root), marker_path=marker_path,
                    host=host, port=port, observation=before,
                )
                if error:
                    return {
                        "schema_version": LIFECYCLE_SCHEMA_VERSION, "ok": False,
                        "state": "stop_failed_no_handoff", "error_code": error,
                        "marker_path": str(marker_path), "marker_changed": False, "before": before,
                    }
            same_root = bool(previous_root and previous_root.resolve() == target.resolve())
            if previous_was_active and same_root and not restart_same_root:
                return {
                    "schema_version": LIFECYCLE_SCHEMA_VERSION,
                    "ok": True,
                    "state": "already_active_target",
                    "target_root": str(target),
                    "previous_root": str(previous_root),
                    "marker_path": str(marker_path),
                    "before": before,
                    "after": before,
                    "changed": False,
                }

            stop_result: dict[str, Any] | None = None
            if previous_was_active:
                stop_result = stop_daemon(
                    JaznConfig(root=previous_root or observation_root),
                    host=host,
                    port=port,
                    marker_output=marker_path,
                    timeout=stop_timeout,
                )
                if stop_result.get("ok") is not True:
                    return {
                        "schema_version": LIFECYCLE_SCHEMA_VERSION,
                        "ok": False,
                        "state": "stop_failed_no_handoff",
                        "error_code": stop_result.get("error_code") or "daemon_stop_failed",
                        "target_root": str(target),
                        "previous_root": str(previous_root) if previous_root else None,
                        "marker_path": str(marker_path),
                        "before": before,
                        "stop": stop_result,
                        "marker_changed": False,
                    }

                # Rollback must preserve the terminal evidence produced by stop.
                marker_before = _read_bytes(marker_path)

            marker_clear = {"ok": True, "removed": False}
            if previous_was_active and marker_before is None:
                return {"schema_version": LIFECYCLE_SCHEMA_VERSION, "ok": False,
                        "state": "target_marker_publication_failed", "error_code": "terminal_marker_missing",
                        "stop": stop_result, "marker_path": str(marker_path)}
            terminal = (stop_result or {}).get("after") if previous_was_active else before
            grant = (daemon_handoff.LaunchGrant() if not same_root and
                     (previous_was_active or (terminal or {}).get("stopped_confirmed") is True) else None)
            try:
                if same_root:
                    marker_target = {"path": str(marker_path), "changed": False}
                else:
                    with runtime_sqlite_write_guard(marker_path.with_name(marker_path.name + ".daemon-owner"), timeout_ms=100):
                        marker_target = write_active_runtime_marker(
                            target, marker_output=marker_path, action="runtime_reload_target_prestart",
                            previous_marker=marker_before, grant=grant, observation=terminal,
                            expected_instance=before.get("daemon_instance_id") or "", host=host, port=port,
                        )
            except (OSError, ValueError) as exc:
                # A directory sync can fail after replacement. Preserve both
                # files and return without guessing which state is durable.
                return {"schema_version": LIFECYCLE_SCHEMA_VERSION, "ok": False,
                        "state": "target_marker_publication_failed", "error_code": "active_runtime_marker_transition_failed",
                        "target_root": str(target), "marker_path": str(marker_path), "error": str(exc),
                        "stop": stop_result, "rollback": None}
            target_marker_before_start = _read_bytes(marker_path)
            start_result = start_daemon(
                JaznConfig(root=target),
                host=host,
                port=port,
                marker_output=marker_path,
                heartbeat_interval=heartbeat_interval,
                startup_timeout=startup_timeout,
                handoff_grant=grant,
            )
            if start_result.get("ok") is True:
                after = status_daemon(JaznConfig(root=target), host=host, port=port, marker_output=marker_path)
                success = _started_runtime_matches(
                    target, start_result, after, previous_instance=before.get("daemon_instance_id"),
                )
                if success:
                    return {
                        "schema_version": LIFECYCLE_SCHEMA_VERSION,
                        "ok": True,
                        "state": "reloaded" if same_root else "handoff_committed",
                        "changed": True,
                        "target_root": str(target),
                        "previous_root": str(previous_root) if previous_root else None,
                        "marker_path": str(marker_path),
                        "target_preflight": target_preflight,
                        "before": before,
                        "stop": stop_result,
                        "marker_clear": marker_clear,
                        "marker_target": marker_target,
                        "start": start_result,
                        "after": after,
                        "rollback": None,
                    }

            if (start_result.get("started") is not False or start_result.get("process_spawn_attempted") is not False):
                return {"schema_version": LIFECYCLE_SCHEMA_VERSION, "ok": False,
                        "state": "target_start_unresolved", "error_code": "daemon_stop_unverified",
                        "marker_path": str(marker_path), "start": start_result, "rollback": None,
                        "target_rollback_evidence": {"ok": False, "reason": "target_no_spawn_unverified"}}
            with runtime_sqlite_write_guard(marker_path.with_name(marker_path.name + ".daemon-owner"), timeout_ms=100):
                rollback_evidence = _target_rollback_evidence(
                    target, marker_path, target_marker_before_start, start_result, host=host, port=port,
                )
                if rollback_evidence.get("ok") is not True:
                    return {
                        "schema_version": LIFECYCLE_SCHEMA_VERSION, "ok": False,
                        "state": "target_start_unresolved", "error_code": "daemon_stop_unverified",
                        "marker_path": str(marker_path), "start": start_result, "rollback": None,
                        "target_rollback_evidence": rollback_evidence,
                    }
                if target_marker_before_start:
                    pending_marker = json.loads(target_marker_before_start)
                    if "handoff" in pending_marker:
                        daemon_handoff.cancel_unspawned(marker_path, pending_marker)
                rollback_marker = _restore_marker(marker_path, marker_before)
            rollback_start: dict[str, Any] | None = None
            rollback_after: dict[str, Any] | None = None
            if previous_was_active and previous_root is not None and rollback_marker.get("ok") is True:
                rollback_start = start_daemon(
                    JaznConfig(root=previous_root),
                    host=host,
                    port=port,
                    marker_output=marker_path,
                    heartbeat_interval=heartbeat_interval,
                    startup_timeout=startup_timeout,
                )
                rollback_after = status_daemon(
                    JaznConfig(root=previous_root),
                    host=host,
                    port=port,
                    marker_output=marker_path,
                )
            rollback_ok = bool(
                rollback_marker.get("ok") is True
                and (
                    not previous_was_active
                    or (
                        isinstance(rollback_start, dict)
                        and rollback_start.get("ok") is True
                        and isinstance(rollback_after, dict)
                        and previous_root is not None
                        and _started_runtime_matches(
                            previous_root, rollback_start, rollback_after,
                            previous_instance=before.get("daemon_instance_id"),
                        )
                    )
                )
            )
            return {
                "schema_version": LIFECYCLE_SCHEMA_VERSION,
                "ok": False,
                "state": "target_start_failed_rolled_back" if rollback_ok else "target_start_failed_rollback_failed",
                "error_code": "target_daemon_start_failed",
                "target_root": str(target),
                "previous_root": str(previous_root) if previous_root else None,
                "marker_path": str(marker_path),
                "target_preflight": target_preflight,
                "before": before,
                "stop": stop_result,
                "marker_clear": marker_clear,
                "marker_target": marker_target,
                "start": start_result,
                "target_rollback_evidence": rollback_evidence,
                "rollback": {
                    "ok": rollback_ok,
                    "marker": rollback_marker,
                    "start_previous": rollback_start,
                    "after": rollback_after,
                },
            }
    except (OSError, ValueError) as exc:
        return {"schema_version": LIFECYCLE_SCHEMA_VERSION, "ok": False, "state": "handoff_evidence_unresolved",
                "error_code": "handoff_evidence_unverified", "error": str(exc), "marker_path": str(marker_path)}
    except (RuntimeWorkspaceBusyError, sqlite3.OperationalError) as exc:
        return {
            "schema_version": LIFECYCLE_SCHEMA_VERSION,
            "ok": False,
            "state": "lifecycle_busy",
            "error_code": "runtime_lifecycle_busy",
            "error": str(exc),
            "target_root": str(target),
            "marker_path": str(marker_path),
        }


def restart_daemon(
    config: JaznConfig,
    **kwargs: Any,
) -> dict[str, Any]:
    return reload_daemon(config, target_root=Path(config.root), restart_same_root=True, **kwargs)


def wait_for_runtime_root(
    config: JaznConfig,
    target_root: Path,
    *,
    timeout: float = 10.0,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
) -> dict[str, Any]:
    """Small monotonic helper used by integration tests/operator diagnostics."""

    deadline = time.monotonic() + max(0.0, float(timeout))
    last = status_daemon(config, host=host, port=port)
    while time.monotonic() < deadline:
        last = status_daemon(config, host=host, port=port)
        if last.get("active_state") in {"active_trusted", "active_degraded"} and Path(str(last.get("active_root"))).resolve() == Path(target_root).resolve():
            return last
        time.sleep(0.1)
    return last
