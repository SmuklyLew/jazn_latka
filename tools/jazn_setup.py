"""Operator-owned Jaźń installer; stdlib-only before Dependency Studio handoff.

No daemon lifecycle, MEMORY mutations, public tunnel or automatic network access.
All package resolution, hash verification and installation belong to Dependency Studio.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import struct
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

REQUIRED_FILES = ("run.py", "main.py", "pyproject.toml", "AGENTS.md")
SUPPORTED_PYTHONS = {(3, 12), (3, 13), (3, 14)}
MAX_OUTPUT = 1600


class SetupError(RuntimeError):
    """An explicit setup refusal, not a silently recovered install error."""


def _base_python() -> Path:
    """Never install into an ambient v89 or unrelated activated virtualenv."""
    return Path(getattr(sys, "_base_executable", sys.executable)).absolute()


def _venv_path(root: Path) -> Path:
    return root / ".venv"


def _venv_python(root: Path) -> Path:
    return _venv_path(root) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _run(command: Sequence[str], root: Path, *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    for key in ("PYTHONPATH", "PYTHONHOME", "SSLKEYLOGFILE", "PIP_TARGET", "PIP_PREFIX", "PIP_USER", "PIP_TRUSTED_HOST", "VIRTUAL_ENV"):
        env.pop(key, None)
    env["PYTHONUTF8"] = "1"
    env["JAZN_ROOT"] = str(root)
    try:
        return subprocess.run(
            list(command), cwd=root, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SetupError(f"Przekroczono limit czasu kroku instalatora ({timeout} s). Sprawdź stan przed ponowieniem.") from exc
    except OSError as exc:
        raise SetupError(f"Cannot execute installer step: {type(exc).__name__}") from exc


def _root_check(root: Path) -> None:
    if root != ROOT:
        raise SetupError("Installer root must be its own SYSTEM directory")
    missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    if missing:
        raise SetupError("Incomplete SYSTEM root: " + ", ".join(missing))


def _target() -> dict[str, Any]:
    import platform
    version = sys.version_info[:2]
    platform_name = sys.platform
    supported = (sys.implementation.name == "cpython" and struct.calcsize("P") == 8
                 and version in SUPPORTED_PYTHONS
                 and platform.machine().lower() in {"amd64", "x86_64"}
                 and (platform_name == "win32" or
                      (platform_name.startswith("linux") and platform.libc_ver()[0] == "glibc")))
    return {
        "python": f"{version[0]}.{version[1]}",
        "base_executable": str(_base_python()),
        "platform": platform_name,
        "architecture": platform.machine(),
        "pip_available": importlib.util.find_spec("pip") is not None,
        "ensurepip_available": importlib.util.find_spec("ensurepip") is not None,
        "tkinter_available": importlib.util.find_spec("tkinter") is not None,
        "release_wheelhouse_target_supported": supported,
    }


def _available_profiles(root: Path) -> set[str]:
    registry = root / "latka_jazn/resources/dependencies/profiles.json"
    data = json.loads(registry.read_text(encoding="utf-8"))
    return set(data["profiles"])


def _requested_profiles(root: Path, raw: Sequence[str]) -> list[str]:
    choices = _available_profiles(root)
    profiles = ["core"]
    for entry in raw:
        for raw_name in entry.split(","):
            name = raw_name.strip()
            if not name:
                continue
            if name not in choices or name == "all":
                raise SetupError(f"Unsupported dependency profile: {name}")
            if name not in profiles:
                profiles.append(name)
    return profiles


def _project_markers_valid(root: Path) -> bool:
    """Check ownership from the base process before executing any local interpreter."""
    from latka_jazn.dependencies.common import (
        ENVIRONMENT_MARKER_NAME, ENVIRONMENT_SCHEMA, existing_environment_marker_path,
    )
    venv = _venv_path(root)
    try:
        local = venv / ENVIRONMENT_MARKER_NAME
        active = existing_environment_marker_path(root)
        for marker in (local, active):
            if (not marker.is_file() or marker.is_symlink()
                    or not marker.resolve().is_relative_to(root.resolve())):
                return False
        raw = local.read_bytes()
        if raw != active.read_bytes():
            return False
        data = json.loads(raw)
        return (isinstance(data, dict) and data.get("schema_version") == ENVIRONMENT_SCHEMA
                and data.get("ready") is True
                and data.get("project_root") == str(root.resolve())
                and data.get("environment_root") == str(venv.resolve())
                and data.get("python_executable") == str(_venv_python(root).absolute()))
    except (OSError, ValueError, RuntimeError):
        return False


def _probe_venv(root: Path, *, just_created: bool = False) -> dict[str, Any]:
    venv = _venv_path(root)
    python = _venv_python(root)
    status: dict[str, Any] = {"path": str(venv), "python": str(python), "ready": False}
    if not venv.exists() and not venv.is_symlink() and not venv.is_junction():
        status["state"] = "missing"
        return status
    if venv.is_symlink() or venv.is_junction():
        status["state"] = "unsafe_symlink"
        return status
    if not (venv / "pyvenv.cfg").is_file() or not python.is_file():
        status["state"] = "incomplete"
        return status
    if (python.parent.resolve() != python.parent.absolute()
            or (os.name == "nt" and python.is_symlink()) or (venv / "pyvenv.cfg").is_symlink()
            or (not just_created and not _project_markers_valid(root))):
        status["state"] = "unverified_environment"
        return status
    code = (
        "import json,sys;"
        "print(json.dumps({'prefix':sys.prefix,'base':sys.base_prefix,"
        "'executable':sys.executable}))"
    )
    run = _run([str(python), "-I", "-X", "utf8", "-c", code], root, timeout=15)
    if run.returncode:
        status["state"] = "interpreter_failed"
        return status
    try:
        result = json.loads(run.stdout)
        same = Path(result["prefix"]).resolve() == venv.resolve()
        isolated = result["prefix"] != result["base"]
        correct_entry = Path(result["executable"]).absolute() == python.absolute()
        status["ready"] = bool(same and isolated and correct_entry)
        status["state"] = "ready" if status["ready"] else "wrong_environment"
    except (ValueError, KeyError, TypeError, OSError):
        status["state"] = "invalid_interpreter_response"
    return status


def _operator_python(root: Path) -> Path:
    """Use only the verified project's .venv or a system base interpreter."""
    current = _probe_venv(root)
    return _venv_python(root) if current["ready"] else _base_python()


def _read_declarations(root: Path) -> dict[str, Any]:
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    result: dict[str, Any] = {}
    for entry in data.get("project", {}).get("dependencies", []):
        name = re.split(r"[<>=!~\[; ]", entry, maxsplit=1)[0]
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            version = None
        result[name] = {"installed_version_in_invoking_interpreter": version, "requirement": entry}
    return result


def dependency_reason(detail: str) -> str:
    """Map untrusted subprocess output to bounded messages. No raw tracebacks or URLs."""
    value = detail.lower()
    for tokens, reason in (
        (("winerror 225", "winerror 226", "virus", "antivirus"),
         "Ochrona systemu zablokowała operację. Przerwij instalację i sprawdź alert."),
        (("certificate_verify_failed", "sslerror", "certificate verify failed"),
         "Błąd certyfikatu TLS. Sprawdź datę i konfigurację sieci."),
        (("no module named pip", "no module named 'pip'"),
         "Brak pip w Pythonie instalatora. Sprawdź instalację Pythona."),
        (("packaging is required", "no module named 'packaging'"),
         "Brak biblioteki packaging w Pythonie instalatora. Wybierz zweryfikowany zestaw offline."),
        (("hashes", "hash mismatch", "sha256", "record verification", "verification failed", "crc failed"),
         "Weryfikacja integralności odrzucona. Sprawdź źródło i zgodność zestawu."),
        (("wheelhouse_profile_or_contract_mismatch",), "Pakiet offline ma inny profil lub nieaktualny kontrakt."),
        (("no space left", "winerror 112"), "Brak miejsca na dysku."),
        (("permissionerror", "permission denied", "winerror 5", "access denied"),
         "Odmowa dostępu. Sprawdź uprawnienia katalogu i historię ochrony."),
        (("pip download deadline exceeded",),
         "Przekroczono limit pobierania. Sprawdź połączenie lub wybierz kompletny zestaw offline."),
        (("incomplete-download", "incomplete download", "connection broken", "incompleteread", "invalidchunklength", "protocolerror",
          "read timed out", "connection reset", "readtimeout", "connectionerror", "proxyerror"),
         "[transport] Przerwana transmisja pip. Sprawdź połączenie. Po wyjaśnieniu alertów można wznowić pobieranie."),
        (("no matching distribution", "could not find a version", "resolutionimpossible"),
         "[resolution] Brak zgodnej wersji biblioteki lub konflikt zależności."),
        (("private_extension", "extension_", "already installed", "version conflict"),
         "Nie można bezpiecznie rozszerzyć środowiska. Sprawdź zgodność wersji i tryb Naprawa."),
        (("active_runtime_marker",), "Wykryto znacznik runtime. Przerwano konserwację."),
    ):
        if any(token in value for token in tokens):
            return reason
    if detail in {"external_environment_mutation_forbidden", "unsafe_root_venv_link",
                  "private_venv_missing_or_invalid", "root_venv_incomplete_manual_recovery_required"}:
        return detail
    if "pip download failed" in value:
        return "pip nie pobrał bibliotek. Sprawdź sieć i dostępność pakietów."
    return "Nie potwierdzono poprawności operacji Dependency Studio."


def _cached_bundle(root: Path, profiles: list[str], version: str) -> Path | None:
    from latka_jazn.dependencies.common import dependency_contract_fingerprint, default_wheelhouse_root
    from latka_jazn.dependencies.wheelhouse import discover_bundles
    store = default_wheelhouse_root(root)
    if not store.is_dir() or store.is_symlink() or store.is_junction():
        return None
    expected = dependency_contract_fingerprint(root, profiles)
    for item in discover_bundles(root, required_profiles=profiles, python_version=version,
                                 platform_alias="current", verify=False):
        folder = Path(item["bundle_dir"])
        if folder.name.startswith(".") or folder.is_symlink() or folder.is_junction():
            continue
        if folder.resolve().parent != store.resolve():
            continue
        if item["manifest"].get("dependency_contract_fingerprint") == expected:
            # Caller always runs canonical verification again, including on reuse.
            return folder
    return None


def _dependency_studio(root: Path, operation: str, *options: str, timeout: int = 1800) -> dict[str, Any]:
    command = [
        str(_base_python() if operation == "download" else _operator_python(root)), "-X", "utf8", "-m",
        "latka_jazn.tools.dependency_studio",
        "--root", str(root), "--json", operation, *options,
    ]
    done = _run(command, root, timeout=timeout)
    try:
        payload = json.loads(done.stdout)
    except (ValueError, TypeError):
        detail = dependency_reason(done.stderr or "")
        raise SetupError(
            f"Dependency Studio · {operation} (kod {done.returncode}) · brak raportu JSON. {detail}"
        ) from None
    if not isinstance(payload, dict) or payload.get("pending"):
        raise SetupError(f"Dependency Studio {operation}: invalid or incomplete report")
    if done.returncode or payload.get("ok") is not True:
        reason = str(payload.get("error_type") or payload.get("state") or "not_ready")
        if not re.fullmatch(r"[a-zA-Z0-9_]{1,60}", reason):
            reason = "unknown"
        detail = dependency_reason(str(payload.get("error") or payload.get("errors") or ""))
        raise SetupError(f"Dependency Studio · {operation} ({reason}, kod {done.returncode}) · {detail}")
    return payload


def _managed_status(root: Path) -> dict[str, Any]:
    command = [
        str(_operator_python(root)), "-X", "utf8", "-c",
        "import json,sys; from latka_jazn.dependencies.runtime import managed_environment_status;"
        "print(json.dumps(managed_environment_status(sys.argv[1])))", str(root),
    ]
    completed = _run(command, root, timeout=30)
    if completed.returncode:
        return {"ready": False, "status": "managed_probe_unavailable"}
    try:
        payload = json.loads(completed.stdout)
        return payload if isinstance(payload, dict) else {"ready": False, "status": "invalid_managed_probe"}
    except (ValueError, TypeError):
        return {"ready": False, "status": "invalid_managed_probe"}


def _managed_matches(
    status: dict[str, Any], profiles: Sequence[str], *, root: Path | None = None,
) -> bool:
    if status.get("ready") is not True:
        return False
    configured = set(status.get("resolved_profiles") or status.get("profiles") or [])
    python = status.get("python_executable")
    ready = (set(profiles).issubset(configured)
             and isinstance(python, str) and Path(python).is_file())
    if ready and root is not None and (root / "local_resources").is_dir():
        # A previously verified managed venv is not the active ROOT/.venv.
        ready = (Path(str(status.get("environment_root") or "")).resolve()
                 == (root / ".venv").resolve())
    return ready


def _create_venv(root: Path) -> dict[str, Any]:
    previous = _probe_venv(root)
    if previous["ready"]:
        return {"created": False, "venv": previous}
    if previous["state"] != "missing":
        raise SetupError(
            f"Existing .venv is {previous['state']}; never overwrite or repair it in place."
        )
    if sys.version_info[:2] not in SUPPORTED_PYTHONS:
        raise SetupError("Supported Python for this release: 3.12, 3.13 or 3.14")
    python = _base_python()
    if not python.is_file():
        raise SetupError("Base Python executable unavailable")
    created = _run([str(python), "-m", "venv", str(_venv_path(root))], root, timeout=180)
    if created.returncode:
        raise SetupError(f"venv creation failed (exit {created.returncode})")
    verified = _probe_venv(root, just_created=True)
    if not verified["ready"]:
        raise SetupError("venv created but interpreter ownership check failed")
    return {"created": True, "venv": verified}


def _confirm(yes: bool, online: bool) -> None:
    if yes:
        return
    if not sys.stdin.isatty():
        raise SetupError("Non-interactive mutation requires --yes")
    message = "POBIERZ" if online else "INSTALUJ"
    print(f"Operator action; type {message} to authorize:", file=sys.stderr)
    if input("> ").strip() != message:
        raise SetupError("Operator did not approve the install")


def _wizard(args: argparse.Namespace) -> dict[str, Any]:
    """Interactive selection of operator-owned components and supply path."""
    if not sys.stdin.isatty():
        raise SetupError("Wizard requires a terminal; use install --yes with explicit options in CI")
    print("Jaźń guided setup — no daemon, MEMORY or tunnel changes")
    print("  1. Jaźń Core")
    print("  2. Core + JSS + TPA (Run Studio, pytest)")
    print("  3. Core + JSS + TPA + local MCP (configure auth in JSS)")
    print("  4. Core + JSS + TPA + Polish NLP (large download)")
    choices = {
        "1": ["core"], "2": ["core", "run-studio", "test-evidence"],
        "3": ["core", "run-studio", "mcp-http", "test-evidence"],
        "4": ["core", "run-studio", "polish-nlp", "test-evidence"],
    }
    selection = input("Choose profile [1-4]: ").strip()
    if selection not in choices:
        raise SetupError("Invalid wizard choice; nothing changed")
    print("Exact verified offline bundle directory, or blank for approved network download:")
    choice = input("Bundle path [blank = online]: ").strip()
    delegated = argparse.Namespace(**vars(args))
    # Existing ROOT/.venv is extended additively, never replaced or redirected.
    delegated.mode = "extend" if _probe_venv(ROOT)["ready"] else "install"
    delegated.profile = choices[selection]
    delegated.bundle = choice
    delegated.online = not bool(choice)
    delegated.yes = False
    return execute(delegated)


def execute(args: argparse.Namespace) -> dict[str, Any]:
    root = ROOT
    _root_check(root)
    from latka_jazn.dependencies.environment_manager import (
        EnvironmentPolicyError, require_operator_managed_environment,
    )
    if args.mode in {"wizard", "venv", "install", "repair", "online", "extend"}:
        try:
            require_operator_managed_environment(root)
        except EnvironmentPolicyError as exc:
            raise SetupError(str(exc)) from exc
    if args.mode == "wizard":
        return _wizard(args)
    profiles = _requested_profiles(root, args.profile)
    target = _target()
    if args.mode in {"doctor", "preflight", "verify"}:
        local = _probe_venv(root)
        managed = _managed_status(root)
        ready = _managed_matches(managed, profiles, root=root) and (
            local["ready"] or (local["state"] == "missing" and not (root / "local_resources").is_dir()))
        if args.mode == "verify":
            return {
                "ok": ready, "mode": "verify", "profiles": profiles,
                "managed_environment": managed, "local_venv": local,
                "note": "Managed dependency readiness only; daemon and MCP are separate.",
            }
        return {
            "ok": True, "mode": "doctor", "root": str(root), "target": target,
            "local_venv": local, "core_declarations": _read_declarations(root),
            "managed_environment": managed,
            "environment_ready": ready,
            "status": "ready" if ready else "requires_setup",
            "note": "Inspection succeeded; environment_ready is independent of daemon/Ollama/MCP.",
        }
    if args.mode == "venv":
        _confirm(args.yes, False)
        return {"ok": True, "mode": "venv", **_create_venv(root)}
    if args.mode not in {"install", "repair", "online", "extend"}:
        raise SetupError("Unsupported setup mode")
    if not target["release_wheelhouse_target_supported"]:
        raise SetupError("Unsupported release wheelhouse target; use supported Windows/Linux x64 and Python 3.12–3.14")
    managed = _managed_status(root)
    venv_state = _probe_venv(root)
    if args.layout == "project" and not venv_state["ready"] and venv_state.get("state") != "missing":
        raise SetupError("Niezweryfikowane .venv. Zachowaj katalog i użyj naprawy z czystej kopii.")
    if args.mode == "extend":
        if args.layout != "project" or venv_state["ready"] is not True:
            raise SetupError("Extend requires a verified ROOT/.venv and project layout")
        if _managed_matches(managed, profiles, root=root):
            return {"ok": True, "mode": "extend", "state": "already_ready",
                    "python_executable": str(_venv_python(root)), "profiles": profiles}
    elif args.mode != "repair" and _managed_matches(managed, profiles, root=root):
        return {"ok": True, "mode": "install", "state": "already_ready",
                "python_executable": managed["python_executable"], "profiles": profiles}
    if args.mode != "extend" and args.layout == "project" and (
            _venv_path(root).exists() or _venv_path(root).is_symlink()):
        raise SetupError(
            "Existing .venv cannot be overwritten. Use -Mode extend for additive "
            "installations; reviewed upgrades require a separate maintenance procedure."
        )
    online = args.online or args.mode == "online"
    if online and args.bundle:
        raise SetupError("Choose --bundle OR --online, not both")
    _confirm(args.yes, online)
    cached = _cached_bundle(root, profiles, target["python"]) if online else None
    if cached is not None:
        bundle = cached
    elif online:
        if target.get("pip_available") is False:
            raise SetupError(dependency_reason("No module named pip"))
        result = _dependency_studio(
            root, "download", "--profile", ",".join(profiles),
            "--platform", "current", "--python-version", target["python"],
            "--python-executable", str(_base_python()), timeout=3600,
        )
        bundle = Path(str(result.get("bundle_dir") or ""))
    else:
        if args.bundle:
            bundle = Path(args.bundle).expanduser()
        else:
            try:
                discovered = _dependency_studio(
                    root, "verify", "--profile", ",".join(profiles), "--platform", "current",
                )
                bundles = discovered.get("bundles") or []
                verified = next((item for item in bundles
                                 if isinstance(item, dict) and
                                 (item.get("verification") or {}).get("ok") is True), None)
                bundle = Path(str(verified["bundle_dir"])) if verified else Path("")
            except (SetupError, KeyError, TypeError):
                bundle = Path("")
            if not bundle.is_absolute():
                raise SetupError(
                    "No compatible verified offline wheelhouse; supply --bundle or approve --online"
                )
    if not bundle.is_absolute() or not bundle.is_dir():
        raise SetupError("No wheelhouse bundle available after the download step")
    verification = _dependency_studio(root, "verify", "--bundle", str(bundle),
                                      "--profile", ",".join(profiles))
    operation = "extend" if args.mode == "extend" else "install"
    extension_options = (
        ["--python-executable", str(_venv_python(root))]
        if operation == "extend" else
        ["--python-executable", str(_base_python()), "--layout", args.layout]
    )
    installation = _dependency_studio(
        root, operation, "--bundle", str(bundle), "--profile", ",".join(profiles),
        *extension_options, "--offline", timeout=3600,
    )
    python_path = str(installation.get("python_executable") or "")
    if not python_path or not Path(python_path).is_file():
        raise SetupError("Dependency Studio did not return a real managed interpreter")
    status = _managed_status(root)
    # Every setup request includes core. Never accept a missing activation
    # marker or a different interpreter as proof of the requested installation.
    ready = (_managed_matches(status, profiles, root=root if args.layout == "project" else None)
             and Path(status["python_executable"]).absolute() == Path(python_path).absolute())
    if not ready:
        raise SetupError("Post-install managed environment verification failed")
    return {
        "ok": True, "mode": operation, "state": str(installation.get("state")),
        "profiles": profiles, "python_executable": python_path,
        "bundle": str(bundle), "bundle_verified": verification.get("ok") is True,
        "activation_marker_updated": installation.get("activation_marker_updated") is True,
        "layout": args.layout,
        "next": {
            "core": f'"{python_path}" -X utf8 run.py host-preflight --json',
            "jss": f'"{python_path}" -X utf8 run_studio.py',
            "mcp": "Configure authenticated MCP transport later in JSS; do not publish loopback-dev.",
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Jaźń operator setup (no daemon lifecycle)")
    parser.add_argument("mode", nargs="?", default="doctor",
                        choices=("doctor", "wizard", "install", "extend", "repair", "verify", "venv",
                                 "preflight", "online"))
    parser.add_argument("--profile", action="append", default=[],
                        help="One or more canonical Dependency Studio profiles, comma-separated")
    parser.add_argument("--bundle", default="", help="Exact existing verified wheelhouse directory")
    parser.add_argument("--online", action="store_true", help="Explicit operator-authorized bundle download")
    parser.add_argument("--layout", choices=("project", "managed"), default="project",
                        help="Fresh installs use ROOT/.venv; managed preserves side-by-side upgrades")
    parser.add_argument("--yes", action="store_true", help="Noninteractive operator approval")
    parser.add_argument("--json", action="store_true", help="Machine-readable result")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = execute(args)
        code = 0 if result.get("ok") is True else 3
    except SetupError as exc:
        code = 2
        result = {"ok": False, "mode": args.mode, "error_type": "SetupError", "reason": str(exc)}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        label = ("INSPECTED" if args.mode in {"doctor", "preflight"} and result.get("ok")
                 else "PASS" if result.get("ok") else "BLOCKED")
        print("Jaźń setup:", label)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
