from __future__ import annotations

from latka_jazn.core import daemon_handoff
from latka_jazn.dependencies.process_handoff import managed_python_command
from latka_jazn.core.daemon_process_control import pid_is_alive
from latka_jazn.core.daemon_status_sanitizer import (
    sanitize_status_payload, sanitized_daemon_status, STATUS_TEXT_REPLACEMENTS,
)

from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterator
import hashlib
import json
import os
import queue
import re
import secrets
import signal
import sqlite3
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from latka_jazn.config import JaznConfig
from latka_jazn.core.admission_owner_context import (
    ADMISSION_OWNER_HEADER, admission_session_id, current_admission_owner, is_admission_owner_endpoint,
    public_private_context_authorized,
)
from latka_jazn.core.runtime_root import (
    RuntimeWorkspaceBusyError,
    active_runtime_marker_path,
    find_start_file,
    runtime_memory_transition_lock,
    resolve_active_runtime_marker_path,
    resolve_active_runtime_root,
    workspace_runtime_path,
)
from latka_jazn.core.rest_cycle_controller import RestCycleController
from latka_jazn.core.background_execution_authority import BackgroundAuthorityIssuer
from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
from latka_jazn.memory.memory_sync_controller import MemorySyncController
from latka_jazn.core.clock import (
    resolve_timezone,
    TRUSTED_HOST_TIME_ISO_ENV_NAMES,
    TRUSTED_HOST_TIME_MAX_AGE_ENV_NAMES,
    TRUSTED_HOST_TIME_MONOTONIC_ANCHOR_ENV_NAMES,
    TRUSTED_HOST_TIME_SOURCE_ENV_NAMES,
    WarsawClock,
)
from latka_jazn.core.runtime_session import JaznRuntimeSession
from latka_jazn.core.conversation_channel import (
    canonical_chat_command,
    model_channel_public_metadata,
    normalize_model_channel_config,
)
from latka_jazn.core.turn_timeout import (
    HardIsolatedRuntimeSessionWorker,
    RuntimeSessionWorker,
    RuntimeTurnTimeoutError,
    RuntimeWorkerProcessError,
    runtime_turn_timeout_for_text,
)
from latka_jazn.core.turn_execution import TurnExecutionContext
from latka_jazn.core.daemon_execution_authority import (
    DaemonExecutionAuthority, EXECUTION_FENCE_TIMEOUT_MS, admission_identity_witness,
)
from latka_jazn.core.runtime_truth_gate import daemon_active_state, time_trust_state
from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard, sqlite_error_diagnostics
from latka_jazn.memory.runtime_write_access_contract import build_runtime_write_access_status
from latka_jazn.tools.active_extraction_cache import (
    build_active_runtime_status,
    write_active_runtime_marker,
)
from latka_jazn.tools.package_integrity import verify_package_integrity_manifest
from latka_jazn.core.process_identity import (
    PROCESS_FINGERPRINT_SCHEMA_VERSION,
    process_fingerprint,
    process_fingerprint_matches,
)
from latka_jazn.core.source_provenance import read_source_provenance
from latka_jazn.core.version_source import read_runtime_version_from_version_py
from latka_jazn.version import PACKAGE_VERSION, PACKAGE_VERSION_FULL, schema_version

_daemon_session_startup_context: ContextVar[TurnExecutionContext | None] = ContextVar(
    "jazn_daemon_session_startup_context", default=None,
)

DEFAULT_DAEMON_HOST = "127.0.0.1"
DEFAULT_DAEMON_PORT = 8787
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 30.0
# A Windows cold-start does protected manifest checks, creates runtime-write
# state and imports the Qt-capable runtime before HTTP can bind. The previous
# 12s cap killed a healthy fresh daemon on hosted Windows runners before
# endpoint_bound. Keep a finite limit and require verified /live identity.
DEFAULT_START_TIMEOUT_SECONDS = 45.0 if os.name == "nt" else 12.0
DEFAULT_STOP_TIMEOUT_SECONDS = 5.0
DEFAULT_PROCESS_TERMINATION_GRACE_SECONDS = 1.5
_NATIVE_DAEMON_LIFECYCLE_IDENTITY_V2 = True
DEFAULT_HTTP_TIMEOUT_SECONDS = 2.0
DEFAULT_STATUS_HTTP_TIMEOUT_SECONDS = 3.0
DEFAULT_LITE_STATUS_HTTP_TIMEOUT_SECONDS = 0.75
DEFAULT_DAEMON_CHAT_TIMEOUT_SECONDS = 180.0
DEFAULT_DAEMON_CHAT_CLI_WAIT_BUDGET_SECONDS = 30.0
DEFAULT_DAEMON_CHAT_INLINE_WAIT_SECONDS = 0.5
DEFAULT_DAEMON_CHAT_POLL_INTERVAL_SECONDS = 0.25
DEFAULT_DAEMON_CHAT_JOB_TTL_SECONDS = 3600.0
DEFAULT_DAEMON_CHAT_QUEUE_SIZE = 64
DEFAULT_DAEMON_CHAT_WATCHDOG_INTERVAL_SECONDS = 0.25
DEFAULT_DAEMON_HOST_FINALIZATION_GATE_SECONDS = 8.0
DEFAULT_HEARTBEAT_FRESH_MULTIPLIER = 3.0
DAEMON_CONSOLE_ENV = "JAZN_DAEMON_CONSOLE"
DAEMON_CONSOLE_HIDDEN = "hidden"
DAEMON_CONSOLE_VISIBLE = "visible"
DAEMON_CONSOLE_MODES = {DAEMON_CONSOLE_HIDDEN, DAEMON_CONSOLE_VISIBLE}
DEFAULT_TIMESTAMP_BACKGROUND_REFRESH_MIN_SECONDS = 20.0
DEFAULT_TIMESTAMP_BACKGROUND_REFRESH_TIMEOUT_SECONDS = 0.35
DEFAULT_DAEMON_TRUSTED_TIME_HOLD_SECONDS = 120.0
DAEMON_MAX_BODY_BYTES = 1_000_000
DEFAULT_DAEMON_MAX_SESSIONS = 32
DEFAULT_DAEMON_SESSION_IDLE_TTL_SECONDS = 3600.0
DEFAULT_WORKER_PROCESS_CANCEL_GRACE_SECONDS = 0.5
DEFAULT_WORKER_PROCESS_STARTUP_TIMEOUT_SECONDS = 30.0
DAEMON_AUTH_HEADER = "X-JAZN-Daemon-Token"
DAEMON_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
DAEMON_SCHEMA_VERSION = schema_version("persistent_daemon_runtime", version=PACKAGE_VERSION_FULL)
DAEMON_MARKER_STATUS_ACTIVE = "active_daemon_runtime"
DAEMON_MARKER_STATUS_STOPPED = "stopped_daemon_runtime"
_DAEMON_MARKER_WRITE_LOCK = threading.Lock()
LOOPBACK_CLIENTS = {"127.0.0.1", "::1", "localhost"}
DAEMON_CHAT_JOB_TERMINAL_STATES = {
    "completed",
    "failed",
    "execution_timeout",
    "cancelled",
    "recovered_after_restart",
    "host_finalization_expired",
    "host_finalization_rejected",
}
DAEMON_CHAT_JOB_HOST_PENDING_STATE = "awaiting_host_finalization"
DAEMON_CHAT_JOB_HOST_WAIT_STATE = "waiting_for_host_finalization"

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def daemon_default_marker_path(root: Path) -> Path:
    return active_runtime_marker_path(root)


def daemon_pid_path(root: Path) -> Path:
    return workspace_runtime_path(Path(root)) / "jazn_daemon.pid"



def _runtime_versions(
    root: Path,
    fallback: str = PACKAGE_VERSION_FULL,
) -> tuple[str, str]:
    full = str(
        read_runtime_version_from_version_py(
            Path(root),
            fallback=fallback,
        )
        or fallback
    ).strip()
    base = full.split("-", 1)[0].lstrip("v")
    return base, full


def _cleanup_owned_pid_file(
    root: Path,
    expected_pid: int | None,
) -> dict[str, Any]:
    path = daemon_pid_path(root)
    result: dict[str, Any] = {
        "path": str(path),
        "removed": False,
        "owned": False,
        "error": None,
    }
    if not expected_pid:
        return result
    try:
        recorded = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return result
    except OSError as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result
    result["owned"] = recorded == str(int(expected_pid))
    if result["owned"]:
        try:
            path.unlink(missing_ok=True)
            result["removed"] = True
        except OSError as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def _terminate_spawned_process(
    proc: subprocess.Popen[Any],
    grace_seconds: float = DEFAULT_PROCESS_TERMINATION_GRACE_SECONDS,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "attempted": False,
        "terminated": False,
        "killed": False,
        "returncode": proc.poll(),
        "error": None,
    }
    if proc.poll() is not None:
        result.update(
            {
                "terminated": True,
                "returncode": proc.returncode,
            }
        )
        return result
    result["attempted"] = True
    try:
        proc.terminate()
        try:
            proc.wait(timeout=max(0.05, float(grace_seconds)))
            result["terminated"] = True
        except subprocess.TimeoutExpired:
            proc.kill()
            result["killed"] = True
            proc.wait(timeout=max(0.05, float(grace_seconds)))
            result["terminated"] = True
        result["returncode"] = proc.returncode
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["returncode"] = proc.poll()
    return result


def daemon_auth_token_path(root: Path) -> Path:
    return workspace_runtime_path(Path(root)) / "daemon" / "capability.token"


def _write_private_token(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(token + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def read_daemon_auth_token(root: Path) -> str | None:
    path = daemon_auth_token_path(root)
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return token or None


def normalize_daemon_session_id(value: str | None) -> str | None:
    candidate = str(value or "").strip()
    if not candidate:
        return None
    if not DAEMON_SESSION_ID_RE.fullmatch(candidate):
        raise ValueError("session_id_contains_unsafe_characters_or_invalid_length")
    return candidate

def daemon_log_dir(root: Path) -> Path:
    return workspace_runtime_path(Path(root)) / "daemon"


def daemon_process_event_path(root: Path) -> Path:
    return daemon_log_dir(root) / "process_events.jsonl"


_DAEMON_PROCESS_EVENT_LOCK = threading.RLock()


def resolve_daemon_console_mode(
    value: str | None = None,
    *,
    env: dict[str, str] | os._Environ[str] | None = None,
) -> str:
    source = os.environ if env is None else env
    raw = str(value or source.get(DAEMON_CONSOLE_ENV, "") or DAEMON_CONSOLE_HIDDEN).strip().lower()
    return raw if raw in DAEMON_CONSOLE_MODES else DAEMON_CONSOLE_HIDDEN


def windows_daemon_creationflags(console_mode: str, *, subprocess_module: Any = subprocess) -> int:
    """Return a non-flashing hidden mode or one explicit persistent console.

    CREATE_NO_WINDOW is intentionally not combined with DETACHED_PROCESS because
    Win32 documents that CREATE_NO_WINDOW is ignored with DETACHED_PROCESS.
    """
    mode = resolve_daemon_console_mode(console_mode, env={})
    process_group = int(getattr(subprocess_module, "CREATE_NEW_PROCESS_GROUP", 0))
    if mode == DAEMON_CONSOLE_VISIBLE:
        return process_group | int(getattr(subprocess_module, "CREATE_NEW_CONSOLE", 0))
    return process_group | int(getattr(subprocess_module, "CREATE_NO_WINDOW", 0))


def append_daemon_process_event(root: Path, event: str, **details: Any) -> Path:
    path = daemon_process_event_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "timestamp_utc": utc_now_iso(),
        "event": str(event),
        "launcher_pid": os.getpid(),
        **details,
    }
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str) + "\n"
    try:
        with _DAEMON_PROCESS_EVENT_LOCK:
            with path.open("a", encoding="utf-8", newline="") as handle:
                handle.write(line)
                handle.flush()
    except OSError:
        # Audyt procesu jest diagnostyczny: błąd logu nie może powodować
        # restartów ani blokować startu właściwego daemona.
        pass
    return path


def _emit_visible_daemon_event(event: str, **details: Any) -> None:
    if resolve_daemon_console_mode() != DAEMON_CONSOLE_VISIBLE:
        return
    payload = {"timestamp_utc": utc_now_iso(), "event": event, "pid": os.getpid(), **details}
    print("[jazn_daemon] " + json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str), flush=True)


def daemon_url(host: str = DEFAULT_DAEMON_HOST, port: int = DEFAULT_DAEMON_PORT, path: str = "/status") -> str:
    return f"http://{host}:{int(port)}{path}"


def read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


_JSON_ATOMIC_WRITE_LOCK = threading.RLock()


def _sync_json_parent_directory(path: Path) -> None:
    # POSIX rename visibility alone does not persist the directory entry.
    # Python has no portable equivalent for flushing a directory on Windows.
    if os.name == "posix":
        fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write_json_atomic(path: Path, payload: dict[str, Any], *, durable: bool = False) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # The durable ledger contains opaque identifiers and lineage.
    serialized = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    tmp = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp"
    )
    try:
        with _JSON_ATOMIC_WRITE_LOCK:
            if durable:
                with tmp.open("w", encoding="utf-8") as handle:
                    handle.write(serialized)
                    handle.flush()
                    os.fsync(handle.fileno())
            else:
                tmp.write_text(serialized, encoding="utf-8")
            last_error: PermissionError | None = None
            for attempt in range(6):
                try:
                    os.replace(tmp, path)
                    break
                except PermissionError as exc:
                    last_error = exc
                    if attempt == 5:
                        raise
                    time.sleep(0.02 * (attempt + 1))
            else:
                if last_error is not None:
                    raise last_error
            if durable:
                # A failure here is an ambiguous publication, never an ACK.
                # Do not retry the rename: its source may already be gone.
                _sync_json_parent_directory(path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _env_bool_value(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "tak", "on"}


def _env_float_value(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _env_int_value(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _first_env_value(names: tuple[str, ...]) -> tuple[str | None, str | None]:
    for name in names:
        value = str(os.environ.get(name, "")).strip()
        if value:
            return value, name
    return None, None


def trusted_host_time_env_available() -> bool:
    """True only when a host/loader supplied an explicit trusted timestamp."""
    value, _name = _first_env_value(TRUSTED_HOST_TIME_ISO_ENV_NAMES)
    return bool(value)


def apply_daemon_trusted_time_env(
    *,
    trusted_time_iso: str | None = None,
    source: str | None = None,
    max_age_seconds: int | None = None,
) -> dict[str, Any]:
    """Inject a host-provided trusted timestamp for this process and daemon children.

    ChatGPT-hosted runs cannot rely on Python network access from the sandbox.
    The loader can pass its trusted current timestamp into the runtime with
    --trusted-time-iso, JAZN_TRUSTED_TIME_ISO, or one of the explicit host
    aliases such as CHATGPT_HOST_TIME_ISO / OPENAI_HOST_TIME_ISO.  This helper
    only records supplied host data; it never invents trusted time from the
    local system clock.
    """
    changed: list[str] = []
    alias_used: str | None = None
    explicit_iso_supplied = bool(str(trusted_time_iso or "").strip())
    supplied_iso = str(trusted_time_iso or "").strip()
    if not supplied_iso:
        supplied_iso, alias_used = _first_env_value(TRUSTED_HOST_TIME_ISO_ENV_NAMES)
        supplied_iso = str(supplied_iso or "").strip()
    if supplied_iso:
        os.environ["JAZN_TRUSTED_TIME_ISO"] = supplied_iso
        changed.append("JAZN_TRUSTED_TIME_ISO")
        if alias_used and alias_used != "JAZN_TRUSTED_TIME_ISO":
            changed.append(f"canonicalized:{alias_used}->JAZN_TRUSTED_TIME_ISO")

        anchor_name = TRUSTED_HOST_TIME_MONOTONIC_ANCHOR_ENV_NAMES[0]
        anchor_present = bool(str(os.environ.get(anchor_name, "")).strip())
        if explicit_iso_supplied or alias_used or not anchor_present:
            os.environ[anchor_name] = str(time.monotonic_ns())
            changed.append(anchor_name)

    supplied_source = str(source or "").strip()
    if not supplied_source:
        supplied_source, source_alias = _first_env_value(TRUSTED_HOST_TIME_SOURCE_ENV_NAMES)
        supplied_source = str(supplied_source or "").strip()
        if source_alias and source_alias != "JAZN_TRUSTED_TIME_SOURCE":
            changed.append(f"canonicalized:{source_alias}->JAZN_TRUSTED_TIME_SOURCE")
    if not supplied_source and alias_used and alias_used != "JAZN_TRUSTED_TIME_ISO":
        supplied_source = f"{alias_used.lower()}_alias"
    if supplied_source:
        os.environ["JAZN_TRUSTED_TIME_SOURCE"] = supplied_source
        changed.append("JAZN_TRUSTED_TIME_SOURCE")

    supplied_max_age = max_age_seconds
    max_age_alias: str | None = None
    if supplied_max_age is None:
        raw_max_age, max_age_alias = _first_env_value(TRUSTED_HOST_TIME_MAX_AGE_ENV_NAMES)
        if raw_max_age:
            try:
                supplied_max_age = int(raw_max_age)
            except (TypeError, ValueError):
                supplied_max_age = None
    if supplied_max_age is not None and int(supplied_max_age) > 0:
        os.environ["JAZN_TRUSTED_TIME_MAX_AGE_SECONDS"] = str(int(supplied_max_age))
        changed.append("JAZN_TRUSTED_TIME_MAX_AGE_SECONDS")
        if max_age_alias and max_age_alias != "JAZN_TRUSTED_TIME_MAX_AGE_SECONDS":
            changed.append(f"canonicalized:{max_age_alias}->JAZN_TRUSTED_TIME_MAX_AGE_SECONDS")

    canonical_present = bool(os.environ.get("JAZN_TRUSTED_TIME_ISO", "").strip())
    return {
        "trusted_time_env_present": canonical_present,
        "trusted_time_env_alias_used": alias_used,
        "trusted_time_source": os.environ.get("JAZN_TRUSTED_TIME_SOURCE", "chatgpt_loader_time"),
        "trusted_time_max_age_seconds": _env_int_value("JAZN_TRUSTED_TIME_MAX_AGE_SECONDS", 120),
        "trusted_time_monotonic_anchor_present": bool(
            str(os.environ.get(TRUSTED_HOST_TIME_MONOTONIC_ANCHOR_ENV_NAMES[0], "")).strip()
        ),
        "changed_env": changed,
        "truth_boundary": "Trusted time is accepted only when explicitly injected by the host/loader or supplied through the environment; the daemon must not silently promote local fallback time to trusted.",
    }


def daemon_timestamp_contract(
    config: JaznConfig,
    *,
    network_first: bool | None = None,
    timeout_seconds: float | None = None,
    reason: str = "direct",
) -> dict[str, Any]:
    # /status nadal musi być szybki, ale nie może z definicji fałszować stanu
    # czasu. Jeśli daemon może pobrać zaufany czas sieciowy albo dostał świeży
    # czas wstrzyknięty przez loader, marker ma prawo przejść w active_trusted.
    # Gdy sieć zawiedzie, wracamy do jawnego active_degraded.
    clock = WarsawClock(config.timezone)
    network_allowed = bool(getattr(config, "allow_network", True)) and _env_bool_value("JAZN_DAEMON_STATUS_NETWORK_TIME", True)
    if network_first is None:
        network_first = network_allowed and bool(getattr(config, "network_time_first", True))
    else:
        network_first = bool(network_first) and network_allowed
    if timeout_seconds is None:
        timeout_seconds = _env_float_value("JAZN_DAEMON_STATUS_NETWORK_TIME_TIMEOUT", 0.8)
    sample = clock.now(
        network_first=network_first,
        allow_fallback=True,
        timeout_seconds=float(timeout_seconds),
    )
    contract = clock.sample_contract(sample)
    contract["daemon_status_network_time_checked"] = bool(network_first)
    contract["daemon_status_network_time_allowed"] = network_allowed
    contract["daemon_status_network_time_timeout_seconds"] = float(timeout_seconds)
    contract["daemon_status_refresh_reason"] = reason
    contract["time_trust_state"] = time_trust_state(
        timestamp_trusted=bool(contract.get("trusted")),
        timestamp_source=contract.get("source"),
        time_error=contract.get("error"),
    )
    contract["does_not_block_startup"] = True
    contract["runtime_startup_blocking"] = False
    if contract.get("trusted") is True:
        if str(contract.get("timestamp_source") or "") == "host_injected":
            contract["daemon_status_time_mode"] = "trusted_host_time_confirmed_network_unavailable"
        else:
            contract["daemon_status_time_mode"] = "trusted_time_confirmed"
        contract["error"] = None
    else:
        contract["daemon_status_time_mode"] = "local_machine_unverified_nonblocking"
        contract["error"] = contract.get("error") or "trusted network or injected time unavailable; using explicit local machine fallback without blocking runtime startup"
    return contract


def _project_retained_trusted_time(
    previous: dict[str, Any],
    *,
    elapsed_seconds: float,
    reason: str,
    hold_seconds: float,
) -> dict[str, Any] | None:
    """Advance a recently trusted sample by monotonic elapsed time.

    This never promotes local fallback time. It only preserves a sample that was
    already trusted and labels the retention explicitly. Once the hold TTL ends,
    callers must return to degraded local time.
    """
    if previous.get("trusted") is not True:
        return None
    raw = str(previous.get("sample_iso") or previous.get("local_iso") or "").strip()
    if not raw or elapsed_seconds < 0 or elapsed_seconds > hold_seconds:
        return None
    try:
        base = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if base.tzinfo is None:
            return None
        timezone_key = str(previous.get("timezone") or previous.get("timezone_key") or "Europe/Warsaw")
        local = (base + timedelta(seconds=elapsed_seconds)).astimezone(resolve_timezone(timezone_key))
    except Exception:
        return None
    header = f"🕒 {local:%Y-%m-%d %H:%M:%S}"
    retained = dict(previous)
    retained.update({
        "sample_iso": local.isoformat(),
        "local_iso": local.isoformat(),
        "utc_iso": local.astimezone(timezone.utc).isoformat(),
        "human_time_header": header,
        "timestamp_header": header,
        "timezone": timezone_key,
        "timezone_key": timezone_key,
        "source": "trusted_time_retention",
        "timestamp_source": "runtime_projected_trusted_time",
        "timestamp_source_detail": str(previous.get("source") or previous.get("timestamp_source_detail") or "trusted_sample"),
        "trusted": True,
        "timestamp_trusted": True,
        "timestamp_freshness_ok": True,
        "timestamp_freshness_seconds": 0,
        "trusted_source_age_seconds": round(float(elapsed_seconds), 3),
        "trusted_time_hold_seconds": float(hold_seconds),
        "trusted_time_retained": True,
        "daemon_status_refresh_reason": reason,
        "daemon_status_time_mode": "trusted_time_retained_with_monotonic_projection",
        "time_trust_state": "trusted_time_retained",
        "error": None,
        "degradation_reason": None,
    })
    return retained


def extract_daemon_user_text(payload: dict[str, Any] | str) -> tuple[str, str]:
    if isinstance(payload, str):
        return payload.strip(), "plain_text"
    if not isinstance(payload, dict):
        return "", "invalid_payload"
    for field_name in ("message", "text", "user_text", "content", "prompt"):
        value = payload.get(field_name)
        if value is not None and str(value).strip():
            return str(value).strip(), f"json.{field_name}"
    messages = payload.get("messages")
    if isinstance(messages, list):
        fallback = ""
        for item in messages:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if isinstance(content, list):
                parts: list[str] = []
                for part in content:
                    if isinstance(part, dict) and part.get("text") is not None:
                        parts.append(str(part.get("text")))
                    elif part is not None:
                        parts.append(str(part))
                text = "".join(parts).strip()
            else:
                text = str(content or "").strip()
            if not text:
                continue
            fallback = text
            if str(item.get("role") or "").lower() == "user":
                return text, "json.messages[user].content"
        if fallback:
            return fallback, "json.messages[].content"
    return "", "missing_message"


def _parse_iso_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:
        return None


def _age_seconds(value: str | None, *, now: datetime | None = None) -> float | None:
    parsed = _parse_iso_utc(value)
    if parsed is None:
        return None
    now = now or datetime.now(timezone.utc)
    return max(0.0, (now - parsed).total_seconds())


def _heartbeat_fresh(marker: dict[str, Any] | None) -> tuple[bool, float | None, float]:
    if not isinstance(marker, dict):
        return False, None, DEFAULT_HEARTBEAT_INTERVAL_SECONDS * DEFAULT_HEARTBEAT_FRESH_MULTIPLIER
    interval = marker.get("heartbeat_interval_seconds") or (marker.get("runtime_daemon") or {}).get("heartbeat_interval_seconds") or DEFAULT_HEARTBEAT_INTERVAL_SECONDS
    try:
        interval_f = max(1.0, float(interval))
    except (TypeError, ValueError):
        interval_f = DEFAULT_HEARTBEAT_INTERVAL_SECONDS
    threshold = max(interval_f * DEFAULT_HEARTBEAT_FRESH_MULTIPLIER, interval_f + 10.0)
    age = _age_seconds(marker.get("last_heartbeat_at_utc") or (marker.get("runtime_daemon") or {}).get("last_heartbeat_at_utc"))
    return bool(age is not None and age <= threshold), age, threshold


@dataclass(slots=True)
class DaemonRuntimeState:
    root: str
    host: str = DEFAULT_DAEMON_HOST
    port: int = DEFAULT_DAEMON_PORT
    pid: int = field(default_factory=os.getpid)
    started_at_utc: str = field(default_factory=utc_now_iso)
    last_heartbeat_at_utc: str = field(default_factory=utc_now_iso)
    request_count: int = 0
    turn_count: int = 0
    sessions: int = 0
    status: str = DAEMON_MARKER_STATUS_ACTIVE
    last_request_at_utc: str | None = None
    last_status_latency_ms: int | None = None
    response_write_error_count: int = 0
    last_response_write_error: str | None = None
    last_response_write_failure: dict[str, Any] | None = None
    timestamp_refresh_count: int = 0
    timestamp_refresh_in_progress: bool = False
    last_timestamp_refresh_at_utc: str | None = None
    chat_job_submitted_count: int = 0
    chat_job_completed_count: int = 0
    chat_job_failed_count: int = 0
    chat_job_execution_timeout_count: int = 0
    chat_job_cancelled_count: int = 0
    chat_job_recovered_count: int = 0
    chat_job_host_finalization_expired_count: int = 0
    chat_job_host_finalization_rejected_count: int = 0
    chat_job_host_finalization_replay_rejected_count: int = 0
    chat_job_host_finalization_hash_rejected_count: int = 0
    chat_job_host_finalization_gate_wait_count: int = 0
    chat_job_host_finalization_gate_released_count: int = 0
    chat_job_host_finalization_gate_failed_count: int = 0
    chat_job_host_finalization_gate_timeout_count: int = 0
    chat_job_host_finalization_gate_abandoned_count: int = 0
    chat_job_pending_count: int = 0
    chat_job_queued_count: int = 0
    chat_job_running_count: int = 0
    last_chat_job_id: str | None = None
    heartbeat_failure_count: int = 0
    last_heartbeat_error: str | None = None
    last_successful_heartbeat_at_utc: str | None = None
    recovery_persist_failure_count: int = 0
    last_recovery_persist_error: str | None = None
    marker_write_failure_count: int = 0
    last_marker_write_error: str | None = None
    auth_failure_count: int = 0
    session_limit_rejection_count: int = 0

    def touch(self) -> None:
        self.last_heartbeat_at_utc = utc_now_iso()

    def note_request(self, *, latency_ms: int | None = None) -> None:
        self.request_count += 1
        self.last_request_at_utc = utc_now_iso()
        if latency_ms is not None:
            self.last_status_latency_ms = int(latency_ms)

    def uptime_seconds(self) -> float | None:
        started = _parse_iso_utc(self.started_at_utc)
        if started is None:
            return None
        return max(0.0, (datetime.now(timezone.utc) - started).total_seconds())

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["uptime_seconds"] = self.uptime_seconds()
        payload.update({
            "submitted_total": self.chat_job_submitted_count,
            "accepted_total": self.chat_job_submitted_count,
            "completed_total": self.chat_job_completed_count,
            "failed_non_timeout_total": self.chat_job_failed_count,
            "execution_timeout_total": self.chat_job_execution_timeout_count,
            "cancelled_total": self.chat_job_cancelled_count,
            "recovered_total": self.chat_job_recovered_count,
            "host_finalization_expired_total": self.chat_job_host_finalization_expired_count,
            "host_finalization_rejected_total": self.chat_job_host_finalization_rejected_count,
            "host_finalization_replay_rejected_total": self.chat_job_host_finalization_replay_rejected_count,
            "host_finalization_hash_rejected_total": self.chat_job_host_finalization_hash_rejected_count,
            "host_finalization_gate_wait_total": self.chat_job_host_finalization_gate_wait_count,
            "host_finalization_gate_released_total": self.chat_job_host_finalization_gate_released_count,
            "host_finalization_gate_failed_total": self.chat_job_host_finalization_gate_failed_count,
            "host_finalization_gate_timeout_total": self.chat_job_host_finalization_gate_timeout_count,
            "host_finalization_gate_abandoned_total": self.chat_job_host_finalization_gate_abandoned_count,
            "terminal_failure_total": (
                self.chat_job_failed_count
                + self.chat_job_execution_timeout_count
                + self.chat_job_cancelled_count
                + self.chat_job_recovered_count
                + self.chat_job_host_finalization_expired_count
                + self.chat_job_host_finalization_rejected_count
            ),
            "pending_current": self.chat_job_pending_count,
            "queued_current": self.chat_job_queued_count,
            "running_current": self.chat_job_running_count,
        })
        return payload


@dataclass(slots=True)
class DaemonChatJob:
    request_id: str
    user_text: str
    input_field: str
    session_id: str | None
    no_carryover: bool
    client: str
    command: str = "--chat"
    model_channel_config: dict[str, Any] = field(default_factory=dict)
    reset_session: bool = False
    request_fingerprint: str | None = None
    admission_owner_sha256: str | None = None
    user_text_sha256: str | None = None
    created_at_utc: str = field(default_factory=utc_now_iso)
    started_at_utc: str | None = None
    completed_at_utc: str | None = None
    status: str = "queued"
    result: dict[str, Any] | None = None
    error: str | None = None
    last_heartbeat_at_utc: str | None = None
    execution_timeout_seconds: float | None = None
    timeout_profile: str = "default"
    recovery_disposition: str | None = None
    worker_generation: int | None = None
    execution_daemon_instance_id: str | None = None
    watchdog_terminalized: bool = False
    execution_phase: str = "queued"
    turn_metrics: dict[str, float] = field(default_factory=dict)
    pickup_timings_ms: dict[str, float] = field(default_factory=dict)
    execution_settlement_pending: bool = False
    host_settlement_unverified: bool = False
    host_ack_recovered: bool = False
    revocation_repair_attempted: bool = False
    phase_result_ready_at_utc: str | None = None
    host_turn_id: str | None = None
    host_trace_id: str | None = None
    host_request_contract_hash: str | None = None
    host_request_expires_at_utc: str | None = None
    host_finalization_reason: str | None = None
    accepted_finalization_at_utc: str | None = None
    last_host_attempt_at_utc: str | None = None
    host_finalization_attempt_count: int = 0
    previous_request_id: str | None = None
    previous_runtime_turn_id: str | None = None
    previous_trace_id: str | None = None
    host_finalization_gate_state: str = "not_required"
    host_finalization_gate_wait_started_at_utc: str | None = None
    host_finalization_gate_settled_at_utc: str | None = None
    host_finalization_gate_wait_seconds: float = 0.0
    host_finalization_error_code: str | None = None
    host_projection_recovery_status: str = "not_reverified"
    turn_context: TurnExecutionContext | None = field(default=None, repr=False)
    active_session_worker: RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker | None = field(default=None, repr=False)
    done_event: threading.Event = field(default_factory=threading.Event, repr=False)

    def __post_init__(self) -> None:
        self.command = canonical_chat_command(self.command)
        self.model_channel_config = normalize_model_channel_config(
            self.model_channel_config
        )
        if not str(self.user_text_sha256 or "").strip() and self.user_text:
            self.user_text_sha256 = hashlib.sha256(self.user_text.encode("utf-8")).hexdigest()

    def admits_host_channel(self) -> bool:
        return self.command == "--chat-gpt" or (
            self.command == "--chat" and self.client in {"chatgpt_daemon_bridge", "secure_mcp_gateway"}
        )

    def terminal(self) -> bool:
        return self.status in DAEMON_CHAT_JOB_TERMINAL_STATES

    def phase_result_ready(self) -> bool:
        return bool(
            self.status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
            and not self.execution_settlement_pending
            and not self.host_settlement_unverified
            and isinstance(self.result, dict)
            and self.phase_result_ready_at_utc
        )

    def snapshot(self, *, include_result: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": DAEMON_SCHEMA_VERSION,
            "ok": bool(
                isinstance(self.result, dict)
                and self.result.get("ok", True)
                and (self.status == "completed" or self.phase_result_ready())
            ),
            "accepted": True,
            "request_id": self.request_id,
            "job_status": self.status,
            "done": self.terminal(),
            "phase_result_ready": self.phase_result_ready(),
            "awaiting_host_finalization": self.status == DAEMON_CHAT_JOB_HOST_PENDING_STATE,
            "created_at_utc": self.created_at_utc,
            "started_at_utc": self.started_at_utc,
            "completed_at_utc": self.completed_at_utc,
            "session_id": self.session_id,
            "client": self.client,
            "command": self.command,
            "model_channel": model_channel_public_metadata(self.model_channel_config),
            "reset_session": bool(self.reset_session),
            "input_field": self.input_field,
            "user_text": self.user_text,
            "user_text_sha256": str(self.user_text_sha256 or hashlib.sha256(self.user_text.encode("utf-8")).hexdigest()),
            "error": self.error,
            "last_heartbeat_at_utc": self.last_heartbeat_at_utc,
            "execution_timeout_seconds": self.execution_timeout_seconds,
            "timeout_profile": self.timeout_profile,
            "recovery_disposition": self.recovery_disposition,
            "worker_generation": self.worker_generation,
            "execution_daemon_instance_id": self.execution_daemon_instance_id,
            "watchdog_terminalized": self.watchdog_terminalized,
            "execution_phase": self.execution_phase,
            "turn_metrics": dict(self.turn_metrics) if self.terminal() else {},
            "pickup_timings_ms": dict(self.pickup_timings_ms),
            "phase_result_ready_at_utc": self.phase_result_ready_at_utc,
            "host_turn_id": self.host_turn_id,
            "host_trace_id": self.host_trace_id,
            "host_request_contract_hash": self.host_request_contract_hash,
            "host_request_expires_at_utc": self.host_request_expires_at_utc,
            "host_finalization_reason": self.host_finalization_reason,
            "host_finalization_attempt_count": self.host_finalization_attempt_count,
            "previous_request_id": self.previous_request_id,
            "previous_runtime_turn_id": self.previous_runtime_turn_id,
            "previous_trace_id": self.previous_trace_id,
            "host_finalization_gate_state": self.host_finalization_gate_state,
            "host_finalization_gate_wait_started_at_utc": self.host_finalization_gate_wait_started_at_utc,
            "host_finalization_gate_settled_at_utc": self.host_finalization_gate_settled_at_utc,
            "host_finalization_gate_wait_seconds": self.host_finalization_gate_wait_seconds,
            "host_finalization_error_code": self.host_finalization_error_code,
            "host_projection_recovery_status": self.host_projection_recovery_status,
            "next_turn_acceptance_state": (
                "waiting_for_host_finalization"
                if self.status == DAEMON_CHAT_JOB_HOST_WAIT_STATE
                else "awaiting_host_finalization"
                if self.status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                else "idle_accepting_turns"
                if self.terminal()
                else "turn_in_flight"
            ),
            "result_endpoint": f"/chat-result/{urllib.parse.quote(self.request_id, safe='')}",
        }
        if self.turn_context is not None:
            payload["turn_telemetry"] = self.turn_context.snapshot()
        if self.host_settlement_unverified:
            # Preserve the internal status/lineage for recovery, but never
            # project a provisional phase-2 transition as a public success.
            payload.update(
                ok=False, job_status="failed", done=True,
                phase_result_ready=False, awaiting_host_finalization=False,
                phase_result_ready_at_utc=None, completed_at_utc=None,
                next_turn_acceptance_state="recovery_required",
                host_settlement_unverified=True,
                error="host_finalization_job_persist_failed",
                recovery_required=True, must_not_replay=True,
                must_not_claim_runtime_voice=True,
            )
            if include_result:
                payload["result"] = {
                    "ok": False, "error_code": "host_finalization_job_persist_failed",
                    "request_id": self.request_id, "recovery_required": True,
                    "must_not_replay": True, "must_not_resubmit_user_message": True,
                    "must_not_claim_runtime_voice": True,
                }
        elif self.execution_settlement_pending:
            # Until the final metadata write returns, the computed result
            # is not an externally observable terminal/phase-1 receipt.
            payload.update(
                ok=False, job_status="running", done=False,
                phase_result_ready=False, awaiting_host_finalization=False,
                phase_result_ready_at_utc=None, completed_at_utc=None,
                next_turn_acceptance_state="turn_in_flight",
                execution_settlement_pending=True,
            )
        elif include_result and self.result is not None:
            payload["result"] = self.result
        if self.host_ack_recovered:
            # A repaired historical receipt never clears the instance-wide
            # recovery latch or promises that another turn may execute.
            payload.update(
                host_ack_recovered=True, recovery_required=True,
                next_turn_acceptance_state="recovery_required",
                must_not_replay=True, must_not_claim_runtime_voice=True,
            )
        return payload


def validate_expected_daemon_instance(value: object) -> str:
    """A supplied instance pin must be explicit and must not be normalized away."""
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9_.:-]{1,256}", value) is None:
        raise ValueError("invalid_expected_daemon_instance")
    return value


def normalize_daemon_request_id(value: str | None) -> str:
    candidate = str(value or "").strip()
    if not candidate:
        return str(uuid.uuid4())
    if len(candidate) > 128:
        raise ValueError("request_id_too_long")
    if any(ch.isspace() or ch in {"/", "\\", "?", "#"} for ch in candidate):
        raise ValueError("request_id_contains_unsafe_characters")
    return candidate


def _valid_admission_owner(value: object) -> bool:
    return value is None or (isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None)


def daemon_chat_request_fingerprint(
    *,
    user_text: str,
    session_id: str | None,
    no_carryover: bool,
    client: str,
    command: str = "--chat",
    model_channel_config: dict[str, Any] | None = None,
    reset_session: bool = False,
    admission_owner_sha256: str | None = None,
) -> str:
    if not _valid_admission_owner(admission_owner_sha256):
        raise ValueError("invalid_admission_owner")
    canonical = json.dumps(
        {
            "user_text": str(user_text),
            "session_id": session_id,
            "no_carryover": bool(no_carryover),
            "client": str(client),
            "command": canonical_chat_command(command),
            "model_channel_config": normalize_model_channel_config(
                model_channel_config
            ),
            "reset_session": bool(reset_session),
            **({"admission_owner_sha256": admission_owner_sha256}
               if admission_owner_sha256 is not None else {}),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class _ChatAdmissionOwnerError(PermissionError):
    """An authenticated transport is not the owner of the requested admission."""


class _ChatAdmissionLedgerError(ValueError):
    """The earlier admission history cannot safely be classified as absent."""


def durable_admission_owner_matches(root: Path, request_id: str, owner_sha256: str) -> bool:
    """Read-only proof for public delivery when the owning daemon is offline.

    The canonical v2 identity witness is shared with live admission. A missing,
    inconsistent or concurrently changed snapshot grants no authority.
    This is not a MAC against an operator able to rewrite both files.
    """
    if not request_id or owner_sha256 is None or not _valid_admission_owner(owner_sha256):
        return False
    try:
        if normalize_daemon_request_id(request_id) != request_id:
            return False
        ledger_path = resolve_active_runtime_marker_path(root).parent / "daemon_chat_jobs.json"
        guard_path = ledger_path.with_name("daemon_chat_jobs.admission-established")
        before = guard_path.read_bytes()
        payload = json.loads(ledger_path.read_text(encoding="utf-8"))
        after = guard_path.read_bytes()
        if before != after:
            return False
        witness = json.loads(before)
        rows = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or not isinstance(witness, dict):
            return False
        seen: set[str] = set()
        matched_owner: str | None = None
        for row in rows:
            if not isinstance(row, dict):
                return False
            identity = row.get("request_id")
            owner = row.get("admission_owner_sha256")
            fingerprint = row.get("request_fingerprint")
            if (not isinstance(identity, str) or not identity or identity in seen
                    or "user_text" in row or not _valid_admission_owner(owner)
                    or (owner is not None and (not isinstance(fingerprint, str)
                        or re.fullmatch(r"[0-9a-f]{64}", fingerprint) is None))):
                return False
            seen.add(identity)
            if identity == request_id:
                matched_owner = owner
        if witness != JaznDaemonServer._chat_admission_identity_witness(rows):
            return False
        return isinstance(matched_owner, str) and secrets.compare_digest(matched_owner, owner_sha256)
    except (OSError, ValueError, TypeError, RecursionError):
        return False


class JaznDaemonServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    block_on_close = False

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        *,
        config: JaznConfig,
        marker_path: Path,
        heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
        session_factory: Callable[..., Any] = JaznRuntimeSession,
        execution_timeout_seconds: float | None = None,
        hard_worker_process_isolation: bool | None = None,
        daemon_instance_id: str | None = None,
        bootstrap_background_owner: bool = False,
    ) -> None:
        super().__init__(server_address, RequestHandlerClass)
        self.config = config
        self.marker_path = Path(marker_path)
        self.daemon_instance_id = str(daemon_instance_id or uuid.uuid4())
        self.heartbeat_interval = float(heartbeat_interval)
        self._session_factory = session_factory
        configured_process_isolation = bool(
            getattr(config, "hard_worker_process_isolation", True)
        )
        self.hard_worker_process_isolation = bool(
            configured_process_isolation
            and (
                session_factory is JaznRuntimeSession
                if hard_worker_process_isolation is None
                else hard_worker_process_isolation
            )
        )
        self.worker_process_cancel_grace_seconds = max(
            0.05,
            float(
                getattr(
                    config,
                    "worker_process_cancel_grace_seconds",
                    DEFAULT_WORKER_PROCESS_CANCEL_GRACE_SECONDS,
                )
            ),
        )
        self.worker_process_startup_timeout_seconds = max(
            1.0,
            float(
                getattr(
                    config,
                    "worker_process_startup_timeout_seconds",
                    DEFAULT_WORKER_PROCESS_STARTUP_TIMEOUT_SECONDS,
                )
            ),
        )
        # Persistent daemon turns have a separate hard execution budget from
        # one-shot/runtime-session calls.  The public daemon CLI already exposes
        # a 180 s per-turn budget; using the generic 45 s runtime default here was
        # an accidental wiring mismatch that made healthy long turns fail early.
        self.execution_timeout_seconds = float(
            execution_timeout_seconds
            or getattr(config, "daemon_chat_execution_timeout_seconds", DEFAULT_DAEMON_CHAT_TIMEOUT_SECONDS)
        )
        self.sessions: dict[str, RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker] = {}
        bound_host, bound_port = self.server_address[:2]
        self.state = DaemonRuntimeState(root=str(config.root), host=str(bound_host), port=int(bound_port))
        self.shutdown_requested = threading.Event()
        self._heartbeat_thread: threading.Thread | None = None
        self._timestamp_lock = threading.Lock()
        self._timestamp_contract: dict[str, Any] | None = None
        self._timestamp_contract_updated_at_utc: str | None = None
        self._trusted_timestamp_contract: dict[str, Any] | None = None
        self._trusted_timestamp_monotonic: float | None = None
        self._timestamp_refresh_thread: threading.Thread | None = None
        self._last_timestamp_refresh_started_monotonic = 0.0
        self._sessions_lock = threading.RLock()
        self._session_admission = threading.Condition(self._sessions_lock)
        self._session_starting = False
        self._retired_process_lock = threading.Lock()
        self._retired_process_workers: dict[int, HardIsolatedRuntimeSessionWorker] = {}
        self._retired_process_inflight: set[int] = set()
        self._shutdown_recovery_thread: threading.Thread | None = None
        self._session_last_used_monotonic: dict[str, float] = {}
        self._active_session_ids: set[str] = set()
        self.max_sessions = max(1, _env_int_value("JAZN_DAEMON_MAX_SESSIONS", DEFAULT_DAEMON_MAX_SESSIONS))
        self.session_idle_ttl_seconds = max(60.0, _env_float_value(
            "JAZN_DAEMON_SESSION_IDLE_TTL_SECONDS",
            DEFAULT_DAEMON_SESSION_IDLE_TTL_SECONDS,
        ))
        self.auth_token_path = daemon_auth_token_path(config.root)
        self.auth_token = secrets.token_urlsafe(32)
        _write_private_token(self.auth_token_path, self.auth_token)
        self.max_http_workers = max(1, _env_int_value("JAZN_DAEMON_MAX_HTTP_WORKERS", 32))
        self._http_worker_slots = threading.BoundedSemaphore(self.max_http_workers)
        self.chat_jobs: dict[str, DaemonChatJob] = {}
        self._chat_jobs_lock = threading.RLock()
        self._session_submission_locks_lock = threading.RLock()
        self._session_submission_locks: dict[str, threading.Lock] = {}
        self._chat_queue: queue.Queue[DaemonChatJob | None] = queue.Queue(
            maxsize=max(1, _env_int_value("JAZN_DAEMON_CHAT_QUEUE_SIZE", DEFAULT_DAEMON_CHAT_QUEUE_SIZE))
        )
        self._chat_worker_thread: threading.Thread | None = None
        self._chat_worker_start_lock = threading.Lock()
        self._chat_worker_generation = 0
        self._chat_worker_state = "not_started_lazy"
        self._chat_worker_error: str | None = None
        self._chat_watchdog_thread: threading.Thread | None = None
        self._chat_watchdog_start_lock = threading.Lock()
        self._chat_watchdog_interval_seconds = max(0.01, _env_float_value(
            "JAZN_DAEMON_CHAT_WATCHDOG_INTERVAL_SECONDS",
            DEFAULT_DAEMON_CHAT_WATCHDOG_INTERVAL_SECONDS,
        ))
        self._chat_state_path = self.marker_path.parent / "daemon_chat_jobs.json"
        self._chat_ledger_guard_path = self._chat_state_path.with_name(
            "daemon_chat_jobs.admission-established"
        )
        self._chat_ledger_seen = False
        self._chat_authority_claimed = False
        self._chat_recovery_snapshot: tuple[bytes | None, bytes | None] | None = None
        self._chat_execution_recovery_required = False
        # Direct, passive construction preserves deferred first admission.
        # The canonical daemon start explicitly requires durable ownership
        # before creating any background store or starting any scheduler.
        self._background_owner_bootstrap_requested = bootstrap_background_owner
        self._recover_chat_jobs()
        # Resolve optional resource paths independently: absent MEMORY
        # must not prevent construction of the primary dialogue daemon.
        def optional_background_path(resolve: Callable[[], Path]) -> tuple[Path, ...]:
            try:
                return (resolve().resolve(),)
            except (OSError, RuntimeError, TypeError, ValueError):
                return ()

        rest_resources = optional_background_path(lambda: config.rest_cycle_db_path)
        memory_resources = optional_background_path(lambda: config.memory_tier_db_path)
        self._background_authority = BackgroundAuthorityIssuer(
            ledger_path=self._chat_state_path, witness_path=self._chat_ledger_guard_path,
            instance_id=self.daemon_instance_id,
            blocked=lambda kind: (
                not self._chat_authority_claimed or self._chat_execution_recovery_required
                or (kind != "rest_maintenance" and self.shutdown_requested.is_set())
            ),
            allowed_resources={
                "rest": rest_resources + memory_resources,
                "rest_maintenance": rest_resources,
                "memory_sync": memory_resources,
            },
            write_record=lambda path, value: write_json_atomic(path, value, durable=True),
        )
        self.rest_cycle_controller: RestCycleController | None = None
        self._rest_cycle_init_error: str | None = None
        if bool(getattr(config, "rest_cycle_enabled", True)) and (
                not self._chat_authority_claimed or self._chat_execution_recovery_required):
            self._rest_cycle_init_error = (
                "background_owner_recovery_required" if self._chat_execution_recovery_required
                else "background_owner_not_established"
            )
        elif bool(getattr(config, "rest_cycle_enabled", True)):
            try:
                with self._background_authority.scope("rest_maintenance", resources=(config.rest_cycle_db_path,)):
                    self.rest_cycle_controller = RestCycleController(
                        config,
                        runtime_busy=self._rest_runtime_busy,
                        execution_scope=lambda: self._background_authority.scope(
                            "rest", resources=rest_resources + memory_resources,
                        ),
                        maintenance_scope=lambda: self._background_authority.scope(
                            "rest_maintenance", resources=rest_resources,
                        ),
                        recovery_scope=lambda scene_id: self._background_authority.scope(
                            "rest_maintenance", resources=rest_resources, record_id=scene_id,
                        ),
                        defer_startup_recovery=True,
                        revoke_execution=lambda: self._background_authority.revoke("rest"),
                    )
                self.rest_cycle_controller.recover_startup()
            except Exception as exc:
                # Rest is deliberately fail-soft for the primary chat daemon.
                self._rest_cycle_init_error = f"{type(exc).__name__}: {exc}"
        self.memory_sync_controller: MemorySyncController | None = None
        self._memory_sync_init_error: str | None = None
        try:
            # The controller is harmless in local-only mode: it reports disabled and
            # starts no thread/network activity when JAZN_MEMORY_SYNC_MODE=off.
            self.memory_sync_controller = MemorySyncController(
                config,
                daemon_instance_id=self.daemon_instance_id,
                runtime_busy=self._rest_runtime_busy,
                recovery_blocked=self._background_recovery_blocked,
                execution_scope=lambda: self._background_authority.scope(
                    "memory_sync", resources=memory_resources,
                ),
                revoke_execution=lambda: self._background_authority.revoke("memory_sync"),
            )
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            # Cloud durability must never block construction of the dialogue daemon.
            self._memory_sync_init_error = f"{type(exc).__name__}: {exc}"

    def _background_recovery_blocked(self) -> bool:
        with self._chat_jobs_lock:
            return self.shutdown_requested.is_set() or self._chat_execution_recovery_required

    def _rest_runtime_busy(self) -> bool:
        if self.shutdown_requested.is_set():
            return True
        with self._sessions_lock:
            if self._active_session_ids:
                return True
        with self._chat_jobs_lock:
            return (
                getattr(self, "_chat_execution_recovery_required", False)
                or any(
                    job.execution_settlement_pending
                    or job.status in {"queued", "running"}
                    for job in self.chat_jobs.values()
                )
            )

    def rest_cycle_status(self) -> dict[str, Any]:
        controller = self.rest_cycle_controller
        if controller is None:
            return {
                "schema_version": schema_version("rest_cycle_controller"),
                "enabled": bool(getattr(self.config, "rest_cycle_enabled", True)),
                "state": "unavailable" if self._rest_cycle_init_error else "disabled",
                "init_error": self._rest_cycle_init_error,
                "ordinary_dialogue_allowed": True,
                "automatic_l3_allowed": False,
                "truth_boundary": "Rest-cycle failure or disablement does not block the primary dialogue daemon.",
            }
        return controller.status_payload()

    def memory_sync_status(self) -> dict[str, Any]:
        controller = self.memory_sync_controller
        if controller is None:
            return {
                "schema_version": schema_version("memory_sync_controller"),
                "enabled": False,
                "state": "unavailable",
                "init_error": self._memory_sync_init_error,
                "ordinary_dialogue_allowed": True,
                "local_memory_ready_independent_of_cloud": True,
                "truth_boundary": (
                    "Cloud memory synchronization is optional durability. Controller initialization failure "
                    "does not block the primary dialogue daemon or local memory."
                ),
            }
        payload = controller.status_payload()
        payload["init_error"] = self._memory_sync_init_error
        return payload

    def process_request(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: Any,
    ) -> None:
        if not self._http_worker_slots.acquire(blocking=False):
            if not isinstance(request, socket.socket):
                self.shutdown_request(request)
                return
            try:
                body = b'{"ok":false,"error_code":"daemon_http_worker_limit"}'
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Content-Type: application/json; charset=utf-8\r\n"
                    + f"Content-Length: {len(body)}\r\n".encode("ascii")
                    + b"Connection: close\r\n\r\n"
                    + body
                )
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._http_worker_slots.release()
            raise

    def process_request_thread(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: Any,
    ) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._http_worker_slots.release()

    @staticmethod
    def _discard_session_worker(worker: RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker) -> None:
        # Production workers provide resource-only cleanup. Preserve the
        # compatibility contract of injected test/session workers.
        discard = getattr(worker, "discard_close", None)
        if callable(discard):
            discard()
        else:
            worker.close()

    def _close_session_worker_async(
        self,
        worker: RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker,
    ) -> None:
        if isinstance(worker, HardIsolatedRuntimeSessionWorker):
            self._schedule_retired_process_cleanup(worker)
            return

        def _close() -> None:
            try:
                self._discard_session_worker(worker)
            except (RuntimeError, OSError, TimeoutError):
                return

        threading.Thread(
            target=_close,
            name="jazn-retired-session-worker-close",
            daemon=True,
        ).start()

    def _retain_failed_startup_worker(
        self,
        worker: HardIsolatedRuntimeSessionWorker,
    ) -> None:
        # A rejected constructor cannot return the worker
        # through get_session(). Retain incomplete cleanup
        # in the existing bounded recovery lifecycle.
        with self._retired_process_lock:
            if worker.cleanup_complete:
                self._retired_process_workers.pop(id(worker), None)
            else:
                self._retired_process_workers[id(worker)] = worker

    def _schedule_retired_process_cleanup(
        self,
        worker: HardIsolatedRuntimeSessionWorker,
    ) -> None:
        key = id(worker)

        with self._retired_process_lock:
            if key in self._retired_process_inflight:
                return

            if worker.cleanup_complete:
                self._retired_process_workers.pop(key, None)
                return

            # Register ownership before submitting asynchronous cleanup.
            self._retired_process_workers[key] = worker

            # Bound physical cleanup submissions independently of
            # the number of retained worker references.
            if len(self._retired_process_inflight) >= 8:
                return

            # Rotate scheduled entries to avoid starving later workers.
            self._retired_process_workers.pop(key)
            self._retired_process_workers[key] = worker
            self._retired_process_inflight.add(key)

        def _close() -> None:
            try:
                self._discard_session_worker(worker)
            except (RuntimeError, OSError, TimeoutError, ValueError):
                pass
            finally:
                with self._retired_process_lock:
                    self._retired_process_inflight.discard(key)
                    if worker.cleanup_complete:
                        self._retired_process_workers.pop(key, None)

        try:
            threading.Thread(
                target=_close,
                name="jazn-retired-session-worker-close",
                daemon=True,
            ).start()
        except RuntimeError:
            # Failed submission must not discard ownership.
            with self._retired_process_lock:
                self._retired_process_inflight.discard(key)

    def _retry_retired_process_cleanup(self) -> None:
        with self._retired_process_lock:
            workers = [
                worker
                for key, worker in self._retired_process_workers.items()
                if key not in self._retired_process_inflight and not worker.physical_start_pending
            ][:8]

        for worker in workers:
            self._schedule_retired_process_cleanup(worker)

    def _retire_session_worker(
        self,
        worker: RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker,
    ) -> None:
        with self._sessions_lock:
            retired_keys = [key for key, value in self.sessions.items() if value is worker]
            for key in retired_keys:
                self.sessions.pop(key, None)
                self._session_last_used_monotonic.pop(key, None)
                self._active_session_ids.discard(key)
            self._close_session_worker_async(worker)

    def _cleanup_idle_sessions_locked(self) -> None:
        now = time.monotonic()
        stale: list[tuple[str, RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker]] = []
        for key, worker in list(self.sessions.items()):
            if key in self._active_session_ids:
                continue
            last_used = self._session_last_used_monotonic.get(key, now)
            expired = (now - last_used) > self.session_idle_ttl_seconds
            if expired or not worker.usable:
                stale.append((key, worker))
        for key, worker in stale:
            self.sessions.pop(key, None)
            self._session_last_used_monotonic.pop(key, None)
            self._close_session_worker_async(worker)

    def get_session(
        self,
        session_id: str | None,
        *,
        no_carryover: bool = False,
        client: str = "daemon_http",
        command: str = "--chat",
        reset_session: bool = False,
    ) -> tuple[RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker, str]:
        normalized = normalize_daemon_session_id(session_id)
        normalized_command = canonical_chat_command(command)
        startup_context = _daemon_session_startup_context.get()
        key = normalized or (
            startup_context.session_id if startup_context is not None else f"daemon-{uuid.uuid4()}"
        )
        if startup_context is not None:
            if (startup_context.session_id != key
                    or startup_context.daemon_execution_authority is None):
                raise RuntimeError("daemon_worker_startup_lineage_mismatch")
            reason = startup_context.check_daemon_execution_authority()
            if reason is not None:
                raise RuntimeError(reason)
        elif self._session_factory is JaznRuntimeSession:
            # The canonical daemon creates sessions only after durable pickup.
            # Injected standalone test/extension factories retain the low-level seam.
            raise RuntimeError("daemon_worker_startup_grant_missing")
        with self._session_admission:
            while self._session_starting and not self.shutdown_requested.is_set():
                self._session_admission.wait()
            if self.shutdown_requested.is_set():
                raise RuntimeError("daemon_shutdown_execution_revoked")
            self._cleanup_idle_sessions_locked()
            existing = self.sessions.get(key)
            if existing is not None and reset_session:
                self.sessions.pop(key, None)
                self._session_last_used_monotonic.pop(key, None)
                self._active_session_ids.discard(key)
                self._close_session_worker_async(existing)
                existing = None
            if existing is not None and not existing.usable:
                self.sessions.pop(key, None)
                self._session_last_used_monotonic.pop(key, None)
                self._close_session_worker_async(existing)
                existing = None
            if existing is None:
                with self._retired_process_lock:
                    retained_count = len(self._retired_process_workers)

                # Keep the existing active-session limit. Reserve at
                # most one additional active-session budget for recovery.
                if (
                    len(self.sessions) >= self.max_sessions
                    or len(self.sessions) + retained_count >= 2 * self.max_sessions
                ):
                    self.state.session_limit_rejection_count += 1
                    raise RuntimeError("daemon_session_limit_reached")
                self._session_starting = True
            else:
                self._session_last_used_monotonic[key] = time.monotonic()
                return existing, "payload" if normalized else "generated"

        # Preserve serialized admission, but let shutdown observe the
        # reservation without waiting for the constructor's startup budget.
        try:
            if self.hard_worker_process_isolation:
                existing = HardIsolatedRuntimeSessionWorker(
                    session_factory=self._session_factory, config=self.config,
                    session_id=key, no_carryover=no_carryover, source_client=client,
                    command=normalized_command, timeout_seconds=self.execution_timeout_seconds,
                    cancel_grace_seconds=self.worker_process_cancel_grace_seconds,
                    startup_timeout_seconds=self.worker_process_startup_timeout_seconds,
                    startup_context=startup_context,
                    startup_recovery_owner=self._retain_failed_startup_worker,
                )
            else:
                existing = RuntimeSessionWorker(
                    session_factory=self._session_factory, config=self.config,
                    session_id=key, no_carryover=no_carryover, source_client=client,
                    command=normalized_command, timeout_seconds=self.execution_timeout_seconds,
                    startup_context=startup_context,
                )
            with self._sessions_lock:
                if self.shutdown_requested.is_set():
                    self._close_session_worker_async(existing)
                    raise RuntimeError("daemon_shutdown_execution_revoked")
                self.sessions[key] = existing
                self._session_last_used_monotonic[key] = time.monotonic()
                return existing, "payload" if normalized else "generated"
        finally:
            with self._session_admission:
                self._session_starting = False
                self._session_admission.notify_all()

    @staticmethod
    def _chat_admission_identity_witness(rows: list[dict[str, Any]]) -> dict[str, Any]:
        return admission_identity_witness(rows)

    def _read_chat_admission_witness_locked(self) -> dict[str, Any] | None:
        try:
            raw = self._chat_ledger_guard_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except UnicodeError as exc:
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record") from exc
        except OSError as exc:
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unreadable") from exc
        try:
            witness = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record") from exc
        if witness == {"schema_version": "daemon_chat_admission_established/v1"}:
            return witness
        if not (
            isinstance(witness, dict)
            and witness.get("schema_version") == "daemon_chat_admission_established/v2"
            and type(witness.get("identity_count")) is int
            and witness["identity_count"] >= 0
            and isinstance(witness.get("identity_sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", witness["identity_sha256"])
        ):
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record")
        return witness

    def _background_owner_history_exists_locked(self) -> bool:
        """A surviving grant record also proves this is not a virgin ledger."""
        try:
            return any(
                path.name.startswith("daemon_chat_jobs.background-") and path.name.endswith(".json")
                for path in self._chat_state_path.parent.iterdir()
            )
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unreadable") from exc

    def _read_chat_admission_ledger_locked(self) -> list[dict[str, Any]] | None:
        """Distinguish a virgin ledger from missing, unreadable or invalid history."""
        try:
            raw_text = self._chat_state_path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            try:
                self._chat_ledger_guard_path.stat()
                established = True
            except FileNotFoundError:
                established = False
            except OSError as guard_error:
                raise _ChatAdmissionLedgerError("daemon_chat_ledger_unreadable") from guard_error
            if (self._chat_ledger_seen or established or any(
                self._chat_state_path.parent.glob("daemon_chat_jobs.json.corrupt-*")
            ) or self._background_owner_history_exists_locked()):
                raise _ChatAdmissionLedgerError("daemon_chat_ledger_missing") from exc
            return None
        except UnicodeError as exc:
            self._chat_ledger_seen = True
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_invalid") from exc
        except OSError as exc:
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unreadable") from exc
        self._chat_ledger_seen = True
        try:
            payload = json.loads(raw_text)
        except (ValueError, RecursionError) as exc:
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_invalid") from exc
        rows = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_invalid")
        seen: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                raise _ChatAdmissionLedgerError("daemon_chat_ledger_invalid")
            request_id = row.get("request_id")
            if (not isinstance(request_id, str) or not request_id
                    or request_id in seen or "user_text" in row
                    or not _valid_admission_owner(row.get("admission_owner_sha256"))):
                raise _ChatAdmissionLedgerError("daemon_chat_ledger_invalid")
            seen.add(request_id)
        witness = self._read_chat_admission_witness_locked()
        if witness is not None and witness.get("schema_version") == "daemon_chat_admission_established/v2":
            if witness != self._chat_admission_identity_witness(rows):
                raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record")
        elif (payload.get("admission_identity_witness_required") is True
              or (witness is not None and not rows)
              or any(row.get("admission_owner_sha256") is not None for row in rows)):
            # A missing/downgraded witness or empty legacy established ledger
            # is not proof of absence. Do not repair it from an empty cache.
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record")
        return rows

    def _validate_background_owner_header_locked(
        self, rows: list[dict[str, Any]], *, require_current: bool,
    ) -> None:
        """Validate a modern owner header without manufacturing missing history.

        Legacy ledgers can migrate through the existing writer only when no
        modern owner or background grant evidence requires the v2 contract.
        The identity witness deliberately covers request IDs, not owner epoch.
        """
        payload = json.loads(self._chat_state_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("jobs") != rows:
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record")
        contract = payload.get("persistence_contract")
        modern = (
            require_current or self._background_owner_history_exists_locked()
            or contract not in (None, "daemon_chat_recovery_metadata/v1")
            or payload.get("admission_identity_witness_required") is True
            or "execution_daemon_instance_id" in payload
            or "active_worker_generation" in payload
        )
        if not modern:
            # The known legacy metadata-only contract has no owner header.
            # The canonical reader has already validated rows and witness.
            return
        owner = payload.get("execution_daemon_instance_id")
        generation = payload.get("active_worker_generation")
        if (payload.get("persistence_contract") != "daemon_chat_recovery_metadata/v2"
                or payload.get("admission_identity_witness_required") is not True
                or not isinstance(owner, str) or not owner
                or type(generation) is not int or generation < 0
                or self._read_chat_admission_witness_locked() != self._chat_admission_identity_witness(rows)
                or (require_current and owner != self.daemon_instance_id)):
            raise _ChatAdmissionLedgerError("daemon_background_owner_header_unverified")

    def _establish_background_owner(self) -> bool:
        """Explicit owner bootstrap; no fabricated chat request or replay.

        Use the snapshot captured by startup recovery, not a freshly adopted
        snapshot from another daemon. The canonical writer publishes witness
        before ledger under owner-transfer -> ledger locks. Verify readback
        before allowing background work; uncertainty latches recovery.
        No semantic database is opened inside this lock scope.
        """
        with self._chat_jobs_lock:
            if self._chat_execution_recovery_required or self.shutdown_requested.is_set():
                return False
            try:
                with runtime_sqlite_write_guard(
                    self._phase2_owner_fence_path(), timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                ), runtime_sqlite_write_guard(
                    self._chat_state_path, timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                ):
                    rows = self._read_chat_admission_ledger_locked()
                    if rows is not None:
                        self._validate_background_owner_header_locked(
                            rows, require_current=self._chat_authority_claimed,
                        )
                    if not self._chat_authority_claimed:
                        if not self._persist_chat_jobs_locked(stage="background_owner_bootstrap"):
                            raise _ChatAdmissionLedgerError("daemon_background_owner_persist_failed")
                    published = self._read_chat_admission_ledger_locked()
                    if published is None:
                        raise _ChatAdmissionLedgerError("daemon_background_owner_readback_missing")
                    self._validate_background_owner_header_locked(published, require_current=True)
                    if rows is not None and (
                        self._chat_admission_identity_witness(published)
                        != self._chat_admission_identity_witness(rows)
                    ):
                        raise _ChatAdmissionLedgerError("daemon_background_owner_identity_changed")
                    if rows is None and published:
                        raise _ChatAdmissionLedgerError("daemon_background_owner_unexpected_jobs")
                    self._chat_authority_claimed = True
                return True
            except (OSError, sqlite3.Error, ValueError, TypeError, RecursionError) as exc:
                self._chat_authority_claimed = False
                self._chat_execution_recovery_required = True
                self.state.recovery_persist_failure_count += 1
                self.state.last_recovery_persist_error = f"background_owner_bootstrap: {type(exc).__name__}: {exc}"
                return False

    def _persist_chat_jobs_locked_unsafe(self) -> None:
        recoverable = []
        for job in self.chat_jobs.values():
            result_value = job.result if isinstance(job.result, dict) else {}
            result_error_code = str(result_value.get("error_code") or "")
            # Keep a metadata-only tombstone for an already completed turn.
            # A daemon restart or an in-memory TTL must never make an accepted
            # request_id eligible for a second execution.  The visible result
            # is intentionally NOT stored in this recovery ledger.
            completed_tombstone = (
                job.status == "completed"
                or job.recovery_disposition == "completed_request_result_unavailable"
            )
            terminal_error_code = (
                self._terminal_metadata_code(result_error_code, job.error, job.status)
                if job.terminal() and not completed_tombstone else None
            )
            recoverable.append({
                "request_id": job.request_id,
                "request_fingerprint": job.request_fingerprint,
                "admission_owner_sha256": job.admission_owner_sha256,
                "user_text_sha256": job.user_text_sha256,
                "input_field": job.input_field,
                "session_id": job.session_id,
                "no_carryover": job.no_carryover,
                "client": job.client,
                "command": job.command,
                "model_channel_config": dict(job.model_channel_config),
                "reset_session": bool(job.reset_session),
                "created_at_utc": job.created_at_utc,
                "started_at_utc": job.started_at_utc,
                "completed_at_utc": job.completed_at_utc,
                "status": "completed" if completed_tombstone else job.status,
                "error": None if completed_tombstone else (terminal_error_code or job.error),
                "result_error_code": None if completed_tombstone else (terminal_error_code or result_error_code or None),
                "recovery_disposition": (
                    "completed_request_result_unavailable"
                    if completed_tombstone else job.recovery_disposition
                ),
                "last_heartbeat_at_utc": job.last_heartbeat_at_utc,
                "execution_timeout_seconds": job.execution_timeout_seconds,
                "timeout_profile": job.timeout_profile,
                "worker_generation": job.worker_generation,
                "execution_daemon_instance_id": job.execution_daemon_instance_id,
                "execution_turn_id": job.turn_context.turn_id if job.turn_context else None,
                "execution_trace_id": job.turn_context.trace_id if job.turn_context else None,
                "execution_session_id": job.turn_context.session_id if job.turn_context else None,
                "phase_result_ready_at_utc": job.phase_result_ready_at_utc,
                "host_turn_id": job.host_turn_id,
                "host_trace_id": job.host_trace_id,
                "host_request_contract_hash": job.host_request_contract_hash,
                "host_request_expires_at_utc": job.host_request_expires_at_utc,
                "host_finalization_reason": (
                    self._terminal_metadata_code(job.host_finalization_reason)
                    if job.terminal() else job.host_finalization_reason
                ),
                "accepted_finalization_at_utc": job.accepted_finalization_at_utc,
                "last_host_attempt_at_utc": job.last_host_attempt_at_utc,
                "host_finalization_attempt_count": job.host_finalization_attempt_count,
                "previous_request_id": job.previous_request_id,
                "previous_runtime_turn_id": job.previous_runtime_turn_id,
                "previous_trace_id": job.previous_trace_id,
                "host_finalization_gate_state": job.host_finalization_gate_state,
                "host_finalization_gate_wait_started_at_utc": job.host_finalization_gate_wait_started_at_utc,
                "host_finalization_gate_wait_seconds": job.host_finalization_gate_wait_seconds,
                "host_finalization_error_code": job.host_finalization_error_code,
            })
        # Rejections and completed request IDs outlive the in-memory TTL.
        # Preserve the metadata-only record from the previous durable snapshot
        # when a separate job is persisted later. Never restore visible text.
        live_ids = set(self.chat_jobs)
        previous = self._read_chat_admission_ledger_locked()
        if previous is not None:
            for raw in previous:
                if not isinstance(raw, dict):
                    continue
                request_id = str(raw.get("request_id") or "")
                if request_id in live_ids:
                    continue
                if (str(raw.get("status") or "") not in DAEMON_CHAT_JOB_TERMINAL_STATES
                        or not isinstance(raw.get("request_fingerprint"), str)
                        or not raw.get("request_fingerprint")
                        or not _parse_iso_utc(raw.get("completed_at_utc"))):
                    # An unrepresented durable identity is not disposable.
                    raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record")
                # Copy only known metadata keys. No user prompt or response
                # is resurrected, stored, or exposed by the durable tombstone.
                keys = (
                    "request_id", "request_fingerprint", "admission_owner_sha256", "user_text_sha256",
                    "input_field", "session_id", "no_carryover", "client",
                    "command", "model_channel_config", "reset_session",
                    "created_at_utc", "started_at_utc", "completed_at_utc",
                    "status", "error", "result_error_code",
                    "recovery_disposition", "last_heartbeat_at_utc",
                    "execution_timeout_seconds", "timeout_profile",
                    "worker_generation", "execution_daemon_instance_id",
                    "execution_turn_id", "execution_trace_id", "execution_session_id",
                    "phase_result_ready_at_utc", "host_turn_id", "host_trace_id",
                    "host_request_contract_hash", "host_request_expires_at_utc",
                    "host_finalization_reason", "host_finalization_attempt_count",
                    "last_host_attempt_at_utc", "accepted_finalization_at_utc",
                    "previous_request_id", "previous_runtime_turn_id",
                    "previous_trace_id", "host_finalization_gate_state",
                    "host_finalization_gate_wait_started_at_utc",
                    "host_finalization_gate_wait_seconds",
                    "host_finalization_error_code",
                )
                recoverable.append({key: raw.get(key) for key in keys})
                live_ids.add(request_id)
        # Existing identities are immutable even when represented by a live job.
        # Publish a content-free identity witness before any enlarged ledger.
        # A crash between the two files deliberately fails closed on restart.
        next_identities = {
            row["request_id"]: (row.get("request_fingerprint"), row.get("admission_owner_sha256"))
            for row in recoverable
        }
        if any(next_identities.get(row["request_id"]) != (
            row.get("request_fingerprint"), row.get("admission_owner_sha256")
        ) for row in previous or []):
            raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record")
        # A terminal transition must never lower the generation of this
        # instance. In particular the direct/synthetic pickup path may bind
        # a generation before a worker thread has been started. The previous
        # durable header is the lower bound, even when no row remains running.
        active_generation = self._chat_worker_generation or max(
            (int(row["worker_generation"] or 0) for row in recoverable
             if row["status"] == "running"), default=0,
        )
        if self._chat_authority_claimed:
            previous_payload = json.loads(self._chat_state_path.read_text(encoding="utf-8"))
            previous_generation = previous_payload.get("active_worker_generation")
            if (previous_payload.get("execution_daemon_instance_id") != self.daemon_instance_id
                    or type(previous_generation) is not int or previous_generation < 0):
                self._chat_execution_recovery_required = True
                raise _ChatAdmissionLedgerError("daemon_execution_generation_unverified")
            active_generation = max(active_generation, previous_generation)
        witness = self._chat_admission_identity_witness(recoverable)
        if self._read_chat_admission_witness_locked() != witness:
            write_json_atomic(self._chat_ledger_guard_path, witness, durable=True)
        write_json_atomic(
            self._chat_state_path,
            {
                "schema_version": DAEMON_SCHEMA_VERSION,
                "persistence_contract": "daemon_chat_recovery_metadata/v2",
                "contains_user_text": False,
                "admission_identity_witness_required": True,
                "execution_daemon_instance_id": self.daemon_instance_id,
                "active_worker_generation": active_generation,
                "jobs": recoverable,
            },
            durable=True,
        )
        self._chat_ledger_seen = True

    def _chat_ledger_snapshot_locked(self) -> tuple[bytes | None, bytes | None]:
        """Exact first-claim evidence; called with the shared ledger fence."""
        def read_optional(path: Path) -> bytes | None:
            try:
                return path.read_bytes()
            except FileNotFoundError:
                return None

        return (read_optional(self._chat_state_path), read_optional(self._chat_ledger_guard_path))

    def _revoke_latched_execution_locked(self, job: DaemonChatJob, *, repair: bool = False) -> bool:
        """Revoke one exact running grant without publishing an uncertain cache.

        Caller owns the daemon job lock. The same interprocess fence as
        cooperating storage commits validates ownership, lineage and witness.
        A write exception (even after replacement) is not a durable ACK.
        """
        context = job.turn_context
        authority = context.daemon_execution_authority if context is not None else None
        if (not getattr(self, "_chat_execution_recovery_required", False)
                or not getattr(self, "_chat_authority_claimed", False)
                or authority is None
                or authority.ledger_path != self._chat_state_path
                or authority.witness_path != self._chat_ledger_guard_path
                or authority.daemon_instance_id != self.daemon_instance_id
                or authority.request_id != job.request_id
                or authority.request_fingerprint != job.request_fingerprint
                or authority.worker_generation != job.worker_generation):
            return False
        try:
            guard = authority.revocation_repair_guard() if repair else authority.guard()
            with guard:
                # The repair guard also accepts exact already-settled rows.
                # In that case re-establish durability without changing any
                # settlement metadata, never adopt or disclose a result.
                payload = json.loads(self._chat_state_path.read_text(encoding="utf-8"))
                row = next(item for item in payload["jobs"] if item["request_id"] == job.request_id)
                if row["status"] == "running":
                    row.update(
                        status="cancelled",
                        error="daemon_recovery_execution_revoked",
                        result_error_code="daemon_recovery_execution_revoked",
                        completed_at_utc=utc_now_iso(),
                        recovery_disposition="execution_authority_denied_without_replay",
                    )
                write_json_atomic(self._chat_state_path, payload, durable=True)
            return True
        except (OSError, RuntimeError, ValueError, TypeError, KeyError,
                StopIteration, sqlite3.Error, RecursionError):
            return False

    def _repair_latched_revocation_locked(self, job: DaemonChatJob) -> bool:
        """One bounded repair attempt for a locally settled, uncertain grant.

        Only the watchdog invokes this on a later pass. A read of a
        non-running row is insufficient after an ambiguous write: repeat
        the durable write of the verified payload. Do not retry inference,
        clear the latch, change counters or repair other cache entries.
        """
        context = job.turn_context
        if (not getattr(self, "_chat_execution_recovery_required", False)
                or not job.terminal() or not job.done_event.is_set()
                or job.revocation_repair_attempted
                or context is None or not context.cancelled
                or context.daemon_execution_authority is None
                or job.result is None
                or job.result.get("durable_revocation_verified") is not False):
            return False
        job.revocation_repair_attempted = True
        verified = self._revoke_latched_execution_locked(job, repair=True)
        job.result.update(
            durable_revocation_repair_attempted=True,
            durable_revocation_verified=verified,
            recovery_required=True, must_not_replay=True,
            must_not_resubmit_user_message=True, must_not_claim_runtime_voice=True,
        )
        return verified

    def _cancel_execution_context_locked(self, job: DaemonChatJob, *, reason: str, code: str) -> bool:
        """Local cancellation and IPC are not evidence of durable revocation.

        An IPC failure must not abort the independent ledger fence or allow
        ordinary publication from the now-uncertain cache.
        """
        if job.turn_context is None:
            return False
        job.turn_context.cancel(reason=reason, error_code=code)
        if isinstance(job.active_session_worker, HardIsolatedRuntimeSessionWorker):
            try:
                job.active_session_worker.cancel_active_turn(job.turn_context)
            except (OSError, RuntimeError, ValueError, sqlite3.Error):
                self._chat_execution_recovery_required = True
                return True
        return False

    def _phase2_owner_fence_path(self) -> Path:
        # Distinct from the worker publication/ledger fence. Owner transfer
        # and public phase-2 serialize here without holding the ledger lock
        # while phase-2 acquires a semantic SQLite writer lock.
        return self._chat_state_path.with_name("daemon_chat_jobs.phase2-owner")

    @contextmanager
    def _host_repair_owner_scope_locked(self, job: DaemonChatJob) -> Iterator[bool]:
        """Hold current daemon ownership across a historical host repair.

        The job lock is held by the caller. A historical execution instance
        is evidence of origin, not permission to write after owner transfer.
        The current ledger owner and immutable admission identity authorize
        repair; each caller must still verify the committed capture/binding.
        Never keep the ledger fence while acquiring projection/SQLite locks.
        """
        verified = False
        with ExitStack() as locks:
            if (getattr(self, "_chat_authority_claimed", False) is True
                    and isinstance(getattr(self, "_chat_state_path", None), Path)
                    and isinstance(getattr(self, "_chat_ledger_guard_path", None), Path)):
                try:
                    locks.enter_context(runtime_sqlite_write_guard(
                        self._phase2_owner_fence_path(), timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                    ))
                    with runtime_sqlite_write_guard(
                        self._chat_state_path, timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                    ):
                        require_restore_write_allowed(workspace_runtime_path(self.config.root))
                        rows = self._read_chat_admission_ledger_locked()
                        payload = json.loads(self._chat_state_path.read_text(encoding="utf-8"))
                        if (rows is not None and isinstance(payload, dict)
                                and payload.get("jobs") == rows
                                and payload.get("persistence_contract") == "daemon_chat_recovery_metadata/v2"
                                and payload.get("admission_identity_witness_required") is True
                                and payload.get("execution_daemon_instance_id") == self.daemon_instance_id):
                            row = next((r for r in rows if r["request_id"] == job.request_id), None)
                            verified = bool(
                                row is not None and job.request_fingerprint
                                and row.get("request_fingerprint") == job.request_fingerprint
                                and row.get("admission_owner_sha256") == job.admission_owner_sha256
                                and row.get("user_text_sha256") == job.user_text_sha256
                                and row.get("session_id") == job.session_id
                            )
                except (OSError, ValueError, TypeError, sqlite3.Error, RecursionError):
                    verified = False
            if not verified:
                self._chat_execution_recovery_required = True
            yield verified

    def _persist_chat_jobs_locked(self, *, stage: str = "runtime") -> bool:
        # Only the explicit single-row revocation and proven ACK repair
        # may change this ledger after recovery has been latched.
        if getattr(self, "_chat_execution_recovery_required", False):
            return False
        try:
            with ExitStack() as locks:
                # A first claim may transfer ownership. Existing-owner
                # metadata writes retain the original ledger lock order.
                if not self._chat_authority_claimed:
                    locks.enter_context(runtime_sqlite_write_guard(
                        self._phase2_owner_fence_path(), timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                    ))
                locks.enter_context(runtime_sqlite_write_guard(
                    self._chat_state_path, timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                ))
                require_restore_write_allowed(workspace_runtime_path(self.config.root))
                if self._chat_authority_claimed:
                    previous = json.loads(self._chat_state_path.read_text(encoding="utf-8"))
                    if (not isinstance(previous, dict)
                            or previous.get("execution_daemon_instance_id") != self.daemon_instance_id):
                        self._chat_execution_recovery_required = True
                        raise _ChatAdmissionLedgerError("daemon_execution_instance_superseded")
                elif (self._chat_recovery_snapshot is None
                        or self._chat_ledger_snapshot_locked() != self._chat_recovery_snapshot):
                    self._chat_execution_recovery_required = True
                    raise _ChatAdmissionLedgerError("daemon_execution_first_claim_snapshot_changed")
                self._persist_chat_jobs_locked_unsafe()
                self._chat_authority_claimed = True
            self.state.last_recovery_persist_error = None
            return True
        except (OSError, TypeError, ValueError, sqlite3.Error, RecursionError) as exc:
            self.state.recovery_persist_failure_count += 1
            self.state.last_recovery_persist_error = (
                f"{stage}: {type(exc).__name__}: {exc}"
            )
            append_daemon_process_event(
                self.config.root,
                "chat_recovery_persist_failed",
                stage=stage,
                error=self.state.last_recovery_persist_error,
            )
            return False

    @staticmethod
    def _terminal_metadata_code(*values: object) -> str | None:
        """Persist machine-readable failure codes, never free-form exception text."""
        for value in values:
            if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,127}", value):
                return value
        return None

    @staticmethod
    def _additional_terminal_record(raw: dict[str, Any]) -> bool:
        status = str(raw.get("status") or "")
        return (
            status in DAEMON_CHAT_JOB_TERMINAL_STATES
            and status != "completed"
            and not (
                status == "failed"
                and str(raw.get("error") or raw.get("result_error_code") or "")
                == "runtime_turn_not_accepted"
            )
        )

    def _rehydrate_terminal_request_locked(
        self, raw: dict[str, Any],
    ) -> DaemonChatJob | None:
        """Restore a metadata-only terminal receipt without granting execution authority."""
        status = str(raw.get("status") or "")
        request_id = raw.get("request_id")
        fingerprint = raw.get("request_fingerprint")
        if (
            not self._additional_terminal_record(raw)
            or not isinstance(request_id, str) or not request_id
            or not isinstance(fingerprint, str) or not fingerprint
            or "user_text" in raw
            or not _parse_iso_utc(raw.get("completed_at_utc"))
        ):
            return None
        error_code = self._terminal_metadata_code(
            raw.get("result_error_code"), raw.get("error"), status,
        ) or "terminal_request_result_unavailable"
        disposition = (
            self._terminal_metadata_code(raw.get("recovery_disposition"))
            or "terminal_request_result_unavailable"
        )
        try:
            job = DaemonChatJob(
                request_id=request_id,
                user_text="",
                input_field=str(raw.get("input_field") or "recovered_metadata"),
                session_id=str(raw["session_id"]) if raw.get("session_id") is not None else None,
                no_carryover=bool(raw.get("no_carryover")),
                client=str(raw.get("client") or "daemon_http"),
                command=str(raw.get("command") or "--chat"),
                model_channel_config=normalize_model_channel_config(
                    raw.get("model_channel_config")
                    if isinstance(raw.get("model_channel_config"), dict) else {}
                ),
                reset_session=bool(raw.get("reset_session")),
                request_fingerprint=fingerprint,
                accepted_finalization_at_utc=raw.get("accepted_finalization_at_utc"),
                last_host_attempt_at_utc=raw.get("last_host_attempt_at_utc"),
                admission_owner_sha256=raw.get("admission_owner_sha256"),
                user_text_sha256=str(raw.get("user_text_sha256") or "") or None,
                created_at_utc=str(raw.get("created_at_utc") or ""),
                started_at_utc=str(raw.get("started_at_utc")) if raw.get("started_at_utc") else None,
                completed_at_utc=str(raw["completed_at_utc"]),
                status=status,
                error=error_code,
                recovery_disposition=disposition,
                host_turn_id=str(raw.get("host_turn_id") or "") or None,
                host_trace_id=str(raw.get("host_trace_id") or "") or None,
                host_request_contract_hash=str(raw.get("host_request_contract_hash") or "") or None,
                host_request_expires_at_utc=str(raw.get("host_request_expires_at_utc") or "") or None,
                host_finalization_reason=self._terminal_metadata_code(raw.get("host_finalization_reason")),
                host_finalization_attempt_count=int(raw.get("host_finalization_attempt_count") or 0),
                previous_request_id=str(raw.get("previous_request_id") or "") or None,
                previous_runtime_turn_id=str(raw.get("previous_runtime_turn_id") or "") or None,
                previous_trace_id=str(raw.get("previous_trace_id") or "") or None,
                host_finalization_gate_state=str(raw.get("host_finalization_gate_state") or "not_required"),
                host_finalization_gate_wait_started_at_utc=str(raw.get("host_finalization_gate_wait_started_at_utc") or "") or None,
                host_finalization_gate_wait_seconds=float(raw.get("host_finalization_gate_wait_seconds") or 0.0),
                host_finalization_error_code=self._terminal_metadata_code(raw.get("host_finalization_error_code")),
                last_heartbeat_at_utc=str(raw.get("last_heartbeat_at_utc") or "") or None,
                execution_timeout_seconds=float(raw.get("execution_timeout_seconds") or self.execution_timeout_seconds),
                timeout_profile=str(raw.get("timeout_profile") or "default"),
                worker_generation=raw.get("worker_generation") if isinstance(raw.get("worker_generation"), int) else None,
                execution_daemon_instance_id=str(raw.get("execution_daemon_instance_id") or "") or None,
                result={
                    "ok": False,
                    "error_code": error_code,
                    "request_id": request_id,
                    "recovery_disposition": disposition,
                    "automatic_replay_performed": False,
                    "must_not_replay": True,
                    "must_not_claim_runtime_voice": True,
                },
            )
        except (ValueError, TypeError):
            return None
        job.done_event.set()
        return job

    def _recover_chat_jobs(self) -> None:
        # Read, quarantine, rehydrate and first claim share the exact fence
        # used by the durable writer and worker publication. Never quarantine
        # a file that a concurrent writer has already replaced.
        try:
            # Always acquire the owner-transfer fence BEFORE the ledger
            # fence; the nested first claim is re-entrant on this thread.
            with self._chat_jobs_lock, runtime_sqlite_write_guard(
                self._phase2_owner_fence_path(), timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
            ):
                with runtime_sqlite_write_guard(
                    self._chat_state_path, timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                ):
                    require_restore_write_allowed(workspace_runtime_path(self.config.root))
                    reconcile = self._recover_chat_jobs_locked()
                    # Reentrant owner/ledger locks preserve the original
                    # recovery snapshot until bootstrap and readback finish.
                    # Never enter host/projection recovery on uncertain ACK.
                    if (getattr(self, "_background_owner_bootstrap_requested", False)
                            and not self._establish_background_owner()):
                        reconcile = []
                # Only the durably established owner may reconcile host
                # records. Release the ledger before host-store/projection
                # work; keep owner transfer serialized until it completes.
                changed = False
                for recovered in reconcile:
                    changed = self._reconcile_host_finalization_job_locked(recovered) or changed
                if changed and not self._persist_chat_jobs_locked(stage="startup_host_reconciliation"):
                    self._chat_execution_recovery_required = True
                    self.chat_jobs.clear()
        except (OSError, sqlite3.Error, ValueError, TypeError, RecursionError) as exc:
            self._chat_execution_recovery_required = True
            self._chat_recovery_snapshot = None
            self.chat_jobs.clear()
            self.state.recovery_persist_failure_count += 1
            self.state.last_recovery_persist_error = f"startup_recovery: {type(exc).__name__}: {exc}"

    def _recover_chat_jobs_locked(self) -> list[DaemonChatJob]:
        try:
            jobs = self._read_chat_admission_ledger_locked()
            if jobs is not None and getattr(self, "_background_owner_bootstrap_requested", False):
                self._validate_background_owner_header_locked(jobs, require_current=False)
        except _ChatAdmissionLedgerError as exc:
            self.state.recovery_persist_failure_count += 1
            self.state.last_recovery_persist_error = f"recovery_read: {exc}"
            self._chat_execution_recovery_required = True
            if str(exc) != "daemon_chat_ledger_invalid":
                return []
            quarantine = self._chat_state_path.with_name(
                f"{self._chat_state_path.name}.corrupt-{int(time.time())}-{uuid.uuid4().hex[:8]}"
            )
            try:
                os.replace(self._chat_state_path, quarantine)
            except OSError:
                quarantine = None
            append_daemon_process_event(
                self.config.root,
                "chat_recovery_state_quarantined",
                source=str(self._chat_state_path),
                quarantine=str(quarantine) if quarantine else None,
                error=self.state.last_recovery_persist_error,
            )
            return []
        self._chat_recovery_snapshot = self._chat_ledger_snapshot_locked()
        if jobs is None:
            return []
        reconcile: list[DaemonChatJob] = []
        for raw in jobs:
            if isinstance(raw, dict) and self._additional_terminal_record(raw):
                historical = self._rehydrate_terminal_request_locked(raw)
                if historical is not None:
                    self.chat_jobs[historical.request_id] = historical
                continue
            if not isinstance(raw, dict) or str(raw.get("status")) not in {
                "accepted", "queued", "running", "starting", DAEMON_CHAT_JOB_HOST_PENDING_STATE,
                DAEMON_CHAT_JOB_HOST_WAIT_STATE, "failed", "completed",
            }:
                continue
            if str(raw.get("status") or "") == "failed" and str(
                raw.get("error") or raw.get("result_error_code") or ""
            ) != "runtime_turn_not_accepted":
                continue
            if "user_text" in raw or (
                raw.get("status") == "completed"
                and _parse_iso_utc(raw.get("completed_at_utc")) is None
            ):
                continue
            request_id = str(raw.get("request_id") or "").strip()
            request_fingerprint = str(raw.get("request_fingerprint") or "").strip()
            if not request_id or not request_fingerprint:
                continue
            previous_status = str(raw.get("status") or "")
            recovered = DaemonChatJob(
                request_id=request_id,
                user_text="",
                input_field=str(raw.get("input_field") or "recovered_metadata"),
                session_id=str(raw.get("session_id")) if raw.get("session_id") is not None else None,
                no_carryover=bool(raw.get("no_carryover")),
                client=str(raw.get("client") or "daemon_http"),
                command=str(raw.get("command") or "--chat"),
                model_channel_config=normalize_model_channel_config(
                    raw.get("model_channel_config")
                    if isinstance(raw.get("model_channel_config"), dict)
                    else {}
                ),
                reset_session=bool(raw.get("reset_session")),
                request_fingerprint=request_fingerprint,
                accepted_finalization_at_utc=raw.get("accepted_finalization_at_utc"),
                last_host_attempt_at_utc=raw.get("last_host_attempt_at_utc"),
                admission_owner_sha256=raw.get("admission_owner_sha256"),
                user_text_sha256=str(raw.get("user_text_sha256") or "") or None,
                created_at_utc=str(raw.get("created_at_utc") or utc_now_iso()),
                started_at_utc=str(raw.get("started_at_utc")) if raw.get("started_at_utc") else None,
                completed_at_utc=(
                    None
                    if previous_status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    else str(raw.get("completed_at_utc") or utc_now_iso())
                ),
                status=(
                    DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    if previous_status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    else "failed"
                    if previous_status == "failed"
                    else "recovered_after_restart"
                ),
                error=(
                    None
                    if previous_status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    else "runtime_turn_not_accepted"
                    if previous_status == "failed"
                    else "completed_request_result_unavailable"
                    if previous_status == "completed"
                    else "interrupted daemon job recovered without automatic replay"
                ),
                last_heartbeat_at_utc=str(raw.get("last_heartbeat_at_utc")) if raw.get("last_heartbeat_at_utc") else None,
                execution_timeout_seconds=float(raw.get("execution_timeout_seconds") or self.execution_timeout_seconds),
                timeout_profile=str(raw.get("timeout_profile") or "default"),
                worker_generation=raw.get("worker_generation") if isinstance(raw.get("worker_generation"), int) else None,
                execution_daemon_instance_id=str(raw.get("execution_daemon_instance_id") or "") or None,
                recovery_disposition=(
                    "host_finalization_pending_recovered"
                    if previous_status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    else "durable_host_settlement_recovery_pending"
                    if previous_status == "failed"
                    else "completed_request_result_unavailable"
                    if previous_status == "completed"
                    else "failed_without_replay"
                ),
                result=(
                    {
                        "ok": True,
                        "execution_state": DAEMON_CHAT_JOB_HOST_PENDING_STATE,
                        "request_id": request_id,
                        "recovery_disposition": "host_finalization_pending_recovered",
                        "automatic_replay_performed": False,
                    }
                    if previous_status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    else {
                        "ok": False,
                        "error_code": "runtime_turn_not_accepted",
                        "request_id": request_id,
                        "recovery_disposition": "durable_host_settlement_recovery_pending",
                        "automatic_replay_performed": False,
                    }
                    if previous_status == "failed"
                    else {
                        "ok": False,
                        "error_code": "completed_request_result_unavailable",
                        "request_id": request_id,
                        "recovery_disposition": "completed_request_result_unavailable",
                        "automatic_replay_performed": False,
                    }
                    if previous_status == "completed"
                    else {
                        "ok": False,
                        "error_code": "recovered_after_restart",
                        "request_id": request_id,
                        "recovery_disposition": "failed_without_replay",
                        "automatic_replay_performed": False,
                    }
                ),
                phase_result_ready_at_utc=(
                    str(raw.get("phase_result_ready_at_utc") or utc_now_iso())
                    if previous_status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    else None
                ),
                host_turn_id=str(raw.get("host_turn_id") or "") or None,
                host_trace_id=str(raw.get("host_trace_id") or "") or None,
                host_request_contract_hash=str(raw.get("host_request_contract_hash") or "") or None,
                host_request_expires_at_utc=str(raw.get("host_request_expires_at_utc") or "") or None,
                host_finalization_reason=str(raw.get("host_finalization_reason") or "") or None,
                host_finalization_attempt_count=int(raw.get("host_finalization_attempt_count") or 0),
                previous_request_id=str(raw.get("previous_request_id") or "") or None,
                previous_runtime_turn_id=str(raw.get("previous_runtime_turn_id") or "") or None,
                previous_trace_id=str(raw.get("previous_trace_id") or "") or None,
                host_finalization_gate_state=str(raw.get("host_finalization_gate_state") or "not_required"),
                host_finalization_gate_wait_started_at_utc=str(raw.get("host_finalization_gate_wait_started_at_utc") or "") or None,
                host_finalization_gate_wait_seconds=float(raw.get("host_finalization_gate_wait_seconds") or 0.0),
                host_finalization_error_code=str(raw.get("host_finalization_error_code") or "") or None,
            )
            recovered.done_event.set()
            self.chat_jobs[request_id] = recovered
            if previous_status == DAEMON_CHAT_JOB_HOST_PENDING_STATE:
                self.state.chat_job_pending_count += 1
                reconcile.append(recovered)
            elif previous_status == "failed":
                self.state.chat_job_failed_count += 1
                reconcile.append(recovered)
            elif previous_status == "completed":
                # A tombstone blocks replay but is not a new failure or a
                # newly completed turn in this daemon instance.
                pass
            else:
                self.state.chat_job_recovered_count += 1
        if self.chat_jobs:
            if not self._persist_chat_jobs_locked(stage="startup_recovery"):
                self._chat_execution_recovery_required = True
                self.chat_jobs.clear()
                return []
        return reconcile

    def _cleanup_chat_jobs_locked(self) -> None:
        # The recovery latch protects both durable evidence and the live
        # receipts needed for explicit repair. Never flush an uncertain cache.
        if getattr(self, "_chat_execution_recovery_required", False):
            return
        ttl_seconds = max(60.0, _env_float_value("JAZN_DAEMON_CHAT_JOB_TTL_SECONDS", DEFAULT_DAEMON_CHAT_JOB_TTL_SECONDS))
        now = datetime.now(timezone.utc)
        stale_ids: list[str] = []
        for request_id, job in self.chat_jobs.items():
            if not job.terminal():
                continue
            completed = _parse_iso_utc(job.completed_at_utc)
            if completed is not None and (now - completed).total_seconds() > ttl_seconds:
                stale_ids.append(request_id)
        # Keep terminal receipts in memory if a prior snapshot write failed.
        if (stale_ids and self.state.last_recovery_persist_error
                and not self._persist_chat_jobs_locked(stage="before_cache_eviction")):
            return
        for request_id in stale_ids:
            self.chat_jobs.pop(request_id, None)

    @staticmethod
    def _terminal_job_diagnostic(job: DaemonChatJob) -> dict[str, Any]:
        result = job.result if isinstance(job.result, dict) else {}
        telemetry = job.turn_context.snapshot() if job.turn_context is not None else {}
        stages = telemetry.get("stages") if isinstance(telemetry, dict) else {}
        last_stage = None
        if isinstance(stages, dict) and stages:
            def _stage_key(item: tuple[str, Any]) -> str:
                value = item[1] if isinstance(item[1], dict) else {}
                return str(value.get("completed_at") or value.get("started_at") or "")
            name, value = max(stages.items(), key=_stage_key)
            value = value if isinstance(value, dict) else {}
            last_stage = {
                "name": name,
                "status": value.get("status"),
                "error_code": value.get("error_code"),
                "duration_ms": value.get("duration_ms"),
            }
        return {
            "request_id": job.request_id,
            "job_status": job.status,
            "error_code": result.get("error_code") or job.error,
            "completed_at_utc": job.completed_at_utc,
            "execution_timeout_seconds": job.execution_timeout_seconds,
            "timeout_profile": job.timeout_profile,
            "timeout_owner": result.get("timeout_owner"),
            "recovery_disposition": job.recovery_disposition,
            "worker_generation": job.worker_generation,
            "execution_daemon_instance_id": job.execution_daemon_instance_id,
            "last_stage": last_stage,
            "user_text_sha256": hashlib.sha256(job.user_text.encode("utf-8")).hexdigest() if job.user_text else None,
            "contains_user_text": False,
        }

    def chat_job_summary(self) -> dict[str, Any]:
        with self._chat_jobs_lock:
            if not self._chat_execution_recovery_required:
                self._cleanup_chat_jobs_locked()
            if not self._chat_execution_recovery_required:
                reconciled = [
                    job for job in self.chat_jobs.values()
                    if self._reconcile_host_finalization_job_locked(job)
                ]
                if reconciled and not self._persist_chat_jobs_locked(
                    stage="host_finalization_summary_reconciled",
                ):
                    self._mark_host_settlement_unverified_locked(reconciled)
            if not self._chat_execution_recovery_required:
                self._advance_host_finalization_waiters_locked(source="summary")
            counts = {
                "accepted": 0, "queued": 0, "running": 0, "completed": 0,
                "failed": 0, "execution_timeout": 0, "cancelled": 0, "recovered_after_restart": 0,
                "awaiting_host_finalization": 0,
                "waiting_for_host_finalization": 0,
                "host_finalization_expired": 0, "host_finalization_rejected": 0,
            }
            for job in self.chat_jobs.values():
                counts[job.status] = counts.get(job.status, 0) + 1
            pending = (
                counts.get("accepted", 0)
                + counts.get("queued", 0)
                + counts.get("running", 0)
                + counts.get("awaiting_host_finalization", 0)
                + counts.get("waiting_for_host_finalization", 0)
            )
            self.state.chat_job_pending_count = pending
            self.state.chat_job_queued_count = counts.get("accepted", 0) + counts.get("queued", 0)
            self.state.chat_job_running_count = counts.get("running", 0)
            worker_alive = bool(self._chat_worker_thread and self._chat_worker_thread.is_alive())
            terminal_jobs = [job for job in self.chat_jobs.values() if job.terminal()]
            latest_terminal = max(
                terminal_jobs,
                key=lambda job: str(job.completed_at_utc or job.created_at_utc or ""),
                default=None,
            )
            last_terminal_job = self._terminal_job_diagnostic(latest_terminal) if latest_terminal is not None else None
            session_workers = list(self.sessions.values())
            return {
                "queue_size": self._chat_queue.qsize(),
                "queue_capacity": self._chat_queue.maxsize,
                "worker_alive": worker_alive,
                "worker_state": self._chat_worker_state,
                "worker_error": self._chat_worker_error,
                "worker_generation": self._chat_worker_generation,
                "execution_recovery_required": getattr(self, "_chat_execution_recovery_required", False),
                "watchdog_alive": bool(self._chat_watchdog_thread and self._chat_watchdog_thread.is_alive()),
                "last_terminal_job": last_terminal_job,
                "process_liveness": {
                    "process_model": (
                        "persistent_daemon_with_replaceable_spawned_session_processes"
                        if self.hard_worker_process_isolation
                        else "persistent_daemon_with_replaceable_session_threads"
                    ),
                    "parent_process_alive": True,
                    "chat_worker_alive": worker_alive,
                    "watchdog_alive": bool(self._chat_watchdog_thread and self._chat_watchdog_thread.is_alive()),
                    "turn_failure_isolated_from_parent_process": True,
                    "running_thread_hard_cancel_supported": False,
                    "hard_worker_process_isolation": self.hard_worker_process_isolation,
                    "worker_process_start_method": (
                        "spawn" if self.hard_worker_process_isolation else None
                    ),
                    "worker_process_cancel_grace_seconds": (
                        self.worker_process_cancel_grace_seconds
                        if self.hard_worker_process_isolation
                        else None
                    ),
                    "worker_process_pids": sorted(
                        int(worker.worker_pid)
                        for worker in session_workers
                        if isinstance(worker, HardIsolatedRuntimeSessionWorker)
                        and worker.usable
                    ),
                    "truth_boundary": (
                        "This is operational process liveness: the persistent parent daemon stays alive while each production session executes turns in a replaceable spawned child process. "
                        "A deadline requests cooperative cancellation before bounded terminate/kill. It does not claim biological life or phenomenal consciousness, and running Python threads are still not force-cancelled."
                        if self.hard_worker_process_isolation
                        else
                        "This is operational process liveness in compatibility mode with replaceable session threads. It does not claim biological life or phenomenal consciousness, and running Python threads cannot be force-cancelled safely."
                    ),
                },
                "watchdog_interval_seconds": self._chat_watchdog_interval_seconds,
                "execution_timeout_seconds": self.execution_timeout_seconds,
                "pending": pending,
                "submitted_total": self.state.chat_job_submitted_count,
                "accepted_total": self.state.chat_job_submitted_count,
                "completed_total": self.state.chat_job_completed_count,
                "failed_non_timeout_total": self.state.chat_job_failed_count,
                "execution_timeout_total": self.state.chat_job_execution_timeout_count,
                "cancelled_total": self.state.chat_job_cancelled_count,
                "recovered_total": self.state.chat_job_recovered_count,
                "completed_request_tombstones_current": sum(
                    job.recovery_disposition == "completed_request_result_unavailable"
                    for job in self.chat_jobs.values()
                ),
                "host_finalization_expired_total": self.state.chat_job_host_finalization_expired_count,
                "host_finalization_rejected_total": self.state.chat_job_host_finalization_rejected_count,
                "host_finalization_replay_rejected_total": self.state.chat_job_host_finalization_replay_rejected_count,
                "host_finalization_hash_rejected_total": self.state.chat_job_host_finalization_hash_rejected_count,
                "host_finalization_gate_wait_total": self.state.chat_job_host_finalization_gate_wait_count,
                "host_finalization_gate_released_total": self.state.chat_job_host_finalization_gate_released_count,
                "host_finalization_gate_failed_total": self.state.chat_job_host_finalization_gate_failed_count,
                "host_finalization_gate_timeout_total": self.state.chat_job_host_finalization_gate_timeout_count,
                "host_finalization_gate_abandoned_total": self.state.chat_job_host_finalization_gate_abandoned_count,
                "host_finalization_gate_timeout_seconds": max(
                    0.0,
                    _env_float_value(
                        "JAZN_DAEMON_HOST_FINALIZATION_GATE_SECONDS",
                        DEFAULT_DAEMON_HOST_FINALIZATION_GATE_SECONDS,
                    ),
                ),
                "terminal_failure_total": (
                    self.state.chat_job_failed_count
                    + self.state.chat_job_execution_timeout_count
                    + self.state.chat_job_cancelled_count
                    + self.state.chat_job_recovered_count
                    + self.state.chat_job_host_finalization_expired_count
                    + self.state.chat_job_host_finalization_rejected_count
                ),
                "pending_current": pending,
                "queued_current": self.state.chat_job_queued_count,
                "running_current": self.state.chat_job_running_count,
                **counts,
            }

    def _terminalize_watchdog_timeout_locked(
        self,
        job: DaemonChatJob,
        *,
        source: str,
    ) -> RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker | None:
        """Make an overdue non-terminal job terminal without waiting for its worker.

        The normal RuntimeSessionWorker timeout remains the first line of defence.
        This daemon-level guard covers orchestration stalls before/around that
        worker, where a job could otherwise stay ``running`` forever and poison
        the single queue consumer.  Late work is cancelled through the shared
        TurnExecutionContext and its semantic result is ignored.
        """
        if job.terminal():
            return None
        timeout_seconds = float(job.execution_timeout_seconds or self.execution_timeout_seconds)
        if job.execution_phase == "claiming":
            timeout_seconds = max(timeout_seconds, EXECUTION_FENCE_TIMEOUT_MS / 1000.0)
        ipc_failed = self._cancel_execution_context_locked(
            job, reason=f"daemon watchdog execution deadline exceeded ({source})",
            code="execution_timeout",
        )
        if job.turn_context is not None:
            job.turn_context.record_technical_event(
                "daemon_chat_watchdog_timeout",
                {
                    "source": source,
                    "timeout_seconds": timeout_seconds,
                    "timeout_phase": job.execution_phase,
                    "timeout_profile": job.timeout_profile,
                    "worker_generation": job.worker_generation,
                },
            )
        error = (
            f"daemon watchdog terminalized {job.status} job after "
            f"{timeout_seconds:.3g}s execution deadline"
        )
        job.error = error
        job.result = {
            "ok": False,
            "error_code": "execution_timeout",
            "error": error,
            "request_id": job.request_id,
            "execution_timeout_seconds": job.execution_timeout_seconds,
            "timeout_profile": job.timeout_profile,
            "timeout_owner": "daemon_chat_watchdog",
            "timeout_phase": job.execution_phase,
            "phase_timeout_seconds": timeout_seconds,
            "pickup_timings_ms": dict(job.pickup_timings_ms),
            "schema_version": DAEMON_SCHEMA_VERSION,
        }
        job.status = "execution_timeout"
        job.completed_at_utc = utc_now_iso()
        job.recovery_disposition = "watchdog_terminalized_without_replay"
        job.watchdog_terminalized = True
        self.state.chat_job_execution_timeout_count += 1
        self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
        if getattr(self, "_chat_execution_recovery_required", False):
            verified = self._revoke_latched_execution_locked(job)
            job.result.update(recovery_required=True, durable_revocation_verified=verified,
                              must_not_replay=True, must_not_resubmit_user_message=True,
                              must_not_claim_runtime_voice=True)
        elif self._persist_chat_jobs_locked(stage="watchdog_terminal") is not True:
            # The cancellation signal and the local terminal status do not
            # prove that the durable old generation was revoked.
            self._chat_execution_recovery_required = True
            if job.result is not None:
                job.result.update(recovery_required=True, durable_revocation_verified=False,
                                  must_not_replay=True, must_not_resubmit_user_message=True)
        if ipc_failed:
            job.result["ipc_cancellation_signal_failed"] = True
        job.execution_settlement_pending = False
        return job.active_session_worker

    def _scan_overdue_chat_jobs(self) -> bool:
        retired: list[RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker] = []
        terminalized_jobs: list[DaemonChatJob] = []
        replace_worker = False
        with self._chat_jobs_lock:
            if not getattr(self, "_chat_execution_recovery_required", False):
                self._advance_host_finalization_waiters_locked(source="watchdog")
            else:
                # Do not let terminal status in the cache conceal a still
                # running grant. No retry on submit/poll or in the same pass
                # that first reports an ambiguous revocation.
                for job in self.chat_jobs.values():
                    self._repair_latched_revocation_locked(job)
            now = time.monotonic()
            for job in self.chat_jobs.values():
                # execution_timeout owns active execution only. A queued job has
                # not started its execution budget yet; queue latency is tracked
                # separately by the queue_wait stage.
                if job.terminal() or job.status != "running" or job.turn_context is None:
                    continue
                if now < job.turn_context.deadline_monotonic:
                    continue
                was_running = job.status == "running"
                session = self._terminalize_watchdog_timeout_locked(
                    job, source="turn_context_deadline"
                )
                if session is not None:
                    retired.append(session)
                terminalized_jobs.append(job)
                replace_worker = replace_worker or was_running
        for session in {id(worker): worker for worker in retired}.values():
            self._retire_session_worker(session)
        if (replace_worker and not self.shutdown_requested.is_set()
                and not getattr(self, "_chat_execution_recovery_required", False)):
            self.start_chat_worker(force_new=True)
        for job in terminalized_jobs:
            job.done_event.set()
        return bool(retired or replace_worker)

    def start_chat_watchdog(self) -> None:
        with self._chat_watchdog_start_lock:
            if self._chat_watchdog_thread is not None and self._chat_watchdog_thread.is_alive():
                return

            def watchdog() -> None:
                while not self.shutdown_requested.is_set():
                    try:
                        self._scan_overdue_chat_jobs()
                    except (RuntimeError, OSError, ValueError, TypeError) as exc:
                        append_daemon_process_event(
                            self.config.root,
                            "chat_watchdog_scan_failed",
                            error=f"{type(exc).__name__}: {exc}",
                        )
                    self.shutdown_requested.wait(self._chat_watchdog_interval_seconds)

            self._chat_watchdog_thread = threading.Thread(
                target=watchdog,
                name="jazn-daemon-chat-watchdog",
                daemon=True,
            )
            self._chat_watchdog_thread.start()

    def start_chat_worker(self, *, force_new: bool = False) -> None:
        with self._chat_worker_start_lock:
            if (
                not force_new
                and self._chat_worker_thread is not None
                and self._chat_worker_thread.is_alive()
            ):
                return
            with self._chat_jobs_lock:
                if getattr(self, "_chat_execution_recovery_required", False):
                    return
                self._chat_worker_generation += 1
                generation = self._chat_worker_generation
                # A replacement must invalidate the old generation durably
                # before its successor can consume another queued request.
                if force_new and not self._persist_chat_jobs_locked(stage="worker_generation_replaced"):
                    self._chat_execution_recovery_required = True
                    self._chat_worker_state = "failed"
                    self._chat_worker_error = "daemon_execution_generation_persist_failed"
                    return
            self._chat_worker_state = "starting"
            self._chat_worker_error = None

            def worker() -> None:
                if generation == self._chat_worker_generation:
                    self._chat_worker_state = "alive"
                try:
                    while (
                        not self.shutdown_requested.is_set()
                        and generation == self._chat_worker_generation
                    ):
                        try:
                            job = self._chat_queue.get(timeout=0.25)
                        except queue.Empty:
                            continue
                        try:
                            if job is None:
                                break
                            try:
                                self._process_chat_job(job, worker_generation=generation)
                            except (sqlite3.Error, RuntimeError, OSError, ValueError, TypeError) as exc:
                                error = f"{type(exc).__name__}: {exc}"
                                with self._chat_jobs_lock:
                                    if not job.terminal():
                                        job.error = error
                                        job.result = {
                                            "ok": False,
                                            "error_code": "daemon_worker_job_failed",
                                            "error": error,
                                            "request_id": job.request_id,
                                            "schema_version": DAEMON_SCHEMA_VERSION,
                                        }
                                        job.status = "failed"
                                        job.completed_at_utc = utc_now_iso()
                                        self.state.chat_job_pending_count = max(
                                            0, self.state.chat_job_pending_count - 1
                                        )
                                        self.state.chat_job_failed_count += 1
                                        if getattr(self, "_chat_execution_recovery_required", False):
                                            self._reject_unverified_execution_settlement_locked(job)
                                            verified = self._revoke_latched_execution_locked(job)
                                            if job.result is not None:
                                                job.result["durable_revocation_verified"] = verified
                                        elif self._persist_chat_jobs_locked(stage="worker_job_failure") is not True:
                                            self._reject_unverified_execution_settlement_locked(job)
                                        job.execution_settlement_pending = False
                                        job.done_event.set()
                                if generation == self._chat_worker_generation:
                                    self._chat_worker_error = error
                                continue
                        finally:
                            self._chat_queue.task_done()
                except BaseException as exc:  # noqa: BLE001 - process-level failure is surfaced
                    if generation == self._chat_worker_generation:
                        self._chat_worker_state = "failed"
                        self._chat_worker_error = f"{type(exc).__name__}: {exc}"
                finally:
                    if (
                        generation == self._chat_worker_generation
                        and self._chat_worker_state != "failed"
                    ):
                        self._chat_worker_state = "stopped"

            self._chat_worker_thread = threading.Thread(
                target=worker,
                name=f"jazn-daemon-chat-worker-{generation}",
                daemon=True,
            )
            self._chat_worker_thread.start()

    def _session_submission_lock(self, session_id: str | None) -> threading.Lock | None:
        normalized = str(session_id or "").strip()
        if not normalized:
            return None
        with self._session_submission_locks_lock:
            lock = self._session_submission_locks.get(normalized)
            if lock is None:
                lock = threading.Lock()
                self._session_submission_locks[normalized] = lock
            return lock

    def _latest_unsettled_session_job_locked(
        self,
        *,
        session_id: str | None,
        exclude_request_id: str,
    ) -> DaemonChatJob | None:
        normalized = str(session_id or "").strip()
        if not normalized:
            return None
        # Before admitting a successor turn, give any bounded
        # runtime_turn_not_accepted predecessor one chance to reconcile against
        # the durable host settlement.  This closes the window where a failed
        # daemon projection would otherwise let the next turn pass while the
        # same logical turn is still pending/consumed in the host store.
        for candidate in list(self.chat_jobs.values()):
            if (
                candidate.session_id == normalized
                and candidate.request_id != exclude_request_id
                and candidate.status in {"failed", DAEMON_CHAT_JOB_HOST_PENDING_STATE}
            ):
                self._reconcile_host_finalization_job_locked(candidate)
        candidates = [
            job
            for job in self.chat_jobs.values()
            if job.session_id == normalized
            and job.request_id != exclude_request_id
            and (not job.terminal() or job.execution_settlement_pending)
        ]
        return max(
            candidates,
            key=lambda item: (str(item.created_at_utc or ""), item.request_id),
            default=None,
        )

    def _begin_host_finalization_gate_locked(
        self,
        job: DaemonChatJob,
        predecessor: DaemonChatJob,
    ) -> None:
        job.previous_request_id = predecessor.request_id
        job.previous_runtime_turn_id = predecessor.host_turn_id
        job.previous_trace_id = predecessor.host_trace_id
        job.status = DAEMON_CHAT_JOB_HOST_WAIT_STATE
        if predecessor.status == DAEMON_CHAT_JOB_HOST_PENDING_STATE:
            job.host_finalization_gate_state = "awaiting_host_finalization"
            job.host_finalization_gate_wait_started_at_utc = utc_now_iso()
            self.state.chat_job_host_finalization_gate_wait_count += 1
        else:
            job.host_finalization_gate_state = "waiting_for_predecessor_turn"

    def _fail_host_finalization_waiter_locked(
        self,
        job: DaemonChatJob,
        *,
        error_code: str,
        reason: str,
        predecessor: DaemonChatJob | None,
    ) -> None:
        now = utc_now_iso()
        job.status = "failed"
        job.completed_at_utc = now
        job.host_finalization_gate_state = (
            "timed_out" if error_code == "host_finalization_timed_out" else "failed"
        )
        job.host_finalization_gate_settled_at_utc = now
        job.host_finalization_error_code = error_code
        started = _parse_iso_utc(job.host_finalization_gate_wait_started_at_utc)
        if started is not None:
            job.host_finalization_gate_wait_seconds = max(
                0.0,
                (datetime.now(timezone.utc) - started).total_seconds(),
            )
        job.error = reason
        job.result = {
            "ok": False,
            "accepted": True,
            "error_code": error_code,
            "error": reason,
            "request_id": job.request_id,
            "previous_request_id": job.previous_request_id,
            "previous_runtime_turn_id": job.previous_runtime_turn_id,
            "previous_trace_id": job.previous_trace_id,
            "host_finalization_state": predecessor.status if predecessor is not None else None,
            "host_finalization_wait_seconds": job.host_finalization_gate_wait_seconds,
            "next_turn_acceptance_state": (
                "blocked_finalization_timed_out"
                if error_code == "host_finalization_timed_out"
                else "blocked_finalization_failed"
            ),
            "retryable": True,
            "schema_version": DAEMON_SCHEMA_VERSION,
        }
        job.done_event.set()
        self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
        self.state.chat_job_failed_count += 1
        if error_code == "host_finalization_timed_out":
            self.state.chat_job_host_finalization_gate_timeout_count += 1
        else:
            self.state.chat_job_host_finalization_gate_failed_count += 1

    def _promote_host_finalization_waiter_locked(
        self,
        job: DaemonChatJob,
        *,
        predecessor: DaemonChatJob,
        release_state: str = "released",
        recovery_disposition: str | None = None,
    ) -> None:
        now = utc_now_iso()
        started = _parse_iso_utc(job.host_finalization_gate_wait_started_at_utc)
        if started is not None:
            job.host_finalization_gate_wait_seconds = max(
                0.0,
                (datetime.now(timezone.utc) - started).total_seconds(),
            )
        job.host_finalization_gate_settled_at_utc = now
        job.host_finalization_gate_state = str(release_state or "released")
        if recovery_disposition:
            job.recovery_disposition = str(recovery_disposition)
        job.previous_runtime_turn_id = job.previous_runtime_turn_id or predecessor.host_turn_id
        job.previous_trace_id = job.previous_trace_id or predecessor.host_trace_id
        job.status = "queued"
        try:
            self._chat_queue.put_nowait(job)
        except queue.Full:
            self._fail_host_finalization_waiter_locked(
                job,
                error_code="daemon_chat_queue_full_after_finalization_gate",
                reason="chat queue became full while releasing the host-finalization gate",
                predecessor=predecessor,
            )
            return
        self.state.chat_job_host_finalization_gate_released_count += 1

    def _abandon_unclaimed_host_predecessor_locked(
        self,
        predecessor: DaemonChatJob,
        *,
        source: str,
    ) -> bool:
        """Expire one stale *pending* phase-1 request without racing phase-2.

        A successor user turn is already queued behind this predecessor. Once
        the bounded gate elapses, leaving an unclaimed pending request in place
        would permanently wedge every later turn. The durable host-request
        store remains settlement authority: only a still-pending record may be
        atomically moved to expired. Claimed/consumed/indeterminate requests
        are not rewritten by this recovery path.
        """

        if (
            predecessor.status != DAEMON_CHAT_JOB_HOST_PENDING_STATE
            or not predecessor.host_turn_id
            or not predecessor.host_request_contract_hash
        ):
            return False
        from latka_jazn.core.chatgpt_host_pending_store import (
            HostRequestStoreError,
            abandon_pending_host_request,
        )

        try:
            lifecycle = abandon_pending_host_request(
                self.config.root,
                turn_id=predecessor.host_turn_id,
                request_contract_hash=predecessor.host_request_contract_hash,
                reason="successor_gate_timeout_superseded_unclaimed_phase1",
                daemon_request_id=predecessor.request_id,
                owner_guard=lambda: self._host_repair_owner_scope_locked(predecessor),
            )
        except (HostRequestStoreError, OSError, RuntimeError, ValueError, TypeError) as exc:
            append_daemon_process_event(
                self.config.root,
                "host_finalization_abandon_failed",
                request_id=predecessor.request_id,
                source=source,
                error=f"{type(exc).__name__}: {exc}",
            )
            return False

        state = str(lifecycle.get("state") or "")
        if state == "consumed":
            return self._reconcile_host_finalization_job_locked(predecessor) and predecessor.terminal()
        if state != "expired":
            return False

        reason = str(
            lifecycle.get("expiration_reason")
            or "successor_gate_timeout_superseded_unclaimed_phase1"
        )
        self._terminalize_host_finalization_locked(
            predecessor,
            status="host_finalization_expired",
            reason=reason,
        )
        predecessor.recovery_disposition = "superseded_by_successor_after_finalization_gate_timeout"
        append_daemon_process_event(
            self.config.root,
            "host_finalization_abandoned_for_successor",
            request_id=predecessor.request_id,
            turn_id=predecessor.host_turn_id,
            trace_id=predecessor.host_trace_id,
            source=source,
            reason=reason,
        )
        return True

    def _mark_host_settlement_unverified_locked(self, jobs: list[DaemonChatJob]) -> None:
        """A failed ledger write is not evidence of rollback or durable ACK."""
        self._chat_execution_recovery_required = True
        for job in jobs:
            job.host_settlement_unverified = True

    def _advance_host_finalization_waiters_locked(self, *, source: str) -> bool:
        if getattr(self, "_chat_execution_recovery_required", False):
            return False
        prior_status = {job.request_id: job.status for job in self.chat_jobs.values()}
        changed = False
        timeout_seconds = max(
            0.0,
            _env_float_value(
                "JAZN_DAEMON_HOST_FINALIZATION_GATE_SECONDS",
                DEFAULT_DAEMON_HOST_FINALIZATION_GATE_SECONDS,
            ),
        )
        waiters = sorted(
            (job for job in self.chat_jobs.values() if job.status == DAEMON_CHAT_JOB_HOST_WAIT_STATE),
            key=lambda item: (str(item.created_at_utc or ""), item.request_id),
        )
        for job in waiters:
            predecessor = self.chat_jobs.get(str(job.previous_request_id or ""))
            if predecessor is None:
                self._fail_host_finalization_waiter_locked(
                    job,
                    error_code="host_finalization_predecessor_missing",
                    reason=f"predecessor job missing during {source}",
                    predecessor=None,
                )
                changed = True
                continue

            if predecessor.execution_settlement_pending:
                continue
            if predecessor.status == DAEMON_CHAT_JOB_HOST_PENDING_STATE:
                if self._reconcile_host_finalization_job_locked(predecessor):
                    changed = True

            if not predecessor.terminal():
                if predecessor.status == DAEMON_CHAT_JOB_HOST_PENDING_STATE:
                    if job.host_finalization_gate_wait_started_at_utc is None:
                        job.host_finalization_gate_wait_started_at_utc = utc_now_iso()
                        job.host_finalization_gate_state = "awaiting_host_finalization"
                        job.previous_runtime_turn_id = predecessor.host_turn_id
                        job.previous_trace_id = predecessor.host_trace_id
                        self.state.chat_job_host_finalization_gate_wait_count += 1
                        changed = True
                    started = _parse_iso_utc(job.host_finalization_gate_wait_started_at_utc)
                    elapsed = (
                        max(0.0, (datetime.now(timezone.utc) - started).total_seconds())
                        if started is not None
                        else 0.0
                    )
                    job.host_finalization_gate_wait_seconds = elapsed
                    if elapsed >= timeout_seconds:
                        if self._abandon_unclaimed_host_predecessor_locked(
                            predecessor, source=source
                        ):
                            self.state.chat_job_host_finalization_gate_timeout_count += 1
                            self.state.chat_job_host_finalization_gate_abandoned_count += 1
                            self._promote_host_finalization_waiter_locked(
                                job,
                                predecessor=predecessor,
                                release_state="released_after_predecessor_abandoned",
                                recovery_disposition=(
                                    "predecessor_unclaimed_host_finalization_superseded_after_gate_timeout"
                                ),
                            )
                            changed = True
                        else:
                            self._fail_host_finalization_waiter_locked(
                                job,
                                error_code="host_finalization_timed_out",
                                reason=(
                                    "previous turn remained awaiting_host_finalization beyond "
                                    f"{timeout_seconds:.3g}s"
                                ),
                                predecessor=predecessor,
                            )
                            changed = True
                continue

            if predecessor.status in {"host_finalization_expired", "host_finalization_rejected"}:
                self._fail_host_finalization_waiter_locked(
                    job,
                    error_code="host_finalization_failed",
                    reason=(
                        predecessor.host_finalization_reason
                        or predecessor.error
                        or predecessor.status
                    ),
                    predecessor=predecessor,
                )
                changed = True
                continue

            self._recover_committed_job_projections_locked(predecessor)
            self._promote_host_finalization_waiter_locked(job, predecessor=predecessor)
            changed = True

        if changed and not self._persist_chat_jobs_locked(stage=f"host_finalization_gate:{source}"):
            # Queue pickup uses the same in-process job lock and checks the
            # recovery latch before execution; no promoted waiter can run.
            self._mark_host_settlement_unverified_locked([
                job for job in self.chat_jobs.values()
                if prior_status.get(job.request_id) != job.status
            ])
        return changed

    def submit_chat_job(
        self,
        *,
        user_text: str,
        input_field: str,
        session_id: str | None,
        no_carryover: bool,
        client: str,
        command: str = "--chat",
        model_channel_config: dict[str, Any] | None = None,
        reset_session: bool = False,
        request_id: str | None = None,
        admission_owner_sha256: str | None = None,
    ) -> tuple[DaemonChatJob | None, bool, dict[str, Any] | None]:
        # Trusted caller seam. HTTP obtains the digest only from the
        # authenticated loopback gateway/operator, never from the JSON body.
        if not _valid_admission_owner(admission_owner_sha256):
            return None, False, {"ok": False, "error_code": "invalid_admission_owner"}
        if self.shutdown_requested.is_set():
            return None, False, {"ok": False, "error_code": "daemon_shutting_down"}
        try:
            normalized_id = normalize_daemon_request_id(request_id)
        except ValueError as exc:
            return None, False, {
                "ok": False,
                "error_code": str(exc),
                "request_id": str(request_id or ""),
            }
        try:
            normalized_command = canonical_chat_command(command)
            normalized_channel_config = normalize_model_channel_config(
                model_channel_config
            )
        except (TypeError, ValueError) as exc:
            return None, False, {
                "ok": False,
                "error_code": "invalid_conversation_channel",
                "error": str(exc),
                "request_id": normalized_id,
            }
        try:
            session_id = normalize_daemon_session_id(session_id)
            effective_session_id = admission_session_id(
                session_id, request_id=normalized_id, owner_sha256=admission_owner_sha256,
            )
        except ValueError as exc:
            return None, False, {"ok": False, "error_code": str(exc),
                                 "request_id": normalized_id, "must_not_resubmit_user_message": True}
        request_fingerprint = daemon_chat_request_fingerprint(
            user_text=user_text,
            session_id=session_id,
            no_carryover=no_carryover,
            client=client,
            command=normalized_command,
            model_channel_config=normalized_channel_config,
            reset_session=reset_session,
            admission_owner_sha256=admission_owner_sha256,
        )
        model_timeout_seconds = float(
            normalized_channel_config.get("model_timeout_seconds") or 0.0
        )
        channel_base_timeout = max(
            self.execution_timeout_seconds,
            model_timeout_seconds + 30.0 if model_timeout_seconds > 0.0 else 0.0,
        )
        job_timeout_seconds, timeout_profile = runtime_turn_timeout_for_text(
            user_text,
            config=self.config,
            base_timeout_seconds=channel_base_timeout,
        )

        def existing_job_locked() -> tuple[DaemonChatJob | None, dict[str, Any] | None]:
            existing = self.chat_jobs.get(normalized_id)
            if existing is None:
                # The terminal in-memory cache can expire before the durable
                # request ledger. Recover its fingerprint (including completed
                # requests) before allowing any execution of the same ID.
                try:
                    rows = self._read_chat_admission_ledger_locked() or []
                except _ChatAdmissionLedgerError as exc:
                    return None, {
                        "ok": False, "error_code": str(exc),
                        "request_id": normalized_id, "must_not_resubmit_user_message": True,
                    }
                existing = self._read_terminal_chat_job_tombstone_locked(normalized_id, rows=rows)
                if existing is not None:
                    if not getattr(self, "_chat_execution_recovery_required", False):
                        self.chat_jobs[normalized_id] = existing
                elif any(row.get("request_id") == normalized_id for row in rows):
                    return None, {
                        "ok": False, "error_code": "daemon_chat_ledger_unresolved_record",
                        "request_id": normalized_id, "must_not_resubmit_user_message": True,
                    }
            if existing is None:
                return None, None
            if existing.admission_owner_sha256 != admission_owner_sha256:
                # A request ID does not convey ownership, including for legacy
                # records without a verified owner. Never adopt those records.
                return None, {
                    "ok": False, "error_code": "request_id_conflict",
                    "request_id": normalized_id, "must_not_resubmit_user_message": True,
                }
            same_request = existing.request_fingerprint == request_fingerprint
            if existing.request_fingerprint is None:
                same_request = (
                    existing.user_text == user_text
                    and existing.session_id == session_id
                    and existing.no_carryover == bool(no_carryover)
                    and existing.client == client
                    and existing.command == normalized_command
                    and existing.model_channel_config == normalized_channel_config
                    and existing.reset_session == bool(reset_session)
                )
            if not same_request:
                return None, {
                    "ok": False,
                    "error_code": "request_id_conflict",
                    "request_id": normalized_id,
                    "job_status": existing.status,
                }
            return existing, None

        def create_job_serialized() -> tuple[DaemonChatJob | None, bool, dict[str, Any] | None]:
            with self._chat_jobs_lock:
                if not getattr(self, "_chat_execution_recovery_required", False):
                    self._cleanup_chat_jobs_locked()
                if not getattr(self, "_chat_execution_recovery_required", False):
                    self._advance_host_finalization_waiters_locked(source="submit_preflight")
                # Existing IDs still receive the same owner/fingerprint checks.
                # During recovery the lookup is read-only, including tombstones.
                existing, existing_error = existing_job_locked()
                if existing_error is not None:
                    return None, False, existing_error
                if existing is not None:
                    return existing, False, None
                if getattr(self, "_chat_execution_recovery_required", False):
                    return None, False, {
                        "ok": False, "error_code": "daemon_chat_execution_recovery_required",
                        "request_id": normalized_id, "recovery_required": True,
                        "must_not_resubmit_user_message": True,
                    }

                pending_current = sum(1 for item in self.chat_jobs.values() if not item.terminal())
                if pending_current >= self._chat_queue.maxsize:
                    return None, False, {
                        "ok": False,
                        "error_code": "daemon_chat_queue_full",
                        "queue_capacity": self._chat_queue.maxsize,
                        "pending_current": pending_current,
                    }

                predecessor = self._latest_unsettled_session_job_locked(
                    session_id=effective_session_id,
                    exclude_request_id=normalized_id,
                )
                job = DaemonChatJob(
                    request_id=normalized_id,
                    user_text=user_text,
                    input_field=input_field,
                    session_id=effective_session_id,
                    no_carryover=bool(no_carryover),
                    client=client,
                    command=normalized_command,
                    model_channel_config=normalized_channel_config,
                    reset_session=bool(reset_session),
                    request_fingerprint=request_fingerprint,
                    admission_owner_sha256=admission_owner_sha256,
                    execution_timeout_seconds=job_timeout_seconds,
                    timeout_profile=timeout_profile,
                    turn_context=TurnExecutionContext.create(
                        request_id=normalized_id,
                        session_id=effective_session_id or f"daemon-{uuid.uuid4()}",
                        timeout_seconds=job_timeout_seconds,
                        audit_db_path=self.config.audit_db_path,
                    ),
                )
                if predecessor is None and self._chat_queue.full():
                    return None, False, {
                        "ok": False,
                        "error_code": "daemon_chat_queue_full",
                        "queue_capacity": self._chat_queue.maxsize,
                    }
                if predecessor is not None:
                    self._begin_host_finalization_gate_locked(job, predecessor)
                self.chat_jobs[normalized_id] = job
                # Admission is ordered before both queue visibility and the ACK.
                try:
                    persisted = self._persist_chat_jobs_locked(stage="job_submitted")
                except (OSError, TypeError, ValueError):
                    persisted = False
                if persisted is not True:
                    self.chat_jobs.pop(normalized_id, None)
                    if job.host_finalization_gate_wait_started_at_utc is not None:
                        self.state.chat_job_host_finalization_gate_wait_count -= 1
                    return None, False, {
                        "ok": False,
                        "error_code": "daemon_chat_state_persist_failed",
                        "request_id": normalized_id,
                        "must_not_resubmit_user_message": True,
                    }
                self.state.chat_job_submitted_count += 1
                self.state.chat_job_pending_count += 1
                self.state.last_chat_job_id = normalized_id
                if predecessor is None:
                    try:
                        self._chat_queue.put_nowait(job)
                    except queue.Full:
                        # The identity was already committed; retain its receipt.
                        job.status = "failed"
                        job.error = "daemon_chat_queue_full_after_admission"
                        job.completed_at_utc = utc_now_iso()
                        job.result = {
                            "ok": False,
                            "error_code": job.error,
                            "request_id": normalized_id,
                            "automatic_replay_performed": False,
                        }
                        self.state.chat_job_failed_count += 1
                        self.state.chat_job_pending_count -= 1
                        self._persist_chat_jobs_locked(stage="job_submit_queue_full_after_admission")
                        job.done_event.set()
                return job, True, None

        # No session-lock allocation, wake notification or worker startup is
        # needed for an identity lookup in an already latched instance.
        with self._chat_jobs_lock:
            if getattr(self, "_chat_execution_recovery_required", False):
                return create_job_serialized()
        submission_lock = self._session_submission_lock(effective_session_id)
        if submission_lock is None:
            job, created, error = create_job_serialized()
        else:
            with submission_lock:
                job, created, error = create_job_serialized()
        if error is not None or job is None:
            return job, created, error

        with self._chat_jobs_lock:
            if getattr(self, "_chat_execution_recovery_required", False):
                return job, created, None
        if self.rest_cycle_controller is not None:
            try:
                self.rest_cycle_controller.note_user_activity()
            except Exception as exc:
                self._rest_cycle_init_error = f"user_activity:{type(exc).__name__}: {exc}"
        self.start_chat_watchdog()
        self.start_chat_worker()
        return job, created, None

    def _read_terminal_chat_job_tombstone_locked(
        self, request_id: str, *, rows: list[dict[str, Any]] | None = None,
    ) -> DaemonChatJob | None:
        """Rehydrate a completed request or durable rejection without replaying user text.

        A memory TTL is a cache-eviction policy, not evidence that the
        original daemon request never existed. Invalid metadata fails closed.
        """
        if rows is None:
            try:
                rows = self._read_chat_admission_ledger_locked() or []
            except _ChatAdmissionLedgerError:
                return None
        for raw in rows:
            if not isinstance(raw, dict) or raw.get("request_id") != request_id:
                continue
            source_status = str(raw.get("status") or "")
            if self._additional_terminal_record(raw):
                return self._rehydrate_terminal_request_locked(raw)
            if (source_status not in {"failed", "completed"}
                    or (source_status == "failed" and str(
                        raw.get("error") or raw.get("result_error_code") or ""
                    ) != "runtime_turn_not_accepted")
                    or "user_text" in raw
                    or not isinstance(raw.get("request_fingerprint"), str)
                    or not raw.get("request_fingerprint")
                    or not _parse_iso_utc(raw.get("completed_at_utc"))):
                return None
            try:
                job = DaemonChatJob(
                    request_id=request_id,
                    user_text="",
                    input_field=str(raw.get("input_field") or "recovered_metadata"),
                    session_id=str(raw["session_id"]) if raw.get("session_id") is not None else None,
                    no_carryover=bool(raw.get("no_carryover")),
                    client=str(raw.get("client") or "daemon_http"),
                    command=str(raw.get("command") or "--chat"),
                    model_channel_config=normalize_model_channel_config(
                        raw.get("model_channel_config")
                        if isinstance(raw.get("model_channel_config"), dict) else {}
                    ),
                    reset_session=bool(raw.get("reset_session")),
                    request_fingerprint=raw["request_fingerprint"],
                    admission_owner_sha256=raw.get("admission_owner_sha256"),
                    user_text_sha256=str(raw.get("user_text_sha256") or "") or None,
                    created_at_utc=str(raw.get("created_at_utc") or ""),
                    started_at_utc=str(raw.get("started_at_utc")) if raw.get("started_at_utc") else None,
                    completed_at_utc=str(raw["completed_at_utc"]),
                    host_turn_id=str(raw.get("host_turn_id") or "") or None,
                    host_trace_id=str(raw.get("host_trace_id") or "") or None,
                    host_request_contract_hash=str(raw.get("host_request_contract_hash") or "") or None,
                    status=(
                        "recovered_after_restart"
                        if source_status == "completed" else "failed"
                    ),
                    error=(
                        "completed_request_result_unavailable"
                        if source_status == "completed" else "runtime_turn_not_accepted"
                    ),
                    recovery_disposition=(
                        "completed_request_result_unavailable"
                        if source_status == "completed"
                        else "durable_terminal_rejection_rehydrated"
                    ),
                    result={
                        "ok": False,
                        "error_code": (
                            "completed_request_result_unavailable"
                            if source_status == "completed"
                            else "runtime_turn_not_accepted"
                        ),
                        "request_id": request_id,
                        "automatic_replay_performed": False,
                        "recovery_disposition": (
                            "completed_request_result_unavailable"
                            if source_status == "completed"
                            else "durable_terminal_rejection_rehydrated"
                        ),
                    },
                )
            except (ValueError, TypeError):
                return None
            job.done_event.set()
            return job
        return None

    def get_chat_job(
        self, request_id: str, *, admission_owner_sha256: str | None = None,
    ) -> DaemonChatJob | None:
        if not _valid_admission_owner(admission_owner_sha256):
            raise _ChatAdmissionOwnerError("invalid_admission_owner")
        with self._chat_jobs_lock:
            if not getattr(self, "_chat_execution_recovery_required", False):
                self._cleanup_chat_jobs_locked()
            job = self.chat_jobs.get(str(request_id))
            if job is None:
                rows = self._read_chat_admission_ledger_locked() or []
                job = self._read_terminal_chat_job_tombstone_locked(str(request_id), rows=rows)
                if job is not None:
                    if not getattr(self, "_chat_execution_recovery_required", False):
                        self.chat_jobs[job.request_id] = job
                elif any(row.get("request_id") == str(request_id) for row in rows):
                    raise _ChatAdmissionLedgerError("daemon_chat_ledger_unresolved_record")
            if job is not None and job.admission_owner_sha256 != admission_owner_sha256:
                # Do not return or reconcile another principal's job.
                raise _ChatAdmissionOwnerError("daemon_chat_owner_mismatch")
            if (job is not None and admission_owner_sha256 is not None
                    and not public_private_context_authorized(self.config.root, admission_owner_sha256)):
                raise _ChatAdmissionOwnerError("public_private_context_owner_unverified")
            if not self._chat_execution_recovery_required:
                if job is not None and self._reconcile_host_finalization_job_locked(job):
                    if not self._persist_chat_jobs_locked(stage="host_finalization_reconciled"):
                        self._mark_host_settlement_unverified_locked([job])
                if job is not None and not self._chat_execution_recovery_required:
                    self._recover_committed_job_projections_locked(job)
                if not self._chat_execution_recovery_required:
                    self._advance_host_finalization_waiters_locked(source="chat_job_probe")
                if job is not None and not self._chat_execution_recovery_required:
                    self._reconcile_committed_notification_locked(job)
            return job

    def _recover_committed_job_projections_locked(self, job: DaemonChatJob) -> None:
        """Repair the existing commit under the owning daemon lock, never execute a turn."""
        if job.execution_settlement_pending:
            return
        if not (job.status == "completed" or (
            job.status == "recovered_after_restart"
            and job.recovery_disposition == "completed_request_result_unavailable"
        )):
            return
        turn_id = str(job.host_turn_id or "")
        trace_id = str(job.host_trace_id or "")
        digest = str(job.host_request_contract_hash or "")
        user_hash = str(job.user_text_sha256 or "")
        if not (turn_id and trace_id and re.fullmatch(r"[0-9a-f]{64}", digest)
                and re.fullmatch(r"[0-9a-f]{64}", user_hash)):
            return
        # An in-process success receipt is not a persistent substitute for
        # re-verification after restart. Pending repairs remain retryable.
        if job.host_projection_recovery_status == "published":
            return
        from latka_jazn.core.chatgpt_host_pending_store import (
            HostRequestStoreError, read_committed_host_request,
        )
        from latka_jazn.core.conversation_turn_api import RunnerOperations

        try:
            with self._host_repair_owner_scope_locked(job) as verified:
                if not verified:
                    job.host_projection_recovery_status = "pending_recovery"
                    return
                record = read_committed_host_request(self.config.root, turn_id=turn_id)
                binding = record.get("binding")
                if not (isinstance(binding, dict)
                        and record.get("request_contract_hash") == digest
                        and binding.get("daemon_request_id") == job.request_id
                        and binding.get("turn_id") == turn_id and binding.get("trace_id") == trace_id
                        and binding.get("user_text_sha256") == user_hash):
                    job.host_projection_recovery_status = "binding_mismatch"
                    return
                # Do not alter session state under an executing worker. The
                # canonical projection also checks before-state/continuity hashes.
                if any(other is not job and other.status == "running"
                       and other.session_id == job.session_id
                       for other in self.chat_jobs.values()):
                    job.host_projection_recovery_status = "deferred_active_session"
                    return
                repair = RunnerOperations.recover_projection(
                    config=self.config, turn_id=turn_id, request_id=job.request_id,
                )
                capture = repair.get("capture") or {}
                conversation = repair.get("conversation") or {}
                session = repair.get("session") or {}
                job.host_projection_recovery_status = (
                    "published" if repair.get("acceptance_state") == "already_committed"
                    and capture.get("projection_status") == "published"
                    and conversation.get("ok") is True and session.get("saved") is True
                    else "pending_recovery"
                )
        except (HostRequestStoreError, OSError, RuntimeError, ValueError, TypeError, sqlite3.Error):
            job.host_projection_recovery_status = "pending_recovery"

    def _reconcile_committed_notification_locked(self, job: DaemonChatJob) -> bool:
        """Repair only the durable notification of an already accepted job.

        A completed tombstone may confirm the historical projection after a
        restart, but must not authorize new generation or synthesize final text.
        """
        from latka_jazn.core.chatgpt_host_pending_store import (
            HostRequestStoreError, read_committed_host_request, mark_daemon_finalization_notification,
        )

        if job.execution_settlement_pending:
            return False
        if not (job.status == "completed" or (
            job.status == "recovered_after_restart"
            and job.recovery_disposition == "completed_request_result_unavailable"
        )):
            return False
        turn_id = str(job.host_turn_id or "")
        trace_id = str(job.host_trace_id or "")
        digest = str(job.host_request_contract_hash or "")
        user_hash = str(job.user_text_sha256 or "")
        if not (turn_id and trace_id and re.fullmatch(r"[0-9a-f]{64}", digest)
                and re.fullmatch(r"[0-9a-f]{64}", user_hash)):
            return False
        try:
            with self._host_repair_owner_scope_locked(job) as verified:
                if not verified:
                    return False
                record = read_committed_host_request(self.config.root, turn_id=turn_id)
                binding = record.get("binding")
                if not (isinstance(binding, dict)
                        and record.get("request_contract_hash") == digest
                        and binding.get("daemon_request_id") == job.request_id
                        and binding.get("turn_id") == turn_id and binding.get("trace_id") == trace_id
                        and binding.get("user_text_sha256") == user_hash):
                    return False
                if record.get("daemon_finalization_notification_state") == "delivered":
                    return True
                # A failed write of the job journal must never be reported as a
                # durable ACK. Retry only the projection, not candidate acceptance.
                if self._persist_chat_jobs_locked(stage="host_finalization_ack_recovery") is not True:
                    return False
                settlement = mark_daemon_finalization_notification(
                    self.config.root, turn_id=turn_id, request_contract_hash=digest, delivered=True,
                )
                return settlement.get("daemon_finalization_notification_state") == "delivered"
        except (HostRequestStoreError, OSError, RuntimeError, ValueError, TypeError, sqlite3.Error):
            return False

    def _terminalize_host_finalization_locked(
        self,
        job: DaemonChatJob,
        *,
        status: str,
        reason: str,
    ) -> None:
        if job.terminal():
            return
        completed_at = utc_now_iso()
        job.status = status
        job.completed_at_utc = completed_at
        job.host_finalization_reason = str(reason or status)
        job.host_finalization_attempt_count += 1
        if status == "completed" and job.host_turn_id:
            from latka_jazn.core.chatgpt_host_pending_store import HostRequestStoreError, read_committed_host_request
            try:
                record = read_committed_host_request(self.config.root, turn_id=job.host_turn_id)
            except HostRequestStoreError:
                record = {}
            binding = record.get("binding") or {}
            if (record.get("request_contract_hash") == job.host_request_contract_hash
                    and binding.get("daemon_request_id") == job.request_id
                    and binding.get("trace_id") == job.host_trace_id):
                job.accepted_finalization_at_utc = record.get("consumed_at_utc")
        job.error = None if status == "completed" else job.host_finalization_reason
        job.result = {
            "ok": status == "completed",
            "request_id": job.request_id,
            "execution_state": status,
            "turn_id": job.host_turn_id,
            "trace_id": job.host_trace_id,
            "host_request_contract_hash": job.host_request_contract_hash,
            "host_finalization_reason": job.host_finalization_reason,
            "completed_at_utc": completed_at,
            "schema_version": DAEMON_SCHEMA_VERSION,
        }
        job.done_event.set()
        self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
        if status == "completed":
            self.state.chat_job_completed_count += 1
        elif status == "host_finalization_expired":
            self.state.chat_job_host_finalization_expired_count += 1
        else:
            self.state.chat_job_host_finalization_rejected_count += 1

    @staticmethod
    def _job_execution_error_code(job: DaemonChatJob) -> str:
        result = job.result if isinstance(job.result, dict) else {}
        return str(result.get("error_code") or job.error or "").strip()

    def _adopt_durable_host_settlement_locked(self, job: DaemonChatJob) -> bool:
        """Rebind one recoverable daemon rejection to its durable phase-1 settlement.

        ``runtime_turn_not_accepted`` may be followed by a source-controlled
        host-recovery path that has already persisted the exact same daemon
        request lineage.  In that bounded case the durable host-request record
        is the settlement authority; arbitrary worker/process failures remain
        terminal and are never rewritten by this recovery path.
        """

        from latka_jazn.core.turn_settlement import (
            execution_failure_allows_durable_settlement_recovery,
            resolve_durable_turn_settlement,
        )

        if job.status != "failed" or not job.admits_host_channel():
            return False
        error_code = self._job_execution_error_code(job)
        if not execution_failure_allows_durable_settlement_recovery(error_code):
            return False
        settlement = resolve_durable_turn_settlement(
            self.config.root,
            daemon_request_id=job.request_id,
            expected_user_text_sha256=job.user_text_sha256,
            expected_user_text=job.user_text if job.user_text else None,
        )
        if settlement.get("valid") is not True:
            return False
        binding_value = settlement.get("binding")
        binding = binding_value if isinstance(binding_value, dict) else {}
        supplied = {
            "turn_id": str(binding.get("turn_id") or ""),
            "trace_id": str(binding.get("trace_id") or ""),
            "request_contract_hash": str(
                settlement.get("request_contract_hash") or ""
            ).strip().lower(),
        }
        current = {
            "turn_id": str(job.host_turn_id or ""),
            "trace_id": str(job.host_trace_id or ""),
            "request_contract_hash": str(job.host_request_contract_hash or ""),
        }
        if any(current[key] and current[key] != supplied[key] for key in current):
            return False

        job.host_turn_id = supplied["turn_id"] or None
        job.host_trace_id = supplied["trace_id"] or None
        job.host_request_contract_hash = supplied["request_contract_hash"] or None
        generation_value = settlement.get("generation_context")
        generation = generation_value if isinstance(generation_value, dict) else {}
        job.host_request_expires_at_utc = str(
            generation.get("expires_at_utc") or job.host_request_expires_at_utc or ""
        ) or None
        job.completed_at_utc = None
        job.error = None
        job.status = DAEMON_CHAT_JOB_HOST_PENDING_STATE
        job.phase_result_ready_at_utc = job.phase_result_ready_at_utc or utc_now_iso()
        job.host_finalization_reason = "durable_host_settlement_rebound_after_runtime_rejection"
        job.recovery_disposition = "durable_host_settlement_rebound_after_runtime_rejection"
        self.state.chat_job_failed_count = max(0, self.state.chat_job_failed_count - 1)
        self.state.chat_job_pending_count += 1

        bridge = {**binding}
        bridge.update({
            "schema_version": schema_version("chatgpt_host_bridge_turn"),
            "phase": "host_visible_generation_requested",
            "status": "durable_host_settlement_recovered",
            "pending_request_persisted": True,
            "host_must_generate_visible_reply": True,
            "host_reply_finalization_required": True,
            "host_request_contract_hash": supplied["request_contract_hash"],
            "daemon_request_id": job.request_id,
            "host_generation_policy": generation.get("host_generation_policy") or {},
            "host_generation_rules": generation.get("host_generation_rules") or [],
            "host_generation_context": generation.get("host_generation_context") or {},
            "runtime_summary": generation.get("runtime_summary") or {},
            "session_continuity_commit": generation.get("session_continuity_commit") or {},
        })
        job.result = {
            "ok": True,
            "host_finalization_pending": True,
            "execution_state": DAEMON_CHAT_JOB_HOST_PENDING_STATE,
            "request_id": job.request_id,
            "chatgpt_host_bridge": bridge,
            "recovery_disposition": job.recovery_disposition,
            "settlement_authority": settlement.get("authority"),
            "schema_version": DAEMON_SCHEMA_VERSION,
        }

        state = str(settlement.get("state") or "")
        if state == "consumed":
            self._terminalize_host_finalization_locked(
                job, status="completed", reason="host_visible_reply_finalized"
            )
        elif state == "expired":
            self._terminalize_host_finalization_locked(
                job, status="host_finalization_expired", reason="host_request_expired"
            )
        elif state == "indeterminate":
            self._terminalize_host_finalization_locked(
                job,
                status="host_finalization_rejected",
                reason="host_request_persistence_indeterminate",
            )
        return True

    def _expire_pending_host_job_locked(
        self, job: DaemonChatJob, *, now: datetime | None = None,
    ) -> dict[str, Any]:
        from latka_jazn.core.chatgpt_host_pending_store import (
            HostRequestStoreError, expire_pending_host_request,
        )
        if (self._chat_execution_recovery_required or not job.host_turn_id
                or not job.host_request_contract_hash
                or job.status != DAEMON_CHAT_JOB_HOST_PENDING_STATE):
            raise HostRequestStoreError("host_request_expiry_owner_unverified")
        return expire_pending_host_request(
            self.config.root, turn_id=job.host_turn_id,
            request_contract_hash=job.host_request_contract_hash,
            daemon_request_id=job.request_id,
            owner_guard=lambda: self._host_repair_owner_scope_locked(job),
            now=now,
        )

    def _reconcile_host_finalization_job_locked(self, job: DaemonChatJob) -> bool:
        if job.execution_settlement_pending:
            return False
        changed = False
        if job.status == "failed":
            changed = self._adopt_durable_host_settlement_locked(job)
            if job.terminal():
                return changed
        if job.status != DAEMON_CHAT_JOB_HOST_PENDING_STATE or not job.host_turn_id:
            return changed
        try:
            from latka_jazn.core.chatgpt_host_pending_store import host_request_lifecycle_state

            lifecycle = host_request_lifecycle_state(self.config.root, turn_id=job.host_turn_id)
            if lifecycle.get("state") == "pending" and lifecycle.get("ttl_elapsed") is True:
                lifecycle = self._expire_pending_host_job_locked(job)
        except (OSError, RuntimeError, ValueError, TypeError):
            return False
        contract_hash = str(lifecycle.get("request_contract_hash") or "")
        if contract_hash and contract_hash != str(job.host_request_contract_hash or ""):
            self._terminalize_host_finalization_locked(
                job,
                status="host_finalization_rejected",
                reason="host_request_contract_hash_mismatch_during_recovery",
            )
            return True
        state = str(lifecycle.get("state") or "")
        if state == "consumed":
            # A directory rename proves settlement persistence, not the
            # accepted envelope.  Never mark a daemon job complete when a
            # recovered consumed record lacks an intact final capture.
            from latka_jazn.core.chatgpt_host_pending_store import (
                HostRequestStoreError,
                read_committed_host_request,
            )

            try:
                read_committed_host_request(
                    self.config.root, turn_id=job.host_turn_id
                )
            except HostRequestStoreError:
                self._terminalize_host_finalization_locked(
                    job,
                    status="host_finalization_rejected",
                    reason="committed_host_request_capture_invalid_during_recovery",
                )
                return True
            self._terminalize_host_finalization_locked(
                job,
                status="completed",
                reason="host_visible_reply_finalized",
            )
            return True
        if state == "expired":
            self._terminalize_host_finalization_locked(
                job,
                status="host_finalization_expired",
                reason=str(lifecycle.get("expiration_reason") or "host_request_expired"),
            )
            return True
        if state == "indeterminate":
            self._terminalize_host_finalization_locked(
                job,
                status="host_finalization_rejected",
                reason="host_request_persistence_indeterminate",
            )
            return True
        return changed

    def _phase2_durable_owner_verified_locked(self, job: DaemonChatJob) -> bool:
        """Check exact pending admission under the ledger fence.

        Caller holds both the local job lock and owner-transfer fence.
        Release the ledger fence before acquiring any semantic SQLite lock.
        """
        if not self._chat_authority_claimed:
            return False
        with runtime_sqlite_write_guard(
            self._chat_state_path, timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
        ):
            require_restore_write_allowed(workspace_runtime_path(self.config.root))
            rows = self._read_chat_admission_ledger_locked()
            payload = json.loads(self._chat_state_path.read_text(encoding="utf-8"))
            if (rows is None or not isinstance(payload, dict)
                    or payload.get("jobs") != rows
                    or payload.get("persistence_contract") != "daemon_chat_recovery_metadata/v2"
                    or payload.get("admission_identity_witness_required") is not True
                    or payload.get("execution_daemon_instance_id") != self.daemon_instance_id):
                return False
            row = next((item for item in rows if item["request_id"] == job.request_id), None)
            return bool(
                row is not None
                and row.get("status") == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                and row.get("execution_daemon_instance_id") == self.daemon_instance_id
                and row.get("request_fingerprint") == job.request_fingerprint
                and row.get("admission_owner_sha256") == job.admission_owner_sha256
                and row.get("user_text_sha256") == job.user_text_sha256
                and row.get("session_id") == job.session_id
                and row.get("host_turn_id") == job.host_turn_id
                and row.get("host_trace_id") == job.host_trace_id
                and row.get("host_request_contract_hash") == job.host_request_contract_hash
            )

    def finalize_public_host_candidate(
        self, *, authority: dict[str, Any], candidate: dict[str, Any],
        chat_bridge_meta: dict[str, Any], contract: dict[str, Any],
        host_action_evidence: Any,
        admission_owner_sha256: str | None = None,
    ) -> dict[str, Any]:
        """The owning daemon serializes authority, claim, commit and lifecycle ACK.

        A graceful shutdown uses the same lock. Abrupt process failure still
        relies on the canonical pending/claimed/consumed recovery protocol.
        """
        from latka_jazn.core.chat_command_contract import (
            build_chatgpt_host_presentation_packet, persist_chatgpt_host_visible_reply,
        )
        from latka_jazn.core.chatgpt_host_pending_store import (
            HostRequestStoreError, host_request_lifecycle_state,
            mark_daemon_finalization_notification,
        )
        from latka_jazn.core.host_action_evidence import host_action_evidence_scope

        request_id = str(authority.get("request_id") or "")
        turn_id = str(candidate.get("turn_id") or "")
        trace_id = str(candidate.get("trace_id") or "")
        digest = str(candidate.get("host_request_contract_hash") or "").strip().lower()

        def response(result: dict[str, Any]) -> dict[str, Any]:
            return {"ok": result.get("ok") is True, "request_id": request_id,
                    "daemon_instance_id": self.daemon_instance_id, "result": result}

        def deny(code: str, *, uncertain: bool = False) -> dict[str, Any]:
            return response({
                "ok": False, "accepted": False, "action": "host_diagnostic",
                "error_code": code, "must_not_claim_runtime_voice": True,
                "must_not_replay": True, "recovery_required": uncertain,
            })

        with self._chat_jobs_lock:
            if self.shutdown_requested.is_set() or self.state.status != DAEMON_MARKER_STATUS_ACTIVE:
                return deny("phase2_daemon_not_accepting")
            if getattr(self, "_chat_execution_recovery_required", False):
                return deny("phase2_daemon_recovery_required", uncertain=True)
            if (not request_id or not turn_id or not trace_id
                    or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                    or authority.get("daemon_instance_id") != self.daemon_instance_id
                    or authority.get("turn_id") != turn_id or authority.get("trace_id") != trace_id
                    or authority.get("host_request_contract_hash") != digest):
                return deny("phase2_authority_binding_mismatch")
            job = self.chat_jobs.get(request_id)
            if (not _valid_admission_owner(admission_owner_sha256)
                    or (job is not None and job.admission_owner_sha256 != admission_owner_sha256)):
                return deny("daemon_chat_owner_mismatch")
            if (admission_owner_sha256 is not None
                    and not public_private_context_authorized(self.config.root, admission_owner_sha256)):
                return deny("public_private_context_owner_unverified")
            if (job is None or job.status != DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    or not job.phase_result_ready()
                    or job.host_turn_id != turn_id or job.host_trace_id != trace_id
                    or job.host_request_contract_hash != digest):
                return deny("phase2_daemon_job_not_verified")
            # An initialized, durably claimed owner is a prerequisite, not
            # an optional optimization. Never fall back to a live-cache
            # identity if the backing paths or claim are unavailable.
            if (getattr(self, "_chat_authority_claimed", False) is not True
                    or not isinstance(getattr(self, "_chat_state_path", None), Path)
                    or not isinstance(getattr(self, "_chat_ledger_guard_path", None), Path)):
                self._chat_execution_recovery_required = True
                return deny("phase2_durable_owner_unverified", uncertain=True)
            try:
                # Serialize the complete candidate commit + lifecycle ACK
                # with cooperating first claim/recovery ownership transfer.
                with runtime_sqlite_write_guard(
                    self._phase2_owner_fence_path(), timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                ):
                    try:
                        owner_verified = self._phase2_durable_owner_verified_locked(job)
                    except (OSError, ValueError, TypeError, sqlite3.Error, RecursionError):
                        # Missing, unreadable or malformed durable evidence
                        # is not an invitation to reconstruct it from cache.
                        owner_verified = False
                    if not owner_verified:
                        self._chat_execution_recovery_required = True
                        return deny("phase2_durable_owner_unverified", uncertain=True)
                    lifecycle = host_request_lifecycle_state(self.config.root, turn_id=turn_id)
                    if lifecycle.get("state") == "pending" and lifecycle.get("ttl_elapsed") is True:
                        lifecycle = self._expire_pending_host_job_locked(job)
                    binding = lifecycle.get("binding")
                    if not (
                        lifecycle.get("found") is True and lifecycle.get("state") == "pending"
                        and lifecycle.get("request_contract_hash") == digest
                        and isinstance(binding, dict)
                        and binding.get("daemon_request_id") == request_id
                        and binding.get("daemon_instance_id") == self.daemon_instance_id
                        and binding.get("turn_id") == turn_id and binding.get("trace_id") == trace_id
                        and binding.get("runtime_version") == PACKAGE_VERSION_FULL
                    ):
                        return deny("phase2_durable_binding_not_verified")
                    with host_action_evidence_scope(
                        host_action_evidence, expected_turn_id=turn_id,
                        expected_trace_id=trace_id, expected_request_contract_hash=digest,
                    ):
                        persisted, errors = persist_chatgpt_host_visible_reply(
                            config=self.config, payload=candidate,
                            chat_bridge_meta=chat_bridge_meta, contract=contract,
                        )
                    if errors or not isinstance(persisted, dict):
                        # The durable store, not the caller, determines whether the
                        # failed attempt is pending, expired or indeterminate.
                        lifecycle = host_request_lifecycle_state(self.config.root, turn_id=turn_id)
                        state = lifecycle.get("state")
                        if state in {"claimed", "indeterminate", "consumed"}:
                            return deny("phase2_persistence_recovery_required", uncertain=True)
                        expired = state == "expired"
                        _, notification_error = self.note_host_finalization(
                            request_id=request_id, turn_id=turn_id, trace_id=trace_id,
                            request_contract_hash=digest, outcome="expired" if expired else "rejected",
                            reason="runtime_finalization_rejected",
                            terminal=expired or any("regeneration_budget_exhausted" in x for x in errors),
                        )
                        if notification_error is not None:
                            return deny("phase2_persistence_recovery_required", uncertain=True)
                        return deny("runtime_finalization_rejected")
                    presentation = build_chatgpt_host_presentation_packet(persisted)
                    action = presentation.get("action")
                    if action == "generate_then_finalize":
                        _, error = self.note_host_finalization(
                            request_id=request_id, turn_id=turn_id, trace_id=trace_id,
                            request_contract_hash=digest, outcome="regeneration_requested",
                            reason="host_candidate_regeneration_requested",
                        )
                        if error is not None:
                            return deny("phase2_regeneration_lifecycle_unverified", uncertain=True)
                        persisted["daemon_job_lifecycle"] = {"ok": True, "request_id": request_id}
                        return response(persisted)
                    if action != "display_exact":
                        return deny("phase2_final_not_displayable", uncertain=True)
                    _, error = self.note_public_host_finalization(
                        request_id=request_id, turn_id=turn_id, trace_id=trace_id,
                        request_contract_hash=digest, outcome="accepted",
                        reason="host_visible_reply_finalized", terminal=True,
                        admission_owner_sha256=admission_owner_sha256,
                    )
                    if error is not None:
                        return deny("host_finalization_lifecycle_incomplete", uncertain=True)
                    settlement = mark_daemon_finalization_notification(
                        self.config.root, turn_id=turn_id, request_contract_hash=digest,
                        delivered=True, error=None,
                    )
                    persisted.update(
                        accepted=True, host_finalization_lifecycle_complete=True,
                        daemon_job_lifecycle={"ok": True, "request_id": request_id,
                                              "daemon_instance_id": self.daemon_instance_id},
                        turn_settlement=settlement,
                    )
                    return response(persisted)
            except (HostRequestStoreError, OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
                return deny("phase2_persistence_recovery_required", uncertain=True)

    def note_public_host_finalization(
        self,
        *,
        request_id: str,
        turn_id: str,
        trace_id: str,
        request_contract_hash: str,
        outcome: str,
        reason: str,
        terminal: bool = False,
        admission_owner_sha256: str | None = None,
    ) -> tuple[DaemonChatJob | None, dict[str, Any] | None]:
        """A public ACK cannot manufacture an accepted finalization.

        Hold the job lock across the durable proof check and the existing
        state transition. This does not replace the finalization transaction.
        """
        from latka_jazn.core.chatgpt_host_pending_store import (
            HostRequestStoreError,
            read_committed_host_request,
        )

        with self._chat_jobs_lock:
            job = self.chat_jobs.get(str(request_id))
            if job is None:
                return None, {"ok": False, "error_code": "chat_job_not_found", "request_id": request_id}
            if (not _valid_admission_owner(admission_owner_sha256)
                    or job.admission_owner_sha256 != admission_owner_sha256):
                return None, {"ok": False, "error_code": "daemon_chat_owner_mismatch",
                              "request_id": request_id, "must_not_replay": True}
            if (admission_owner_sha256 is not None
                    and not public_private_context_authorized(self.config.root, admission_owner_sha256)):
                return None, {"ok": False, "error_code": "public_private_context_owner_unverified",
                              "request_id": request_id, "must_not_replay": True}
            with self._host_repair_owner_scope_locked(job) as verified:
                if not verified:
                    return job, {
                        "ok": False, "error_code": "host_finalization_durable_owner_unverified",
                        "request_id": request_id, "recovery_required": True,
                        "must_not_replay": True, "must_not_claim_runtime_voice": True,
                    }
                if str(outcome or "").strip().lower() == "accepted":
                    try:
                        record = read_committed_host_request(self.config.root, turn_id=turn_id)
                    except (HostRequestStoreError, OSError, RuntimeError, ValueError, TypeError):
                        return job, {
                            "ok": False, "error_code": "host_finalization_committed_capture_required",
                            "request_id": request_id,
                        }
                    binding = record.get("binding")
                    digest = str(request_contract_hash or "").strip().lower()
                    if not (
                        isinstance(binding, dict)
                        and digest
                        and record.get("request_contract_hash") == digest
                        and binding.get("daemon_request_id") == request_id
                        and binding.get("turn_id") == turn_id
                        and binding.get("trace_id") == trace_id
                    ):
                        return job, {
                            "ok": False, "error_code": "host_finalization_committed_binding_mismatch",
                            "request_id": request_id,
                        }
                return self.note_host_finalization(
                    request_id=request_id, turn_id=turn_id, trace_id=trace_id,
                    request_contract_hash=request_contract_hash, outcome=outcome,
                    reason=reason, terminal=terminal,
                )

    def _repair_uncertain_accepted_ack_locked(self, job: DaemonChatJob) -> bool:
        """Repair one proven accepted receipt, never republish the live cache.

        The caller holds the job lock. Preserve the instance recovery latch
        even after success: unrelated execution/revocation remains uncertain.
        """
        from latka_jazn.core.chatgpt_host_pending_store import (
            HostRequestStoreError, read_committed_host_request,
        )

        if (not getattr(self, "_chat_authority_claimed", False)
                or not (job.host_settlement_unverified or job.host_ack_recovered)
                or job.execution_settlement_pending or job.status != "completed"):
            return False
        turn_id = str(job.host_turn_id or "")
        trace_id = str(job.host_trace_id or "")
        digest = str(job.host_request_contract_hash or "")
        user_hash = str(job.user_text_sha256 or "")
        if (not turn_id or not trace_id or not job.request_fingerprint
                or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                or re.fullmatch(r"[0-9a-f]{64}", user_hash) is None
                or not _parse_iso_utc(job.completed_at_utc)
                or job.execution_daemon_instance_id != self.daemon_instance_id):
            return False
        try:
            with runtime_sqlite_write_guard(
                self._chat_state_path, timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
            ):
                rows = self._read_chat_admission_ledger_locked()
                payload = json.loads(self._chat_state_path.read_text(encoding="utf-8"))
                witness = self._read_chat_admission_witness_locked()
                if (rows is None or not isinstance(payload, dict)
                        or payload.get("jobs") != rows
                        or payload.get("persistence_contract") != "daemon_chat_recovery_metadata/v2"
                        or payload.get("admission_identity_witness_required") is not True
                        or payload.get("execution_daemon_instance_id") != self.daemon_instance_id
                        or witness != self._chat_admission_identity_witness(rows)):
                    return False
                row = next((item for item in rows if item["request_id"] == job.request_id), None)
                if (row is None or row.get("status") not in {"awaiting_host_finalization", "completed"}
                        or row.get("request_fingerprint") != job.request_fingerprint
                        or row.get("admission_owner_sha256") != job.admission_owner_sha256
                        or row.get("user_text_sha256") != user_hash
                        or row.get("session_id") != job.session_id
                        or row.get("execution_daemon_instance_id") != self.daemon_instance_id
                        or row.get("host_turn_id") != turn_id
                        or row.get("host_trace_id") != trace_id
                        or row.get("host_request_contract_hash") != digest):
                    return False
                # This canonical reader verifies consumed state, capture hash
                # and MessageEnvelope. A caller's "accepted" is not evidence.
                record = read_committed_host_request(self.config.root, turn_id=turn_id)
                binding = record.get("binding")
                accepted_at = record.get("consumed_at_utc")
                if (not isinstance(binding, dict)
                        or record.get("request_contract_hash") != digest
                        or binding.get("daemon_request_id") != job.request_id
                        or binding.get("daemon_instance_id") != self.daemon_instance_id
                        or binding.get("turn_id") != turn_id
                        or binding.get("trace_id") != trace_id
                        or binding.get("user_text_sha256") != user_hash
                        or not isinstance(accepted_at, str) or not _parse_iso_utc(accepted_at)):
                    return False
                # The identity witness covers immutable IDs, fingerprints and
                # owners; none changes. Preserve all other durable rows and
                # the active generation, even if the live cache disagrees.
                row.update(
                    status="completed", error=None, result_error_code=None,
                    recovery_disposition="completed_request_result_unavailable",
                    completed_at_utc=job.completed_at_utc,
                    accepted_finalization_at_utc=accepted_at,
                    host_finalization_reason=self._terminal_metadata_code(
                        job.host_finalization_reason,
                    ) or "host_visible_reply_finalized",
                    host_finalization_attempt_count=job.host_finalization_attempt_count,
                    last_host_attempt_at_utc=job.last_host_attempt_at_utc,
                )
                payload["jobs"] = rows
                write_json_atomic(self._chat_state_path, payload, durable=True)
            job.accepted_finalization_at_utc = accepted_at
            job.host_settlement_unverified = False
            job.host_ack_recovered = True
            return True
        except (HostRequestStoreError, OSError, RuntimeError, ValueError, TypeError,
                sqlite3.Error, RecursionError):
            return False

    def note_host_finalization(
        self,
        *,
        request_id: str,
        turn_id: str,
        trace_id: str,
        request_contract_hash: str,
        outcome: str,
        reason: str,
        terminal: bool = False,
    ) -> tuple[DaemonChatJob | None, dict[str, Any] | None]:
        with self._chat_jobs_lock:
            job = self.chat_jobs.get(str(request_id))
            if job is None:
                return None, {"ok": False, "error_code": "chat_job_not_found", "request_id": request_id}
            if getattr(self, "_chat_execution_recovery_required", True):
                if (str(outcome or "").strip().lower() == "accepted"
                        and str(turn_id or "") == job.host_turn_id
                        and str(trace_id or "") == job.host_trace_id
                        and str(request_contract_hash or "").strip().lower() == job.host_request_contract_hash
                        and self._repair_uncertain_accepted_ack_locked(job)):
                    return job, None
                return job, {
                    "ok": False, "error_code": "host_finalization_job_persist_failed",
                    "request_id": request_id, "recovery_required": True,
                    "must_not_replay": True, "must_not_claim_runtime_voice": True,
                }
            normalized_outcome = str(outcome or "").strip().lower()
            if normalized_outcome not in {
                "accepted", "expired", "replay_rejected", "hash_rejected",
                "rejected", "regeneration_requested",
            }:
                return job, {
                    "ok": False, "error_code": "host_finalization_outcome_invalid",
                    "request_id": request_id,
                }
            if job.status == "failed":
                self._reconcile_host_finalization_job_locked(job)
            expected = {
                "turn_id": str(job.host_turn_id or ""),
                "trace_id": str(job.host_trace_id or ""),
                "request_contract_hash": str(job.host_request_contract_hash or ""),
            }
            supplied = {
                "turn_id": str(turn_id or ""),
                "trace_id": str(trace_id or ""),
                "request_contract_hash": str(request_contract_hash or "").strip().lower(),
            }
            mismatches = [key for key in expected if expected[key] != supplied[key]]
            if mismatches:
                return job, {
                    "ok": False,
                    "error_code": "host_finalization_job_binding_mismatch",
                    "mismatches": mismatches,
                    "request_id": request_id,
                }
            if job.terminal() and normalized_outcome == "accepted":
                if job.status == "completed":
                    # Exactly-once/idempotent ACK: the same bound acceptance may
                    # be retried by the host without mutating counters/reason or
                    # touching any newer turn. Re-persist metadata in case
                    # the previous transition succeeded only in memory.
                    if self._persist_chat_jobs_locked(stage="host_finalization_notification_retry") is not True:
                        self._mark_host_settlement_unverified_locked([job])
                        return job, {"ok": False, "error_code": "host_finalization_job_persist_failed",
                                     "request_id": request_id, "recovery_required": True,
                                     "must_not_replay": True}
                    return job, None
                return job, {
                    "ok": False,
                    "error_code": "host_finalization_already_settled",
                    "request_id": request_id,
                    "job_status": job.status,
                }
            job.last_host_attempt_at_utc = utc_now_iso()
            job.host_finalization_attempt_count += 1
            job.host_finalization_reason = str(reason or normalized_outcome or "host_finalization_attempt")
            if normalized_outcome == "accepted":
                job.host_finalization_attempt_count -= 1
                self._terminalize_host_finalization_locked(
                    job,
                    status="completed",
                    reason=job.host_finalization_reason,
                )
            elif normalized_outcome == "expired":
                job.host_finalization_attempt_count -= 1
                self._terminalize_host_finalization_locked(
                    job,
                    status="host_finalization_expired",
                    reason=job.host_finalization_reason,
                )
            elif normalized_outcome == "replay_rejected":
                self.state.chat_job_host_finalization_replay_rejected_count += 1
            elif normalized_outcome == "hash_rejected":
                self.state.chat_job_host_finalization_hash_rejected_count += 1
            elif normalized_outcome == "rejected" and terminal:
                job.host_finalization_attempt_count -= 1
                self._terminalize_host_finalization_locked(
                    job,
                    status="host_finalization_rejected",
                    reason=job.host_finalization_reason,
                )
            # All outcomes, including regeneration and nonterminal rejection,
            # require a durable ACK. Do not release successors beforehand.
            if self._persist_chat_jobs_locked(stage="host_finalization_notification") is not True:
                self._mark_host_settlement_unverified_locked([job])
                return job, {"ok": False, "error_code": "host_finalization_job_persist_failed",
                             "request_id": request_id, "recovery_required": True,
                             "must_not_replay": True}
            self._advance_host_finalization_waiters_locked(source="host_finalization_notification")
            if getattr(self, "_chat_execution_recovery_required", True):
                return job, {"ok": False, "error_code": "host_finalization_job_persist_failed",
                             "request_id": request_id, "recovery_required": True,
                             "must_not_replay": True}
            return job, None

    def _process_chat_job(
        self,
        job: DaemonChatJob,
        *,
        worker_generation: int | None = None,
    ) -> None:
        pickup_started = time.monotonic()
        session: RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker | None = None
        session_key: str | None = None
        with self._chat_jobs_lock:
            # Only the canonical queued job can acquire execution authority.
            # A duplicate pickup of a running/settled job must not reset its
            # deadline, replace its worker identity or enter the session.
            if self.chat_jobs.get(job.request_id) is not job or job.status != "queued":
                return
            if getattr(self, "_chat_execution_recovery_required", False):
                code = "daemon_chat_execution_recovery_required"
                if job.turn_context is not None:
                    job.turn_context.cancel(reason=code, error_code=code)
                job.status = "failed"
                job.error = code
                job.completed_at_utc = utc_now_iso()
                job.recovery_disposition = "execution_authority_denied_without_replay"
                job.result = {
                    "ok": False, "answer_ok": False, "error_code": code,
                    "request_id": job.request_id, "execution_started": False,
                    "recovery_required": True, "must_not_replay": True,
                    "must_not_resubmit_user_message": True, "must_not_claim_runtime_voice": True,
                    "durable_revocation_verified": False,
                }
                self.state.chat_job_failed_count += 1
                self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
                # No authority was acquired by this queued job. Do not turn
                # its local refusal into a publication of other uncertain rows.
                # Durable admission remains available for explicit recovery.
                job.done_event.set()
                return
            if (worker_generation is not None and self._chat_worker_generation > 0
                    and worker_generation != self._chat_worker_generation):
                # The old consumer may have dequeued just before replacement.
                # This job has not acquired execution authority: return it to
                # the queue, not to the model. Never replay a running job.
                try:
                    self._chat_queue.put_nowait(job)
                except queue.Full:
                    job.status = "failed"
                    job.error = "daemon_stale_worker_queue_full"
                    job.completed_at_utc = utc_now_iso()
                    job.result = {"ok": False, "error_code": job.error,
                                  "request_id": job.request_id, "must_not_replay": True}
                    self.state.chat_job_failed_count += 1
                    self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
                    self._persist_chat_jobs_locked(stage="stale_worker_queue_full")
                    job.done_event.set()
                return
            # Claiming is bounded by the existing durable-fence budget, not
            # the model execution budget. Lock wait counts against claiming;
            # neither an expired nor a cancelled grant may be renewed.
            job.execution_phase = "claiming"
            job.pickup_timings_ms["chat_jobs_lock_wait"] = round(
                (time.monotonic() - pickup_started) * 1000.0, 3
            )
            if job.turn_context is not None:
                job.turn_context.mark_interval(
                    "queue_wait", started_monotonic=job.turn_context.created_monotonic,
                )
                job.turn_context.deadline_monotonic = pickup_started + max(
                    job.turn_context.timeout_seconds, EXECUTION_FENCE_TIMEOUT_MS / 1000.0,
                )
            job.status = "running"
            job.worker_generation = (
                self._chat_worker_generation if worker_generation is None else worker_generation
            )
            job.execution_daemon_instance_id = self.daemon_instance_id
            job.started_at_utc = utc_now_iso()
            job.last_heartbeat_at_utc = job.started_at_utc
            # Persist the exclusive pickup before any session reset, creation,
            # model dispatch or semantic write. Admission alone is not proof
            # that this executor has acquired the right to start.
            persist_started = time.monotonic()
            persisted = self._persist_chat_jobs_locked(stage="job_started")
            job.pickup_timings_ms["durable_claim"] = round(
                (time.monotonic() - persist_started) * 1000.0, 3
            )
            if persisted is not True:
                code = "daemon_chat_execution_authority_persist_failed"
                if job.turn_context is not None:
                    job.turn_context.cancel(reason=code, error_code=code)
                job.status = "failed"
                job.error = code
                job.started_at_utc = None
                job.completed_at_utc = utc_now_iso()
                job.recovery_disposition = "execution_authority_denied_without_replay"
                job.result = {
                    "ok": False,
                    "answer_ok": False,
                    "error_code": code,
                    "request_id": job.request_id,
                    "schema_version": DAEMON_SCHEMA_VERSION,
                    "execution_state": "rejected",
                    "execution_started": False,
                    "automatic_replay_performed": False,
                    "must_not_replay": True,
                    "must_not_resubmit_user_message": True,
                    "must_not_claim_runtime_voice": True,
                }
                self.state.chat_job_failed_count += 1
                self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
                # If this second write also fails, the already durable
                # admission remains authoritative and startup recovery never
                # replays it. Do not retry inference or erase the identity.
                self._persist_chat_jobs_locked(stage="job_execution_authority_rejected")
                job.done_event.set()
                return
            job.execution_settlement_pending = True
            if job.turn_context is not None and job.worker_generation is not None:
                identity_started = time.monotonic()
                identity = process_fingerprint(os.getpid())
                job.pickup_timings_ms["process_identity"] = round(
                    (time.monotonic() - identity_started) * 1000.0, 3
                )
                bind_started = time.monotonic()
                job.turn_context.bind_daemon_execution_authority(DaemonExecutionAuthority(
                    ledger_path=self._chat_state_path,
                    witness_path=self._chat_ledger_guard_path,
                    request_id=job.request_id,
                    request_fingerprint=str(job.request_fingerprint or ""),
                    daemon_instance_id=self.daemon_instance_id,
                    worker_generation=job.worker_generation,
                    turn_id=job.turn_context.turn_id, trace_id=job.turn_context.trace_id,
                    session_id=job.turn_context.session_id,
                    daemon_pid=os.getpid(),
                    daemon_identity_token=str(identity.get("identity_token") or ""),
                ))
                job.pickup_timings_ms["authority_binding"] = round(
                    (time.monotonic() - bind_started) * 1000.0, 3
                )
        if job.turn_context is not None:
            job.turn_context.mark_interval("worker_pickup", started_monotonic=pickup_started)
        try:
            if job.turn_context is not None:
                check_started = time.monotonic()
                authority_reason = job.turn_context.check_daemon_execution_authority()
                job.pickup_timings_ms["authority_verification"] = round(
                    (time.monotonic() - check_started) * 1000.0, 3
                )
                if authority_reason == "execution_timeout":
                    raise RuntimeTurnTimeoutError(
                        command=job.command, phase="claiming",
                        timeout_seconds=max(
                            job.turn_context.timeout_seconds, EXECUTION_FENCE_TIMEOUT_MS / 1000.0,
                        ),
                    )
                if authority_reason is not None:
                    raise RuntimeError(authority_reason)
            if (job.admission_owner_sha256 is not None
                    and not public_private_context_authorized(self.config.root, job.admission_owner_sha256)):
                # Refuse before worker creation, engine hydration, retrieval,
                # wake-state, or any reset of another session's state.
                raise RuntimeError("daemon_session_private_context_owner_unverified")
            with self._chat_jobs_lock:
                if job.terminal():
                    return
                if job.turn_context is not None:
                    if job.turn_context.remaining_seconds() <= 0:
                        raise RuntimeTurnTimeoutError(
                            command=job.command, phase="claiming",
                            timeout_seconds=max(
                                job.turn_context.timeout_seconds, EXECUTION_FENCE_TIMEOUT_MS / 1000.0,
                            ),
                        )
                    job.turn_context.deadline_monotonic = (
                        time.monotonic() + job.turn_context.timeout_seconds
                    )
                job.execution_phase = "session_startup"
            session_init_started = time.monotonic()
            if job.reset_session and job.session_id:
                normalized_reset_id = normalize_daemon_session_id(job.session_id)
                if normalized_reset_id:
                    with self._sessions_lock:
                        previous = self.sessions.pop(normalized_reset_id, None)
                        self._session_last_used_monotonic.pop(normalized_reset_id, None)
                        self._active_session_ids.discard(normalized_reset_id)
                        if previous is not None:
                            self._close_session_worker_async(previous)
            startup_token = _daemon_session_startup_context.set(job.turn_context)
            try:
                session, session_id_source = self.get_session(
                    job.session_id,
                    no_carryover=job.no_carryover,
                    client=job.client,
                )
            except RuntimeError as exc:
                if str(exc) == "execution_timeout" and job.turn_context is not None:
                    raise RuntimeTurnTimeoutError(
                        command=job.command, phase="session_startup",
                        timeout_seconds=job.turn_context.timeout_seconds,
                    ) from exc
                raise
            finally:
                _daemon_session_startup_context.reset(startup_token)
            with self._chat_jobs_lock:
                terminalized_while_initializing = job.terminal()
                if not terminalized_while_initializing:
                    job.active_session_worker = session
                    # A late startup may not renew an expired grant, even
                    # when the watchdog has not yet been scheduled.
                    if job.turn_context is not None:
                        if job.turn_context.remaining_seconds() <= 0:
                            raise RuntimeTurnTimeoutError(
                                command=job.command, phase="session_startup",
                                timeout_seconds=job.turn_context.timeout_seconds,
                            )
                        job.turn_context.deadline_monotonic = (
                            time.monotonic() + job.turn_context.timeout_seconds
                        )
                    job.execution_phase = "executing"
            if terminalized_while_initializing:
                self._retire_session_worker(session)
                return
            session_key = str(getattr(session.state, "session_id", None) or job.session_id or "") or None
            if session_key:
                with self._sessions_lock:
                    self._active_session_ids.add(session_key)
                    self._session_last_used_monotonic[session_key] = time.monotonic()
            if job.turn_context is not None:
                job.turn_context.mark_interval(
                    "session_initialization",
                    started_monotonic=session_init_started,
                    status="completed_or_reused",
                )
            if job.turn_context is not None:
                authority_reason = job.turn_context.check_daemon_execution_authority()
                if authority_reason is not None:
                    raise RuntimeError(authority_reason)
            from latka_jazn.core.local_observations import observe_turn
            with observe_turn(job.turn_metrics):
                result = session.process_user_text(
                    job.user_text,
                    client=job.client,
                    lifecycle="persistent_daemon_async_job",
                    session_id_source=session_id_source,
                    process_reused=True,
                    command=job.command,
                    model_channel_config=job.model_channel_config,
                    _turn_context=job.turn_context,
                    _timeout_seconds_override=job.execution_timeout_seconds,
                    _timeout_profile=job.timeout_profile,
                    _heartbeat_callback=lambda: setattr(job, "last_heartbeat_at_utc", utc_now_iso()),
                )
            with self._chat_jobs_lock:
                if job.terminal():
                    return
                # Settlement retains the existing execution deadline; never
                # renew a grant merely because a worker returned a result.
                job.execution_phase = "settlement"
            if job.turn_context is not None:
                authority_reason = job.turn_context.check_daemon_execution_authority()
                if authority_reason is not None:
                    result.update(ok=False, answer_ok=False, host_finalization_pending=False,
                                  execution_state="rejected", error_code=authority_reason,
                                  final_visible_text="", exact_runtime_text=None,
                                  must_not_replay=True, must_not_claim_runtime_voice=True)
            result["ok"] = bool(result.get("ok", True))
            host_channel = job.admits_host_channel()
            if result.get("host_finalization_pending") is True and not host_channel:
                result.update(ok=False, answer_ok=False, host_finalization_pending=False,
                              execution_state="rejected", must_not_replay=True)
                result["error_code"] = result.get("error_code") or "host_executor_not_authorized"

            # The independent watchdog may have terminalized this job while the
            # session worker was still unwinding.  Never let a late result
            # overwrite the terminal timeout or re-enable semantic persistence.
            with self._chat_jobs_lock:
                if job.terminal():
                    return

            if result["ok"]:
                self.state.turn_count += 1

            marker_sha_source = None
            marker_write_degraded = False
            try:
                marker = self.write_marker()
                marker_sha_source = marker.get("manifest_current_sha256")
            except (OSError, RuntimeError, ValueError, TypeError) as exc:
                marker_write_degraded = True
                self.state.marker_write_failure_count += 1
                self.state.last_marker_write_error = f"{type(exc).__name__}: {exc}"
                append_daemon_process_event(
                    self.config.root,
                    "marker_write_failed_after_turn",
                    request_id=job.request_id,
                    error=self.state.last_marker_write_error,
                )

            result["daemon"] = {
                "schema_version": DAEMON_SCHEMA_VERSION,
                "pid": self.state.pid,
                "host": self.state.host,
                "port": self.state.port,
                "status": self.state.status,
                "last_heartbeat_at_utc": self.state.last_heartbeat_at_utc,
                "marker_path": str(self.marker_path),
                "marker_sha_source": marker_sha_source,
                "marker_write_degraded": marker_write_degraded,
                "request_id": job.request_id,
                "daemon_instance_id": self.daemon_instance_id,
                "async_job": True,
            }
            if host_channel:
                from contextlib import nullcontext
                from latka_jazn.core.chat_command_contract import attach_chatgpt_host_contract

                scope = job.turn_context.publication_scope() if job.turn_context is not None else nullcontext()
                with scope:
                    attach_chatgpt_host_contract(
                        result,
                        config=self.config,
                        user_text=job.user_text,
                        chat_bridge_meta={
                            "client": job.client,
                            "input_kind": "daemon_http",
                            "input_field": job.input_field,
                            "line_index": None,
                            "request_id": job.request_id,
                            "process_lifecycle": "persistent_daemon_async_job",
                        },
                    )
            with self._chat_jobs_lock:
                if job.terminal():
                    return
                if job.turn_context is not None:
                    authority_reason = job.turn_context.check_daemon_execution_authority()
                    if authority_reason is not None:
                        result.update(ok=False, answer_ok=False, host_finalization_pending=False,
                                      execution_state="rejected", error_code=authority_reason,
                                      final_visible_text="", exact_runtime_text=None,
                                      must_not_replay=True, must_not_claim_runtime_voice=True)
                job.result = result
                bridge_value = result.get("chatgpt_host_bridge")
                bridge = bridge_value if isinstance(bridge_value, dict) else {}
                host_pending = bool(
                    result.get("host_finalization_pending") is True
                    and bridge.get("phase") == "host_visible_generation_requested"
                    and bridge.get("pending_request_persisted") is True
                )
                if result["ok"] and host_pending:
                    job.status = DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    job.host_turn_id = str(bridge.get("turn_id") or "") or None
                    job.host_trace_id = str(bridge.get("trace_id") or "") or None
                    job.host_request_contract_hash = str(bridge.get("host_request_contract_hash") or "") or None
                    job.host_request_expires_at_utc = str(bridge.get("pending_request_expires_at_utc") or "") or None
                    job.host_finalization_reason = "phase_1_accepted_awaiting_host_finalization"
                elif result["ok"] and result.get("host_finalization_pending") is True:
                    job.status = "host_finalization_rejected"
                    job.error = str(
                        bridge.get("diagnostic_reason")
                        or bridge.get("status")
                        or "host_finalization_contract_not_persisted"
                    )
                    job.host_finalization_reason = job.error
                    self.state.chat_job_host_finalization_rejected_count += 1
                elif result["ok"]:
                    job.status = "completed"
                    from latka_jazn.core.chat_command_contract import chatgpt_result_has_displayable_runtime_final
                    if (result.get("canonical_persistence_ok") is True
                            and result.get("persistence_degraded") is False
                            and result.get("answer_ok") is True
                            and chatgpt_result_has_displayable_runtime_final(result)):
                        job.accepted_finalization_at_utc = utc_now_iso()
                    self.state.chat_job_completed_count += 1
                else:
                    job.status = "failed"
                    source_error = str(result.get("error_code") or "").strip()
                    if not source_error:
                        # A failed runtime result without a code is not a
                        # transport timeout. Preserve that distinction and
                        # keep the original missing-code evidence explicit.
                        result["error_code"] = "runtime_turn_not_accepted"
                        result["runtime_turn_failure"] = {
                            "diagnostic_code": "runtime_result_failed_without_error_code",
                            "source_error_code_present": False,
                            "execution_state": (
                                str(result.get("execution_state"))
                                if str(result.get("execution_state") or "").isascii()
                                and str(result.get("execution_state") or "").replace("_", "").isalnum()
                                and len(str(result.get("execution_state") or "")) <= 64
                                else "unspecified"
                            ),
                            "answer_ok": result.get("answer_ok") is True,
                            "runtime_truth_gate_ok": (
                                isinstance(result.get("runtime_truth_gate"), dict)
                                and result["runtime_truth_gate"].get("ok") is True
                            ),
                            "contains_user_text": False,
                        }
                    job.error = source_error or "runtime_turn_not_accepted"
                    self.state.chat_job_failed_count += 1
        except RuntimeTurnTimeoutError as exc:
            preserve_dispatch_worker = False
            error = f"{type(exc).__name__}: {exc}"
            hard_termination = (
                dict(session.last_termination)
                if isinstance(session, HardIsolatedRuntimeSessionWorker)
                and isinstance(session.last_termination, dict)
                else None
            )
            with self._chat_jobs_lock:
                # A phase label or liveness alone is
                # not sufficient evidence for worker reuse.
                if (
                    session is not None and type(session) in (
                        RuntimeSessionWorker,
                        HardIsolatedRuntimeSessionWorker,
                    )
                    and job.status == "running"
                    and not job.terminal()
                    and not job.watchdog_terminalized
                    and job.active_session_worker is session
                    and job.turn_context is not None
                    and job.turn_context.cancelled
                    and exc.confirmed_dispatch_refusal(
                        session, job.turn_context,
                    )
                    and (
                        self._chat_worker_generation <= 0
                        or job.worker_generation == self._chat_worker_generation
                    )
                    and not self.shutdown_requested.is_set()
                    and not getattr(
                        self, "_chat_execution_recovery_required", False,
                    )
                ):
                    try:
                        preserve_dispatch_worker = bool(session.usable)
                    except (AttributeError, OSError, RuntimeError, ValueError):
                        preserve_dispatch_worker = False

                if not job.terminal():
                    job.error = error
                    job.result = {
                        "ok": False,
                        "error_code": "execution_timeout",
                        "error": error,
                        "request_id": job.request_id,
                        "execution_timeout_seconds": job.execution_timeout_seconds,
                        "timeout_profile": job.timeout_profile,
                        "timeout_owner": (
                            "hard_isolated_runtime_worker_process"
                            if hard_termination is not None
                            else "runtime_session_worker"
                        ),
                        "hard_worker_process_termination": hard_termination,
                        "timeout_phase": job.execution_phase,
                        "worker_timeout_phase": exc.phase,
                        "phase_timeout_seconds": exc.timeout_seconds,
                        "pickup_timings_ms": dict(job.pickup_timings_ms),
                        "schema_version": DAEMON_SCHEMA_VERSION,
                    }
                    job.status = "execution_timeout"
                    self.state.chat_job_execution_timeout_count += 1
            if session is not None and not preserve_dispatch_worker:
                self._retire_session_worker(session)
        except sqlite3.Error as exc:
            if session is not None:
                self._retire_session_worker(session)
            diagnostics = sqlite_error_diagnostics(exc, operation="daemon_chat_turn")
            error = f"{type(exc).__name__}: {exc}"
            append_daemon_process_event(
                self.config.root,
                "chat_job_sqlite_error",
                request_id=job.request_id,
                session_id=session_key,
                sqlite_errorcode=diagnostics.get("sqlite_errorcode"),
                sqlite_errorname=diagnostics.get("sqlite_errorname"),
                sqlite_version=diagnostics.get("sqlite_version"),
                error=error,
            )
            with self._chat_jobs_lock:
                if not job.terminal():
                    job.error = error
                    job.result = {
                        "ok": False,
                        "error_code": "runtime_sqlite_error",
                        "error": error,
                        "request_id": job.request_id,
                        "sqlite": diagnostics,
                        "recovery_disposition": "session_retired_no_automatic_database_recovery",
                        "schema_version": DAEMON_SCHEMA_VERSION,
                    }
                    job.status = "failed"
                    job.recovery_disposition = "session_retired_no_automatic_database_recovery"
                    self.state.chat_job_failed_count += 1
        except RuntimeWorkerProcessError as exc:
            if session is not None:
                self._retire_session_worker(session)
            error = f"{type(exc).__name__}: {exc}"
            with self._chat_jobs_lock:
                if not job.terminal():
                    job.error = error
                    job.result = {
                        "ok": False,
                        "error_code": exc.error_code,
                        "error": error,
                        "remote_error_type": exc.remote_type,
                        "request_id": job.request_id,
                        "recovery_disposition": "worker_process_retired_without_replay",
                        "schema_version": DAEMON_SCHEMA_VERSION,
                    }
                    job.status = "failed"
                    job.recovery_disposition = "worker_process_retired_without_replay"
                    self.state.chat_job_failed_count += 1
        except RuntimeError as exc:
            error_code = str(exc) if str(exc).startswith("daemon_session_") else "runtime_turn_failed"
            error = f"{type(exc).__name__}: {exc}"
            with self._chat_jobs_lock:
                if not job.terminal():
                    job.error = error
                    job.result = {
                        "ok": False,
                        "error_code": error_code,
                        "error": error,
                        "request_id": job.request_id,
                        "schema_version": DAEMON_SCHEMA_VERSION,
                    }
                    job.status = "failed"
                    self.state.chat_job_failed_count += 1
        except (OSError, ValueError, TypeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            with self._chat_jobs_lock:
                if not job.terminal():
                    job.error = error
                    job.result = {
                        "ok": False,
                        "error_code": "runtime_turn_failed",
                        "error": error,
                        "request_id": job.request_id,
                        "schema_version": DAEMON_SCHEMA_VERSION,
                    }
                    job.status = "failed"
                    self.state.chat_job_failed_count += 1
        finally:
            if session_key:
                with self._sessions_lock:
                    # An old consumer may unwind after a successor has already
                    # registered a different worker for the same session.
                    if self.sessions.get(session_key) is session:
                        self._active_session_ids.discard(session_key)
                        self._session_last_used_monotonic[session_key] = time.monotonic()
            retire_unverified = False
            with self._chat_jobs_lock:
                if not job.done_event.is_set() and not job.watchdog_terminalized:
                    phase_pending = job.status == DAEMON_CHAT_JOB_HOST_PENDING_STATE
                    if phase_pending:
                        job.phase_result_ready_at_utc = utc_now_iso()
                    else:
                        job.completed_at_utc = utc_now_iso()
                        self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
                    if getattr(self, "_chat_execution_recovery_required", False):
                        self._reject_unverified_execution_settlement_locked(job)
                        verified = self._revoke_latched_execution_locked(job)
                        if job.result is not None:
                            job.result["durable_revocation_verified"] = verified
                        retire_unverified = session is not None
                    else:
                        persisted = self._persist_chat_jobs_locked(
                            stage="job_phase_result_ready" if phase_pending else "job_terminal",
                        )
                        if persisted is not True:
                            self._reject_unverified_execution_settlement_locked(job)
                            retire_unverified = session is not None
                    job.execution_settlement_pending = False
                    job.done_event.set()
                if job.active_session_worker is session:
                    job.active_session_worker = None
                if not getattr(self, "_chat_execution_recovery_required", False):
                    self._advance_host_finalization_waiters_locked(source="worker_finally")
            if retire_unverified and session is not None:
                self._retire_session_worker(session)
            try:
                self.write_marker()
            except (OSError, RuntimeError, ValueError, TypeError) as exc:
                self.state.marker_write_failure_count += 1
                self.state.last_marker_write_error = f"{type(exc).__name__}: {exc}"

    def _reject_unverified_execution_settlement_locked(self, job: DaemonChatJob) -> None:
        """Never expose an execution result whose final ledger write was ambiguous.

        The preceding semantic/file effects may already be durable. Do not
        replay, delete them or claim rollback. Preserve request identity and
        host binding for explicit recovery; this instance stops new execution.
        Independent already-accepted phase-2 notification recovery is separate.
        """
        code = "daemon_chat_execution_settlement_unverified"
        self._chat_execution_recovery_required = True
        ipc_failed = self._cancel_execution_context_locked(job, reason=code, code=code)
        if job.status == DAEMON_CHAT_JOB_HOST_PENDING_STATE:
            self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
        elif job.status == "completed":
            self.state.chat_job_completed_count = max(0, self.state.chat_job_completed_count - 1)
        elif job.status == "failed":
            self.state.chat_job_failed_count = max(0, self.state.chat_job_failed_count - 1)
        elif job.status == "host_finalization_rejected":
            self.state.chat_job_host_finalization_rejected_count = max(
                0, self.state.chat_job_host_finalization_rejected_count - 1,
            )
        elif job.status == "execution_timeout":
            self.state.chat_job_execution_timeout_count = max(
                0, self.state.chat_job_execution_timeout_count - 1,
            )
        self.state.chat_job_failed_count += 1
        job.status = "failed"
        job.error = code
        job.completed_at_utc = utc_now_iso()
        job.phase_result_ready_at_utc = None
        job.accepted_finalization_at_utc = None
        job.recovery_disposition = "execution_settlement_unverified_without_replay"
        job.result = {
            "ok": False, "answer_ok": False, "error_code": code,
            "request_id": job.request_id, "execution_state": "rejected",
            "host_finalization_pending": False, "final_visible_text": "",
            "recovery_required": True, "durable_revocation_verified": False,
            "persistence_effects_unknown": True, "must_not_replay": True,
            "must_not_resubmit_user_message": True, "must_not_claim_runtime_voice": True,
        }
        if ipc_failed:
            job.result["ipc_cancellation_signal_failed"] = True

    def _local_timestamp_contract(self, *, reason: str) -> dict[str, Any]:
        return daemon_timestamp_contract(
            self.config,
            network_first=False,
            timeout_seconds=0.0,
            reason=reason,
        )

    def cached_timestamp_contract(self) -> dict[str, Any]:
        with self._timestamp_lock:
            if self._timestamp_contract is not None:
                contract = dict(self._timestamp_contract)
                updated_at = self._timestamp_contract_updated_at_utc
            else:
                contract = self._local_timestamp_contract(reason="status_fast_local_bootstrap")
                updated_at = utc_now_iso()
                self._timestamp_contract = dict(contract)
                self._timestamp_contract_updated_at_utc = updated_at
        contract["daemon_status_fast_path"] = True
        contract["daemon_status_cached_at_utc"] = updated_at
        contract["daemon_status_cache_age_seconds"] = _age_seconds(updated_at)
        contract["daemon_status_refresh_in_progress"] = self.state.timestamp_refresh_in_progress
        return contract

    def refresh_timestamp_contract(self, *, reason: str, background: bool = True, force: bool = False) -> None:
        min_interval = _env_float_value("JAZN_DAEMON_TIMESTAMP_REFRESH_MIN_SECONDS", DEFAULT_TIMESTAMP_BACKGROUND_REFRESH_MIN_SECONDS)
        timeout_seconds = _env_float_value("JAZN_DAEMON_TIMESTAMP_REFRESH_TIMEOUT", DEFAULT_TIMESTAMP_BACKGROUND_REFRESH_TIMEOUT_SECONDS)
        now_monotonic = time.monotonic()
        if not force and now_monotonic - self._last_timestamp_refresh_started_monotonic < min_interval:
            return
        if self.state.timestamp_refresh_in_progress:
            return

        def worker() -> None:
            self.state.timestamp_refresh_in_progress = True
            self._last_timestamp_refresh_started_monotonic = time.monotonic()
            try:
                contract = daemon_timestamp_contract(
                    self.config,
                    network_first=True,
                    timeout_seconds=timeout_seconds,
                    reason=reason,
                )
                with self._timestamp_lock:
                    if contract.get("trusted") is True:
                        self._trusted_timestamp_contract = dict(contract)
                        self._trusted_timestamp_monotonic = time.monotonic()
                    elif self._trusted_timestamp_contract is not None and self._trusted_timestamp_monotonic is not None:
                        hold_seconds = max(0.0, _env_float_value("JAZN_DAEMON_TRUSTED_TIME_HOLD_SECONDS", DEFAULT_DAEMON_TRUSTED_TIME_HOLD_SECONDS))
                        retained = _project_retained_trusted_time(
                            self._trusted_timestamp_contract,
                            elapsed_seconds=time.monotonic() - self._trusted_timestamp_monotonic,
                            reason=reason,
                            hold_seconds=hold_seconds,
                        )
                        if retained is not None:
                            contract = retained
                    self._timestamp_contract = dict(contract)
                    self._timestamp_contract_updated_at_utc = utc_now_iso()
                self.state.timestamp_refresh_count += 1
                self.state.last_timestamp_refresh_at_utc = self._timestamp_contract_updated_at_utc
            except Exception as exc:
                fallback = self._local_timestamp_contract(reason=f"{reason}_refresh_failed")
                fallback["daemon_status_refresh_error"] = f"{type(exc).__name__}: {exc}"
                with self._timestamp_lock:
                    if self._trusted_timestamp_contract is not None and self._trusted_timestamp_monotonic is not None:
                        hold_seconds = max(0.0, _env_float_value("JAZN_DAEMON_TRUSTED_TIME_HOLD_SECONDS", DEFAULT_DAEMON_TRUSTED_TIME_HOLD_SECONDS))
                        retained = _project_retained_trusted_time(
                            self._trusted_timestamp_contract,
                            elapsed_seconds=time.monotonic() - self._trusted_timestamp_monotonic,
                            reason=f"{reason}_exception_retention",
                            hold_seconds=hold_seconds,
                        )
                        if retained is not None:
                            retained["daemon_status_refresh_error"] = fallback["daemon_status_refresh_error"]
                            fallback = retained
                    self._timestamp_contract = dict(fallback)
                    self._timestamp_contract_updated_at_utc = utc_now_iso()
            finally:
                self.state.timestamp_refresh_in_progress = False

        if background:
            self._timestamp_refresh_thread = threading.Thread(target=worker, name="jazn-daemon-time-refresh", daemon=True)
            self._timestamp_refresh_thread.start()
        else:
            worker()

    def install_injected_timestamp_contract(self, *, reason: str) -> dict[str, Any]:
        """Refresh cached time from host-injected env without a network attempt."""
        contract = daemon_timestamp_contract(
            self.config,
            network_first=False,
            timeout_seconds=0.0,
            reason=reason,
        )
        if contract.get("trusted") is not True:
            return {
                "ok": False,
                "error_code": "trusted_time_rejected",
                "timestamp_contract": contract,
            }
        with self._timestamp_lock:
            self._timestamp_contract = dict(contract)
            self._timestamp_contract_updated_at_utc = utc_now_iso()
            self._trusted_timestamp_contract = dict(contract)
            self._trusted_timestamp_monotonic = time.monotonic()
        self.state.timestamp_refresh_count += 1
        self.state.last_timestamp_refresh_at_utc = self._timestamp_contract_updated_at_utc
        return {
            "ok": True,
            "timestamp_contract": dict(contract),
            "cached_at_utc": self._timestamp_contract_updated_at_utc,
        }

    def marker_payload(self, *, status: str | None = None, timestamp_contract: dict[str, Any] | None = None) -> dict[str, Any]:
        self.state.sessions = len(self.sessions)
        self.state.status = status or self.state.status
        chat_jobs = self.chat_job_summary()
        active = build_active_runtime_status(self.config.root, marker_output=self.marker_path)
        timestamp_contract = timestamp_contract or self.cached_timestamp_contract()
        runtime_version = str(active.get("version") or PACKAGE_VERSION)
        active_state = daemon_active_state(
            marker_found=True,
            pid_alive=True,
            ping_ok=True,
            timestamp_trusted=timestamp_contract.get("trusted"),
        )
        time_state = time_trust_state(
            timestamp_trusted=timestamp_contract.get("trusted"),
            timestamp_source=timestamp_contract.get("source"),
            time_error=timestamp_contract.get("error"),
        )
        runtime_write_access_status = build_runtime_write_access_status(
            self.config, initialize=False, deep_verify=False
        ).to_dict()
        payload = {
            **active,
            "schema_version": DAEMON_SCHEMA_VERSION,
            "daemon_instance_id": self.daemon_instance_id,
            "runtime_daemon": {**self.state.to_dict(), "daemon_instance_id": self.daemon_instance_id},
            "active_state": active_state,
            "runtime_active_state": active_state,
            "time_trust_state": time_state,
            "timestamp_contract": timestamp_contract,
            "timestamp_trusted": bool(timestamp_contract.get("trusted")),
            "timestamp_degraded": timestamp_contract.get("trusted") is not True,
            "timestamp_does_not_block_startup": True,
            "runtime_write_access_status": runtime_write_access_status,
            "runtime_write_ready": bool(runtime_write_access_status.get("ok")),
            "runtime_write_verification_mode": runtime_write_access_status.get("verification_mode"),
            "daemon_auth_required": True,
            "daemon_auth_header": DAEMON_AUTH_HEADER,
            "daemon_auth_token_path": str(self.auth_token_path),
            "daemon_max_sessions": self.max_sessions,
            "daemon_session_idle_ttl_seconds": self.session_idle_ttl_seconds,
            "daemon_max_http_workers": self.max_http_workers,
            "daemon_chat_jobs": chat_jobs,
            "rest_cycle_status": self.rest_cycle_status(),
            "memory_sync_status": self.memory_sync_status(),
            "daemon_chat_async_supported": True,
            "daemon_chat_submit_endpoint": "/chat-submit",
            "daemon_chat_result_endpoint_template": "/chat-result/{request_id}",
            "daemon_pid": self.state.pid,
            "process_fingerprint": process_fingerprint(self.state.pid),
            "daemon_host": self.state.host,
            "daemon_port": self.state.port,
            "daemon_url": daemon_url(self.state.host, self.state.port),
            "daemon_status": self.state.status,
            "daemon_started_at_utc": self.state.started_at_utc,
            "last_heartbeat_at_utc": self.state.last_heartbeat_at_utc,
            "heartbeat_interval_seconds": self.heartbeat_interval,
            "runtime_process_active": True,
            "runtime_version": runtime_version,
            "runtime_version_full": PACKAGE_VERSION_FULL,
            "start_file": (find_start_file(self.config.root) or Path(self.config.root).resolve() / "main.py").name,
            "version": runtime_version,
            "truth_boundary": "Ten marker oznacza działający lokalny proces daemonu, gdy PID żyje, heartbeat jest świeży i /status odpowiada z localhost. Zaufanie czasu jest osobnym time_trust_state: brak czasu sieciowego nie blokuje startu, tylko jawnie oznacza lokalny czas maszyny jako niezweryfikowany.",
        }
        fresh, age, threshold = _heartbeat_fresh(payload)
        payload["heartbeat_fresh"] = fresh
        payload["heartbeat_age_seconds"] = age
        payload["heartbeat_fresh_threshold_seconds"] = threshold
        return payload

    def liveness_status_payload(
        self,
        *,
        endpoint: str = "/live",
        latency_ms: int | None = None,
    ) -> dict[str, Any]:
        """Return process identity without touching readiness dependencies.

        Liveness must remain observable while a runtime database, rest-cycle
        status collector, or chat-job reconciliation is temporarily blocked.
        Readiness is intentionally owned by :meth:`lite_status_payload`.
        """

        timestamp_contract = self.cached_timestamp_contract()
        heartbeat_marker = {
            "last_heartbeat_at_utc": self.state.last_heartbeat_at_utc,
            "heartbeat_interval_seconds": self.heartbeat_interval,
        }
        heartbeat_fresh, heartbeat_age, heartbeat_threshold = _heartbeat_fresh(
            heartbeat_marker
        )
        liveness_ok = bool(
            heartbeat_fresh and self.state.status != DAEMON_MARKER_STATUS_STOPPED
        )
        marker_found = self.marker_path.exists()
        active_state = daemon_active_state(
            marker_found=marker_found,
            pid_alive=liveness_ok,
            ping_ok=True,
            timestamp_trusted=timestamp_contract.get("trusted"),
        )
        time_state = time_trust_state(
            timestamp_trusted=timestamp_contract.get("trusted"),
            timestamp_source=timestamp_contract.get("source"),
            time_error=timestamp_contract.get("error"),
        )
        return {
            "schema_version": DAEMON_SCHEMA_VERSION,
            "daemon_instance_id": self.daemon_instance_id,
            "ok": liveness_ok,
            "liveness_ok": liveness_ok,
            "active_state": active_state if liveness_ok else "inactive",
            "runtime_active_state": active_state if liveness_ok else "inactive",
            "time_trust_state": time_state,
            "daemon_pid": self.state.pid,
            "process_fingerprint": process_fingerprint(self.state.pid),
            "daemon_host": self.state.host,
            "daemon_port": self.state.port,
            "runtime_process_active": liveness_ok,
            "runtime_version": PACKAGE_VERSION_FULL,
            "active_root": str(self.config.root),
            "marker_path": str(self.marker_path),
            "marker_found": marker_found,
            "endpoint_ok": True,
            "endpoint": endpoint,
            "status_latency_ms": int(latency_ms or 0),
            "timestamp_trusted": bool(timestamp_contract.get("trusted")),
            "timestamp_degraded": timestamp_contract.get("trusted") is not True,
            "timestamp_does_not_block_startup": True,
            "timestamp_contract": timestamp_contract,
            "heartbeat_fresh": heartbeat_fresh,
            "heartbeat_age_seconds": heartbeat_age,
            "heartbeat_fresh_threshold_seconds": heartbeat_threshold,
            "last_heartbeat_at_utc": self.state.last_heartbeat_at_utc,
            "heartbeat_interval_seconds": self.heartbeat_interval,
            "request_count": self.state.request_count,
            "turn_count": self.state.turn_count,
            "uptime_seconds": self.state.uptime_seconds(),
            "truth_boundary": (
                "Liveness confirms only the daemon process identity and fresh heartbeat. "
                "Use /ready or /status-lite for runtime-write, chat-worker and subsystem readiness."
            ),
        }

    def lite_status_payload(
        self,
        *,
        endpoint: str = "/ready",
        latency_ms: int | None = None,
    ) -> dict[str, Any]:
        timestamp_contract = self.cached_timestamp_contract()
        chat_jobs = self.chat_job_summary()
        heartbeat_marker = {
            "last_heartbeat_at_utc": self.state.last_heartbeat_at_utc,
            "heartbeat_interval_seconds": self.heartbeat_interval,
        }
        heartbeat_fresh, heartbeat_age, heartbeat_threshold = _heartbeat_fresh(heartbeat_marker)
        liveness_ok = bool(
            heartbeat_fresh and self.state.status != DAEMON_MARKER_STATUS_STOPPED
        )
        marker_found = self.marker_path.exists()
        runtime_write = build_runtime_write_access_status(
            self.config, initialize=False, deep_verify=False
        ).to_dict()
        from latka_jazn.core.local_observations import snapshot
        worker_state = str(chat_jobs.get("worker_state") or "unknown")
        worker_ready = worker_state in {"not_started_lazy", "starting", "alive"}
        readiness_reasons: list[str] = []
        if not liveness_ok:
            readiness_reasons.append("liveness_failed")
        if not marker_found:
            readiness_reasons.append("active_marker_missing")
        if not runtime_write.get("ok"):
            readiness_reasons.append("runtime_write_not_ready")
        if not worker_ready:
            readiness_reasons.append("chat_worker_not_ready")
        if (getattr(self, "_background_owner_bootstrap_requested", False)
                and (not self._chat_authority_claimed or self._chat_execution_recovery_required)):
            readiness_reasons.append("daemon_background_owner_not_ready")
        readiness_ok = not readiness_reasons
        active_state = daemon_active_state(
            marker_found=marker_found,
            pid_alive=liveness_ok,
            ping_ok=True,
            timestamp_trusted=timestamp_contract.get("trusted"),
        )
        time_state = time_trust_state(
            timestamp_trusted=timestamp_contract.get("trusted"),
            timestamp_source=timestamp_contract.get("source"),
            time_error=timestamp_contract.get("error"),
        )
        return {
            "schema_version": DAEMON_SCHEMA_VERSION,
            "daemon_instance_id": self.daemon_instance_id,
            "ok": readiness_ok,
            "liveness_ok": liveness_ok,
            "readiness_ok": readiness_ok,
            "service_readiness_state": "ready" if readiness_ok else "not_ready",
            "readiness_reasons": readiness_reasons,
            "active_state": active_state if liveness_ok else "inactive",
            "runtime_active_state": active_state if liveness_ok else "inactive",
            "time_trust_state": time_state,
            "daemon_pid": self.state.pid,
            "process_fingerprint": process_fingerprint(self.state.pid),
            "daemon_host": self.state.host,
            "daemon_port": self.state.port,
            "runtime_process_active": liveness_ok,
            "runtime_version": PACKAGE_VERSION_FULL,
            "active_root": str(self.config.root),
            "marker_path": str(self.marker_path),
            "marker_found": marker_found,
            "endpoint_ok": True,
            "endpoint": endpoint,
            "status_latency_ms": int(latency_ms or 0),
            "timestamp_trusted": bool(timestamp_contract.get("trusted")),
            "timestamp_degraded": timestamp_contract.get("trusted") is not True,
            "timestamp_does_not_block_startup": True,
            "timestamp_contract": timestamp_contract,
            "heartbeat_fresh": heartbeat_fresh,
            "heartbeat_age_seconds": heartbeat_age,
            "heartbeat_fresh_threshold_seconds": heartbeat_threshold,
            "last_heartbeat_at_utc": self.state.last_heartbeat_at_utc,
            "heartbeat_interval_seconds": self.heartbeat_interval,
            "request_count": self.state.request_count,
            "turn_count": self.state.turn_count,
            "sessions": len(self.sessions),
            "daemon_max_sessions": self.max_sessions,
            "daemon_session_idle_ttl_seconds": self.session_idle_ttl_seconds,
            "daemon_auth_required": True,
            "daemon_chat_jobs": chat_jobs,
            "rest_cycle_status": self.rest_cycle_status(),
            "memory_sync_status": self.memory_sync_status(),
            "runtime_write_access_status": runtime_write,
            "local_observations": snapshot(self.config.root),
            "runtime_write_ready": bool(runtime_write.get("ok")),
            "runtime_write_verification_mode": runtime_write.get("verification_mode"),
            "daemon_chat_async_supported": True,
            "uptime_seconds": self.state.uptime_seconds(),
            "truth_boundary": (
                "Liveness reports only the process/heartbeat. Readiness additionally requires "
                "the active marker, a usable chat worker and a metadata-only read probe of "
                "the critical runtime-write databases. Full SQLite integrity checks remain "
                "reserved for doctor and explicit validation commands."
            ),
        }

    def write_marker(self, *, status: str | None = None, timestamp_contract: dict[str, Any] | None = None) -> dict[str, Any]:
        self.state.touch()
        payload = self.marker_payload(status=status, timestamp_contract=timestamp_contract)
        with _DAEMON_MARKER_WRITE_LOCK:
            if not self.shutdown_requested.is_set():
                write_json_atomic(self.marker_path, payload)
                daemon_pid_path(self.config.root).parent.mkdir(parents=True, exist_ok=True)
                daemon_pid_path(self.config.root).write_text(str(self.state.pid), encoding="utf-8")
        return payload

    def start_heartbeat(self) -> None:
        def loop() -> None:
            while not self.shutdown_requested.is_set():
                try:
                    self._retry_retired_process_cleanup()
                    self.refresh_timestamp_contract(
                        reason="heartbeat_background", background=True
                    )
                    marker = self.write_marker()
                    self.state.last_successful_heartbeat_at_utc = (
                        marker.get("last_heartbeat_at_utc") or utc_now_iso()
                    )
                    self.state.last_heartbeat_error = None
                    _emit_visible_daemon_event(
                        "heartbeat",
                        active_state=marker.get("active_state"),
                        heartbeat_at_utc=marker.get("last_heartbeat_at_utc"),
                        turn_count=self.state.turn_count,
                        request_count=self.state.request_count,
                    )
                except (OSError, RuntimeError, ValueError, TypeError) as exc:
                    self.state.heartbeat_failure_count += 1
                    self.state.last_heartbeat_error = f"{type(exc).__name__}: {exc}"
                    append_daemon_process_event(
                        self.config.root,
                        "heartbeat_failed",
                        failure_count=self.state.heartbeat_failure_count,
                        error=self.state.last_heartbeat_error,
                    )
                self.shutdown_requested.wait(self.heartbeat_interval)

        self._heartbeat_thread = threading.Thread(
            target=loop, name="jazn-daemon-heartbeat", daemon=True
        )
        self._heartbeat_thread.start()

    def close_sessions(self) -> None:
        with self._chat_jobs_lock:
            self.shutdown_requested.set()
        if self.rest_cycle_controller is not None:
            try:
                self.rest_cycle_controller.stop()
            except Exception as exc:
                self._rest_cycle_init_error = f"shutdown:{type(exc).__name__}: {exc}"
        if self.memory_sync_controller is not None:
            try:
                self.memory_sync_controller.stop(join_timeout_seconds=2.0)
            except (OSError, RuntimeError, TypeError, ValueError) as exc:
                self._memory_sync_init_error = f"shutdown:{type(exc).__name__}: {exc}"
        try:
            self._chat_queue.put_nowait(None)
        except queue.Full:
            pass
        chat_worker_thread = self._chat_worker_thread
        watchdog_thread = self._chat_watchdog_thread
        if watchdog_thread is not None and watchdog_thread.is_alive():
            watchdog_thread.join(timeout=1.0)
        worker_alive = bool(chat_worker_thread is not None and chat_worker_thread.is_alive())
        if worker_alive and chat_worker_thread is not None:
            chat_worker_thread.join(timeout=5.0)
        worker_alive = bool(
            self._chat_worker_thread is not None
            and self._chat_worker_thread.is_alive()
        )
        if worker_alive:
            self.state.status = "shutdown_degraded"
            self._chat_worker_error = self._chat_worker_error or "chat_worker_shutdown_timeout"
        # Drain what could finish normally first. Revoke any remaining running
        # jobs before disposing of their sessions; pending host phase-2 jobs
        # retain their existing restart contract and are not replayed.
        with self._chat_jobs_lock:
            unsettled = [job for job in self.chat_jobs.values() if job.status == "running"]
            for job in unsettled:
                reason = "daemon_shutdown_execution_revoked"
                ipc_failed = self._cancel_execution_context_locked(job, reason=reason, code=reason)
                job.status = "cancelled"
                job.error = reason
                job.completed_at_utc = utc_now_iso()
                job.recovery_disposition = "shutdown_cancelled_without_replay"
                job.result = {"ok": False, "error_code": reason, "request_id": job.request_id,
                              "must_not_replay": True, "must_not_resubmit_user_message": True}
                if ipc_failed:
                    job.result["ipc_cancellation_signal_failed"] = True
                self.state.chat_job_cancelled_count += 1
                self.state.chat_job_pending_count = max(0, self.state.chat_job_pending_count - 1)
            if unsettled:
                if getattr(self, "_chat_execution_recovery_required", False):
                    for job in unsettled:
                        verified = self._revoke_latched_execution_locked(job)
                        if job.result is not None:
                            job.result.update(recovery_required=True, durable_revocation_verified=verified,
                                              must_not_claim_runtime_voice=True)
                elif self._persist_chat_jobs_locked(stage="shutdown_execution_revoked") is not True:
                    self._chat_execution_recovery_required = True
                    for job in unsettled:
                        if job.result is not None:
                            job.result.update(recovery_required=True, durable_revocation_verified=False)
                for job in unsettled:
                    job.execution_settlement_pending = False
                    job.done_event.set()
            # A recovery latch denotes unresolved durable authority, not a
            # clean shutdown. Even a verified single-row revocation cannot
            # clear uncertainty about the rest of the ledger.
            if self._chat_execution_recovery_required:
                self.state.status = "shutdown_degraded"
        with self._session_admission:
            self._session_admission.notify_all()
            sessions = list(self.sessions.values())
            for session in sessions:
                if isinstance(session, HardIsolatedRuntimeSessionWorker):
                    self._schedule_retired_process_cleanup(session)
            self.sessions.clear()
            self._session_last_used_monotonic.clear()
            self._active_session_ids.clear()
        for session in sessions:
            if isinstance(session, HardIsolatedRuntimeSessionWorker):
                continue
            if worker_alive:
                self._close_session_worker_async(session)
                continue
            try:
                self._discard_session_worker(session)
            except (RuntimeError, OSError, TimeoutError):
                continue

        # Do not silently drop retired children at shutdown.
        # This is a bounded recovery pass, not proof of process exit.
        recovery_deadline = time.monotonic() + 2.0

        while self._process_cleanup_pending():
            remaining = recovery_deadline - time.monotonic()

            if remaining <= 0:
                self.state.status = "shutdown_degraded"
                self._continue_shutdown_recovery()
                break

            self._retry_retired_process_cleanup()
            time.sleep(min(0.05, remaining))

    def _process_cleanup_pending(self) -> bool:
        # Match the order of the admission-to-recovery handoff.
        with self._sessions_lock, self._retired_process_lock:
            return self._session_starting or bool(self._retired_process_workers)

    def _continue_shutdown_recovery(self) -> None:
        # The heartbeat stops at shutdown. Drive the same bounded recovery
        # queue while this host can still release the outstanding handles.
        def drain() -> None:
            while self._process_cleanup_pending():
                self._retry_retired_process_cleanup()
                time.sleep(0.1)

        with self._retired_process_lock:
            thread = self._shutdown_recovery_thread
            if thread is None or not thread.is_alive():
                thread = threading.Thread(target=drain, daemon=True, name="jazn-shutdown-recovery")
                thread.start()
                self._shutdown_recovery_thread = thread


class JaznDaemonHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    PUBLIC_STATUS_PATHS = {"/live", "/liveness", "/ready", "/status-lite", "/readiness"}

    def _daemon_server(self) -> JaznDaemonServer:
        if not isinstance(self.server, JaznDaemonServer):
            raise RuntimeError("jazn_daemon_handler_requires_jazn_server")
        return self.server

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return

    def _loopback_only(self) -> bool:
        host = str(self.client_address[0])
        if host in LOOPBACK_CLIENTS or host.startswith("127."):
            return True
        self._json_response(
            {"ok": False, "error": "daemon accepts loopback clients only", "client": host},
            status=HTTPStatus.FORBIDDEN,
        )
        return False

    def _authenticated(self, *, mutating: bool = False) -> bool:
        if mutating and self.headers.get("Origin"):
            self._daemon_server().state.auth_failure_count += 1
            self._drain_bounded_request_body()
            self._json_response(
                {"ok": False, "error_code": "browser_origin_not_allowed"},
                status=HTTPStatus.FORBIDDEN,
            )
            return False
        supplied = str(self.headers.get(DAEMON_AUTH_HEADER) or "").strip()
        if not supplied:
            authorization = str(self.headers.get("Authorization") or "").strip()
            if authorization.lower().startswith("bearer "):
                supplied = authorization[7:].strip()
        if supplied and secrets.compare_digest(supplied, self._daemon_server().auth_token):
            return True
        self._daemon_server().state.auth_failure_count += 1
        self._drain_bounded_request_body()
        self._json_response(
            {"ok": False, "error_code": "daemon_auth_required"},
            status=HTTPStatus.UNAUTHORIZED,
        )
        return False

    def _drain_bounded_request_body(self) -> None:
        """Boundedly consume a POST body before closing an HTTP connection.

        Windows may reset a connection when a reply closes a socket with unread
        request bytes. This applies to valid shutdown acknowledgements as well
        as rejected requests. Keep a short socket deadline for slow clients.
        """

        raw_values = self.headers.get_all("Content-Length") or []
        if len(raw_values) != 1:
            return
        try:
            remaining = int(raw_values[0])
        except (TypeError, ValueError):
            return
        max_body = _env_int_value("JAZN_DAEMON_MAX_BODY_BYTES", DAEMON_MAX_BODY_BYTES)
        if remaining <= 0 or remaining > max_body:
            return
        previous_timeout = self.connection.gettimeout()
        try:
            self.connection.settimeout(0.05)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 64 * 1024))
                if not chunk:
                    break
                remaining -= len(chunk)
        except (ConnectionResetError, ConnectionAbortedError, socket.timeout, OSError):
            return
        finally:
            try:
                self.connection.settimeout(previous_timeout)
            except OSError:
                pass

    def _read_json_or_text(self) -> Any:
        raw_values = self.headers.get_all("Content-Length") or []
        if len(raw_values) > 1:
            return {"__daemon_error__": "multiple_content_length_headers"}
        raw_length = raw_values[0] if raw_values else "0"
        try:
            length = int(raw_length)
        except (TypeError, ValueError):
            return {"__daemon_error__": "invalid_content_length", "received": str(raw_length)}
        if length < 0:
            return {"__daemon_error__": "negative_content_length", "received_bytes": length}
        max_body = _env_int_value("JAZN_DAEMON_MAX_BODY_BYTES", DAEMON_MAX_BODY_BYTES)
        if length > max_body:
            return {
                "__daemon_error__": "body_too_large",
                "max_body_bytes": max_body,
                "received_bytes": length,
            }
        if self.headers.get("Transfer-Encoding"):
            return {"__daemon_error__": "transfer_encoding_not_supported"}
        raw = self.rfile.read(length) if length else b""
        if len(raw) != length:
            return {
                "__daemon_error__": "request_body_truncated",
                "expected_bytes": length,
                "received_bytes": len(raw),
            }
        if not raw:
            return {}
        try:
            text = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            return {
                "__daemon_error__": "invalid_utf8",
                "start": exc.start,
                "end": exc.end,
            }
        content_type = str(self.headers.get("Content-Type") or "").lower()
        if "application/json" in content_type:
            try:
                return json.loads(text)
            except json.JSONDecodeError as exc:
                return {
                    "__daemon_error__": "invalid_json_payload",
                    "line": exc.lineno,
                    "column": exc.colno,
                }
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    def _record_response_write_failure(
        self, payload: dict[str, Any], *, status: int, stage: str, exc: OSError,
    ) -> None:
        # Never retain raw request IDs, query strings, text or exception messages.
        path = getattr(self, "path", "").partition("?")[0]
        endpoint = "/chat-result" if path.startswith("/chat-result/") else (
            path if path in {"/chat-result", "/chat-submit", "/chat", "/message",
                             "/host-finalize", "/chat-finalization", "/shutdown",
                             "/live", "/liveness", "/ready", "/readiness",
                             "/status", "/status-lite", "/health"} else "other"
        )
        job = payload.get("daemon_job")
        request_id = job.get("request_id") if isinstance(job, dict) else payload.get("request_id")
        request_hash = (hashlib.sha256(request_id.encode("utf-8")).hexdigest()
                        if isinstance(request_id, str) and request_id else None)
        state = self._daemon_server().state
        with _DAEMON_PROCESS_EVENT_LOCK:
            state.response_write_error_count += 1
            state.last_response_write_error = f"{type(exc).__name__}: daemon response delivery failed"
            state.last_response_write_failure = {
                "endpoint": endpoint, "http_status": int(status), "stage": stage,
                "error_type": type(exc).__name__, "request_id_sha256": request_hash,
                "timestamp_utc": utc_now_iso(), "delivery_confirmed": False,
            }

    def _json_response(self, payload: dict[str, Any], *, status: int = 200) -> None:
        # Wire serialization must preserve the exact accepted body and IDs.
        data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        stage = "headers"
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            stage = "body"
            self.wfile.write(data)
            stage = "flush"
            self.wfile.flush()
            self.close_connection = True
        except OSError as exc:
            self.close_connection = True
            self._record_response_write_failure(payload, status=status, stage=stage, exc=exc)

    def _request_path_and_query(self) -> tuple[str, dict[str, list[str]]]:
        parsed = urllib.parse.urlsplit(self.path)
        return parsed.path, urllib.parse.parse_qs(parsed.query, keep_blank_values=False)

    def _chat_job_response(self, job: DaemonChatJob, *, created: bool, force_envelope: bool = False) -> None:
        server = self._daemon_server()
        with server._chat_jobs_lock:
            summary = server.chat_job_summary()
            snapshot = job.snapshot(include_result=True)
            snapshot["daemon_instance_id"] = server.daemon_instance_id
            # This response is already owner-checked and authenticated.
            snapshot["request_fingerprint"] = job.request_fingerprint
            snapshot["created"] = bool(created)
            snapshot["idempotent_replay"] = not bool(created)
            snapshot["daemon_chat_jobs"] = summary
            snapshot["runtime_daemon"] = server.state.to_dict()
            value = snapshot.get("result")
            result = dict(value) if isinstance(value, dict) else None
        # The HTTP writer uses one snapshot, never re-reads mutable job state
        # after releasing the owning daemon's lock.
        if result is not None and not force_envelope:
            if snapshot["job_status"] == "completed" or snapshot["phase_result_ready"]:
                result.setdefault("ok", True)
                result["daemon_job"] = snapshot
                self._json_response(result, status=HTTPStatus.OK)
                return
            if snapshot["done"]:
                result["daemon_job"] = snapshot
                self._json_response(result, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return
        self._json_response(
            snapshot,
            status=HTTPStatus.OK if snapshot["done"] or snapshot["phase_result_ready"] else HTTPStatus.ACCEPTED,
        )

    def _admission_owner_header(self) -> str | None:
        # Called only after loopback and daemon-token checks. Duplicate,
        # empty and malformed headers never degrade to the ownerless route.
        values = self.headers.get_all(ADMISSION_OWNER_HEADER) or []
        if not values:
            return None
        if len(values) != 1 or not values[0] or not _valid_admission_owner(values[0]):
            raise _ChatAdmissionOwnerError("invalid_admission_owner")
        return str(values[0])

    def _submit_chat_job_from_payload(
        self, payload: Any, *, admission_owner_sha256: str | None = None,
    ) -> tuple[DaemonChatJob | None, bool, dict[str, Any] | None]:
        if isinstance(payload, dict) and "admission_owner_sha256" in payload:
            return None, False, {"ok": False, "error_code": "admission_owner_body_not_allowed"}
        if isinstance(payload, dict) and payload.get("__daemon_error__"):
            error_code = str(payload.get("__daemon_error__"))
            return None, False, {"ok": False, "error_code": error_code, **payload}
        if (isinstance(payload, dict) and payload.get("client") == "secure_mcp_gateway"
                and "expected_daemon_instance_id" not in payload):
            return None, False, {"ok": False, "accepted": False,
                                 "error_code": "daemon_instance_pin_required",
                                 "request_id": payload.get("request_id"),
                                 "must_not_resubmit_user_message": True}
        if isinstance(payload, dict) and "expected_daemon_instance_id" in payload:
            try:
                expected = validate_expected_daemon_instance(payload["expected_daemon_instance_id"])
            except ValueError:
                return None, False, {"ok": False, "accepted": False,
                                     "error_code": "invalid_expected_daemon_instance",
                                     "must_not_resubmit_user_message": True}
            # The process instance is immutable for this server's lifetime.
            # Reject before looking up or creating any job in a replacement daemon.
            if expected != self._daemon_server().daemon_instance_id:
                return None, False, {"ok": False, "accepted": False,
                                     "error_code": "daemon_instance_mismatch",
                                     "request_id": payload.get("request_id"),
                                     "must_not_resubmit_user_message": True}
        user_text, input_field = extract_daemon_user_text(payload)
        if not user_text:
            return None, False, {"ok": False, "error_code": "empty_message", "input_field": input_field}
        session_id = payload.get("session_id") if isinstance(payload, dict) else None
        try:
            session_id = normalize_daemon_session_id(str(session_id) if session_id is not None else None)
        except ValueError as exc:
            return None, False, {"ok": False, "error_code": str(exc)}
        no_carryover = bool(payload.get("no_carryover")) if isinstance(payload, dict) else False
        client = str(payload.get("client") or "daemon_http") if isinstance(payload, dict) else "daemon_http"
        command = str(payload.get("command") or "--chat") if isinstance(payload, dict) else "--chat"
        model_channel_config = (
            payload.get("model_channel_config")
            if isinstance(payload, dict) and isinstance(payload.get("model_channel_config"), dict)
            else {}
        )
        reset_session = bool(payload.get("reset_session")) if isinstance(payload, dict) else False
        request_id = payload.get("request_id") if isinstance(payload, dict) else None
        return self._daemon_server().submit_chat_job(
            user_text=user_text,
            input_field=input_field,
            session_id=session_id,
            no_carryover=no_carryover,
            client=client,
            command=command,
            model_channel_config=model_channel_config,
            reset_session=reset_session,
            request_id=str(request_id).strip() if request_id else None,
            admission_owner_sha256=admission_owner_sha256,
        )

    def do_GET(self) -> None:
        if not self._loopback_only():
            return
        started = time.perf_counter()
        path, query = self._request_path_and_query()
        if path not in self.PUBLIC_STATUS_PATHS and not self._authenticated(mutating=False):
            return
        if path.startswith("/chat-result/") or path == "/chat-result":
            request_id = urllib.parse.unquote(path.removeprefix("/chat-result/")).strip() if path.startswith("/chat-result/") else ""
            if not request_id:
                request_id = str((query.get("request_id") or [""])[0]).strip()
            if not request_id:
                self._json_response({"ok": False, "error_code": "missing_request_id"}, status=HTTPStatus.BAD_REQUEST)
                return
            server = self._daemon_server()
            try:
                owner = self._admission_owner_header()
                job = server.get_chat_job(request_id, admission_owner_sha256=owner)
            except _ChatAdmissionOwnerError as exc:
                self._json_response({"ok": False, "error_code": str(exc),
                                     "must_not_resubmit_user_message": True},
                                    status=HTTPStatus.FORBIDDEN)
                return
            except _ChatAdmissionLedgerError as exc:
                # Absence is not proven. Return no result or new authority.
                self._json_response({
                    "ok": False, "error_code": str(exc), "request_id": request_id,
                    "daemon_instance_id": server.daemon_instance_id,
                    "admission_history_verified": False,
                    "must_not_resubmit_user_message": True,
                }, status=HTTPStatus.SERVICE_UNAVAILABLE)
                return
            if job is None:
                self._json_response({"ok": False, "error_code": "chat_job_not_found", "request_id": request_id}, status=HTTPStatus.NOT_FOUND)
                return
            self._chat_job_response(job, created=False, force_envelope=True)
            return
        if path == "/active-memory-evidence":
            # Existing daemon auth and loopback-only policy apply first.
            from latka_jazn.core.active_memory_evidence import build_active_memory_payload
            values = query.get("nonce") or []
            if len(values) != 1 or re.fullmatch(r"[0-9a-f]{32}", values[0]) is None:
                self._json_response({"ok": False, "error_code": "invalid_evidence_nonce"}, status=HTTPStatus.BAD_REQUEST)
                return
            server = self._daemon_server()
            payload = build_active_memory_payload(
                server.config,
                liveness=server.liveness_status_payload(endpoint=path),
                nonce=values[0],
                token=server.auth_token,
            )
            self._json_response(payload)
            return
        if path == "/chat-jobs":
            self._json_response({"ok": True, "daemon_chat_jobs": self._daemon_server().chat_job_summary()})
            return
        if path in {"/live", "/liveness"}:
            latency_ms = int((time.perf_counter() - started) * 1000)
            self._daemon_server().state.note_request(latency_ms=latency_ms)
            payload = self._daemon_server().liveness_status_payload(
                endpoint=path, latency_ms=latency_ms
            )
            self._json_response(payload)
            return
        if path in {"/ready", "/status-lite", "/readiness"}:
            latency_ms = int((time.perf_counter() - started) * 1000)
            self._daemon_server().state.note_request(latency_ms=latency_ms)
            payload = self._daemon_server().lite_status_payload(endpoint=path, latency_ms=latency_ms)
            self._json_response(payload)
            return
        if path in {"/", "/status", "/health"}:
            payload = self._daemon_server().write_marker()
            latency_ms = int((time.perf_counter() - started) * 1000)
            self._daemon_server().state.note_request(latency_ms=latency_ms)
            payload["endpoint_ok"] = True
            payload["ok"] = payload.get("active_state") == "active_trusted"
            payload["endpoint"] = path
            payload["status_latency_ms"] = latency_ms
            self._json_response(payload)
            return
        if path == "/refresh-time":
            self._json_response(
                {"ok": False, "error_code": "method_not_allowed", "allowed": ["POST"]},
                status=HTTPStatus.METHOD_NOT_ALLOWED,
            )
            return
        if path == "/runtime-write-status":
            latency_ms = int((time.perf_counter() - started) * 1000)
            self._daemon_server().state.note_request(latency_ms=latency_ms)
            payload = build_runtime_write_access_status(self._daemon_server().config, initialize=False).to_dict()
            payload["endpoint"] = path
            payload["status_latency_ms"] = latency_ms
            self._json_response(payload)
            return
        self._json_response({"ok": False, "error": "not_found", "path": path}, status=404)

    def do_POST(self) -> None:
        if not self._loopback_only():
            return
        path, _query = self._request_path_and_query()
        if not self._authenticated(mutating=True):
            return
        self._daemon_server().state.note_request()
        owner: str | None = None
        if is_admission_owner_endpoint(path):
            try:
                owner = self._admission_owner_header()
            except _ChatAdmissionOwnerError as exc:
                self._drain_bounded_request_body()
                self._json_response({"ok": False, "error_code": str(exc)},
                                    status=HTTPStatus.FORBIDDEN)
                return
        if path == "/host-finalize":
            payload_in = self._read_json_or_text()
            if (not isinstance(payload_in, dict)
                    or payload_in.get("__daemon_error__")
                    or any(not isinstance(payload_in.get(key), dict)
                           for key in ("authority", "candidate", "chat_bridge_meta", "contract"))):
                self._json_response({"ok": False, "error_code": "invalid_phase2_payload"},
                                    status=HTTPStatus.BAD_REQUEST)
                return
            response = self._daemon_server().finalize_public_host_candidate(
                authority=payload_in["authority"], candidate=payload_in["candidate"],
                chat_bridge_meta=payload_in["chat_bridge_meta"], contract=payload_in["contract"],
                host_action_evidence=payload_in.get("host_action_evidence"),
                admission_owner_sha256=owner,
            )
            self._json_response(response)
            return
        if path == "/chat-finalization":
            payload_in = self._read_json_or_text()
            if not isinstance(payload_in, dict):
                self._json_response({"ok": False, "error_code": "invalid_json_payload"}, status=HTTPStatus.BAD_REQUEST)
                return
            required = (
                "request_id", "turn_id", "trace_id", "request_contract_hash", "outcome", "reason",
            )
            missing = [name for name in required if not str(payload_in.get(name) or "").strip()]
            if missing:
                self._json_response(
                    {"ok": False, "error_code": "host_finalization_notification_incomplete", "missing": missing},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            job, error = self._daemon_server().note_public_host_finalization(
                request_id=str(payload_in["request_id"]),
                turn_id=str(payload_in["turn_id"]),
                trace_id=str(payload_in["trace_id"]),
                request_contract_hash=str(payload_in["request_contract_hash"]),
                outcome=str(payload_in["outcome"]),
                reason=str(payload_in["reason"]),
                terminal=bool(payload_in.get("terminal")),
                admission_owner_sha256=owner,
            )
            if error is not None:
                status = HTTPStatus.NOT_FOUND if error.get("error_code") == "chat_job_not_found" else HTTPStatus.CONFLICT
                self._json_response(error, status=status)
                return
            assert job is not None
            response = job.snapshot(include_result=False)
            response["ok"] = True
            response["host_finalization_outcome"] = str(payload_in["outcome"])
            self._json_response(response)
            return
        if path == "/refresh-time":
            self._daemon_server().refresh_timestamp_contract(
                reason="manual_http_refresh",
                background=True,
                force=True,
            )
            payload = self._daemon_server().lite_status_payload(endpoint=path, latency_ms=0)
            payload.update({
                "ok": True,
                "refresh_started": True,
                "timestamp_refresh_in_progress": self._daemon_server().state.timestamp_refresh_in_progress,
            })
            self._json_response(payload)
            return
        if path in {"/chat", "/message", "/chat-submit"}:
            payload = self._read_json_or_text()
            job, created, error = self._submit_chat_job_from_payload(
                payload, admission_owner_sha256=owner,
            )
            if error is not None:
                status = (
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE
                    if error.get("error_code") == "body_too_large"
                    else HTTPStatus.BAD_REQUEST
                )
                if error.get("error_code") == "daemon_chat_queue_full":
                    status = HTTPStatus.SERVICE_UNAVAILABLE
                if error.get("error_code") in {
                    "request_id_conflict",
                    "host_finalization_failed",
                    "host_finalization_timed_out",
                }:
                    status = HTTPStatus.CONFLICT
                self._json_response(error, status=status)
                return
            assert job is not None
            if path == "/chat-submit":
                self._chat_job_response(job, created=created, force_envelope=True)
                return
            inline_wait = _env_float_value("JAZN_DAEMON_CHAT_INLINE_WAIT_SECONDS", DEFAULT_DAEMON_CHAT_INLINE_WAIT_SECONDS)
            inline_wait_value = payload.get("inline_wait_seconds") if isinstance(payload, dict) else None
            if inline_wait_value is not None:
                try:
                    inline_wait = float(inline_wait_value)
                except (TypeError, ValueError):
                    inline_wait = DEFAULT_DAEMON_CHAT_INLINE_WAIT_SECONDS
            inline_wait = max(0.0, min(float(inline_wait), 5.0))
            if not job.terminal() and inline_wait > 0:
                job.done_event.wait(inline_wait)
            self._chat_job_response(job, created=created, force_envelope=False)
            return
        if path == "/trusted-time":
            payload_in = self._read_json_or_text()
            if not isinstance(payload_in, dict):
                self._json_response({"ok": False, "error_code": "invalid_json_payload"}, status=400)
                return
            trusted_time_iso = str(payload_in.get("trusted_time_iso") or "").strip()
            if not trusted_time_iso:
                self._json_response({"ok": False, "error_code": "missing_trusted_time_iso"}, status=400)
                return
            max_age_raw = payload_in.get("max_age_seconds")
            try:
                max_age = int(max_age_raw) if max_age_raw is not None else None
            except (TypeError, ValueError):
                max_age = None
            env_status = apply_daemon_trusted_time_env(
                trusted_time_iso=trusted_time_iso,
                source=str(payload_in.get("source") or "chatgpt_loader_time"),
                max_age_seconds=max_age,
            )
            installed = self._daemon_server().install_injected_timestamp_contract(reason="manual_trusted_time_injection")
            if not installed.get("ok"):
                self._json_response(
                    {
                        "ok": False,
                        "error_code": installed.get("error_code") or "trusted_time_rejected",
                        "trusted_time_env": env_status,
                        "timestamp_contract": installed.get("timestamp_contract"),
                    },
                    status=HTTPStatus.UNPROCESSABLE_ENTITY,
                )
                return
            marker = self._daemon_server().write_marker(timestamp_contract=installed["timestamp_contract"])
            marker["trusted_time_env"] = env_status
            marker["trusted_time_installation"] = installed
            marker["ok"] = marker.get("active_state") == "active_trusted"
            self._json_response(marker)
            return
        if path == "/runtime-write-init":
            status_payload = build_runtime_write_access_status(self._daemon_server().config, initialize=True, writes_enabled=True).to_dict()
            marker = self._daemon_server().write_marker()
            marker["runtime_write_access_status"] = status_payload
            marker["runtime_write_ready"] = bool(status_payload.get("ok"))
            marker["ok"] = marker.get("active_state") == "active_trusted" and bool(status_payload.get("ok"))
            self._json_response(marker)
            return
        if path == "/shutdown":
            # The authenticated stop operation must never depend on writing a
            # large marker or successfully delivering its acknowledgement.
            # A slow Windows consumer may time out or disconnect during a
            # response; scheduling shutdown only afterwards strands the daemon.
            # An authenticated client may have sent a small JSON body. Leaving
            # it unread can reset the connection on Windows before the ACK.
            self._drain_bounded_request_body()
            daemon_server = self._daemon_server()
            with daemon_server._chat_jobs_lock:
                daemon_server.shutdown_requested.set()

            def stop_later() -> None:
                # Give the small ACK a chance to flush, but complete shutdown
                # even if the client has already disconnected.
                time.sleep(0.15)
                daemon_server.shutdown()

            threading.Thread(
                target=stop_later, name="jazn-daemon-shutdown", daemon=True
            ).start()
            self._json_response({
                "schema_version": DAEMON_SCHEMA_VERSION,
                "ok": True,
                "shutdown_requested": True,
                "daemon_instance_id": daemon_server.daemon_instance_id,
                "daemon_pid": daemon_server.state.pid,
                "active_root": str(daemon_server.config.root),
            })
            return
        self._json_response({"ok": False, "error": "not_found", "path": path}, status=404)


class _DenyDaemonRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    token: str | None = None,
) -> dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if token:
        headers[DAEMON_AUTH_HEADER] = token
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    target = urllib.parse.urlsplit(url)
    owner = current_admission_owner()
    if owner is not None and token and is_admission_owner_endpoint(target.path):
        if (target.scheme != "http" or target.hostname not in LOOPBACK_CLIENTS
                or target.username is not None or target.password is not None):
            raise ValueError("admission_owner_requires_trusted_loopback")
        headers[ADMISSION_OWNER_HEADER] = owner
    req = urllib.request.Request(url, data=data, method=method.upper(), headers=headers)
    # A daemon loopback probe must never inherit HTTP_PROXY/HTTPS_PROXY. Desktop
    # environments can carry a proxy even while connecting to 127.0.0.1.
    # Preserve the existing opener for non-loopback requests.
    open_url = (
        urllib.request.build_opener(urllib.request.ProxyHandler({}), _DenyDaemonRedirect()).open
        if target.scheme == "http" and target.hostname in LOOPBACK_CLIENTS
        else urllib.request.urlopen
    )
    with open_url(req, timeout=timeout) as response:
        raw = response.read()
        return json.loads(raw.decode("utf-8", errors="strict"))


def submit_daemon_host_finalization(
    config: JaznConfig, *, authority: dict[str, Any], candidate: dict[str, Any],
    chat_bridge_meta: dict[str, Any], contract: dict[str, Any],
    host_action_evidence: list[dict[str, Any]],
    host: str = DEFAULT_DAEMON_HOST, port: int = DEFAULT_DAEMON_PORT,
) -> dict[str, Any]:
    """One authenticated, non-retried phase-2 POST to a loopback daemon."""
    if host not in LOOPBACK_CLIENTS or not 1 <= int(port) <= 65535:
        raise ValueError("phase2_daemon_endpoint_invalid")
    token = read_daemon_auth_token(config.root)
    if not token:
        raise ValueError("phase2_daemon_auth_unavailable")
    return http_json("POST", daemon_url(host, int(port), "/host-finalize"), {
        "authority": authority, "candidate": candidate,
        "chat_bridge_meta": chat_bridge_meta, "contract": contract,
        "host_action_evidence": host_action_evidence,
    }, token=token, timeout=30.0)


def run_daemon(
    config: JaznConfig,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    marker_output: Path | None = None,
    heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    execution_timeout_seconds: float | None = None,
    daemon_instance_id: str | None = None,
) -> int:
    handoff_key = os.environ.pop(daemon_handoff.CHILD_KEY_ENV, None)
    marker_path = resolve_active_runtime_marker_path(config.root, marker_output)
    package_verification = verify_package_integrity_manifest(config.root)
    source_provenance = read_source_provenance(config.root, profile="system_smoke").to_dict()
    source_provenance_verified = source_provenance.get("status") in {
        "clean_checkout_verified",
        "development_dirty_verified",
        "verified_export_without_git_history",
    }
    if package_verification.get("ok") is not True or not source_provenance_verified:
        payload = {
            "ok": False,
            "started": False,
            "error_code": (
                "package_integrity_verification_failed"
                if package_verification.get("ok") is not True
                else "source_provenance_not_verified"
            ),
            "package_integrity_verification": package_verification,
            "source_provenance": source_provenance,
            "marker_path": str(marker_path),
            "truth_boundary": (
                "Niskopoziomowe wejście Daemona podlega tym samym bramom integralności i pochodzenia "
                "co kanoniczne `run.py start`; nie może ominąć preflightu."
            ),
        }
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 3
    # One cooperating canonical daemon per resolved workspace, including
    # startup, marker/token publication, serving and graceful teardown.
    # An OS-held sidecar lock is released on process exit; it is not a PID
    # file that another process may unlink based on elapsed time.
    with ExitStack() as owner:
        try:
            owner.enter_context(runtime_sqlite_write_guard(
                marker_path.with_name(marker_path.name + ".daemon-owner"), timeout_ms=100,
            ))
            owner.enter_context(runtime_sqlite_write_guard(
                workspace_runtime_path(config.root) / ".locks" / "daemon-lifecycle",
                timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
            ))
        except (OSError, sqlite3.Error):
            print(json.dumps({"ok": False, "started": False,
                              "error_code": "daemon_lifecycle_owner_busy_or_unverified"}), file=sys.stderr)
            return 4
        try:
            with runtime_memory_transition_lock(config.root):
                require_restore_write_allowed(workspace_runtime_path(config.root))
                current = read_json_file(marker_path) or {}
                if current.get("active_root") and not _same_runtime_path(current["active_root"], config.root):
                    return 4
                grant = None
                if handoff_key is not None:
                    binding = current.get("handoff")
                    if not isinstance(binding, dict) or not daemon_instance_id:
                        return 4
                    grant = daemon_handoff.LaunchGrant(str(binding.get("transaction") or ""),
                                                      daemon_instance_id, handoff_key)
                previous_error = previous_daemon_start_error(
                    config, marker_path=marker_path, host=host, port=port, grant=grant, child=True,
                )
                if previous_error:
                    print(json.dumps({"ok": False, "started": False, "error_code": previous_error}), file=sys.stderr)
                    return 4
                if grant is not None:
                    try:
                        daemon_handoff.consume_entry(marker_path, grant)
                    except (OSError, ValueError):
                        return 4
                # Every phase is an operator-owned local JSONL diagnostic, not an alternate
                # readiness decision. Keep the original identity and integrity gates intact.
                append_daemon_process_event(config.root, "boot_phase", phase="release_verified", daemon_pid=os.getpid())
                # runtime_write_v1 is a critical local write layer; initialize a clean store if the release pack omitted stale shards.
                append_daemon_process_event(config.root, "boot_phase", phase="runtime_write_init", daemon_pid=os.getpid())
                build_runtime_write_access_status(config, initialize=True, writes_enabled=True)
                append_daemon_process_event(config.root, "boot_phase", phase="runtime_write_ready", daemon_pid=os.getpid())
                # Write the normal active-runtime marker first; then the daemon marker extends it.
                append_daemon_process_event(config.root, "boot_phase", phase="active_marker_write", daemon_pid=os.getpid())
                if grant is None:
                    write_active_runtime_marker(config.root, marker_output=marker_path, action="daemon_run_start")
                append_daemon_process_event(config.root, "boot_phase", phase="http_bind", daemon_pid=os.getpid())
                server = JaznDaemonServer(
                    (host, int(port)),
                    JaznDaemonHandler,
                    config=config,
                    marker_path=marker_path,
                    heartbeat_interval=heartbeat_interval,
                    execution_timeout_seconds=execution_timeout_seconds,
                    daemon_instance_id=daemon_instance_id,
                    bootstrap_background_owner=True,
                )
                server.refresh_timestamp_contract(reason="startup_background", background=True, force=True)
                server.write_marker()
                append_daemon_process_event(config.root, "boot_phase", phase="endpoint_bound", daemon_pid=os.getpid())
                _emit_visible_daemon_event("started", host=host, port=int(port), root=str(config.root), heartbeat_interval_seconds=float(heartbeat_interval))
                server.start_heartbeat()
                # Keep the diagnostic endpoint available on a failed
                # bootstrap, but never start an unauthorized scheduler.
                if server._chat_authority_claimed and not server._chat_execution_recovery_required:
                    if server.rest_cycle_controller is not None:
                        server.rest_cycle_controller.start()
                    if server.memory_sync_controller is not None:
                        server.memory_sync_controller.start()
        except MemoryRestoreWriteBlocked as exc:
            print(json.dumps({"ok": False, "started": False, "error_code": str(exc)}), file=sys.stderr)
            return 4
        except RuntimeWorkspaceBusyError:
            print(json.dumps({"ok": False, "started": False,
                              "error_code": "runtime_memory_transition_busy"}), file=sys.stderr)
            return 4
        try:
            server.serve_forever(poll_interval=0.25)
        finally:
            with server._chat_jobs_lock:
                server.shutdown_requested.set()
            shutdown_complete = False
            try:
                server.close_sessions()
                shutdown_complete = server.state.status != "shutdown_degraded"
            finally:
                try:
                    # The daemon has already left serve_forever. Rebuilding the full
                    # active marker here would re-verify thousands of files during
                    # the time-critical stop budget. Preserve the most recent
                    # marker evidence and change only the final lifecycle facts.
                    final_status = DAEMON_MARKER_STATUS_STOPPED if shutdown_complete else "shutdown_degraded"
                    server.state.status = final_status
                    payload = read_json_file(marker_path) or {}
                    payload = dict(payload) if isinstance(payload, dict) else {}
                    payload.update({
                        "schema_version": DAEMON_SCHEMA_VERSION,
                        "daemon_instance_id": server.daemon_instance_id,
                        "active_root": str(config.root),
                        "daemon_pid": server.state.pid,
                        "daemon_status": final_status,
                        "active_state": "inactive" if shutdown_complete else final_status,
                        "runtime_active_state": "inactive" if shutdown_complete else final_status,
                        "runtime_process_active": False,
                        "heartbeat_fresh": False,
                    })
                    if shutdown_complete:
                        payload["stopped_at_utc"] = utc_now_iso()
                    else:
                        payload.pop("stopped_at_utc", None)
                        payload["shutdown_degraded_at_utc"] = utc_now_iso()
                    nested = payload.get("runtime_daemon")
                    if isinstance(nested, dict):
                        payload["runtime_daemon"] = {
                            **nested,
                            "status": final_status,
                            "runtime_process_active": False,
                        }
                    with _DAEMON_MARKER_WRITE_LOCK:
                        write_json_atomic(marker_path, payload)
                except (OSError, RuntimeError, ValueError, TypeError) as exc:
                    # No terminal publication acknowledgement: do not report
                    # successful shutdown even if session disposal completed.
                    shutdown_complete = False
                    server.state.status = "shutdown_degraded"
                    append_daemon_process_event(
                        config.root,
                        "final_stopped_marker_write_failed",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                finally:
                    _emit_visible_daemon_event("stopped" if shutdown_complete else "shutdown_degraded", root=str(config.root))
                    server.server_close()
                    try:
                        server.auth_token_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    _cleanup_owned_pid_file(config.root, os.getpid())
        return 0 if shutdown_complete else 1


def build_daemon_start_command(
    root: Path,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    marker_output: Path | None = None,
    heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    execution_timeout_seconds: float | None = None,
    daemon_instance_id: str | None = None,
) -> list[str]:
    root = Path(root).resolve()
    start_file = root / "main.py" if (root / "main.py").is_file() else (find_start_file(root) or root / "main.py")
    cmd = [sys.executable, str(start_file), "--root", str(root), "--daemon-run", "--daemon-host", host, "--daemon-port", str(int(port)), "--daemon-heartbeat-interval", str(float(heartbeat_interval))]
    if execution_timeout_seconds is not None:
        cmd.extend(["--daemon-chat-timeout", str(float(execution_timeout_seconds))])
    if marker_output:
        cmd.extend(["--daemon-marker-output", str(resolve_active_runtime_marker_path(root, marker_output))])
    if daemon_instance_id:
        cmd.extend(["--daemon-instance-id", str(daemon_instance_id)])
    return cmd


def _daemon_pid_from_status(status: dict[str, Any]) -> int | None:
    value = status.get("daemon_pid") or status.get("pid") or (status.get("runtime_daemon") or {}).get("pid")
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def _same_runtime_path(left: Any, right: Any) -> bool:
    if left in (None, "") or right in (None, ""):
        return False
    try:
        return Path(str(left)).expanduser().resolve() == Path(str(right)).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return False


def _endpoint_confirms_pid(pid: int | None, ping: dict[str, Any] | None) -> bool:
    if not pid or not isinstance(ping, dict):
        return False
    ping_pid = _daemon_pid_from_status(ping)
    return bool(ping_pid and int(ping_pid) == int(pid) and ping.get("runtime_process_active") is True)


def _endpoint_reported_root(ping: dict[str, Any] | None) -> Any:
    if not isinstance(ping, dict):
        return None
    endpoint_root = ping.get("active_root") or ping.get("configured_runtime_root")
    if endpoint_root in (None, "") and isinstance(ping.get("marker"), dict):
        endpoint_root = ping["marker"].get("active_root")
    return endpoint_root


def _endpoint_confirms_root(root: Path, ping: dict[str, Any] | None) -> bool:
    return _same_runtime_path(root, _endpoint_reported_root(ping))


def _endpoint_confirms_runtime_identity(
    *,
    root: Path,
    pid: int | None,
    ping: dict[str, Any] | None,
) -> bool:
    return bool(_endpoint_confirms_pid(pid, ping) and _endpoint_confirms_root(root, ping))


def _confirmed_daemon_subject_root(
    config: JaznConfig,
    status: dict[str, Any],
) -> Path | None:
    """Return subject B only after the live endpoint identity gate accepted it."""

    if status.get("endpoint_identity_matches") is not True:
        return None
    raw_subject = status.get("resolved_active_root") or status.get("subject_runtime_root")
    raw_endpoint = status.get("endpoint_reported_active_root")
    if raw_subject in (None, "") or raw_endpoint in (None, ""):
        return None
    try:
        subject_path = Path(str(raw_subject)).expanduser()
        endpoint_path = Path(str(raw_endpoint)).expanduser()
        if not subject_path.is_absolute() or not endpoint_path.is_absolute():
            return None
        subject_root = subject_path.resolve()
        endpoint_root = endpoint_path.resolve()
        requested_root = Path(config.root).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    reported_requested = status.get("requested_runtime_root")
    if reported_requested not in (None, "") and not _same_runtime_path(
        requested_root,
        reported_requested,
    ):
        return None
    return subject_root if subject_root == endpoint_root else None


def _probe_daemon_status(host: str, port: int, *, timeout: float = DEFAULT_LITE_STATUS_HTTP_TIMEOUT_SECONDS) -> tuple[dict[str, Any] | None, str | None, str | None]:
    errors: list[str] = []
    # Three bounded attempts cover a transient timeout. Prefer the strict
    # liveness endpoint so readiness probes cannot hide a healthy process;
    # /status-lite remains a compatibility fallback for older daemons.
    for attempt, endpoint in enumerate(("/live", "/status-lite", "/live"), start=1):
        try:
            payload = http_json("GET", daemon_url(host, int(port), endpoint), timeout=timeout)
            payload.setdefault("endpoint", endpoint)
            payload.setdefault("endpoint_probe_attempt", attempt)
            return payload, None, endpoint
        except Exception as exc:
            errors.append(f"attempt={attempt} {endpoint}: {type(exc).__name__}: {exc}")
            if attempt < 3:
                time.sleep(0.05 * attempt)
    return None, "; ".join(errors) if errors else "daemon endpoint unavailable", None


def _daemon_degraded_recommendation(
    *,
    endpoint_reachable: bool,
    endpoint_root_matches: bool,
    endpoint_pid_matches: bool,
    endpoint_instance_matches: bool | None,
    timestamp_trusted: bool | None,
    heartbeat_fresh: bool,
) -> dict[str, Any] | None:
    if endpoint_reachable and not endpoint_root_matches:
        return {
            "kind": "runtime_root_mismatch",
            "summary": "Port Daemona odpowiada, ale endpoint należy do innego folderu runtime. Nie uruchamiaj ani nie zatrzymuj procesu przez ten marker; wybierz inny port albo zatrzymaj właściwy runtime.",
        }
    if endpoint_reachable and endpoint_instance_matches is False:
        return {
            "kind": "daemon_instance_mismatch",
            "summary": "Endpoint odpowiada, ale daemon_instance_id nie zgadza się z markerem. Port może należeć do starszej lub obcej instancji; status pozostaje fail-closed.",
        }
    if endpoint_reachable and endpoint_instance_matches is None and not endpoint_pid_matches:
        return {
            "kind": "daemon_pid_mismatch",
            "summary": "Legacy endpoint bez daemon_instance_id odpowiada, ale jego PID nie zgadza się z PID-em zapisanym w markerze. Odśwież marker lub uruchom ponownie właściwego Daemona; status nie może być active_trusted.",
        }
    if endpoint_reachable and not heartbeat_fresh:
        return {
            "kind": "heartbeat_stale",
            "summary": "Tożsamość endpointu jest zgodna, ale heartbeat jest nieświeży. Sprawdź wątek heartbeat i logi workspace_runtime/daemon, a następnie wykonaj kontrolowany restart Daemona.",
        }
    if endpoint_reachable and timestamp_trusted is not True:
        return {
            "kind": "trusted_time_missing_nonblocking",
            "summary": "Daemon żyje. Nie ma potwierdzonego czasu sieciowego/wstrzykniętego, więc czas jest lokalny i niezweryfikowany, ale nie blokuje startu runtime.",
            "example": "Opcjonalnie: python -X utf8 main.py --trusted-time-iso <ISO_FROM_CHATGPT_LOADER> --trusted-time-source chatgpt_loader --daemon-start",
        }
    if heartbeat_fresh and not endpoint_reachable:
        return {
            "kind": "endpoint_unreachable",
            "summary": "PID i heartbeat wyglądają świeżo, ale HTTP endpoint nie odpowiada. Sprawdź port, logi workspace_runtime/daemon oraz wykonaj --daemon-stop/--daemon-start.",
        }
    return None


def _handoff_start_error(
    config: JaznConfig, marker_path: Path, marker: dict[str, Any], host: str, port: int,
    grant: daemon_handoff.LaunchGrant | None, *, child: bool = False, rollback: bool = False,
) -> str | None:
    if grant is None and not rollback:
        return "handoff_authorization_required"
    try:
        terminal = daemon_handoff.validate(marker_path, marker, config.root, host, port,
                                          grant=grant, child=child, rollback=rollback)
        archive = marker_path.with_name(marker_path.name + ".predecessor")
        source = Path(terminal["active_root"])
        observed = status_daemon(replace(config, root=source), host=host, port=port, marker_output=archive)
        if (terminal.get("daemon_status") != DAEMON_MARKER_STATUS_STOPPED
                or observed.get("stopped_confirmed") is not True or observed.get("marker") != terminal
                or observed.get("marker_daemon_instance_id") != terminal["daemon_instance_id"]
                or not _same_runtime_path(observed.get("subject_runtime_root"), source)
                or any(path.exists() for root in (source, config.root) for path in
                       (daemon_pid_path(root), daemon_auth_token_path(root)))
                or read_json_file(marker_path) != marker):
            return "daemon_stop_unverified"
    except (OSError, ValueError, TypeError, KeyError):
        return "handoff_authorization_unverified"
    return None


def previous_daemon_start_error(
    config: JaznConfig, *, marker_path: Path, host: str, port: int,
    observation: dict[str, Any] | None = None, grant: daemon_handoff.LaunchGrant | None = None,
    child: bool = False,
) -> str | None:
    """Check predecessor evidence before a new process or marker is published."""
    marker = read_json_file(marker_path)
    if grant is not None or (isinstance(marker, dict) and "handoff" in marker):
        return _handoff_start_error(config, marker_path, marker or {}, host, port, grant, child=child)
    if not isinstance(marker, dict):
        if marker_path.exists():
            return "active_runtime_subject_unresolved"
        marker = {}
    if marker.get("daemon_status") == "shutdown_degraded":
        return "daemon_shutdown_degraded"
    if marker.get("daemon_status") == DAEMON_MARKER_STATUS_STOPPED:
        status = observation if observation is not None else status_daemon(
            config, host=host, port=port, marker_output=marker_path,
        )
        if status.get("stopped_confirmed") is True and status.get("marker") == marker:
            return None
        return "daemon_stop_unverified"
    if any(marker.get(key) for key in ("daemon_pid", "daemon_instance_id", "daemon_status", "runtime_daemon")):
        return "daemon_stop_unverified"
    if any(path.exists() for path in (
        daemon_pid_path(config.root), daemon_auth_token_path(config.root),
        marker_path.with_name("daemon_chat_jobs.json"),
        marker_path.with_name("daemon_chat_jobs.admission-established"),
        marker_path.with_name(marker_path.name + ".predecessor"),
    )):
        return "daemon_stop_unverified"
    return None


@sanitized_daemon_status
def start_daemon(
    config: JaznConfig,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    marker_output: Path | None = None,
    heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    startup_timeout: float = DEFAULT_START_TIMEOUT_SECONDS,
    handoff_grant: daemon_handoff.LaunchGrant | None = None,
    execution_timeout_seconds: float | None = None,
) -> dict[str, Any]:
    requested_root = Path(config.root).expanduser().resolve()
    marker_path = resolve_active_runtime_marker_path(requested_root, marker_output)
    subject_resolution = resolve_active_runtime_root(
        requested_root,
        marker_path=marker_path,
    )
    subject_context = {
        "requested_runtime_root": str(requested_root),
        "resolved_active_root": str(subject_resolution.root),
        "subject_runtime_root": str(subject_resolution.root),
        "active_root_source": subject_resolution.source,
        "active_root_validation_error": subject_resolution.error,
    }
    if subject_resolution.marker_found and not subject_resolution.marker_valid:
        return {
            "ok": False,
            "process_spawn_attempted": False,
            "started": False,
            "error_code": "active_runtime_subject_unresolved",
            "fallback_reason": "ambiguous_subject_root",
            "marker_path": str(marker_path),
            **subject_context,
            "truth_boundary": (
                "Daemon nie może wystartować dla requested root A, gdy istniejący marker nie rozwiązuje "
                "jednoznacznie zweryfikowanego subject root B."
            ),
        }
    subject_root = subject_resolution.root
    if handoff_grant is not None and subject_root != requested_root:
        return {"ok": False, "started": False, "process_spawn_attempted": False,
                "error_code": "handoff_target_root_mismatch", **subject_context}
    subject_config = replace(config, root=subject_root)
    runtime_base_version, runtime_version_full = _runtime_versions(
        subject_root,
        PACKAGE_VERSION_FULL,
    )
    expected_runtime_versions = {
        runtime_base_version,
        runtime_version_full,
    }
    startup_path = "resume_daemon" if subject_resolution.marker_found else "cold_daemon_start"

    try:
        require_restore_write_allowed(workspace_runtime_path(subject_root))
    except MemoryRestoreWriteBlocked as exc:
        return {"ok": False, "process_spawn_attempted": False, "started": False, "error_code": str(exc),
                "marker_path": str(marker_path), **subject_context}

    try:
        warm_existing, _warm_error, warm_endpoint = _probe_daemon_status(host, int(port))
        if isinstance(warm_existing, dict):
            warm_pid = _daemon_pid_from_status(warm_existing)
            warm_root_matches = _endpoint_confirms_root(subject_root, warm_existing)
            warm_instance_id = str(warm_existing.get("daemon_instance_id") or "")
            warm_version_matches = (
                str(warm_existing.get("runtime_version") or warm_existing.get("version") or "")
                in expected_runtime_versions
            )
            warm_heartbeat_fresh, warm_heartbeat_age, warm_heartbeat_threshold = _heartbeat_fresh(
                warm_existing
            )
            if (
                warm_existing.get("active_state") in {"active_trusted", "active_degraded"}
                and warm_root_matches
                and warm_instance_id
                and warm_version_matches
                and warm_heartbeat_fresh
            ):
                warm_existing.setdefault("endpoint", warm_endpoint or warm_existing.get("endpoint"))
                return {
                    "ok": True,
                    "trusted": warm_existing.get("active_state") == "active_trusted",
                    "already_running": True,
                    "started": False,
                    "degraded": warm_existing.get("active_state") == "active_degraded",
                    "startup_path": "warm_daemon_reuse",
                    "package_integrity_reverified": False,
                    "source_provenance_reverified": False,
                    "pid": warm_pid,
                    "daemon_instance_id": warm_instance_id,
                    "status": warm_existing,
                    "marker_path": str(marker_path),
                    "reuse_evidence": {
                        "active_root_matches": True,
                        "runtime_version_matches": True,
                        "daemon_instance_id_present": True,
                        "heartbeat_fresh": True,
                        "heartbeat_age_seconds": warm_heartbeat_age,
                        "heartbeat_fresh_threshold_seconds": warm_heartbeat_threshold,
                    },
                    **subject_context,
                }
    except Exception:
        pass

    package_verification = verify_package_integrity_manifest(subject_root)
    if package_verification.get("ok") is not True:
        return {
            "ok": False,
            "process_spawn_attempted": False,
            "started": False,
            "error_code": "package_integrity_verification_failed",
            "package_integrity_verification": package_verification,
            "marker_path": str(marker_path),
            **subject_context,
            "truth_boundary": (
                "Daemon nie może wystartować ani zapisać aktywnego markera, dopóki rozmiary i SHA-256 "
                "wszystkich plików chronionych manifestem nie są zgodne."
            ),
        }
    source_provenance = read_source_provenance(subject_root, profile="system_smoke").to_dict()
    source_provenance_verified = source_provenance.get("status") in {
        "clean_checkout_verified",
        "development_dirty_verified",
        "verified_export_without_git_history",
    }
    if not source_provenance_verified:
        return {
            "ok": False,
            "process_spawn_attempted": False,
            "started": False,
            "error_code": "source_provenance_not_verified",
            "source_provenance": source_provenance,
            "marker_path": str(marker_path),
            **subject_context,
            "truth_boundary": (
                "Daemon nie może wystartować tylko dlatego, że pliki pasują do lokalnego manifestu. "
                "SOURCE_PROVENANCE.json musi dodatkowo wiarygodnie wiązać paczkę z wersją i źródłem."
            ),
        }
    try:
        existing, existing_error, existing_endpoint = _probe_daemon_status(host, int(port))
        if isinstance(existing, dict):
            existing_pid = _daemon_pid_from_status(existing)
            root_matches = _endpoint_confirms_root(subject_root, existing)
            existing_instance_id = str(existing.get("daemon_instance_id") or "")
            existing_version_matches = str(existing.get("runtime_version") or existing.get("version") or "") in expected_runtime_versions
            existing_heartbeat_fresh = bool(_heartbeat_fresh(existing)[0])
            if (
                existing.get("active_state") in {"active_trusted", "active_degraded"}
                and root_matches
                and existing_instance_id
                and existing_version_matches
                and existing_heartbeat_fresh
            ):
                return {
                    "ok": True,
                    "trusted": existing.get("active_state") == "active_trusted",
                    "already_running": True,
                    "started": False,
                    "degraded": existing.get("active_state") == "active_degraded",
                    "startup_path": "verified_daemon_reuse_after_integrity_gate",
                    "package_integrity_reverified": True,
                    "source_provenance_reverified": True,
                    "pid": existing_pid,
                    "daemon_instance_id": existing_instance_id,
                    "status": existing,
                    "marker_path": str(marker_path),
                    **subject_context,
                }
            if existing.get("active_state") in {"active_trusted", "active_degraded"} and root_matches:
                return {
                    "ok": False,
                    "process_spawn_attempted": False,
                    "trusted": False,
                    "already_running": False,
                    "started": False,
                    "error_code": "daemon_existing_instance_unverified",
                    "error": "Existing endpoint for this root lacks a complete daemon_instance_id/version/heartbeat identity proof.",
                    "existing_pid": existing_pid,
                    "existing_daemon_instance_id": existing_instance_id or None,
                    "existing_status": existing,
                    "marker_path": str(marker_path),
                    **subject_context,
                }
            if not root_matches:
                return {
                    "ok": False,
                    "process_spawn_attempted": False,
                    "trusted": False,
                    "already_running": False,
                    "started": False,
                    "error_code": "daemon_port_in_use_by_other_runtime",
                    "error": (
                        f"Port {int(port)} odpowiada, ale endpoint należy do innego rootu runtime: "
                        f"{existing.get('active_root') or existing.get('configured_runtime_root') or 'unknown'}"
                    ),
                    "endpoint": existing_endpoint or existing.get("endpoint"),
                    "existing_pid": existing_pid,
                    "existing_status": existing,
                    "marker_path": str(marker_path),
                    **subject_context,
                }
        elif existing_error:
            pass
    except Exception:
        pass
    previous_error = previous_daemon_start_error(
        subject_config, marker_path=marker_path, host=host, port=port, grant=handoff_grant,
    )
    if previous_error:
        return {"ok": False, "process_spawn_attempted": False, "started": False, "error_code": previous_error,
                "marker_path": str(marker_path), **subject_context}
    log_dir = daemon_log_dir(subject_root)
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {
            "ok": False,
            "process_spawn_attempted": False,
            "started": False,
            "error_code": "runtime_workspace_unwritable",
            "error": f"{type(exc).__name__}: {exc}",
            "runtime_workspace_dir": str(workspace_runtime_path(subject_root)),
            "marker_path": str(marker_path),
            **subject_context,
            "recovery_hint": (
                "Ustaw JAZN_RUNTIME_WORKSPACE_DIR na bezwzględny zapisywalny katalog hosta "
                "albo uruchom runtime z zapisywalnej, zweryfikowanej instalacji."
            ),
        }
    stdout_path = log_dir / "stdout.log"
    stderr_path = log_dir / "stderr.log"
    console_mode = resolve_daemon_console_mode()
    write_probe = log_dir / f".startup-write-probe-{uuid.uuid4().hex}.tmp"
    try:
        with write_probe.open("xb") as handle:
            handle.write(b"")
        write_probe.unlink()
        if not (os.name == "nt" and console_mode == DAEMON_CONSOLE_VISIBLE):
            with stdout_path.open("ab"), stderr_path.open("ab"):
                pass
    except OSError as exc:
        try:
            write_probe.unlink(missing_ok=True)
        except OSError:
            pass
        return {
            "ok": False,
            "process_spawn_attempted": False,
            "started": False,
            "error_code": "runtime_workspace_unwritable",
            "error": f"{type(exc).__name__}: {exc}",
            "runtime_workspace_dir": str(workspace_runtime_path(subject_root)),
            "stdout_log": str(stdout_path),
            "stderr_log": str(stderr_path),
            "marker_path": str(marker_path),
            **subject_context,
            "recovery_hint": (
                "Ustaw JAZN_RUNTIME_WORKSPACE_DIR na bezwzględny zapisywalny katalog hosta "
                "albo uruchom runtime z zapisywalnej, zweryfikowanej instalacji."
            ),
        }
    try:
        with runtime_memory_transition_lock(subject_root):
            require_restore_write_allowed(workspace_runtime_path(subject_root))
            runtime_write_status = build_runtime_write_access_status(
                subject_config,
                initialize=True,
                writes_enabled=True,
            ).to_dict()
    except MemoryRestoreWriteBlocked as exc:
        return {"ok": False, "process_spawn_attempted": False, "started": False, "error_code": str(exc),
                "marker_path": str(marker_path), **subject_context}
    except RuntimeWorkspaceBusyError:
        return {
            "ok": False, "started": False,
            "error_code": "runtime_memory_transition_busy",
            "marker_path": str(marker_path),
            **subject_context,
        }
    except Exception as exc:
        lowered_error = str(exc).casefold()
        permission_failure = isinstance(exc, PermissionError) or any(
            token in lowered_error
            for token in ("readonly", "read-only", "permission denied", "access is denied")
        )
        return {
            "ok": False,
            "process_spawn_attempted": False,
            "started": False,
            "error_code": (
                "runtime_memory_root_unwritable"
                if permission_failure
                else "runtime_memory_initialization_failed"
            ),
            "error": f"{type(exc).__name__}: {exc}",
            "memory_write_root": str(subject_root / "memory"),
            "runtime_workspace_dir": str(workspace_runtime_path(subject_root)),
            "marker_path": str(marker_path),
            **subject_context,
            "recovery_hint": (
                "Uruchom `python -X utf8 run.py runtime-bootstrap` z nowym, zapisywalnym, "
                "wersjonowanym destination. Sam zewnętrzny workspace nie przenosi pamięci."
            ),
        }
    if runtime_write_status.get("write_capable") is not True:
        return {
            "ok": False,
            "process_spawn_attempted": False,
            "started": False,
            "error_code": "runtime_memory_initialization_failed",
            "runtime_write_access_status": runtime_write_status,
            "memory_write_root": str(subject_root / "memory"),
            "runtime_workspace_dir": str(workspace_runtime_path(subject_root)),
            "marker_path": str(marker_path),
            **subject_context,
        }
    event_path = daemon_process_event_path(subject_root)
    daemon_instance_id = handoff_grant.instance if handoff_grant else str(uuid.uuid4())
    cmd = build_daemon_start_command(
        subject_root,
        host=host,
        port=port,
        marker_output=marker_path,
        heartbeat_interval=heartbeat_interval,
        execution_timeout_seconds=execution_timeout_seconds,
        daemon_instance_id=daemon_instance_id,
    )
    cmd, daemon_env = managed_python_command(sys.executable, cmd[1:])
    daemon_env.pop(daemon_handoff.CHILD_KEY_ENV, None)
    if handoff_grant is not None:
        try:
            daemon_handoff.reserve_spawn(marker_path, handoff_grant)
        except (OSError, ValueError):
            return {"ok": False, "started": False, "process_spawn_attempted": False,
                    "error_code": "handoff_spawn_reservation_failed", **subject_context}
        daemon_env[daemon_handoff.CHILD_KEY_ENV] = handoff_grant.key
    creationflags = 0
    popen_kwargs: dict[str, Any] = {}
    if os.name == "nt":
        creationflags = windows_daemon_creationflags(console_mode)
    else:
        popen_kwargs["start_new_session"] = True
    append_daemon_process_event(
        subject_root,
        "spawn_attempt",
        daemon_instance_id=daemon_instance_id,
        console_mode=console_mode,
        command=cmd,
        cwd=str(subject_root),
        creationflags=creationflags,
        stdout_log=str(stdout_path),
        stderr_log=str(stderr_path),
    )
    try:
        if os.name == "nt" and console_mode == DAEMON_CONSOLE_VISIBLE:
            proc = subprocess.Popen(
                cmd,
                cwd=str(subject_root),
                stdin=subprocess.DEVNULL,
                creationflags=creationflags,
                env=daemon_env,
                **popen_kwargs,
            )
        else:
            with stdout_path.open("ab") as out, stderr_path.open("ab") as err:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(subject_root),
                    stdout=out,
                    stderr=err,
                    stdin=subprocess.DEVNULL,
                    creationflags=creationflags,
                    env=daemon_env,
                    **popen_kwargs,
                )
    except OSError as exc:
        permission_failure = isinstance(exc, PermissionError)
        return {
            "ok": False,
            "process_spawn_attempted": True,
            "started": False,
            "error_code": (
                "runtime_workspace_unwritable"
                if permission_failure
                else "daemon_process_spawn_failed"
            ),
            "error": f"{type(exc).__name__}: {exc}",
            "runtime_workspace_dir": str(workspace_runtime_path(subject_root)),
            "stdout_log": str(stdout_path),
            "stderr_log": str(stderr_path),
            "marker_path": str(marker_path),
            **subject_context,
            "recovery_hint": (
                "Ustaw JAZN_RUNTIME_WORKSPACE_DIR na bezwzględny zapisywalny katalog hosta "
                "albo uruchom runtime z zapisywalnej, zweryfikowanej instalacji."
                if permission_failure
                else "Sprawdź dostępność interpretera, limit procesów oraz reguły uruchamiania hosta."
            ),
        }
    append_daemon_process_event(
        subject_root,
        "spawned",
        daemon_instance_id=daemon_instance_id,
        console_mode=console_mode,
        daemon_pid=proc.pid,
        command=cmd,
        event_log=str(event_path),
    )
    deadline = time.monotonic() + max(0.0, float(startup_timeout))
    last_error: str | None = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            last_error = f"daemon process exited early with code {proc.returncode}"
            break
        try:
            status, status_error, status_endpoint = _probe_daemon_status(host, int(port))
            if isinstance(status, dict) and status.get("active_state") in {"active_trusted", "active_degraded"}:
                status_pid = _daemon_pid_from_status(status)
                root_matches = _endpoint_confirms_root(subject_root, status)
                instance_matches = str(status.get("daemon_instance_id") or "") == daemon_instance_id
                version_matches = str(status.get("runtime_version") or status.get("version") or "") in expected_runtime_versions
                process_matches = bool(status_pid and int(status_pid) == int(proc.pid))
                if root_matches and instance_matches and version_matches:
                    status.setdefault("endpoint", status_endpoint or status.get("endpoint"))
                    return {
                        "ok": True,
                        "trusted": status.get("active_state") == "active_trusted",
                        "started": True,
                        "startup_path": startup_path,
                        "package_integrity_reverified": True,
                        "source_provenance_reverified": True,
                        "degraded": status.get("active_state") == "active_degraded",
                        "pid": status_pid or proc.pid,
                        "spawned_pid": proc.pid,
                        "endpoint_pid": status_pid,
                        "pid_matches_spawn": process_matches,
                        "daemon_instance_id": daemon_instance_id,
                        "status": status,
                        "marker_path": str(marker_path),
                        "stdout_log": str(stdout_path),
                        "stderr_log": str(stderr_path),
                        "process_event_log": str(event_path),
                        "daemon_console_mode": console_mode,
                        "command": cmd,
                        **subject_context,
                    }
                last_error = (
                    "daemon endpoint identity mismatch after spawn: "
                    f"expected_root={subject_root}, endpoint_root="
                    f"{status.get('active_root') or status.get('configured_runtime_root')}, "
                    f"expected_instance={daemon_instance_id}, endpoint_instance={status.get('daemon_instance_id')}, "
                    f"spawned_pid={proc.pid}, endpoint_pid={status_pid}"
                )
            else:
                last_error = status_error or "daemon probe returned no active state"
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(0.2)
    final_status, final_error, final_endpoint = _probe_daemon_status(host, int(port))
    if isinstance(final_status, dict) and final_status.get("active_state") in {"active_trusted", "active_degraded"}:
        final_pid = _daemon_pid_from_status(final_status)
        if (
            _endpoint_confirms_root(subject_root, final_status)
            and str(final_status.get("daemon_instance_id") or "") == daemon_instance_id
            and str(final_status.get("runtime_version") or final_status.get("version") or "") in expected_runtime_versions
        ):
            return {
                "ok": True, "trusted": final_status.get("active_state") == "active_trusted",
                "started": True, "startup_path": startup_path,
                "package_integrity_reverified": True, "source_provenance_reverified": True,
                "degraded": final_status.get("active_state") == "active_degraded",
                "pid": final_pid or proc.pid, "spawned_pid": proc.pid, "endpoint_pid": final_pid,
                "pid_matches_spawn": bool(final_pid and int(final_pid) == int(proc.pid)),
                "daemon_instance_id": daemon_instance_id, "status": final_status,
                "endpoint": final_endpoint, "marker_path": str(marker_path),
                "stdout_log": str(stdout_path), "stderr_log": str(stderr_path),
                "process_event_log": str(event_path), "daemon_console_mode": console_mode,
                "command": cmd, **subject_context,
            }
    startup_error = (
        last_error
        or final_error
        or "daemon did not answer before timeout"
    )
    append_daemon_process_event(
        subject_root,
        "startup_failed",
        daemon_pid=proc.pid,
        daemon_instance_id=daemon_instance_id,
        console_mode=console_mode,
        error=startup_error,
    )
    process_cleanup = _terminate_spawned_process(proc)
    pid_file_cleanup = (
        _cleanup_owned_pid_file(subject_root, proc.pid)
        if process_cleanup.get("terminated") is True
        else {
            "path": str(daemon_pid_path(subject_root)),
            "removed": False,
            "owned": False,
            "error": "spawned_process_not_confirmed_terminated",
        }
    )
    append_daemon_process_event(
        subject_root,
        "startup_cleanup",
        daemon_pid=proc.pid,
        daemon_instance_id=daemon_instance_id,
        process_cleanup=process_cleanup,
        pid_file_cleanup=pid_file_cleanup,
    )
    return {
        "ok": False,
        "process_spawn_attempted": True,
        "started": False,
        "error_code": "daemon_startup_not_ready",
        "pid": proc.pid,
        "daemon_instance_id": daemon_instance_id,
        "error": startup_error,
        "process_cleanup": process_cleanup,
        "pid_file_cleanup": pid_file_cleanup,
        "marker_path": str(marker_path),
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
        "process_event_log": str(event_path),
        "daemon_console_mode": console_mode,
        "command": cmd,
        **subject_context,
    }


@sanitized_daemon_status
def status_daemon(
    config: JaznConfig,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    marker_output: Path | None = None,
    probe_endpoint: bool = True,
) -> dict[str, Any]:
    requested_root = Path(config.root).expanduser().resolve()
    marker_path = resolve_active_runtime_marker_path(requested_root, marker_output)
    marker = read_json_file(marker_path)
    root_resolution = resolve_active_runtime_root(requested_root, marker_path=marker_path)
    subject_root = root_resolution.root
    _runtime_base_version, runtime_version_full = _runtime_versions(
        subject_root,
        PACKAGE_VERSION_FULL,
    )
    marker_root_valid = bool(marker is not None and root_resolution.marker_valid)
    package_verification = verify_package_integrity_manifest(subject_root)
    package_integrity_verified = package_verification.get("ok") is True
    source_provenance = read_source_provenance(subject_root, profile="system_smoke").to_dict()
    source_provenance_verified = source_provenance.get("status") in {
        "clean_checkout_verified",
        "development_dirty_verified",
        "verified_export_without_git_history",
    }
    pid_int = _daemon_pid_from_status(marker or {})
    raw_os_pid_alive = pid_is_alive(pid_int) if pid_int else False
    os_pid_alive = raw_os_pid_alive
    expected_process_fingerprint = (
        (marker or {}).get("process_fingerprint")
        if isinstance(marker, dict)
        else None
    )
    observed_process_fingerprint = (
        process_fingerprint(pid_int)
        if raw_os_pid_alive and pid_int
        else process_fingerprint(None)
    )
    process_fingerprint_match = process_fingerprint_matches(
        expected_process_fingerprint,
        observed_process_fingerprint,
    )

    if probe_endpoint:
        ping, ping_error, ping_endpoint = _probe_daemon_status(host, int(port))
    else:
        ping = None
        ping_error = "endpoint_probe_skipped_read_only"
        ping_endpoint = None

    endpoint_reachable = isinstance(ping, dict)
    endpoint_pid_matches = _endpoint_confirms_pid(pid_int, ping)
    endpoint_reported_root = _endpoint_reported_root(ping)
    endpoint_root_matches = _endpoint_confirms_root(subject_root, ping)
    marker_instance_id = str((marker or {}).get("daemon_instance_id") or "") if isinstance(marker, dict) else ""
    endpoint_instance_id = str((ping or {}).get("daemon_instance_id") or "") if isinstance(ping, dict) else ""
    if marker_instance_id and endpoint_instance_id:
        endpoint_instance_matches: bool | None = marker_instance_id == endpoint_instance_id
        endpoint_identity_matches = bool(endpoint_root_matches and endpoint_instance_matches)
        endpoint_identity_basis = "daemon_instance_id+root"
    else:
        endpoint_instance_matches = None
        endpoint_identity_matches = bool(endpoint_pid_matches and endpoint_root_matches)
        endpoint_identity_basis = "legacy_pid+root"

    marker_heartbeat_fresh, marker_heartbeat_age, marker_heartbeat_threshold = _heartbeat_fresh(marker)
    ping_heartbeat_fresh, ping_heartbeat_age, ping_heartbeat_threshold = _heartbeat_fresh(ping)
    if endpoint_identity_matches and ping_heartbeat_age is not None:
        heartbeat_is_fresh = ping_heartbeat_fresh
        heartbeat_age_seconds = ping_heartbeat_age
        heartbeat_fresh_threshold_seconds = ping_heartbeat_threshold
        heartbeat_source = "endpoint"
    else:
        heartbeat_is_fresh = marker_heartbeat_fresh
        heartbeat_age_seconds = marker_heartbeat_age
        heartbeat_fresh_threshold_seconds = marker_heartbeat_threshold
        heartbeat_source = "marker"

    # A final stopped marker can retain a recent timestamp, but that is
    # historical evidence, not a live heartbeat. Only a fresh endpoint probe
    # and a dead OS PID may confirm the recorded stop; a foreign or live
    # endpoint must still pass the ordinary identity checks.
    stopped_confirmed = bool(
        package_integrity_verified and source_provenance_verified
        and marker_root_valid and isinstance(marker, dict)
        and marker.get("daemon_status") == DAEMON_MARKER_STATUS_STOPPED
        and marker.get("runtime_process_active") is False
        and marker.get("active_state") == "inactive"
        and isinstance(marker.get("stopped_at_utc"), str)
        and _parse_iso_utc(marker.get("stopped_at_utc")) is not None
        and pid_int and not raw_os_pid_alive
        and probe_endpoint and not endpoint_reachable
    )
    if stopped_confirmed:
        marker_heartbeat_fresh = False
        heartbeat_is_fresh = False

    process_identity_confirmed = endpoint_identity_matches
    if (
        process_fingerprint_match is False
        and not process_identity_confirmed
    ):
        os_pid_alive = False
    alive = bool(os_pid_alive or process_identity_confirmed)
    if process_identity_confirmed:
        pid_alive_source = "endpoint_runtime_identity"
    elif process_fingerprint_match is False:
        pid_alive_source = "pid_reused_process_fingerprint_mismatch"
    elif os_pid_alive:
        pid_alive_source = "os_process_probe_unconfirmed_identity"
    else:
        pid_alive_source = "unverified"

    marker_timestamp = (marker or {}).get("timestamp_contract") if isinstance(marker, dict) else {}
    marker_timestamp = marker_timestamp if isinstance(marker_timestamp, dict) else {}
    timestamp_trusted = (ping or {}).get("timestamp_trusted") if isinstance(ping, dict) else marker_timestamp.get("trusted")
    ping_timestamp = (ping or {}).get("timestamp_contract") if isinstance(ping, dict) else {}
    ping_timestamp = ping_timestamp if isinstance(ping_timestamp, dict) else {}
    timestamp_source = ping_timestamp.get("source") if isinstance(ping, dict) else marker_timestamp.get("source")
    timestamp_error = ping_timestamp.get("error") if isinstance(ping, dict) else marker_timestamp.get("error")
    time_state = time_trust_state(
        timestamp_trusted=timestamp_trusted,
        timestamp_source=timestamp_source,
        time_error=timestamp_error,
    )

    active_state = "inactive"
    active_state_reason = "daemon_process_not_confirmed"
    if not package_integrity_verified:
        active_state_reason = "package_integrity_verification_failed"
    elif not source_provenance_verified:
        active_state_reason = "source_provenance_not_verified"
    elif root_resolution.marker_found and not marker_root_valid:
        active_state_reason = root_resolution.error or "active_root_marker_invalid"
    elif not marker_root_valid:
        active_state_reason = "active_runtime_marker_missing"
    elif stopped_confirmed:
        active_state_reason = "daemon_stopped_confirmed"
    elif (
        process_fingerprint_match is False
        and not process_identity_confirmed
    ):
        active_state_reason = "pid_reused_process_fingerprint_mismatch"
    elif endpoint_reachable:
        if not endpoint_root_matches:
            active_state_reason = "endpoint_runtime_root_mismatch"
        elif endpoint_instance_matches is False:
            active_state_reason = "endpoint_daemon_instance_mismatch"
        elif endpoint_instance_matches is None and not endpoint_pid_matches:
            active_state_reason = "endpoint_pid_mismatch"
        elif not heartbeat_is_fresh:
            active_state = "active_degraded"
            active_state_reason = "endpoint_identity_confirmed_heartbeat_stale"
        else:
            active_state = daemon_active_state(
                marker_found=True,
                pid_alive=True,
                ping_ok=True,
                timestamp_trusted=timestamp_trusted,
            )
            active_state_reason = "endpoint_runtime_identity_confirmed"
    elif os_pid_alive and marker_heartbeat_fresh:
        if probe_endpoint:
            active_state = "active_degraded"
            active_state_reason = "fresh_marker_and_live_pid_endpoint_unreachable"
        else:
            active_state = "active_unverified"
            active_state_reason = "fresh_marker_and_live_pid_endpoint_not_probed"
    elif os_pid_alive:
        active_state_reason = "live_pid_but_heartbeat_stale"

    if process_identity_confirmed:
        identity_state = "endpoint_identity_confirmed"
    elif process_fingerprint_match is False:
        identity_state = "process_fingerprint_mismatch"
    elif endpoint_reachable:
        identity_state = "identity_mismatch"
    elif marker_root_valid and os_pid_alive:
        identity_state = "marker_pid_unverified"
    else:
        identity_state = "unknown"
    process_state = (
        "pid_reused"
        if process_fingerprint_match is False and not process_identity_confirmed
        else ("active" if alive else ("dead" if pid_int else "not_observed"))
    )
    heartbeat_state = "fresh" if heartbeat_is_fresh else ("stale" if heartbeat_age_seconds is not None else "unknown")
    if not probe_endpoint:
        readiness_state = "endpoint_not_probed"
        observation_state = "endpoint_not_probed"
    elif stopped_confirmed:
        readiness_state = "not_ready"
        observation_state = "stopped_verified"
    elif active_state == "active_trusted":
        readiness_state = "ready"
        observation_state = "live_verified"
    elif active_state == "active_degraded":
        readiness_state = "temporarily_unreachable_or_stale"
        observation_state = "live_degraded"
    else:
        readiness_state = "not_ready"
        observation_state = "live_probe_failed"

    return {
        "schema_version": DAEMON_SCHEMA_VERSION,
        "ok": active_state == "active_trusted",
        "active_state": active_state,
        "degraded": active_state == "active_degraded",
        "runtime_active_state": active_state,
        "process_state": process_state,
        "identity_state": identity_state,
        "readiness_state": readiness_state,
        "heartbeat_state": heartbeat_state,
        "observation_state": observation_state,
        "time_trust_state": time_state,
        "timestamp_degraded": timestamp_trusted is not True,
        "timestamp_does_not_block_startup": True,
        "runtime_version": runtime_version_full,
        "runtime_version_full": runtime_version_full,
        "active_root": str(subject_root),
        "configured_runtime_root": str(requested_root),
        "requested_runtime_root": str(requested_root),
        "resolved_active_root": str(root_resolution.root),
        "subject_runtime_root": str(subject_root),
        "active_root_source": root_resolution.source,
        "active_root_validation_error": root_resolution.error,
        "marker_path": str(marker_path),
        "marker_found": root_resolution.marker_found,
        "marker_valid": marker_root_valid,
        "package_integrity_verified": package_integrity_verified,
        "package_integrity_verification": package_verification,
        "source_provenance_verified": source_provenance_verified,
        "source_provenance": source_provenance,
        "marker": marker,
        "pid": pid_int,
        "pid_alive": alive,
        "pid_alive_os_probe": raw_os_pid_alive,
        "pid_alive_os_identity": os_pid_alive,
        "pid_alive_source": pid_alive_source,
        "process_fingerprint_schema_version": PROCESS_FINGERPRINT_SCHEMA_VERSION,
        "expected_process_fingerprint": expected_process_fingerprint,
        "observed_process_fingerprint": observed_process_fingerprint,
        "process_fingerprint_match": process_fingerprint_match,
        "process_identity_confirmed": process_identity_confirmed,
        "endpoint_probe_performed": bool(probe_endpoint),
        "endpoint_pid_matches": endpoint_pid_matches,
        "endpoint_root_matches": endpoint_root_matches,
        "endpoint_instance_matches": endpoint_instance_matches,
        "endpoint_identity_basis": endpoint_identity_basis,
        "daemon_instance_id": marker_instance_id or endpoint_instance_id or None,
        "marker_daemon_instance_id": marker_instance_id or None,
        "endpoint_daemon_instance_id": endpoint_instance_id or None,
        "endpoint_identity_matches": endpoint_identity_matches,
        "endpoint_expected_active_root": str(subject_root),
        "endpoint_reported_active_root": (
            str(endpoint_reported_root) if endpoint_reported_root not in (None, "") else None
        ),
        "endpoint_reachable": endpoint_reachable,
        "ping_endpoint": ping_endpoint,
        "ping": ping,
        "ping_error": ping_error,
        "timestamp_trusted": timestamp_trusted,
        "timestamp_source": timestamp_source,
        "timestamp_error": timestamp_error,
        "heartbeat_fresh": heartbeat_is_fresh,
        "heartbeat_age_seconds": heartbeat_age_seconds,
        "heartbeat_fresh_threshold_seconds": heartbeat_fresh_threshold_seconds,
        "heartbeat_source": heartbeat_source,
        "marker_heartbeat_fresh": marker_heartbeat_fresh,
        "marker_heartbeat_age_seconds": marker_heartbeat_age,
        "endpoint_heartbeat_fresh": ping_heartbeat_fresh if endpoint_reachable else None,
        "endpoint_heartbeat_age_seconds": ping_heartbeat_age if endpoint_reachable else None,
        "active_state_reason": active_state_reason,
        "stopped_confirmed": stopped_confirmed,
        "recommended_repair": None if stopped_confirmed or not probe_endpoint else _daemon_degraded_recommendation(
            endpoint_reachable=endpoint_reachable,
            endpoint_root_matches=endpoint_root_matches,
            endpoint_pid_matches=endpoint_pid_matches,
            endpoint_instance_matches=endpoint_instance_matches,
            timestamp_trusted=timestamp_trusted,
            heartbeat_fresh=heartbeat_is_fresh and (endpoint_reachable or os_pid_alive),
        ),
        "truth_boundary": (
            "Status active_trusted wymaga pełnej zgodności rozmiarów i SHA-256 manifestu, "
            "zweryfikowanego pochodzenia źródła, zgodnego markera, "
            "zgodności rootu runtime oraz daemon_instance_id między markerem i endpointem; PID pozostaje dodatkowym dowodem "
            "i jest wymagany tylko dla legacy endpointu bez instance ID. runtime_process_active=true, świeży heartbeat i lokalny endpoint pozostają wymagane. "
            "Żywy PID bez potwierdzonej tożsamości nie wystarcza. Zaufanie czasu jest raportowane osobno; "
            "brak czasu sieciowego nie blokuje startu. Endpoint chwilowo niedostępny przy żywym PID i świeżym "
            "markerze daje wyłącznie active_degraded."
        ),
    }


@sanitized_daemon_status
def refresh_daemon_time(
    config: JaznConfig,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    timeout: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    before = status_daemon(config, host=host, port=port)
    subject_root = _confirmed_daemon_subject_root(config, before)
    if subject_root is None:
        return {
            "schema_version": DAEMON_SCHEMA_VERSION,
            "ok": False,
            "error_code": "daemon_identity_not_confirmed",
            "refresh_response": None,
            "refresh_error": "daemon identity/root confirmation failed before refresh-time",
            "status": before,
        }
    response: dict[str, Any] | None = None
    error: str | None = None
    try:
        response = http_json(
            "POST",
            daemon_url(host, int(port), "/refresh-time"),
            {},
            timeout=timeout,
            token=read_daemon_auth_token(subject_root),
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    status = status_daemon(config, host=host, port=port)
    return {
        "schema_version": DAEMON_SCHEMA_VERSION,
        "ok": error is None,
        "refresh_response": response,
        "refresh_error": error,
        "status": status,
    }


@sanitized_daemon_status
def inject_daemon_trusted_time(
    config: JaznConfig,
    *,
    trusted_time_iso: str,
    source: str | None = None,
    max_age_seconds: int | None = None,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    timeout: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "trusted_time_iso": str(trusted_time_iso).strip(),
        "source": source or "chatgpt_loader_time",
    }
    if max_age_seconds is not None:
        payload["max_age_seconds"] = int(max_age_seconds)
    before = status_daemon(config, host=host, port=port)
    subject_root = _confirmed_daemon_subject_root(config, before)
    if subject_root is None:
        return {
            "schema_version": DAEMON_SCHEMA_VERSION,
            "ok": False,
            "error_code": "daemon_identity_not_confirmed",
            "inject_response": None,
            "inject_error": "daemon identity/root confirmation failed before trusted-time injection",
            "status": before,
            "truth_boundary": "Trusted time injection is refused until endpoint PID and subject root identity are confirmed.",
        }
    response: dict[str, Any] | None = None
    error: str | None = None
    try:
        response = http_json(
            "POST",
            daemon_url(host, int(port), "/trusted-time"),
            payload,
            timeout=timeout,
            token=read_daemon_auth_token(subject_root),
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    probe, probe_error, probe_endpoint = _probe_daemon_status(
        host,
        int(port),
        timeout=min(max(float(timeout), 0.1), DEFAULT_LITE_STATUS_HTTP_TIMEOUT_SECONDS),
    )
    active_state = str((probe or {}).get("active_state") or (response or {}).get("active_state") or "inactive")
    status = {
        "active_state": active_state,
        "ping": probe,
        "ping_error": probe_error,
        "ping_endpoint": probe_endpoint,
        "timestamp_trusted": (probe or {}).get("timestamp_trusted", (response or {}).get("timestamp_trusted")),
    }
    return {
        "schema_version": DAEMON_SCHEMA_VERSION,
        "ok": bool(error is None and active_state == "active_trusted"),
        "inject_response": response,
        "inject_error": error,
        "status": status,
        "truth_boundary": "Trusted time is accepted only when explicitly injected by the host/loader or confirmed by network time; local fallback is never silently promoted.",
    }


def init_runtime_write_v1_daemon(
    config: JaznConfig,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    timeout: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    before = status_daemon(config, host=host, port=port)
    subject_root = _confirmed_daemon_subject_root(config, before)
    if subject_root is None:
        return {
            "schema_version": DAEMON_SCHEMA_VERSION,
            "ok": False,
            "error_code": "daemon_identity_not_confirmed",
            "init_response": None,
            "init_error": "daemon identity/root confirmation failed before runtime-write-init",
            "status": before,
        }
    response: dict[str, Any] | None = None
    error: str | None = None
    try:
        response = http_json(
            "POST",
            daemon_url(host, int(port), "/runtime-write-init"),
            {},
            timeout=timeout,
            token=read_daemon_auth_token(subject_root),
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    status = status_daemon(config, host=host, port=port)
    return {
        "schema_version": DAEMON_SCHEMA_VERSION,
        "ok": error is None,
        "init_response": response,
        "init_error": error,
        "status": status,
    }


def chat_daemon_submit(
    config: JaznConfig,
    user_text: str,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    session_id: str | None = None,
    no_carryover: bool = False,
    client: str = "chatgpt_daemon_bridge",
    command: str = "--chat",
    model_channel_config: dict[str, Any] | None = None,
    reset_session: bool = False,
    request_id: str | None = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    expected_daemon_instance_id: str | None = None,
) -> dict[str, Any]:
    text = str(user_text or "").strip()
    if not text:
        return {"ok": False, "error_code": "empty_message", "schema_version": DAEMON_SCHEMA_VERSION}
    try:
        normalized_request_id = normalize_daemon_request_id(request_id)
    except ValueError as exc:
        return {
            "ok": False,
            "error_code": str(exc),
            "request_id": str(request_id or ""),
            "schema_version": DAEMON_SCHEMA_VERSION,
        }
    payload: dict[str, Any] = {
        "message": text,
        "client": client,
        "command": canonical_chat_command(command),
        "model_channel_config": normalize_model_channel_config(model_channel_config),
        "reset_session": bool(reset_session),
        "no_carryover": bool(no_carryover),
        "request_id": normalized_request_id,
    }
    if session_id:
        payload["session_id"] = session_id
    if expected_daemon_instance_id is not None:
        try:
            payload["expected_daemon_instance_id"] = validate_expected_daemon_instance(expected_daemon_instance_id)
        except ValueError:
            return {"ok": False, "accepted": False, "error_code": "invalid_expected_daemon_instance",
                    "request_id": normalized_request_id, "must_not_resubmit_user_message": True}
    try:
        result = http_json(
            "POST",
            daemon_url(host, int(port), "/chat-submit"),
            payload,
            timeout=max(0.1, float(timeout)),
            token=read_daemon_auth_token(config.root),
        )
        if expected_daemon_instance_id is not None and (
            result.get("accepted") is not True
            or result.get("daemon_instance_id") != expected_daemon_instance_id
            or result.get("request_id") != normalized_request_id
        ):
            return {"ok": False, "accepted": False, "error_code": "daemon_submit_authority_unverified",
                    "request_id": normalized_request_id, "request_acceptance": "unknown",
                    "must_not_resubmit_user_message": True}
        result.setdefault("accepted", True)
        result.setdefault("request_id", normalized_request_id)
        return result
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8", errors="replace"))
        except Exception:
            body = {}
        if isinstance(body, dict):
            body.setdefault("ok", False)
            body.setdefault("accepted", False)
            body.setdefault("request_id", normalized_request_id)
            body.setdefault("http_status", exc.code)
            body.setdefault("schema_version", DAEMON_SCHEMA_VERSION)
            return body
        return {
            "ok": False,
            "accepted": False,
            "error_code": "daemon_chat_submit_http_error",
            "http_status": exc.code,
            "error": f"HTTPError: {exc}",
            "request_id": normalized_request_id,
            "schema_version": DAEMON_SCHEMA_VERSION,
        }
    except Exception as exc:
        # Legacy accepted=False is not an authoritative refusal when the
        # transport lost its response. Preserve the request for reconciliation.
        failure: dict[str, Any] = {
            "ok": False,
            "accepted": False,
            "error_code": "daemon_chat_submit_failed",
            "error": f"{type(exc).__name__}: {exc}",
            "request_id": normalized_request_id,
            "schema_version": DAEMON_SCHEMA_VERSION,
            "request_acceptance": "unknown",
            "submit_acknowledged": False,
            "submit_outcome_authoritative": False,
            "safe_recovery": "poll_same_request_id_before_any_retry",
            "must_not_resubmit_user_message": True,
        }
        try:
            failure["status"] = status_daemon(config, host=host, port=port)
        except Exception as diagnostic_error:
            # Optional diagnostics must never erase the uncertain request ID.
            failure["status_probe_error_type"] = type(diagnostic_error).__name__
        return failure


def chat_daemon_result(
    config: JaznConfig,
    request_id: str,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    timeout: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    raw_request_id = str(request_id or "").strip()
    if not raw_request_id:
        return {
            "ok": False,
            "error_code": "missing_request_id",
            "request_id": "",
            "schema_version": DAEMON_SCHEMA_VERSION,
        }
    try:
        normalized_request_id = normalize_daemon_request_id(raw_request_id)
    except ValueError as exc:
        return {
            "ok": False,
            "error_code": str(exc),
            "request_id": str(request_id or ""),
            "schema_version": DAEMON_SCHEMA_VERSION,
        }
    endpoint = f"/chat-result/{urllib.parse.quote(normalized_request_id, safe='')}"
    errors: list[str] = []
    for attempt in range(1, 4):
        try:
            result = http_json(
                "GET",
                daemon_url(host, int(port), endpoint),
                timeout=max(0.1, float(timeout)),
                token=read_daemon_auth_token(config.root),
            )
            result.setdefault("request_id", normalized_request_id)
            result.setdefault("result_probe_attempt", attempt)
            return result
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8", errors="replace"))
            except Exception:
                body = {}
            if isinstance(body, dict) and body:
                body.setdefault("ok", False)
                body.setdefault("request_id", normalized_request_id)
                body.setdefault("http_status", exc.code)
                body.setdefault("schema_version", DAEMON_SCHEMA_VERSION)
                return body
            return {
                "ok": False,
                "error_code": "daemon_chat_result_http_error",
                "http_status": exc.code,
                "error": f"HTTPError: {exc}",
                "request_id": normalized_request_id,
                "schema_version": DAEMON_SCHEMA_VERSION,
            }
        except Exception as exc:
            errors.append(f"attempt={attempt}: {type(exc).__name__}: {exc}")
            if attempt < 3:
                time.sleep(0.05 * attempt)
    return {
        "ok": False,
        "error_code": "daemon_chat_result_failed",
        "error": "; ".join(errors),
        "request_id": normalized_request_id,
        "result_probe_attempts": 3,
        "schema_version": DAEMON_SCHEMA_VERSION,
    }


def _unwrap_daemon_chat_job(payload: dict[str, Any]) -> dict[str, Any]:
    request_id = str(payload.get("request_id") or "")
    job_status = str(payload.get("job_status") or "")
    result = payload.get("result")
    if (payload.get("done") is True or payload.get("phase_result_ready") is True) and isinstance(result, dict):
        unwrapped = dict(result)
        unwrapped.setdefault(
            "ok",
            job_status in {"completed", DAEMON_CHAT_JOB_HOST_PENDING_STATE},
        )
        unwrapped["daemon_job"] = dict(payload)
        return unwrapped
    return {
        "ok": False,
        "accepted": bool(payload.get("accepted", True)),
        "done": False,
        "error_code": "daemon_chat_pending",
        "request_id": request_id,
        "job_status": job_status or "queued",
        "result_endpoint": payload.get("result_endpoint") or f"/chat-result/{urllib.parse.quote(request_id, safe='')}",
        "retryable": True,
        "schema_version": DAEMON_SCHEMA_VERSION,
        "daemon_job": dict(payload),
    }


def _observe_submit_instance(
    config: JaznConfig, *, host: str, port: int,
) -> str | None:
    """Correlation pin for a legacy local caller, not a readiness proof."""
    if host not in LOOPBACK_CLIENTS:
        return None
    try:
        live = http_json(
            "GET", daemon_url(host, int(port), "/live"),
            timeout=0.75, token=read_daemon_auth_token(config.root),
        )
        if not isinstance(live, dict) or not _endpoint_confirms_root(config.root, live):
            return None
        return validate_expected_daemon_instance(live.get("daemon_instance_id"))
    except (OSError, HTTPException, ValueError, TypeError, RuntimeError):
        return None


def _reconcile_uncertain_submit(
    config: JaznConfig, submitted: dict[str, Any], *,
    host: str, port: int, expected_instance: str | None,
    expected_request_id: str | None, user_text: str,
    session_id: str | None, no_carryover: bool, client: str,
    command: str, model_channel_config: dict[str, Any] | None,
    reset_session: bool, wait_seconds: float, started: float,
) -> dict[str, Any]:
    """Recover only a matching receipt. Never issue another user-message POST."""
    request_id = str(submitted.get("request_id") or "")
    unknown = {
        **submitted, "ok": False, "accepted": None, "done": False,
        "error_code": "daemon_chat_pending",
        "request_acceptance": "unknown",
        "client_wait_status": "submit_outcome_unknown",
        "execution_failed": None, "submit_acknowledged": False,
        "submit_outcome_authoritative": False,
        "must_not_resubmit_user_message": True,
        "safe_recovery": "poll_same_request_id_before_any_retry",
    }
    # Never adopt an unpinned instance after losing the ACK. A missing row
    # can also mean admission is still in progress, not safe to resubmit.
    if expected_instance is None or not request_id or host not in LOOPBACK_CLIENTS:
        return unknown
    if expected_request_id is not None and request_id != expected_request_id.strip():
        return unknown
    try:
        if normalize_daemon_request_id(request_id) != request_id:
            return unknown
        fingerprint = daemon_chat_request_fingerprint(
            user_text=str(user_text or "").strip(),
            session_id=normalize_daemon_session_id(session_id),
            no_carryover=no_carryover, client=client, command=command,
            model_channel_config=model_channel_config, reset_session=reset_session,
            admission_owner_sha256=current_admission_owner(),
        )
        # Read the wire response, not a client envelope that fills missing IDs.
        observed = http_json(
            "GET", daemon_url(host, int(port),
                             "/chat-result/" + urllib.parse.quote(request_id, safe="")),
            timeout=DEFAULT_HTTP_TIMEOUT_SECONDS,
            token=read_daemon_auth_token(config.root),
        )
    except (OSError, HTTPException, ValueError, TypeError, OverflowError, RecursionError) as exc:
        # Transport, malformed wire data or invalid fingerprint input cannot
        # establish admission. Do not mask unexpected programming defects.
        unknown["reconciliation_error_type"] = type(exc).__name__
        return unknown
    if (not isinstance(observed, dict)
            or observed.get("accepted") is not True
            or observed.get("request_id") != request_id
            or observed.get("daemon_instance_id") != expected_instance
            or observed.get("request_fingerprint") != fingerprint
            or not isinstance(observed.get("job_status"), str)
            or type(observed.get("done")) is not bool
            or observed.get("recovery_required") is True
            or observed.get("host_settlement_unverified") is True):
        unknown["reconciliation_error_type"] = "authority_unverified"
        return unknown

    # The canonical authenticated GET holds the admission lock and exposes
    # only a matching job or durable tombstone; no cache inspection here.
    recovered = _unwrap_daemon_chat_job(observed)
    recovered.update(
        submit_acknowledged=False, submit_outcome_authoritative=True,
        request_acceptance="confirmed", admission_reconciled=True,
        must_not_resubmit_user_message=True,
    )
    if recovered.get("error_code") == "daemon_chat_pending":
        exhausted = time.monotonic() - started >= max(0.0, float(wait_seconds))
        recovered.update(
            client_wait_status="client_wait_timeout" if exhausted else "submit_ack_lost",
            client_wait_timeout=exhausted, execution_failed=False,
            wait_timeout_seconds=float(wait_seconds),
        )
    return recovered


def chat_daemon(
    config: JaznConfig,
    user_text: str,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    session_id: str | None = None,
    no_carryover: bool = False,
    client: str = "chatgpt_daemon_bridge",
    command: str = "--chat",
    model_channel_config: dict[str, Any] | None = None,
    reset_session: bool = False,
    request_id: str | None = None,
    timeout: float = DEFAULT_DAEMON_CHAT_TIMEOUT_SECONDS,
    poll_interval: float = DEFAULT_DAEMON_CHAT_POLL_INTERVAL_SECONDS,
    expected_daemon_instance_id: str | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    # Existing explicit pins retain precedence. Legacy local callers can
    # correlate a lost ACK with the same instance observed before submission.
    if expected_daemon_instance_id is None and str(user_text or "").strip():
        expected_daemon_instance_id = _observe_submit_instance(config, host=host, port=port)
    submit_timeout = min(DEFAULT_HTTP_TIMEOUT_SECONDS, max(0.5, float(timeout)))
    submitted = chat_daemon_submit(
        config,
        user_text,
        host=host,
        port=port,
        session_id=session_id,
        no_carryover=no_carryover,
        client=client,
        command=command,
        model_channel_config=model_channel_config,
        reset_session=reset_session,
        request_id=request_id,
        timeout=submit_timeout,
        **({"expected_daemon_instance_id": expected_daemon_instance_id}
           if expected_daemon_instance_id is not None else {}),
    )
    if submitted.get("accepted") is not True:
        if submitted.get("error_code") == "daemon_chat_submit_failed":
            return _reconcile_uncertain_submit(
                config, submitted, host=host, port=port,
                expected_instance=expected_daemon_instance_id,
                expected_request_id=request_id, user_text=user_text,
                session_id=session_id, no_carryover=no_carryover, client=client,
                command=command, model_channel_config=model_channel_config,
                reset_session=reset_session, wait_seconds=timeout, started=started,
            )
        return submitted
    if expected_daemon_instance_id is not None and (
        submitted.get("daemon_instance_id") != expected_daemon_instance_id
        or (request_id is not None and submitted.get("request_id") != request_id)
    ):
        return {"ok": False, "accepted": False, "error_code": "daemon_submit_authority_unverified",
                "request_id": request_id, "must_not_resubmit_user_message": True}
    if submitted.get("done") is True or submitted.get("phase_result_ready") is True:
        return _unwrap_daemon_chat_job(submitted)

    normalized_request_id = str(submitted.get("request_id") or request_id or "")
    deadline = time.monotonic() + max(0.0, float(timeout))
    last_payload = submitted
    last_poll_error: str | None = None
    while time.monotonic() < deadline:
        remaining = max(0.0, deadline - time.monotonic())
        if remaining <= 0:
            break
        time.sleep(min(max(0.02, float(poll_interval)), remaining))
        polled = chat_daemon_result(
            config,
            normalized_request_id,
            host=host,
            port=port,
            timeout=min(DEFAULT_HTTP_TIMEOUT_SECONDS, max(0.1, remaining)),
        )
        error_code = str(polled.get("error_code") or "")
        if error_code in {"daemon_chat_result_failed", "daemon_chat_result_http_error"}:
            last_poll_error = str(polled.get("error") or error_code)
            continue
        if error_code in {
            "daemon_chat_ledger_missing", "daemon_chat_ledger_invalid",
            "daemon_chat_ledger_unreadable", "daemon_chat_ledger_unresolved_record",
        }:
            return {
                "ok": False, "error_code": error_code,
                "request_id": normalized_request_id, "submit_acknowledged": True,
                "submitted_request_id": normalized_request_id,
                "admission_history_verified": False,
                "must_not_resubmit_user_message": True,
                "diagnostic_reason": "acknowledged_job_history_unverified",
            }
        if error_code == "chat_job_not_found":
            # The submit was acknowledged; the missing job is not permission
            # to replay the user's message on this or another runtime route.
            return {
                **polled,
                "submit_acknowledged": True,
                "submitted_request_id": normalized_request_id,
                "must_not_resubmit_user_message": True,
                "diagnostic_reason": "acknowledged_job_missing_from_daemon",
            }
        if error_code in {
            "missing_request_id",
            "request_id_too_long",
            "request_id_contains_unsafe_characters",
        }:
            return polled
        if expected_daemon_instance_id is not None and (
            polled.get("daemon_instance_id") != expected_daemon_instance_id
            or polled.get("request_id") != normalized_request_id
            or polled.get("accepted") is not True
        ):
            return {"ok": False, "accepted": False, "error_code": "daemon_poll_authority_unverified",
                    "request_id": normalized_request_id, "submit_acknowledged": True,
                    "must_not_resubmit_user_message": True}
        last_payload = polled
        if polled.get("done") is True or polled.get("phase_result_ready") is True:
            return _unwrap_daemon_chat_job(polled)

    pending = _unwrap_daemon_chat_job(last_payload)
    pending["request_id"] = normalized_request_id
    pending["wait_timeout_seconds"] = float(timeout)
    pending["client_wait_status"] = "client_wait_timeout"
    pending["client_wait_timeout"] = True
    pending["execution_failed"] = False
    if last_poll_error:
        pending["last_poll_error"] = last_poll_error
    return pending


@sanitized_daemon_status
def stop_daemon(
    config: JaznConfig,
    *,
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
    marker_output: Path | None = None,
    timeout: float = DEFAULT_STOP_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    marker_path = resolve_active_runtime_marker_path(config.root, marker_output)
    before = status_daemon(config, host=host, port=port, marker_output=marker_path)

    subject_root = _confirmed_daemon_subject_root(config, before)
    if subject_root is None:
        return {
            "schema_version": DAEMON_SCHEMA_VERSION,
            "ok": False,
            "stopped": False,
            "error_code": "daemon_identity_not_confirmed",
            "error": (
                "Odmowa wysłania /shutdown: endpoint nie potwierdził jednocześnie zgodnego rootu runtime "
                "i PID-u z aktywnego markera."
            ),
            "before": before,
            "shutdown_response": None,
            "shutdown_error": None,
            "after": before,
        }

    shutdown_response: dict[str, Any] | None = None
    shutdown_error: str | None = None
    try:
        shutdown_response = http_json(
            "POST",
            daemon_url(host, int(port), "/shutdown"),
            None,
            timeout=2.0,
            token=read_daemon_auth_token(subject_root),
        )
    except Exception as exc:
        shutdown_error = f"{type(exc).__name__}: {exc}"

    expected_pid = _daemon_pid_from_status(before)
    deadline = time.monotonic() + max(0.0, float(timeout))
    endpoint_down_observed = False
    process_exit_observed = False
    while time.monotonic() < deadline:
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            http_json("GET", daemon_url(host, int(port), "/ready"), timeout=min(0.5, remaining))
            endpoint_down_observed = False
        except Exception:
            endpoint_down_observed = True
        process_exit_observed = bool(expected_pid and not pid_is_alive(expected_pid))
        if endpoint_down_observed and process_exit_observed:
            break
        time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))

    after = status_daemon(config, host=host, port=port, marker_output=marker_path)
    expected_instance = before.get("daemon_instance_id")
    same_subject = bool(
        expected_pid and _daemon_pid_from_status(after) == expected_pid
        and _same_runtime_path(after.get("resolved_active_root"), subject_root)
        and (
            after.get("marker_daemon_instance_id") == expected_instance if expected_instance
            else process_fingerprint_matches(
                before.get("expected_process_fingerprint"), after.get("expected_process_fingerprint"),
            ) is True
        )
    )
    if same_subject and after.get("pid_alive_os_probe") is False:
        process_exit_observed = True
    stopped = same_subject and after.get("stopped_confirmed") is True
    marker = after.get("marker") or {}
    error_code = error = None
    if not stopped:
        if same_subject and marker.get("daemon_status") == "shutdown_degraded":
            error_code = "daemon_shutdown_degraded"
            error = "Daemon zgłosił niepełne zamknięcie procesów lub zasobów."
        elif process_exit_observed and after.get("endpoint_reachable") is False:
            error_code = "daemon_stop_unverified"
            error = "Brak potwierdzonego końcowego zapisu shutdown dla zatrzymywanej instancji."
        else:
            error_code = "daemon_stop_timeout"
            error = "Nie potwierdzono zakończenia procesu i zamknięcia endpointu."
    return {
        "schema_version": DAEMON_SCHEMA_VERSION,
        "ok": stopped,
        "stopped": stopped,
        "error_code": error_code,
        "error": error,
        "expected_pid": expected_pid,
        "endpoint_down_observed": endpoint_down_observed,
        "process_exit_observed": process_exit_observed,
        "before": before,
        "shutdown_response": shutdown_response,
        "shutdown_error": shutdown_error,
        "after": after,
        "truth_boundary": (
            "Stop jest sukcesem tylko wtedy, gdy właściwy endpoint Daemona został wcześniej potwierdzony "
            "i końcowy zapis pełnego shutdown dotyczy tej samej instancji, proces nie żyje i endpoint nie odpowiada."
        ),
    }


