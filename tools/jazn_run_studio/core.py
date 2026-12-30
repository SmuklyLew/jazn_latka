"""UI-independent operator contracts shared by desktop and terminal modes.

Runtime lifecycle belongs to run.py -> main.py. External process ownership
is a live Popen handle created here, never a PID imported from a settings file.
"""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from hashlib import sha256
from importlib.util import find_spec
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import urlsplit

from latka_jazn.tools.jazn_studio.core import verified_root
from latka_jazn.core.runtime_root import workspace_runtime_path
from latka_jazn.core.system_config import read_system_config, write_system_config
from .external import spawn, environment, run as run_external

MAX_OUTPUT = 2 * 1024 * 1024
MAX_LINE = 16384
SECRET_NAME = re.compile(r"token|secret|password|api.?key|credential|authorization", re.I)
SECRET_ASSIGNMENT = re.compile(
    r'''(?<![\w-])(["']?([\w-]+)["']?\s*[:=]\s*)'''
)
SECRET_ASSIGNMENT_NAME = re.compile(r"token|secret|password|api[_-]?key|credential", re.I)
SECRET_ASSIGNMENT_VALUE = re.compile(r'''"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;}]+''')


def _redact_assignments(text: str) -> str:
    # Scan complete keys once, then test their names. Searching every suffix of
    # a megabyte word with two greedy word ranges caused quadratic backtracking.
    # Public values are still scanned for nested secret assignments, as before.
    pieces: list[str] = []
    copied = position = 0
    while match := SECRET_ASSIGNMENT.search(text, position):
        position = match.end()
        if not SECRET_ASSIGNMENT_NAME.search(match.group(2)):
            continue
        value = SECRET_ASSIGNMENT_VALUE.match(text, position)
        if value is None:
            continue
        pieces.extend((text[copied:position], '"[UKRYTO]"'))
        copied = position = value.end()
    pieces.append(text[copied:])
    return "".join(pieces)


class StudioError(ValueError):
    """An operator action failed validation before execution."""


def helper_failure_code(raw: bytes) -> str:
    """Classify known profile failures without retaining traceback or values.

    A traceback is not trusted free text. Expose only fixed public codes,
    never its message, paths, input, or unrecognized exception class.
    """
    if not raw or len(raw) > MAX_OUTPUT:
        return "helper_failure_unclassified"
    lines = raw.decode("utf-8", "replace").rstrip().splitlines()
    if not lines or not any(line == "Traceback (most recent call last):" for line in lines):
        return "helper_failure_unclassified"
    exception = lines[-1].partition(":")[0]
    return {
        "latka_jazn.tools.application_shell.operator_paths.OperatorPathError": "operator_path_rejected",
        "PermissionError": "helper_permission_denied",
        "FileNotFoundError": "helper_file_missing",
        "json.decoder.JSONDecodeError": "helper_invalid_json",
        "ValueError": "helper_validation_failed",
        "KeyError": "helper_required_input_missing",
        "ModuleNotFoundError": "helper_dependency_missing",
    }.get(exception, "helper_failure_unclassified")


class Redactor:
    def __init__(self, environment: dict[str, str] | None = None):
        environment = dict(os.environ) if environment is None else environment
        self.values = sorted({v for k, v in environment.items() if SECRET_NAME.search(k) and v},
                             key=len, reverse=True)

    def text(self, value: str) -> str:
        text = value.replace("\x00", "")
        for secret in self.values:
            text = text.replace(secret, "[UKRYTO]")
        text = _redact_assignments(text)
        text = re.sub(r"(?i)\bBearer\s+[^\s\"',;]+", "Bearer [UKRYTO]", text)
        text = re.sub(r"\bsk-[A-Za-z0-9_-]+", "[UKRYTO]", text)
        text = re.sub(r"(https?://)[^/\s:@]+:[^/\s@]+@", r"\1[UKRYTO]@", text)
        return text


@dataclass(frozen=True)
class Action:
    key: str
    label: str
    args: tuple[str, ...]
    description: str
    timeout: int = 45
    mutates: bool = False


ACTIONS = (
    Action("version", "Wersja", ("--version",), "Wersja zainstalowanego systemu."),
    Action("preflight", "Sprawdź hosta", ("host-preflight", "--json"), "Możliwości hosta; bez aktywacji rozmowy."),
    Action("status", "Status runtime", ("status", "--json"), "Root, wersja, PID, endpoint, tożsamość i gotowość."),
    Action("doctor", "Pełna diagnostyka", ("doctor", "--json"), "Kanoniczna diagnoza systemu.", 120),
    Action("model", "Adapter i model", ("model-status", "--json"), "Konfiguracja adaptera językowego."),
    Action("memory", "Status pamięci", ("memory-status", "--json"), "Stan pamięci bez edycji danych."),
    Action("supervisor", "Status supervisora", ("supervisor-status", "--json"), "Tożsamość, heartbeat i aktywność nadzorcy; tylko odczyt."),
    Action("start", "Uruchom runtime", ("start",), "Start przez centralny control plane.", 90, True),
    Action("stop", "Zatrzymaj runtime", ("stop",), "Weryfikowany stop przez runtime; bez zabijania PID.", 45, True),
    Action("restart", "Restart runtime", ("restart", "--json"), "Kanoniczny restart z kontrolą tożsamości.", 120, True),
    Action("mcp", "Katalog MCP", ("mcp-probe", "--url", "http://127.0.0.1:8080/mcp",
           "--check-chatgpt-tool-catalog", "--timeout", "8"), "Probe osobnej sesji, bez wywołania rozmowy.", 30),
    Action("package", "Sprawdź paczkę", ("package-smoke", "--profile", "system", "--json"), "Walidacja paczki systemowej.", 180),
)
ACTION_BY_KEY = {a.key: a for a in ACTIONS}
DIAGNOSTIC_BATCH = ("version", "preflight", "status", "doctor", "model", "mcp")


@dataclass(frozen=True)
class Studio:
    key: str
    label: str
    entry: tuple[str, ...]
    description: str


STUDIOS = (
    Studio("operator", "Studio systemowe", ("tools/jazn_studio.py",), "Runtime, MCP i aktualizacje."),
    Studio("configuration", "Konfiguracja", ("tools/jazn_config_studio.py",), "Walidowane profile przyszłych uruchomień."),
    Studio("memory", "Pamięć", ("tools/jazn_memory_studio.py",), "Kanoniczne operacje i inspekcja pamięci."),
    Studio("rebuild", "Odbudowa pamięci", ("tools/rebuild_memory_app.py",), "Rekonstrukcja z kontrolą źródeł."),
    Studio("tests", "Testy", ("tools/jazn_tests_studio.py",), "Katalog, wykonanie i historia testów."),
    Studio("packages", "Generator paczek", ("tools/jazn_pack_generator.py",), "Budowanie i kontrola dystrybucji."),
    Studio("dependencies", "Zależności", ("-m", "latka_jazn.tools.dependency_studio", "--ui", "window"), "Profile i zweryfikowany wheelhouse."),
    Studio("python", "Python Runtime", ("-m", "latka_jazn.tools.python_runtime_studio", "--ui", "window"), "Zarządzanie interpreterami."),
    Studio("start", "Studio Startu (klasyczne)", ("tools/jazn_start_studio.py",), "Dotychczasowa konsola operatora."),
    Studio("versions", "Wersje i metadane", ("tools/jazn_version_rebuild.py",), "Wersjonowanie, backup i kanoniczne metadane."),
)


def _path_without_links(path: Path) -> Path:
    for component in (path, *path.parents):
        if component.is_symlink() or component.is_junction():
            raise StudioError("Dowiązania nie są dozwolone w ścieżce ustawień lub raportu")
    return path


@dataclass(frozen=True)
class Settings:
    python: str = ""
    mcp_python: str = ""
    ollama: str = ""
    cloudflared: str = ""
    tunnel_config: str = ""
    tunnel_id: str = ""
    model: str = ""
    theme: str = "technical-workbench"
    accent: str = "#A783DB"
    cloudflare_url: str = ""
    mcp_port: str = "8080"
    daemon_url: str = "http://127.0.0.1:8787"
    secrets_file: str = ""
    runtime_profile: str = "off"
    service_refresh_seconds: str = "10"
    ollama_host: str = "127.0.0.1"
    ollama_port: str = ""  # Empty preserves legacy endpoint configuration.
    ollama_models: str = ""
    ollama_auto: str = "1"

    def api_base(self) -> str:
        from latka_jazn.core.ollama_endpoint import ollama_api_base
        return ollama_api_base("http://127.0.0.1:" + self.ollama_port if self.ollama_port else None)

    def validate_ollama(self, *, check_folder: bool = True) -> None:
        if self.ollama_host not in ("127.0.0.1", "localhost"):
            raise StudioError("Ollama lokalna wymaga adresu 127.0.0.1 lub localhost.")
        if self.ollama_auto not in ("0", "1"):
            raise StudioError("Nieprawidłowe ustawienie wykrywania modeli.")
        if self.ollama_port and (not re.fullmatch("[1-9][0-9]{3,4}", self.ollama_port)
                                 or not 1024 <= int(self.ollama_port) <= 65535):
            raise StudioError("Port Ollamy musi być liczbą od 1024 do 65535.")
        if self.ollama_models:
            folder = Path(self.ollama_models)
            if not check_folder:
                return
            if (not folder.is_absolute() or str(folder).startswith(("//", "\\\\"))
                    or not folder.is_dir() or folder.parent == folder):
                raise StudioError("Wybierz istniejący lokalny folder modeli Ollamy.")
            if any(folder.iterdir()) and not all((folder / k).is_dir() for k in ("blobs", "manifests")):
                raise StudioError("Wybierz pusty folder lub katalog zawierający blobs i manifests.")


    @classmethod
    def validate(cls, data: dict[str, Any], *, check_folder: bool = True) -> Settings:
        if not isinstance(data, dict) or set(data) - set(cls.__dataclass_fields__):
            raise StudioError("Nieznane pola ustawień")
        if any(not isinstance(v, str) or len(v) > 2048 or any(c in v for c in "\0\r\n") for v in data.values()):
            raise StudioError("Ustawienia muszą być krótkimi tekstami bez znaków sterujących")
        obj = cls(**data)
        obj.validate_ollama(check_folder=check_folder)
        if obj.service_refresh_seconds not in {"1", "10", "30", "60"}:
            raise StudioError("Odstęp monitorowania: 1, 10, 30 albo 60 sekund")
        from .workbench_theme import THEME_CHOICES
        if obj.theme not in {key for _, key in THEME_CHOICES}:
            raise StudioError("Nieznany motyw")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", obj.accent):
            raise StudioError("Kolor wymaga formatu #RRGGBB")
        for path in (obj.python, obj.mcp_python, obj.ollama, obj.cloudflared, obj.tunnel_config, obj.secrets_file):
            if path and (not Path(path).is_absolute() or not Path(path).is_file()):
                raise StudioError("Wskaż istniejący plik przez ścieżkę absolutną")
        if obj.tunnel_id and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}", obj.tunnel_id):
            raise StudioError("Nieprawidłowa nazwa / UUID tunelu")
        if obj.model and (obj.model.startswith("-") or not re.fullmatch(r"[\w./:@-]{1,200}", obj.model)):
            raise StudioError("Nieprawidłowa nazwa modelu")
        if not re.fullmatch(r"[0-9]{4,5}", obj.mcp_port) or not 1024 <= int(obj.mcp_port) <= 65535:
            raise StudioError("Port MCP musi być liczbą od 1024 do 65535")
        try:
            daemon = urlsplit(obj.daemon_url)
            daemon_port = daemon.port
        except ValueError as exc:
            raise StudioError("Nieprawidłowy adres lokalnego daemona") from exc
        if (daemon.scheme != "http" or daemon.hostname != "127.0.0.1"
                or daemon_port is None or not 1 <= daemon_port <= 65535
                or daemon.username is not None
                or daemon.password is not None or daemon.path not in {"", "/"}
                or daemon.query or daemon.fragment):
            raise StudioError("Adres daemona musi wskazywać wyłącznie http://127.0.0.1:PORT")
        if obj.ollama_port and int(obj.ollama_port) in (daemon_port, int(obj.mcp_port)):
            raise StudioError("Ollama, Jaźń i MCP wymagają różnych portów.")
        if daemon_port == int(obj.mcp_port):
            raise StudioError("Jaźń i MCP wymagają różnych portów.")
        if obj.cloudflare_url:
            from latka_jazn.tools.jazn_studio.core import StudioSettings
            StudioSettings.validate({"cloudflare_url": obj.cloudflare_url})
        if obj.runtime_profile not in {"off", "operator"}:
            raise StudioError("Profil runtime: off albo operator")
        # Session catalog and checkpoint identities use the explicit loopback port.
        return replace(obj, daemon_url=f"http://127.0.0.1:{daemon_port}")


def daemon_cli_options(settings: Settings) -> list[str]:
    """Validated local endpoint args shared by Studio lifecycle and chat.

    Do not infer daemon ownership from a listening port. The canonical CLI
    performs root/process verification; Studio only selects the endpoint.
    """
    checked = Settings.validate(asdict(settings), check_folder=False)
    endpoint = urlsplit(checked.daemon_url)
    assert endpoint.port is not None  # Guaranteed by Settings.validate.
    return ["--daemon-host", "127.0.0.1", "--daemon-port", str(endpoint.port)]


def settings_path(root: Path) -> Path:
    # Acceptance settings survive GUI reopens independently of session markers.
    # Ordinary production Studio preserves its existing configuration contract.
    if os.environ.get("JAZN_STUDIO_ACCEPTANCE_PROFILE") == "isolated":
        operator = os.environ.get("JAZN_OPERATOR_STATE_ROOT", "").strip()
        if not operator:
            raise StudioError("Brak odizolowanego katalogu operatora")
        return _path_without_links(Path(operator).resolve() / "jazn_run_studio" / "settings.json")
    from latka_jazn.core.local_settings_layout import (
        local_settings_enabled, resolve_local_settings_layout,
    )
    if local_settings_enabled(root):
        layout = resolve_local_settings_layout(root)
        return _path_without_links(layout.operator / "jazn_run_studio" / "settings.json")
    return _path_without_links(workspace_runtime_path(root) / "jazn_run_studio" / "settings.json")


def load_settings(root: Path) -> tuple[Settings, str | None]:
    canonical = read_system_config(root)
    target = settings_path(root)
    legacy = _path_without_links(Path(root).resolve() / "workspace_runtime" / "jazn_run_studio" / "settings.json")
    source = target
    if (
        os.environ.get("JAZN_STUDIO_ACCEPTANCE_PROFILE") != "isolated"
        and not target.exists()
        and target != legacy
        and legacy.is_file()
    ):
        source = legacy
    if not source.exists():
        return Settings.validate(dict(canonical.studio)), None
    raw = source.read_bytes()
    if len(raw) > 32768:
        raise StudioError("Zbyt duży plik ustawień")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise StudioError("Nieprawidłowy format ustawień Studio")
    from latka_jazn.core.local_settings_layout import (
        local_settings_enabled,
    )
    local_owned = local_settings_enabled(root)
    merged = (
        {**canonical.studio, **data}
        if local_owned or os.environ.get("JAZN_STUDIO_ACCEPTANCE_PROFILE") == "isolated"
        else {**data, **canonical.studio}
    )
    return Settings.validate(merged, check_folder=False), sha256(raw).hexdigest()


def save_settings(root: Path, settings: Settings, expected: str | None) -> str:
    """Serialize cooperating writers; reject stale digests before replacement.

    Legacy settings remain a read-only import source for new local roots.
    """
    from latka_jazn.core.local_settings_layout import local_settings_enabled
    from latka_jazn.core.operator_settings_transaction import exclusive_settings_lock

    settings = Settings.validate(asdict(settings))
    target = settings_path(root)
    _path_without_links(target)

    with exclusive_settings_lock(target):
        _path_without_links(target)
        legacy = _path_without_links(
            Path(root).resolve() / "workspace_runtime" / "jazn_run_studio" / "settings.json"
        )
        previous = target
        if (
            os.environ.get("JAZN_STUDIO_ACCEPTANCE_PROFILE") != "isolated"
            and not target.exists()
            and target != legacy
            and legacy.is_file()
        ):
            previous = legacy
        current = sha256(previous.read_bytes()).hexdigest() if previous.exists() else None
        if current != expected:
            raise StudioError("Ustawienia zmieniły się na dysku; wczytaj je ponownie")

        canonical = read_system_config(root)
        shared = {
            key: val for key, val in (
                ("python", settings.python),
                ("model", settings.model),
                ("daemon_url", settings.daemon_url),
            ) if val
        }
        if (
            os.environ.get("JAZN_STUDIO_ACCEPTANCE_PROFILE") != "isolated"
            and not local_settings_enabled(root)
        ):
            write_system_config(
                root, canonical.values, shared, expected_digest=canonical.digest
            )

        data = (json.dumps(asdict(settings), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        fd, name = tempfile.mkstemp(dir=target.parent, prefix=".settings-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            _path_without_links(target)
            _path_without_links(Path(name))
            if target.parent.resolve() != Path(name).parent.resolve():
                raise StudioError("Zmiana katalogu ustawień podczas zapisu")
            os.replace(name, target)
        finally:
            Path(name).unlink(missing_ok=True)
        return sha256(data).hexdigest()

def python_executable(settings: Settings, *, root: Path | None = None,
                      role: str = "core") -> str:
    if role not in {"core", "mcp"}:
        raise StudioError("Nieznana rola interpretera")
    if role == "core":
        from latka_jazn.dependencies.environment_manager import (
            EnvironmentPolicyError, inspect_external_environment, load_environment_policy,
        )
        project_root = Path(root).resolve() if root else Path(__file__).resolve().parents[2]
        try:
            policy = load_environment_policy(project_root)
            if policy is not None:
                external = inspect_external_environment(project_root, policy)
                if not external["ready"]:
                    raise StudioError("External Python: " + ", ".join(external["errors"]))
                selected = str(external["python_executable"])
                if (settings.python
                        and os.path.normcase(os.path.abspath(settings.python))
                        != os.path.normcase(os.path.abspath(selected))):
                    raise StudioError(
                        "Zapisany Python JSS jest inny niż wybrany External; zaktualizuj ustawienia"
                    )
                return selected
        except EnvironmentPolicyError as exc:
            raise StudioError("Błędna polityka Pythona: " + str(exc)) from exc
    explicit = settings.python or os.environ.get("JAZN_STUDIO_PYTHON", "")
    if explicit:
        if not Path(explicit).is_absolute() or not Path(explicit).is_file():
            raise StudioError("Nieprawidłowy JAZN_STUDIO_PYTHON / interpreter")
        return explicit
    if getattr(sys, "frozen", False):
        raise StudioError("Wersja EXE wymaga ścieżki do Pythona w ustawieniach lub JAZN_STUDIO_PYTHON")
    from latka_jazn.dependencies.private_python import selected_private_python
    try:
        private = selected_private_python(Path(__file__).resolve().parents[2])
    except RuntimeError as exc:
        raise StudioError("Prywatny interpreter Jaźni jest niegotowy: " + str(exc)) from exc
    return private or sys.executable


def executable(explicit: str, name: str) -> str:
    found = explicit or shutil.which(name)
    if not found or not Path(found).is_file():
        raise StudioError("Brak programu: " + name + ". Otwórz stronę instalacji w Studio.")
    return str(Path(found).absolute())


def discovery(settings: Settings) -> dict[str, Any]:
    return {
        "python": settings.python or os.environ.get("JAZN_STUDIO_PYTHON") or (None if getattr(sys, "frozen", False) else sys.executable),
        "python_version": sys.version.split()[0],
        "ollama": settings.ollama or shutil.which("ollama"),
        "cloudflared": settings.cloudflared or shutil.which("cloudflared"),
        "git": shutil.which("git"),
        "dependencies": {m: find_spec(m) is not None for m in ("PySide6", "mcp", "uvicorn", "starlette", "pydantic")},
        "chatgpt": "Zdalny host; lokalny proces nie jest zarządzany przez Studio",
        "openai_api": "Planowane; lokalna rozmowa Ollama nie wymaga klucza",
    }


def mcp_dependency_preflight(interpreter: str, root: Path) -> dict[str, bool]:
    """Verify core and MCP imports *and declared versions* in the exact interpreter.

    The probe is read-only and isolated (-I). No pip, gateway start or daemon
    lifecycle is allowed here. A module import alone does not prove SDK API
    compatibility or that the pinned distribution version is installed.
    """
    script = (
        "import importlib, importlib.metadata, json, sys\n"
        "names = ('mcp', 'uvicorn', 'starlette', 'pydantic', 'packaging', 'tzdata')\n"
        "result = {}\n"
        "for name in names:\n"
        "    try:\n"
        "        if sys.version_info < (3, 12):\n"
        "            raise RuntimeError('unsupported_python')\n"
        "        importlib.import_module(name)\n"
        "        if name == 'mcp':\n"
        "            from mcp.server import MCPServer\n"
        "            from mcp.server.mcpserver import RequestStateSecurity\n"
        "        result[name] = {'import_ok': True, 'version': importlib.metadata.version(name)}\n"
        "    except Exception:\n"
        "        result[name] = {'import_ok': False, 'version': None}\n"
        "print(json.dumps(result))\n"
    )
    try:
        result = run_external([interpreter, "-I", "-c", script], cwd=root, timeout=15)
        if result.returncode or len(result.stdout) > 2048:
            raise StudioError("Interpreter MCP nie przeszedł kontroli importów")
        checks = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise StudioError("Nie można zweryfikować zależności wybranego interpretera MCP") from exc
    names = ("mcp", "uvicorn", "starlette", "pydantic", "packaging", "tzdata")
    if not isinstance(checks, dict) or set(checks) != set(names):
        raise StudioError("Nieprawidłowa odpowiedź kontroli zależności MCP")
    from packaging.requirements import Requirement
    import tomllib

    try:
        declared = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        requirements = [
            *declared["project"]["dependencies"],
            *declared["project"]["optional-dependencies"]["mcp-http"],
        ]
        specs = {str(Requirement(item).name).lower().replace("_", "-"): Requirement(item)
                 for item in requirements}
        if set(specs) != set(names):
            raise ValueError("mcp_http_profile_incomplete")
        output: dict[str, bool] = {}
        for name in names:
            item = checks[name]
            if not isinstance(item, dict) or type(item.get("import_ok")) is not bool:
                raise ValueError("invalid_mcp_import_status")
            version = item.get("version")
            output[name] = bool(
                item["import_ok"]
                and isinstance(version, str)
                and specs[name].specifier.contains(version, prereleases=True)
            )
        return output
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise StudioError("Nie można zweryfikować wersji profilu MCP (core + mcp-http) z pyproject.toml") from exc

def daemon_evidence(data: dict[str, Any], *, expected_root: Path | None = None) -> dict[str, Any]:
    """Keep separate proof of process, runtime root and package identity."""
    from latka_jazn.version import PACKAGE_VERSION_FULL
    daemon = data.get("daemon")
    daemon = daemon if isinstance(daemon, dict) else {}
    ping = daemon.get("ping")
    ping = ping if isinstance(ping, dict) else {}
    matrix = data.get("capability_matrix")
    matrix = matrix if isinstance(matrix, dict) else {}
    root = data.get("resolved_active_root") or data.get("root")
    root_matches = None
    if expected_root is not None:
        try:
            root_matches = (isinstance(root, str) and Path(root).is_absolute()
                            and Path(root).resolve() == expected_root.resolve())
        except (OSError, ValueError, RuntimeError):
            root_matches = False
    # Compare live endpoint identity with the installed SYSTEM, not a historical
    # marker.runtime_version_full. Old markers can survive a verified lifecycle
    # transition, while an explicit mismatching live ping must still fail closed.
    system_version = data.get("runtime_version_full") or data.get("runtime_version")
    daemon_version = (
        ping.get("runtime_version")
        or daemon.get("runtime_version_full")
        or daemon.get("runtime_version")
    )
    version_matches = (
        system_version == PACKAGE_VERSION_FULL
        and daemon_version == PACKAGE_VERSION_FULL
    ) if expected_root is not None else None
    # A canonical active_ready + ready core is positive *service readiness*,
    # never proof of model-generated speech or accepted finalization.
    conversation_ready = matrix.get("conversation_ready") is True or (
        "conversation_ready" not in matrix
        and data.get("operational_state") == "active_ready"
        and data.get("runtime_core_ready") is True
        and daemon.get("readiness_state") == "ready"
    )
    # A missing/invalid probe must not become a positive inactivity proof.
    # Only the canonical live status can classify a fresh empty stage or a
    # verified stopped daemon; a PID fingerprint mismatch remains ambiguous.
    inactive_confirmed = (
        root_matches is True
        and system_version == PACKAGE_VERSION_FULL
        and daemon.get("resolved_active_root") == str(expected_root.resolve())
        and data.get("schema_version") == "runpy_status/v1"
        and data.get("status_scope") == "live_endpoint"
        and daemon.get("package_integrity_verified") is True
        and daemon.get("source_provenance_verified") is True
        and daemon.get("active_state") == "inactive"
        and daemon.get("pid_alive") is False
        and daemon.get("pid_alive_os_probe") is False
        and daemon.get("endpoint_probe_performed") is True
        and daemon.get("endpoint_reachable") is False
        and (
            (daemon.get("active_state_reason") == "active_runtime_marker_missing"
             and daemon.get("marker_found") is False and daemon.get("pid") is None)
            or (daemon.get("active_state_reason") == "daemon_stopped_confirmed"
                and daemon.get("stopped_confirmed") is True)
        )
    ) if expected_root is not None else False
    return {
        "system_version": system_version,
        "daemon_version": daemon_version,
        "inactive_confirmed": inactive_confirmed,
        "pid": daemon.get("pid"),
        "instance_id": daemon.get("daemon_instance_id"),
        "endpoint_reachable": daemon.get("endpoint_reachable") is True,
        "process_identity_confirmed": daemon.get("process_identity_confirmed") is True,
        "endpoint_identity_matches": daemon.get("endpoint_identity_matches") is True,
        "heartbeat_fresh": daemon.get("endpoint_heartbeat_fresh") is True,
        "active_state": daemon.get("active_state") or data.get("runtime_active_state"),
        "conversation_ready": conversation_ready,
        "root_matches": root_matches,
        "version_matches": version_matches,
        "accepted_visible_turn": False,
    }


def memory_evidence(data: dict[str, Any]) -> dict[str, Any]:
    """Operator-only capability projection; never include private memory paths.

    Search availability, autobiographical recall and wake continuity are
    separate capabilities. A successful daemon probe must not promote any of
    them to ready merely because the process is alive.
    """
    readiness = data.get("capability_readiness")
    readiness = readiness if isinstance(readiness, dict) else {}
    startup = data.get("startup")
    startup = startup if isinstance(startup, dict) else {}
    continuity = startup.get("memory_continuity_status")
    continuity = continuity if isinstance(continuity, dict) else {}
    search = readiness.get("memory_search_ready") is True
    recall = readiness.get("full_autobiographical_recall_ready") is True
    continuous = readiness.get("continuity_ready") is True
    return {
        "service": "memory",
        "ready": recall and continuous,
        "memory_search_ready": search,
        "full_autobiographical_recall_ready": recall,
        "continuity_ready": continuous,
        "normalization_status": continuity.get("normalization_status"),
        "wake_state_status": continuity.get("wake_state_status"),
        "accepted_visible_turn": False,
    }


@dataclass
class Job:
    key: str
    state: str = "starting"
    pid: int | None = None
    returncode: int | None = None
    error: str | None = None
    started: float = field(default_factory=time.time)
    finished: float | None = None
    proc: subprocess.Popen[bytes] | None = field(default=None, repr=False)
    done: threading.Event = field(default_factory=threading.Event, repr=False)
    cancel: threading.Event = field(default_factory=threading.Event, repr=False)
    output: bytearray = field(default_factory=bytearray, repr=False)
    input_data: bytes | None = field(default=None, repr=False)
    request_fingerprint: str = field(default="", repr=False)
    daemon_url: str | None = field(default=None, repr=False)

    def snapshot(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in ("key", "state", "pid", "returncode", "error", "started", "finished")}


def write_error_record(root: Path, key: str, snapshot: dict[str, Any], redactor: Redactor) -> Path:
    """Persist only redacted, bounded failure metadata in the Git-ignored workspace.

    Never persist command arguments, chat contents, raw stdout or tracebacks.
    This is an operator diagnostic, not a runtime event or finalization record.
    """
    folder = _path_without_links(workspace_runtime_path(root) / "jazn_run_studio")
    folder.mkdir(parents=True, exist_ok=True)
    filename = _path_without_links(folder / "errors_jazn_studio.log")
    fields = {
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "job": redactor.text(key[:128]),
        "state": "failed",
        "error": redactor.text(str(snapshot.get("error") or "unspecified")[:256]),
        "returncode": snapshot.get("returncode") if isinstance(snapshot.get("returncode"), int) else None,
    }
    handler = RotatingFileHandler(filename, maxBytes=1_048_576, backupCount=3, encoding="utf-8")
    try:
        record = logging.LogRecord("jazn_studio_errors", logging.ERROR, "", 0,
                                   json.dumps(fields, ensure_ascii=False), (), None)
        handler.emit(record)
    finally:
        handler.close()
    return filename


# Generation evidence expires independently of read-only model-list checks.
OLLAMA_GENERATION_PROOF_SECONDS = 180.0


def retain_ollama_generation(
    evidence: dict[str, Any], proof: tuple[str, float] | None, now: float
) -> dict[str, Any]:
    if (proof is None or evidence.get("endpoint_reachable") is not True
            or evidence.get("selected_model_present") is not True
            or evidence.get("selected_model") != proof[0]):
        return evidence
    age = now - proof[1]
    if not 0 <= age <= OLLAMA_GENERATION_PROOF_SECONDS:
        return evidence
    return {**evidence, "generation_verified": True,
            "generation_evidence_age_seconds": age,
            "generation_basis": "recent_explicit_local_api_probe"}


class Controller:
    """Bounded job and event registry; work never runs on the GUI thread."""

    def __init__(self, root: Path, settings: Settings | None = None):
        self.root = verified_root(root)
        self.settings = settings or load_settings(self.root)[0]
        self.redactor = Redactor()
        self.jobs: dict[str, Job] = {}
        self.logs: dict[str, deque[str]] = {}
        self.events: queue.Queue[tuple[str, str, Any]] = queue.Queue(maxsize=5000)
        # Terminal states, validated chat finals and helper results cannot be
        # discarded when a burst of diagnostic logs fills the bounded queue.
        self.critical_events: queue.SimpleQueue[tuple[str, str, Any]] = queue.SimpleQueue()
        self.lock = threading.RLock()
        self.closed = False
        self.chat: Any = None
        self.memory_observations: dict[str, Any] = {}
        self.setup_observation: dict[str, Any] = {}
        # Only a validated final, shown in Qt and durably acknowledged, sets this.
        self.accepted_turn_proof: dict[str, str] | None = None
        self.ollama_generation_endpoint: str | None = None
        self.ollama_generation_proof: tuple[str, float] | None = None
        self.monitor_conditions: dict[str, str] = {}

    def emit(self, key: str, kind: str, value: Any) -> None:
        with self.lock:
            if kind == "log":
                value = self.redactor.text(str(value))
                self.logs.setdefault(key, deque(maxlen=2500)).append(value)
            elif kind == "state" and isinstance(value, dict):
                value = dict(value)
                if value.get("error"):
                    value["error"] = self.redactor.text(str(value["error"]))
                if value.get("state") == "failed":
                    reason = str(value.get("error") or "unspecified")[:160]
                    # Preserve the selected probe transcript; report diagnostics separately.
                    if key.startswith("probe:"):
                        entry = "[" + key + "] BŁĄD operacji: " + reason
                        self.logs.setdefault("studio:errors", deque(maxlen=2500)).append(entry)
                        self.critical_events.put(("studio:errors", "log", entry))
                    else:
                        self.logs.setdefault(key, deque(maxlen=2500)).append("BŁĄD operacji: " + reason)
                    try:
                        write_error_record(self.root, key, value, self.redactor)
                    except (OSError, StudioError):
                        # A diagnostic disk failure must never lose the terminal
                        # job state or the accepted chat-final delivery channel.
                        warning = "BŁĄD: nie można zapisać lokalnego rejestru awarii"
                        self.logs.setdefault("studio:errors", deque(maxlen=2500)).append(warning)
                        self.critical_events.put(("studio:errors", "log", warning))
            try:
                self.events.put_nowait((key, kind, value))
            except queue.Full:
                if kind != "log":
                    self.critical_events.put((key, kind, value))

    def command(self, key: str) -> list[str]:
        try:
            action = ACTION_BY_KEY[key]
        except KeyError:
            raise StudioError("Nieznana operacja") from None
        args = list(action.args)
        if key == "mcp":
            args[args.index("--url") + 1] = f"http://127.0.0.1:{self.settings.mcp_port}/mcp"
        if key in {"status", "doctor", "start", "stop", "restart"}:
            # Preserve unchanged default commands while routing configured
            # non-default endpoints through the public Jaźń control plane.
            if self.settings.daemon_url != "http://127.0.0.1:8787":
                target = daemon_cli_options(self.settings)
                if key in {"start", "stop"}:
                    args.append("--")  # These compatibility verbs use REMAINDER.
                # restart is parsed directly by main.py; its options must not
                # be hidden behind the compatibility separator.
                args.extend(target)
        return [python_executable(self.settings, root=self.root), "-X", "utf8", str(self.root / "run.py"), *args]

    def _reserve(self, key: str) -> Job:
        with self.lock:
            if self.closed:
                raise StudioError("Studio jest zamykane")
            if key in self.jobs and not self.jobs[key].done.is_set():
                raise StudioError("Operacja już trwa: " + key)
            if key in {"start", "stop", "restart"} and any(
                j.key in {"start", "stop", "restart"} and not j.done.is_set() for j in self.jobs.values()
            ):
                raise StudioError("Inna operacja lifecycle już trwa")
            job = Job(key, daemon_url=self.settings.daemon_url)
            self.jobs[key] = job
            return job

    def start_action(self, key: str) -> Job:
        argv = self.command(key)
        fingerprint = sha256(json.dumps([argv, asdict(self.settings)], sort_keys=True).encode()).hexdigest()
        # Reuse an in-flight read under the same lock as reservation. Rapid
        # clicks and batches observe one real result, never launch a duplicate.
        # Mutations retain the strict lifecycle exclusion in _reserve.
        with self.lock:
            current = self.jobs.get(key)
            if (not self.closed and not ACTION_BY_KEY[key].mutates
                    and current is not None and not current.done.is_set()):
                if current.request_fingerprint != fingerprint:
                    raise StudioError("Trwa diagnostyka z poprzednią konfiguracją; poczekaj na jej wynik.")
                return current
            job = self._reserve(key)
            job.request_fingerprint = fingerprint
            self._launch(job, argv, ACTION_BY_KEY[key].timeout)
            return job

    def check_setup(self) -> Job:
        with self.lock:
            current = self.jobs.get("setup:requirements")
            if not self.closed and current is not None and not current.done.is_set():
                return current
            job = self._reserve("setup:requirements")
            self.setup_observation = {}
            argv = [python_executable(self.settings, root=self.root), "-X", "utf8", "-m",
                    "tools.jazn_run_studio.requirements_worker"]
            if self.settings.mcp_python:
                argv.extend(("--mcp-python", self.settings.mcp_python))
            self._launch(job, argv, 600)
            return job

    def git_status(self) -> Job:
        with self.lock:
            current = self.jobs.get("developer:git")
            if not self.closed and current is not None and not current.done.is_set():
                return current
            job = self._reserve("developer:git")
            self._launch(job, [executable("", "git"), "status", "--short", "--branch"], 15)
            return job

    def start_studio(self, key: str) -> Job:
        spec = next((s for s in STUDIOS if s.key == key), None)
        if spec is None:
            raise StudioError("Nieznane Studio")
        entry = list(spec.entry)
        if entry[0] != "-m":
            script = self.root / entry[0]
            if not script.is_file():
                raise StudioError("Brak pliku Studio")
            entry[0] = str(script)
        job = self._reserve("studio:" + key)
        self._launch(job, [python_executable(self.settings, root=self.root), "-X", "utf8", *entry], None)
        return job

    def _ollama_port(self) -> int:
        from latka_jazn.core.ollama_endpoint import configured_ollama_port
        port = int(self.settings.ollama_port) if self.settings.ollama_port else configured_ollama_port()
        if port is None:
            raise StudioError("Nieprawidłowy lokalny endpoint Ollama")
        return port

    def ensure_ollama(self) -> Job:
        """Start only if the loopback port is free; otherwise verify existing API.

        Never adopt an external process just because the port is occupied.
        """
        with socket.socket() as probe:
            probe.settimeout(0.25)
            occupied = probe.connect_ex(("127.0.0.1", self._ollama_port())) == 0
        if occupied:
            return self.probe("ollama")  # HTTP identity and model evidence follow.
        return self.start_service("ollama")

    def start_service(self, service: str) -> Job:
        if service == "ollama":
            # Fail closed if another service already occupies the API port.
            with socket.socket() as probe:
                probe.settimeout(0.3)
                if probe.connect_ex(("127.0.0.1", self._ollama_port())) == 0:
                    raise StudioError("Port Ollama jest zajęty; Studio nie przejmuje istniejącego procesu")
            argv = [executable(self.settings.ollama, "ollama"), "serve"]
        elif service == "cloudflare":
            # Studio starts the gateway in --loopback-dev/noauth mode. A generic
            # cloudflared tunnel could publish that endpoint without authentication.
            # File presence and a local /readyz probe do not establish OAuth.
            raise StudioError(
                "Nie publikuj lokalnej bramy --loopback-dev przez Cloudflare Tunnel. "
                "Wdroż osobny gateway --public-oauth przez deploy/chatgpt_mcp, "
                "zweryfikuj OAuth i tunel w trybie operatora. Studio może wykonać "
                "kontrole odczytowe, ale nie ma dowodu pozwalającego uruchomić publiczny tunel."
            )
        elif service == "gateway":
            port = int(self.settings.mcp_port)
            with socket.socket() as probe:
                probe.settimeout(0.3)
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    raise StudioError("Port MCP jest zajęty; Studio nie przejmuje istniejącej bramy")
            # The canonical CLI refuses MCP without an explicit security mode.
            # Studio owns only a local developer listener; public OAuth must be
            # configured through the separately validated deployment workflow.
            mcp_interpreter = (
            python_executable(Settings(python=self.settings.mcp_python), role="mcp")
            if self.settings.mcp_python else
            python_executable(self.settings, root=self.root)
        )
            imports = mcp_dependency_preflight(mcp_interpreter, self.root)
            missing = [name for name, available in imports.items() if not available]
            if missing:
                raise StudioError(
                    "Brama MCP: brak lub błąd importu w wybranym interpreterze ("
                    + Path(mcp_interpreter).name + "): " + ", ".join(missing)
                    + ". Zainstaluj oficjalny profil .[mcp-http] w tym interpreterze."
                )
            argv = [mcp_interpreter, "-X", "utf8", str(self.root / "run.py"),
                    "mcp-http", "--loopback-dev", "--host", "127.0.0.1",
                    "--port", str(port), "--daemon-url", self.settings.daemon_url]
        else:
            raise StudioError("Ta usługa nie jest lokalnym zarządzanym procesem")
        job = self._reserve("service:" + service)
        self._launch(job, argv, None)
        return job

    def _monitor_condition(self, service: str, reason: str | None) -> None:
        """Emit only changes, not a new log on every 30-second monitor tick."""
        with self.lock:
            if self.monitor_conditions.get(service) == reason:
                return
            if reason is None:
                self.monitor_conditions.pop(service, None)
            else:
                self.monitor_conditions[service] = reason
        key = "monitor:" + service
        self.emit(key, "monitor_issue", {
            "state": "warning" if reason is not None else "resolved",
            "service": service, "error": reason, "observed_at": time.time(),
        })
        self.emit(key, "log", (
            "Ograniczenie usługi: " + reason if reason is not None
            else "Weryfikacja usługi ponownie zakończona powodzeniem"
        ))

    def probe(self, key: str, *, observe_only: bool = False) -> Job:
        """Use passive service observations without a failed operator action.

        An unavailable optional endpoint is a negative observation, not a
        runtime error or a reason to start an unowned process.
        """
        from . import probes
        settings = self.settings
        if observe_only and key not in {"ollama", "ollama_process", "gateway", "cloudflare"}:
            raise StudioError("Monitor może odczytywać tylko usługi bez generowania")
        from latka_jazn.core.ollama_endpoint import configured_ollama_port
        port = (int(settings.ollama_port) if settings.ollama_port else configured_ollama_port()) if key in {"ollama", "ollama_generate"} else None
        fingerprint = sha256(json.dumps([asdict(settings), observe_only, port], sort_keys=True).encode()).hexdigest()
        calls = {"ollama": lambda: probes.ollama(settings.model, api_base=settings.api_base()) if settings.ollama_port else probes.ollama(settings.model),
                 "ollama_process": lambda: probes.ollama_process(settings.ollama),
                 "ollama_generate": lambda: probes.ollama_generation(settings.model, api_base=settings.api_base()) if settings.ollama_port else probes.ollama_generation(settings.model),
                 "gateway": lambda: probes.gateway(settings.mcp_port),
                 "cloudflare": lambda: probes.cloudflare(settings.cloudflare_url),
                 "tunnel_service": lambda: probes.tunnel_service(self.root)}
        if key not in calls:
            raise StudioError("Nieznany test połączenia")
        with self.lock:
            current = self.jobs.get("probe:" + key)
            if not self.closed and current is not None and not current.done.is_set():
                if current.request_fingerprint != fingerprint:
                    raise StudioError("Trwa test połączenia z poprzednią konfiguracją; poczekaj na wynik.")
                return current
            job = self._reserve("probe:" + key)
            job.request_fingerprint = fingerprint
        def worker() -> None:
            try:
                job.state = "running"
                evidence = calls[key]()
                if key in {"ollama_generate", "ollama"} and (settings.model, settings.ollama_port, settings.ollama_models) != (self.settings.model, self.settings.ollama_port, self.settings.ollama_models):
                    job.state, job.error = "failed", "model_selection_changed"
                    return
                if key == "ollama_generate":
                    with self.lock:
                        self.ollama_generation_endpoint = str(port)
                        self.ollama_generation_proof = (
                            (settings.model, time.monotonic())
                            if evidence.get("generation_verified") is True
                            and evidence.get("endpoint_reachable") is True
                            and evidence.get("selected_model") == settings.model == self.settings.model
                            and evidence.get("selected_model_present") is True else None
                        )
                    if self.ollama_generation_proof:
                        evidence = {**evidence, "generation_evidence_age_seconds": 0.0}
                elif key == "ollama":
                    with self.lock:
                        if (self.ollama_generation_proof is not None
                                and (self.ollama_generation_proof[0] != settings.model
                                     or self.ollama_generation_endpoint != str(port))):
                            self.ollama_generation_proof = None
                        if (evidence.get("endpoint_reachable") is not True
                                or evidence.get("selected_model_present") is False):
                            self.ollama_generation_proof = None
                        proof = self.ollama_generation_proof
                    evidence = retain_ollama_generation(evidence, proof, time.monotonic())
                if key in {"ollama", "ollama_process"}:
                    # Ownership is proven only by our still-running Popen handle.
                    # It is not evidence that the API endpoint belongs to this PID.
                    with self.lock:
                        cli = self.jobs.get("service:ollama")
                        owned = (cli is not None and cli.proc is not None
                                 and not cli.done.is_set() and cli.proc.poll() is None)
                    evidence = {**evidence, "jss_owned_process": owned}
                if key == "ollama_process":
                    self._monitor_condition(key, "process_not_running"
                                            if evidence.get("process_running") is False else None)
                if key in {"ollama", "gateway", "cloudflare"}:
                    issue = (
                        "api_unreachable" if evidence.get("endpoint_reachable") is False
                        else "selected_model_missing"
                        if key == "ollama" and evidence.get("selected_model_present") is False
                        else "service_not_ready"
                        if key in {"gateway", "cloudflare"} and evidence.get("ready") is not True
                        else None
                    )
                    self._monitor_condition(key, issue)
                if observe_only:
                    evidence = {**evidence, "monitor_only": True}
                self.emit(job.key, "probe", evidence)
                if not observe_only:
                    self.emit(job.key, "log", json.dumps(evidence, ensure_ascii=False))
                # A reachable endpoint or successful probe execution is not proof
                # of service readiness. Preserve the evidence event, but keep
                # the operator job red when the selected capability is absent.
                if key in {"gateway", "cloudflare"} and evidence.get("ready") is not True:
                    if observe_only:
                        job.state = "succeeded"
                    else:
                        job.state, job.error = "failed", "service_not_ready"
                elif key in {"ollama", "ollama_generate"} and evidence.get("selected_model_present") is False:
                    if observe_only:
                        job.state = "succeeded"
                    else:
                        job.state, job.error = ("failed", "ollama_models_empty" if not evidence.get("models")
                                                 else "selected_model_missing")
                elif key == "ollama_generate" and not self.generation_is_current():
                    job.state, job.error = "failed", "ollama_generation_unverified"
                else:
                    job.state = "succeeded"
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                from .problem_guidance import probe_failure_code, explain_failure
                code = probe_failure_code(exc)
                if key in {"ollama", "ollama_generate"}:
                    with self.lock:
                        self.ollama_generation_proof = None
                if key in {"ollama", "ollama_process", "gateway", "cloudflare"}:
                    self._monitor_condition(key, code)
                if observe_only:
                    # No red terminal failure for an optional, unstarted
                    # service; retain the warning in Operator Tools instead.
                    self.emit(job.key, "probe", {
                        "service": key, "monitor_only": True,
                        "endpoint_reachable": False, "ready": False,
                        "probe_error_code": code,
                        "accepted_visible_turn": False,
                    })
                    job.state = "succeeded"
                else:
                    job.state, job.error = "failed", code
                    guidance = explain_failure(job.key, job.error)
                    self.emit(job.key, "log", guidance.title + ". " + guidance.remedy)
            finally:
                job.finished = time.time()
                job.done.set()
                self.emit(job.key, "state", job.snapshot())
        threading.Thread(target=worker, daemon=True).start()
        return job

    def generation_is_current(self) -> bool:
        """Check the very same explicit probe used by the passive status projection."""
        from latka_jazn.core.ollama_endpoint import configured_ollama_port
        with self.lock:
            proof = self.ollama_generation_proof
            return (proof is not None and bool(self.settings.model)
                    and self.settings.model == proof[0]
                    and 0 <= time.monotonic() - proof[1] <= OLLAMA_GENERATION_PROOF_SECONDS
                    and self.ollama_generation_endpoint == str(self.settings.ollama_port or configured_ollama_port()))

    def connect_chat(self) -> None:
        if self.chat is None:
            from .chat import ChatClient
            self.chat = ChatClient(self)
        self.chat.connect()

    def child_environment(self, *, profile: bool = False) -> dict[str, str]:
        env = environment()
        if profile and self.settings.runtime_profile == "operator":
            result = run_external([python_executable(self.settings, root=self.root), "-X", "utf8", "-m",
                                  "tools.jazn_run_studio.studio_worker", "profile-env"], cwd=self.root, timeout=35)
            if result.returncode or len(result.stdout) > 32768:
                raise StudioError("Walidacja profilu przyszłego uruchomienia nie powiodła się")
            values = json.loads(result.stdout)
            if not isinstance(values, dict):
                raise StudioError("Niepoprawny profil środowiska")
            env.update(values)
        if self.settings.secrets_file:
            target = _path_without_links(Path(self.settings.secrets_file))
            if target.is_relative_to(self.root):
                if not target.is_relative_to(workspace_runtime_path(self.root)):
                    checked = run_external(["git", "check-ignore", "--quiet", "--", str(target)], cwd=self.root, timeout=5)
                    if checked.returncode:
                        raise StudioError("Plik sekretów wewnątrz SYSTEM musi być ignorowany przez Git")
            if target.stat().st_size > 16384:
                raise StudioError("Plik sekretów przekracza 16 KiB")
            values = json.loads(target.read_bytes())
            allowed = {"JAZN_MEMORY_CLOUD_TOKEN", "JAZN_MEMORY_WRITER_LEASE_TOKEN", "JAZN_MCP_OAUTH_CLIENT_SECRET", "TUNNEL_TOKEN"}
            if not isinstance(values, dict) or set(values) - allowed or any(not isinstance(v, str) or not v or "\0" in v or "\n" in v for v in values.values()):
                raise StudioError("Nieprawidłowe pola pliku sekretów")
            env.update(values)
            with self.lock:
                self.redactor.values = sorted(set(self.redactor.values) | set(values.values()), key=len, reverse=True)
        if self.settings.ollama_port:
            env["JAZN_OLLAMA_BASE_URL"] = self.settings.api_base()
        if profile and self.settings.model.rsplit("/", 1)[-1].lower().startswith("qwen3"):
            # Daemon reserves another 30 s above the requested model budget.
            if not any(k in env for k in ("JAZN_MODEL_TIMEOUT", "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS", "JAZN_TURN_TIMEOUT")):
                from latka_jazn.core.local_budget import qwen_budget
                model_seconds = qwen_budget(env.get("JAZN_MODEL_MAX_OUTPUT_TOKENS", "800"), self.settings.model)
                env.update(JAZN_MODEL_TIMEOUT=str(model_seconds),
                           JAZN_RUNTIME_TURN_TIMEOUT_SECONDS=str(model_seconds + 20))
        return env

    def studio_helper(self, mode: str, key: str = "", data: dict[str, Any] | None = None) -> Job:
        if mode not in {"schema", "preview", "execute", "profile-read", "profile-save", "profile-paths", "profile-preview", "profile-validate", "profile-restore", "profile-migrate", "version-inspect"}:
            raise StudioError("Nieznana operacja Studio")
        if mode in {"schema", "preview", "execute"} and key not in {"memory", "rebuild", "tests", "packages", "dependencies", "python"}:
            raise StudioError("Nieznane Studio")
        # Reject malformed input before reserving an operator job.
        # Invalid JSON must not leave an uncompleted "starting" job.
        payload: bytes | None = None
        if data is not None:
            if not isinstance(data, dict):
                raise StudioError("Nieprawidłowe dane operacji")
            try:
                payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            except (TypeError, ValueError, RecursionError):
                raise StudioError("Nieprawidłowe dane operacji") from None
            if len(payload) > 65536:
                raise StudioError("Zbyt duże dane operacji")
        job = self._reserve("helper:" + mode + ":" + key)
        job.input_data = payload
        argv = [python_executable(self.settings, root=self.root), "-X", "utf8", "-m", "tools.jazn_run_studio.studio_worker", mode]
        if key:
            argv.append(key)
        self._launch(job, argv, 7200 if mode == "execute" else 45)
        return job

    def _launch(self, job: Job, argv: list[str], timeout: int | None) -> None:
        threading.Thread(target=self._run, args=(job, argv, timeout), daemon=True,
                         name="studio-" + job.key).start()

    def inspect_memory(self, operation: str, *, project: str = "",
                       reference: str = "", reference_sha256: str = "",
                       parent: str = "", parent_sha256: str = "") -> Job:
        if operation not in {"layout", "comparison", "readiness"}:
            raise StudioError("Nieznana inspekcja pamięci")
        if operation != "readiness" and not project:
            raise StudioError("Wybierz plik projektu pamięci")
        argv = [python_executable(self.settings, root=self.root), "-X", "utf8", str(self.root / "run.py"),
                "memory-inspection", "--root", str(self.root), "--operation", operation, "--json"]
        for option, value in (("project", project), ("reference", reference),
                              ("reference-sha256", reference_sha256), ("parent", parent),
                              ("parent-sha256", parent_sha256)):
            if value:
                argv.extend(("--" + option, value))
        job = self._reserve("memory:p1:" + operation)
        with self.lock:
            self.memory_observations.pop(operation, None)
        # Comparison's existing bounded backups and hashes can each take 90 s.
        self._launch(job, argv, 600 if operation == "comparison" else 45)
        return job

    def _read(self, job: Job, pipe: Any) -> None:
        pending = bytearray()
        overflow = False
        while True:
            chunk = pipe.read1(4096)
            if not chunk:
                break
            with self.lock:
                if job.key.startswith(("service:", "studio:")):
                    pass  # Long-running logs rotate; no raw capture is needed.
                elif len(job.output) + len(chunk) <= MAX_OUTPUT:
                    job.output.extend(chunk)
                else:
                    job.error = "output_limit"
                    job.cancel.set()
            for byte in chunk:
                if byte == 10:
                    if not job.key.startswith(("helper:schema:", "helper:preview:", "helper:profile-", "memory:p1:")):
                        self.emit(job.key, "log", "[Pominięto zbyt długi wiersz]" if overflow else pending.decode("utf-8", "replace").rstrip("\r"))
                    pending.clear()
                    overflow = False
                elif not overflow:
                    if len(pending) >= MAX_LINE:
                        pending.clear()
                        overflow = True
                    else:
                        pending.append(byte)
        if (pending or overflow) and not job.key.startswith(("helper:schema:", "helper:preview:", "helper:profile-", "memory:p1:")):
            self.emit(job.key, "log", "[Pominięto zbyt długi wiersz]" if overflow else pending.decode("utf-8", "replace"))
        pipe.close()

    def _run(self, job: Job, argv: list[str], timeout: int | None) -> None:
        try:
            # Never pass shell text; the retained handle is the ownership proof.
            env = self.child_environment(profile=job.key in {"start", "restart"})
            if job.key == "service:ollama":
                self.settings.validate_ollama()
                env["OLLAMA_HOST"] = f"127.0.0.1:{self._ollama_port()}"
                if self.settings.ollama_models:
                    env["OLLAMA_MODELS"] = self.settings.ollama_models
            proc = spawn(argv, cwd=self.root, stdin=subprocess.PIPE if job.input_data is not None else subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    env=env)
            with self.lock:
                job.proc = proc
                job.pid = proc.pid
                job.state = "running"
            self.emit(job.key, "state", job.snapshot())
            assert proc.stdout is not None
            reader = threading.Thread(target=self._read, args=(job, proc.stdout), daemon=True)
            reader.start()
            # Start the deadline before any input can block. Buffered stdin
            # write/close may wait forever if the child never reads its pipe.
            # A dedicated writer and the existing process watchdog make the
            # entire input + execution phase bounded without blocking Qt.
            deadline = time.monotonic() + timeout if timeout is not None else None
            input_done = threading.Event()
            input_errors: list[str] = []
            writer: threading.Thread | None = None
            if job.input_data is not None:
                assert proc.stdin is not None
                owned_stdin = proc.stdin
                payload = job.input_data
                job.input_data = None

                def write_input() -> None:
                    try:
                        owned_stdin.write(payload)
                        owned_stdin.close()
                    except (OSError, ValueError) as exc:
                        input_errors.append(type(exc).__name__)
                        job.cancel.set()
                    finally:
                        input_done.set()

                writer = threading.Thread(target=write_input, name="studio-stdin-" + job.key, daemon=True)
                writer.start()
            else:
                input_done.set()
            while proc.poll() is None or not input_done.is_set():
                if job.cancel.wait(0.05) or (deadline is not None and time.monotonic() >= deadline):
                    job.state = "stopping"
                    self.emit(job.key, "state", job.snapshot())
                    if not job.cancel.is_set():
                        job.error = "timeout"
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(timeout=3)
                    break
            if writer is not None and not input_done.wait(0.5) and job.error is None:
                job.error = "stdin_write_unresolved"
            if input_errors and job.error is None:
                job.error = "stdin_write_failed"
            reader.join(timeout=3)
            job.returncode = proc.returncode
            if reader.is_alive() and job.error is None:
                job.error = "output_pipe_not_closed"
            if proc.returncode not in (None, 0) and not job.cancel.is_set() and job.error is None:
                job.error = "process_exit:" + str(proc.returncode)
            job.state = ("failed" if job.error else "stopped" if job.cancel.is_set()
                         else "succeeded" if proc.returncode == 0 else "failed")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            job.state = "failed"
            # StudioError messages are bounded; untrusted OS errors stay generic.
            if isinstance(exc, StudioError):
                explanation = str(exc).strip()
                if not explanation or len(explanation) > 220 or any(
                    marker in explanation for marker in ("\\", "/", "=", "\n", "\r", "\x00")
                ):
                    explanation = "Nieprawidłowe ustawienia uruchomienia; sprawdź profil i ustawienia"
                job.error = "StudioError: " + explanation
            else:
                job.error = type(exc).__name__
            self.emit(job.key, "log", "Nie udało się wykonać operacji: " + job.error)
        finally:
            job.finished = time.time()
            # Raw diagnostic stdout is never retained after completion.
            raw = bytes(job.output)
            job.output.clear()
            if job.key == "setup:requirements" and raw:
                try:
                    observation = json.loads(raw)
                    if not isinstance(observation, dict) or observation.get("schema") != "jazn_studio_setup/v1":
                        raise ValueError("setup_shape")
                    with self.lock:
                        self.setup_observation = observation
                    self.emit(job.key, "setup", observation)
                except ValueError:
                    job.state, job.error = "failed", "invalid_setup_json"
            if job.key.startswith("memory:p1:") and job.state in {"succeeded", "failed"} and raw:
                try:
                    observation = json.loads(raw)
                    if not isinstance(observation, dict) or observation.get("schema") != "jazn_memory_operator_observation/v1":
                        raise ValueError("memory_observation_shape")
                    with self.lock:
                        self.memory_observations[job.key.removeprefix("memory:p1:")] = {
                            "observed_at_utc": datetime.fromtimestamp(job.started, timezone.utc).isoformat(),
                            "report": observation,
                        }
                    self.emit(job.key, "memory_report", {"started": job.started, "report": observation})
                except ValueError:
                    job.state, job.error = "failed", "invalid_memory_observation_json"
            if job.state == "succeeded" and job.key in {"start", "stop", "restart"}:
                try:
                    outcome = json.loads(raw)
                    if not isinstance(outcome, dict) or outcome.get("ok") is not True:
                        job.state, job.error = "failed", "runtime_operation_rejected"
                except ValueError:
                    job.state, job.error = "failed", "invalid_operation_json"
            if job.key == "supervisor":
                # Public fields only: raw supervisor output can contain operator paths.
                from .status_summary import supervisor_summary
                try:
                    supervisor = json.loads(raw)
                    if not isinstance(supervisor, dict):
                        raise ValueError("supervisor_shape")
                except ValueError:
                    supervisor = {}
                    job.state, job.error = "failed", "invalid_supervisor_status_json"
                from .status_summary import inactive_supervisor_status_read
                # CLI exit 1 may report a *verified inactive* optional supervisor.
                # It is a successful observation, not proof of active supervision.
                if inactive_supervisor_status_read(
                    supervisor, returncode=job.returncode, error=job.error
                ):
                    job.state, job.error = "succeeded", None
                projection = supervisor_summary(supervisor, command_ok=job.state == "succeeded")
                if job.state == "failed":
                    projection["probe_error_code"] = job.error or "supervisor_status_failed"
                    self._monitor_condition("supervisor", projection["probe_error_code"])
                elif projection.get("inactive_confirmed") is True:
                    self._monitor_condition("supervisor", "supervisor_inactive")
                else:
                    self._monitor_condition("supervisor", None)
                self.emit(job.key, "supervisor_evidence", projection)
            if job.key == "status":
                # A canonical negative status is still an observation. Publish
                # it even on exit 1; malformed output must invalidate old green
                # evidence instead of leaving a stale readiness claim visible.
                from .status_summary import status_summary
                try:
                    value = json.loads(raw)
                    if not isinstance(value, dict):
                        raise ValueError("status_shape")
                except ValueError:
                    value = {}
                    job.state = "failed"
                    if job.error is None or job.error.startswith("process_exit:"):
                        job.error = "invalid_status_json"
                for kind, projection in (
                    ("evidence", daemon_evidence(value, expected_root=self.root)),
                    ("status_summary", status_summary(value)),
                    ("memory_evidence", memory_evidence(value)),
                ):
                    if job.daemon_url:
                        projection["observed_daemon_url"] = job.daemon_url
                    self.emit(job.key, kind, projection)
            if (job.state == "failed" and job.key.startswith(("helper:schema:", "helper:preview:", "helper:profile-"))
                    and job.error == "process_exit:1"):
                job.error = "process_exit:1:" + helper_failure_code(raw)
            if job.state == "succeeded" and job.key.startswith(("helper:schema:", "helper:preview:", "helper:profile-")):
                try:
                    self.emit(job.key, "helper", json.loads(raw))
                except ValueError:
                    job.state, job.error = "failed", "invalid_helper_json"
            job.done.set()
            self.emit(job.key, "state", job.snapshot())

    def stop_owned(self, key: str) -> None:
        with self.lock:
            job = self.jobs.get(key)
            if job is None or job.done.is_set() or job.proc is None or job.proc.poll() is not None:
                raise StudioError("Brak aktywnego procesu należącego do tego Studio")
            job.cancel.set()

    def restart_service(self, service: str) -> None:
        key = "service:" + service
        self.stop_owned(key)
        job = self.jobs[key]
        def restart() -> None:
            if not job.done.wait(10) or job.state != "stopped":
                self.emit(key, "log", "Restart przerwany: zatrzymanie procesu nie zostało potwierdzone")
                return
            try:
                self.start_service(service)
            except (OSError, StudioError) as exc:
                self.emit(key, "log", str(exc))
        threading.Thread(target=restart, daemon=True).start()

    def run_batch(self, keys: tuple[str, ...] = DIAGNOSTIC_BATCH) -> Job:
        if any(key not in ACTION_BY_KEY or ACTION_BY_KEY[key].mutates for key in keys):
            raise StudioError("Pakiet diagnostyczny może zawierać wyłącznie znane odczyty")
        batch = self._reserve("batch")
        def worker() -> None:
            batch.state = "running"
            try:
                for key in keys:
                    if batch.cancel.is_set():
                        batch.state = "stopped"
                        return
                    job = self.start_action(key)
                    while not job.done.wait(0.1):
                        if batch.cancel.is_set():
                            # A batch owns its wait, not a shared read's lifetime.
                            batch.state = "stopped"
                            return
                    if job.state != "succeeded":
                        batch.state = "failed"
                        batch.error = "failed_step:" + key
                        return
                batch.state = "succeeded"
            except StudioError as exc:
                batch.state = "failed"
                batch.error = str(exc)
            finally:
                batch.finished = time.time()
                batch.done.set()
                self.emit("batch", "state", batch.snapshot())
        threading.Thread(target=worker, daemon=True).start()
        return batch

    def confirm_visible_turn(self, result: dict[str, Any]) -> None:
        """Record evidence only after the GUI has shown and acknowledged the final."""
        fields = ("request_id", "turn_id", "trace_id")
        if not all(isinstance(result.get(key), str) and 0 < len(result[key]) <= 128 for key in fields):
            raise StudioError("Niekompletny dowód zaakceptowanej tury")
        with self.lock:
            self.accepted_turn_proof = {
                **{key: result[key] for key in fields},
                "observed_at_utc": datetime.now(timezone.utc).isoformat(),
                "basis": "gui_display_and_checkpoint_ack",
            }

    def report(self) -> dict[str, Any]:
        with self.lock:
            return {"schema": "jazn_run_studio_report/v1", "observed_at_utc": datetime.now(timezone.utc).isoformat(),
                    "jobs": [j.snapshot() for j in self.jobs.values()],
                    "logs": {k: list(lines) for k, lines in self.logs.items()},
                    "memory_observations": dict(self.memory_observations),
                    "memory_observation_boundary": "Separate historical read-only observations; not an atomic cross-database snapshot or activation authority.",
                    "accepted_visible_turn": True if self.accepted_turn_proof else None,
                    "accepted_visible_turn_evidence": dict(self.accepted_turn_proof) if self.accepted_turn_proof else None}

    def export_report(self, path: Path) -> None:
        path = _path_without_links(path.absolute())
        def sanitized(value: Any) -> Any:
            if isinstance(value, str):
                return self.redactor.text(value)
            if isinstance(value, dict):
                return {k: sanitized(v) for k, v in value.items()}
            if isinstance(value, list):
                return [sanitized(v) for v in value]
            return value
        # Exclusive creation prevents silently replacing a source/config file.
        with path.open("x", encoding="utf-8") as stream:
            json.dump(sanitized(self.report()), stream, ensure_ascii=False, indent=2)

    def close(self) -> None:
        with self.lock:
            self.closed = True
            for job in self.jobs.values():
                if not job.done.is_set():
                    job.cancel.set()
