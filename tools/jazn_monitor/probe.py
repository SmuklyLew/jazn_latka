"""Bounded, read-only service probes: no daemon lifecycle or private MEMORY access."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from http.client import IncompleteRead
import json
import os
from pathlib import Path
from typing import Any
from urllib import request

from .telemetry import jobs_snapshot, process_snapshot, _windows_process_rows
from latka_jazn.core.ollama_endpoint import configured_ollama_port
from .paths import monitor_workspace
from .generation import last_ollama_generation

MAX_JSON = 128 * 1024
SERVICES = ("Daemon Jaźni", "Runtime Core", "Ollama", "MCP", "Supervisor", "JSS", "MEMORY", "MCP HTTPS")


@dataclass(frozen=True)
class Observation:
    state: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def local_memory_observation(ready: dict[str, Any]) -> Observation:
    obs = ready.get("local_observations")
    if not isinstance(obs, dict):
        return Observation("unknown", "Brak zweryfikowanych danych")
    if obs.get("profile") == "unavailable":
        return Observation("error", "Nie udało się potwierdzić profilu MEMORY")
    if obs.get("enabled") is False:
        return Observation("disabled", "Pamięć trwała nieaktywna")
    events = obs.get("session_events")
    if obs.get("profile") != "local" or not isinstance(events, dict):
        return Observation("unknown", "Brak danych o lokalnych sesjach")
    counts = [events.get(key, 0) for key in ("committed", "read", "found")]
    if not all(type(n) is int and n >= 0 for n in counts):
        return Observation("unknown", "Nieprawidłowe liczniki sesji")
    database = "nagłówek SQLite poprawny, " + ("runtime gotowy do zapisu" if ready.get("runtime_write_ready") is True else "gotowość zapisu niepotwierdzona")
    return Observation("reachable", f"Profil lokalny • {database}. Od startu daemona • zapisane tury {counts[0]}, "
                       f"odczyty historii faktów {counts[1]}, trafienia {counts[2]}. Pełna ciągłość niepotwierdzona.")


def model_diagnostics(ready: dict[str, Any]) -> str:
    obs = ready.get("local_observations")
    if not isinstance(obs, dict):
        return ""
    details = ["Python " + str(obs.get("python_version", "?")) + (" (venv)" if obs.get("venv") else " (systemowy)")]
    measurements = obs.get("last_model_ms")
    if isinstance(measurements, dict) and measurements:
        details.append("Ostatnia próba modelu")
        for key, label in (("context_compile_duration_ms", "kontekst"), ("load_duration_ms", "ładowanie"),
                           ("prompt_eval_duration_ms", "wejście"), ("eval_duration_ms", "generacja"),
                           ("request_transport_duration_ms", "całe żądanie")):
            value = measurements.get(key)
            if isinstance(value, (float, int)) and not isinstance(value, bool):
                details.append(f"{label} {value / 1000:.2f} s")
    steps = obs.get("last_steps_ms")
    if isinstance(steps, dict):
        for key, label in (("lookup", "ostatni odczyt faktu"), ("validation", "ostatnia walidacja")):
            value = steps.get(key)
            if isinstance(value, (float, int)) and not isinstance(value, bool):
                details.append(f"{label} {value:.2f} ms")
    return " • " + " • ".join(details)


def _parse_json(data: bytes) -> dict[str, Any]:
    if len(data) > MAX_JSON:
        raise ValueError("JSON exceeds size limit")
    obj = json.loads(data.decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("Expected JSON object")
    return obj


def _marker(path: Path) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_JSON:
            return None
        return _parse_json(path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        return None


class _DenyProbeRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def _http_json(port: int, endpoint: str, timeout: float = 1.5) -> dict[str, Any] | None:
    """Fixed 127.0.0.1, explicit endpoint whitelist, no proxy or redirect."""
    if type(port) is not int or not 1 <= port <= 65535:
        return None
    if endpoint not in {"/live", "/ready", "/api/tags", "/api/ps"}:
        return None
    url = f"http://127.0.0.1:{port}{endpoint}"
    # Fixed local HTTP only. Do not initialize unrelated TLS/key logging or proxy handlers.
    opener = request.OpenerDirector()
    for handler in (request.HTTPHandler(), request.HTTPDefaultErrorHandler(),
                    request.HTTPErrorProcessor(), _DenyProbeRedirect()):
        opener.add_handler(handler)
    req = request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with opener.open(req, timeout=timeout) as response:
            if response.status != 200:
                return None
            body = response.read(MAX_JSON + 1)
            declared_length = response.headers.get("Content-Length")
            if declared_length is not None and int(declared_length) != len(body):
                return None
            return _parse_json(body)
    except (OSError, ValueError, UnicodeError, IncompleteRead):
        return None


def _path_matches(value: Any, root: Path) -> bool:
    if not isinstance(value, str) or not Path(value).is_absolute():
        return False
    try:
        return os.path.normcase(os.path.normpath(str(Path(value).resolve()))) == os.path.normcase(
            os.path.normpath(str(root.resolve())))
    except (OSError, ValueError, RuntimeError):
        return False


def _matches_instance(marker: dict[str, Any], live: dict[str, Any], root: Path) -> bool:
    if not (isinstance(marker.get("daemon_instance_id"), str)
            and marker.get("daemon_instance_id")
            and marker.get("daemon_instance_id") == live.get("daemon_instance_id")):
        return False
    marker_pid = marker.get("daemon_pid", marker.get("pid"))
    live_pid = live.get("daemon_pid", live.get("pid"))
    if type(marker_pid) is not int or type(live_pid) is not int:
        return False
    if marker_pid <= 0 or marker_pid != live_pid:
        return False
    return _path_matches(live.get("active_root", live.get("subject_runtime_root")), root)


def snapshot(root: Path | None, *, daemon_port: int = 8787,
             ollama_port: int | None = None) -> dict[str, Any]:
    """Read-only observation. UNKNOWN is not STOPPED and /live is not /ready."""
    services = {name: Observation("unknown", "Brak zweryfikowanych danych") for name in SERVICES}
    selected = Path(root).expanduser().resolve() if root is not None else None
    try:
        workspace = monitor_workspace(selected) if selected is not None else None
    except (OSError, ValueError):
        services["Daemon Jaźni"] = Observation("error", "Nieprawidłowa konfiguracja workspace; odczyt wstrzymany")
        return {"schema_version": "jazn_monitor_snapshot/v1", "observation_only": True,
                "selected_root": str(selected), "observed_at_utc": datetime.now(timezone.utc).isoformat(),
                "services": {name: item.as_dict() for name, item in services.items()},
                "processes": {"state": "unknown", "items": []},
                "jobs": {"state": "unknown", "items": []},
                "finalization": {"state": "unknown", "accepted_finalization": None},
                "ollama_generation": {"state": "unknown"}}
    verified_marker: dict[str, Any] | None = None
    verified_live: dict[str, Any] | None = None
    if selected is not None and (selected / "run.py").is_file():
        assert workspace is not None
        marker = _marker(workspace / "JAZN_ACTIVE_RUNTIME.json")
        live = _http_json(daemon_port, "/live")
        if marker is None:
            services["Daemon Jaźni"] = Observation("unknown", "Brak poprawnego markera instancji")
        elif live is None:
            # A missing HTTP response alone does NOT establish stopped state.
            rows = _windows_process_rows()
            marker_pid = marker.get("daemon_pid")
            fingerprint = marker.get("process_fingerprint")
            identity_verified = (
                isinstance(fingerprint, dict)
                and fingerprint.get("available") is True
                and fingerprint.get("pid") == marker_pid
                and isinstance(fingerprint.get("identity_token"), str)
                and bool(fingerprint["identity_token"])
            )
            if (identity_verified and rows is not None and type(marker_pid) is int
                    and not any(row.get("pid") == marker_pid for row in rows)):
                services["Daemon Jaźni"] = Observation("stopped", "Brak PID w odczycie systemu Windows i brak /live")
            elif rows is not None and identity_verified:
                services["Daemon Jaźni"] = Observation("unavailable", "Brak /live mimo wcześniejszej tożsamości procesu")
            else:
                services["Daemon Jaźni"] = Observation("unknown", "Brak /live i wystarczającego dowodu stanu procesu")
        elif not _matches_instance(marker, live, selected):
            services["Daemon Jaźni"] = Observation("error", "PID, identyfikator lub ROOT nie zgadzają się")
        else:
            trusted = live.get("heartbeat_fresh") is True and live.get("liveness_ok") is True
            services["Daemon Jaźni"] = (
                Observation("ready", f"PID {live.get('daemon_pid')} · port {daemon_port} · świeży heartbeat")
                if trusted else Observation("reachable", "Instancja zgodna, lecz liveness/heartbeat niepotwierdzony"))
            if trusted:
                verified_marker, verified_live = marker, live
                ready = _http_json(daemon_port, "/ready")
                if ready is not None and ready.get("daemon_instance_id") == marker.get("daemon_instance_id"):
                    if (ready.get("readiness_ok") is True
                            and ready.get("runtime_write_ready") is True):
                        services["Runtime Core"] = Observation(
                            "ready", "Chat worker i runtime-write gotowe wg /ready; finalizacja tury osobno" + model_diagnostics(ready))
                    elif ready.get("readiness_ok") is False:
                        services["Runtime Core"] = Observation("reachable", "Daemon działa, /ready zgłasza brak gotowości")
                    if ready.get("authenticated_mcp_ready") is True:
                        services["MCP"] = Observation("reachable", "Uwierzytelnione MCP potwierdzone przez /ready")
                    if (ready.get("full_autobiographical_recall_ready") is True
                            and ready.get("continuity_ready") is True):
                        services["MEMORY"] = Observation("ready", "Recall i continuity potwierdzone")
                    elif ready.get("persistent_memory_enabled") is False:
                        services["MEMORY"] = Observation("disabled", "MEMORY nieaktywna")
                    else:
                        services["MEMORY"] = local_memory_observation(ready)
                elif ready is None:
                    services["Runtime Core"] = Observation("unavailable", "Daemon działa, brak odpowiedzi /ready")
                else:
                    services["Runtime Core"] = Observation("error", "Niezgodna tożsamość instancji w /ready")
    elif selected is not None:
        services["Daemon Jaźni"] = Observation("unknown", "Wybrany katalog nie zawiera run.py")

    port = configured_ollama_port() if ollama_port is None else ollama_port
    tags = _http_json(port, "/api/tags") if port is not None else None
    if isinstance(tags, dict) and isinstance(tags.get("models"), list):
        models = [m.get("name") for m in tags["models"] if isinstance(m, dict)
                  and isinstance(m.get("name"), str)]
        loaded = _http_json(port, "/api/ps") if port is not None else None
        if (isinstance(loaded, dict) and isinstance(loaded.get("models"), list)
                and all(isinstance(item, dict)
                        and isinstance(item.get("name"), str)
                        for item in loaded["models"])):
            loaded_detail = f"załadowanych: {len(loaded['models'])}"
            if not loaded["models"]:
                loaded_detail += " (brak modelu w pamięci)"
        else:
            loaded_detail = "modele załadowane: brak zweryfikowanego odczytu /api/ps"
        services["Ollama"] = Observation(
            "reachable", f"API dostępne · modeli: {len(models)} · {loaded_detail}; "
                         "generacja niesprawdzona przez Monitor (test w JSS)"
        )
    elif port is None:
        services["Ollama"] = Observation("unknown", "Niezweryfikowany lokalny endpoint Ollama")
    elif selected is not None and tags is None:
        services["Ollama"] = Observation("unavailable", "Brak odpowiedzi /api/tags; stan procesu Ollama niepotwierdzony")
    elif selected is not None:
        services["Ollama"] = Observation("error", "Nieprawidłowy format /api/tags")
    if services["MCP"].state == "unknown":
        services["MCP"] = Observation("unknown", "Brak potwierdzonej trasy, autoryzacji i toolsetu")
    services["MCP HTTPS"] = Observation(
        "unknown", "Brak niezależnej weryfikacji HTTPS, OAuth i trasy hosta"
    )
    services["Supervisor"] = Observation("unknown", "Brak niezależnego dowodu właściciela supervisora")
    services["JSS"] = Observation("unknown", "Proces JSS niezweryfikowany; monitor go nie uruchamia")
    processes = process_snapshot(selected, verified_marker, verified_live)
    jobs = jobs_snapshot(selected, verified_marker)
    generation = last_ollama_generation(selected) if verified_marker is not None else {"state": "unknown"}
    return {
        "schema_version": "jazn_monitor_snapshot/v1",
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "selected_root": str(selected) if selected is not None else None,
        "observation_only": True,
        "services": {name: item.as_dict() for name, item in services.items()},
        "processes": processes,
        "jobs": jobs,
        "finalization": jobs["finalization"],
        "ollama_generation": generation,
    }
