"""Desktop setup from a trusted unpacked release. No automatic daemon lifecycle."""
from __future__ import annotations

from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Callable

from tools import jazn_setup as setup
from tools import jazn_installation as layout
from tools import jazn_maintenance as maintenance

MANIFEST = "PACKAGE_INTEGRITY_MANIFEST.json"
Error = setup.SetupError
IN_PLACE = "Na miejscu"


def configured_root(root: Path) -> bool:
    from latka_jazn.core.system_config import NAME
    from tools.jazn_run_studio.core import settings_path
    return any(p.exists() or p.is_symlink() for p in (root / NAME, settings_path(root)))


@dataclass(frozen=True)
class Plan:
    mode: str = "Instalacja"
    previous: str = ""
    bundle: str = ""
    online: bool = False
    profiles: tuple[str, ...] = ("run-studio", "test-evidence")
    model: str = ""
    memory: str = ""
    destination: str = ""
    daemon_port: str = ""
    mcp_port: str = ""
    memory_root: str = ""
    ollama: str = ""
    ollama_models: str = ""
    ollama_host: str = "127.0.0.1"
    ollama_port: str = ""
    ollama_auto: str = "1"
    create_memory: bool = False
    repair_files: tuple[str, ...] = ()
    archive_env: bool = False
    migrate_preferences: bool = False
    test_generation: bool = False
    memory_off: bool = False

    def validate(self, root: Path) -> None:
        new_resume = (self.mode == "Wznów" and bool(self.destination) and Path(self.destination) != root
                      and maintenance.pending(root, Path(self.destination)))
        if self.memory_off and (self.memory or self.memory_root or self.create_memory
                or self.mode not in (IN_PLACE, "Instalacja", "Aktualizacja", "Naprawa") and not new_resume
                or os.environ.get("JAZN_MEMORY_MODE") not in (None, "off")):
            raise Error("Sprawdź konflikt ustawień trybu bez pamięci.")
        if self.migrate_preferences and self.mode != "Aktualizacja":
            raise Error("Przeniesienie preferencji jest dostępne przy aktualizacji.")
        if self.archive_env and self.mode != "Odinstaluj":
            raise Error("Archiwizacja środowiska wymaga trybu odinstalowania.")
        if self.mode == maintenance.REPAIR:
            if (not self.destination or self.previous or self.online or self.model or self.memory
                    or self.bundle or self.daemon_port or self.mcp_port or self.memory_root or self.create_memory):
                raise Error("Naprawa dotyczy tylko plików zarejestrowanej kopii.")
            layout.check_owned(root, Path(self.destination))
            return
        if self.mode == IN_PLACE:
            layout._local(root)
            if self.destination != str(root):
                raise Error("Konfiguracja na miejscu wymaga folderu tego wydania.")
            if (self.daemon_port or self.mcp_port or self.model or self.ollama or self.ollama_port
                    or self.ollama_models or self.memory or self.memory_root or self.memory_off) and configured_root(root):
                raise Error("Wykryto zapisane ustawienia. Otwórz kreator ponownie i zachowaj konfigurację.")
        if self.ollama_port or self.ollama_models or self.ollama:
            from tools.jazn_run_studio.core import Settings
            try:
                Settings.validate(dict(ollama_host=self.ollama_host, ollama=self.ollama, ollama_port=self.ollama_port,
                                       ollama_models=self.ollama_models, ollama_auto=self.ollama_auto,
                                       mcp_port=self.mcp_port or "38788",
                                       daemon_url="http://127.0.0.1:" + (self.daemon_port or "38787")))
            except ValueError as exc:
                raise Error(str(exc)) from exc
        if self.daemon_port or self.mcp_port:
            if not new_resume and self.mode not in (IN_PLACE, "Instalacja", "Naprawa", "Aktualizacja"):
                raise Error("Zmiana portów istniejącej instalacji jest dostępna w ustawieniach JSS.")
            check_ports(self.daemon_port, self.mcp_port)
        if self.create_memory and (not self.memory_root or self.memory):
            raise Error("Wybierz osobny pusty folder na nową pamięć bez paczki.")
        if self.memory_root:
            if not self.destination or (not new_resume and self.mode not in (IN_PLACE, "Instalacja", "Naprawa", "Aktualizacja")):
                raise Error("Nowa lokalizacja wymaga instalacji z paczką MEMORY.")
            check_memory_destination(self, root)
        if self.mode not in (IN_PLACE, "Instalacja", "Naprawa", "Aktualizacja", "Test", "Wznów", "Odinstaluj"):
            raise Error("Nieznany tryb.")
        if self.mode in ("Odinstaluj", "Wznów") and not self.destination:
            raise Error("Wskaż docelowy katalog instalacji.")
        if self.mode == "Odinstaluj" and self.model:
            raise Error("Odinstalowanie nie obejmuje modeli.")
        if self.mode in ("Test", "Odinstaluj") and (self.online or self.memory or self.bundle):
            raise Error("Test: wyłącz pobieranie i pozostaw oba katalogi pakietów puste.")
        if self.online and self.bundle:
            raise Error("Wybierz internet albo pakiet offline.")
        for path in (self.bundle, self.memory):
            if path and not (Path(path).is_absolute() and Path(path).is_dir()):
                raise Error("Wybierz istniejący katalog z pełną ścieżką.")
        if self.memory and not any(Path(self.memory).glob("*.package*.json")):
            raise Error("Nie znaleziono manifestu paczki MEMORY. Wskaż folder z paczką i jej manifestem.")
        if self.model and (not re.fullmatch(r"[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)?:[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", self.model)
                           or "cloud" in self.model.lower() or len(self.model) > 180):
            raise Error("Podaj nazwę lokalnego modelu z tagiem, np. qwen3:4b.")
        if self.destination and self.mode != IN_PLACE:
            folder = Path(self.destination)
            if self.mode == "Wznów" and folder == root:
                layout._local(root)
            elif new_resume:
                if configured_root(folder) or (folder / ".venv").exists():
                    raise Error("Przerwana kopia zawiera konfigurację lub .venv. Zachowano folder do diagnostyki.")
            elif self.mode in ("Test", "Wznów", "Odinstaluj"):
                layout.check_owned(root, folder)
            else:
                layout.target_check(root, folder, Path(self.previous) if self.previous else None)
        if self.mode in ("Aktualizacja", "Naprawa"):
            old = Path(self.previous)
            if not self.previous or not old.is_absolute() or not (old / "run.py").is_file():
                raise Error("Wskaż poprzedni katalog SYSTEM.")
            layout._local(old)
            if self.migrate_preferences:
                from tools.jazn_run_studio.core import load_settings
                load_settings(old)
            old_version = version(old)
            current = version(root)
            if self.mode == "Naprawa" and old_version != current:
                raise Error("Naprawa wymaga źródła tej samej wersji.")
            if self.mode == "Aktualizacja" and current <= old_version:
                raise Error("Uruchom instalator z nowszego wydania SYSTEM.")
        elif self.previous:
            raise Error("Poprzedni katalog dotyczy tylko naprawy i aktualizacji.")


def check_ports(daemon: str, mcp: str) -> None:
    import socket
    used = set()
    for title, value in (("Jaźń", daemon), ("MCP", mcp)):
        if not re.fullmatch("[1-9][0-9]{3,4}", value) or not 1024 <= int(value) <= 65535:
            raise Error(f"{title} wymaga portu od 1024 do 65535.")
        if value in used:
            raise Error("Jaźń i MCP wymagają różnych portów.")
        used.add(value)
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                if os.name == "nt":
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                probe.bind(("127.0.0.1", int(value)))
        except OSError as exc:
            raise Error(f"{title} • port {value} zajęty lub niedostępny. Zmień go w kroku Folder.") from exc


def previous_profile(previous: Path) -> str:
    """Suggest only a verified local profile. Keep the data in place."""
    from latka_jazn.core.system_config import read_system_config
    from latka_jazn.memory.local_profile import is_profile
    raw = read_system_config(previous).values.get("JAZN_MEMORY_ROOT", "")
    if raw or (previous / "memory" / "JAZN_LOCAL_MEMORY.json").is_file():
        path = Path(raw) if raw else previous / "memory"
        layout._local(path)
        if is_profile(path, verify_schema=True):
            return str(path)
    return ""


def check_memory_destination(plan: Plan, root: Path) -> None:
    if plan.create_memory and plan.memory:
        raise Error("Nie można jednocześnie tworzyć i importować pamięci.")
    target = Path(plan.memory_root)
    layout._local(target)
    if os.environ.get("JAZN_MEMORY_ROOT") or os.environ.get("JAZN_RUNTIME_WORKSPACE_DIR"):
        raise Error("Wykryto zewnętrzną konfigurację pamięci lub katalogu roboczego. Sprawdź ustawienia przed dołączeniem.")
    if not plan.memory:
        from latka_jazn.memory.memory_root import memory_root_has_payload
        from latka_jazn.memory.local_profile import is_profile
        canonical = Path(plan.destination) / "memory"
        internal = target == canonical and target.resolve() == Path(plan.destination).resolve() / "memory"
        if plan.create_memory:
            if (not internal and not target.parent.is_dir()) or (target.exists() and (not target.is_dir() or any(target.iterdir()))):
                raise Error("Wybierz pusty folder lub wpisz nową nazwę w istniejącym folderze.")
        elif not target.is_dir() or target.parent == target or (any(target.iterdir()) and not memory_root_has_payload(target)
                and not (target / "sqlite/runtime_write_v2/runtime_memory.sqlite3").is_file()):
            raise Error("Wybierz istniejący osobny katalog MEMORY.")
        if not plan.create_memory:
            try:
                is_profile(target, verify_schema=True)
            except ValueError as exc:
                raise Error(str(exc)) from exc
        previous_memory = (not plan.create_memory and plan.previous and target == Path(plan.previous) / "memory"
                           and is_profile(target, verify_schema=True))
        for item in (root, plan.destination, plan.previous, plan.ollama_models):
            if item and ((internal and Path(item) == Path(plan.destination) and str(item) != plan.ollama_models)
                         or (previous_memory and item == plan.previous and item != plan.ollama_models)):
                continue
            if item and (target.resolve().is_relative_to(Path(item).resolve()) or
                         Path(item).resolve().is_relative_to(target.resolve())):
                raise Error("Folder MEMORY musi być osobny względem programu i modeli.")
        return
    if target.drive.casefold() != Path(plan.destination).drive.casefold():
        raise Error("Wybierz folder MEMORY na dysku programu, aby umożliwić przeniesienie atomowe.")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise Error("Wybierz nowy lub pusty folder docelowy MEMORY.")
    for item in (root, plan.destination, plan.previous, plan.memory):
        if item and (target.is_relative_to(Path(item).resolve()) or Path(item).resolve().is_relative_to(target)):
            raise Error("Folder MEMORY musi być osobny względem programu i paczki.")


def configure_installation(root: Path, plan: Plan) -> None:
    from tools.jazn_run_studio.core import load_settings, save_settings
    from latka_jazn.core.system_config import read_system_config, write_system_config
    if plan.daemon_port:
        check_ports(plan.daemon_port, plan.mcp_port)
        settings, digest = load_settings(root)
        if plan.migrate_preferences:
            old, _ = load_settings(Path(plan.previous))
            settings = replace(settings, theme=old.theme, accent=old.accent,
                               service_refresh_seconds=old.service_refresh_seconds)
        save_settings(root, replace(settings, daemon_url="http://127.0.0.1:" + plan.daemon_port,
                                    mcp_port=plan.mcp_port, ollama=plan.ollama or settings.ollama,
                                    ollama_host=plan.ollama_host, ollama_port=plan.ollama_port or settings.ollama_port,
                                    ollama_models=plan.ollama_models or settings.ollama_models,
                                    ollama_auto=plan.ollama_auto), digest)
    if plan.memory_off:
        current = read_system_config(root)
        write_system_config(root, {**current.values, "JAZN_MEMORY_MODE": "off"}, current.studio,
                            expected_digest=current.digest)
    if plan.memory_root:
        check_memory_destination(plan, setup.ROOT)
        current = read_system_config(root)
        if plan.create_memory:
            from latka_jazn.memory.local_profile import create_profile
            create_profile(Path(plan.memory_root))
        values = {**current.values, "JAZN_MEMORY_MODE": "optional"}
        if Path(plan.memory_root) == root / "memory":
            values.pop("JAZN_MEMORY_ROOT", None)
        else:
            values["JAZN_MEMORY_ROOT"] = plan.memory_root
        write_system_config(root, values,
                            current.studio, expected_digest=current.digest)



def version(root: Path) -> tuple[int, ...]:
    value = json.loads((root / MANIFEST).read_bytes())["runtime_version"].split("-", 1)[0]
    return tuple(map(int, value.split(".")))


def integrity(root: Path) -> None:
    from latka_jazn.core.source_provenance import read_source_provenance
    from latka_jazn.tools.package_integrity import verify_package_integrity_manifest
    report = verify_package_integrity_manifest(root)
    if not report["ok"]:
        raise Error(f"Integralność SYSTEM: {report['errors'][:2]}")
    from latka_jazn.core.system_config import read_system_config
    try:
        read_system_config(root)
    except (OSError, ValueError, RecursionError, RuntimeError) as exc:
        raise Error("Nieprawidłowa lokalna konfiguracja Jaźni. Sprawdź jazn_system_config.json.") from exc
    profile = "release" if (root / ".git").exists() else "export_without_git"
    if read_source_provenance(root, profile=profile).status not in {
        "clean_checkout_verified", "verified_export_without_git_history"
    }:
        raise Error("Nie potwierdzono pochodzenia wydania. Użyj czystej kopii.")


def deploy(source: Path, previous: Path | None, destination: Path | None = None,
           log: Callable[[str], None] | None = None) -> Path:
    """Never move a venv or copy a previous installation's mutable data."""
    raw = (source / MANIFEST).read_bytes()
    if destination is None:
        if previous is None:
            raise Error("Brak folderu docelowego.")
        destination = previous.resolve().with_name("Jazn-" + ".".join(map(str, version(source)))
                                                   + "-" + time.strftime("%Y%m%d-%H%M%S"))
    target = destination
    layout.target_check(source, target, previous)
    target.mkdir()
    maintenance.checkpoint(target, raw, 0)
    return finish_copy(source, target, log)


def finish_copy(source: Path, target: Path, log: Callable[[str], None] | None) -> Path:
    from latka_jazn.tools.safe_paths import validate_safe_relative_path
    if not maintenance.pending(source, target):
        raise Error("Brak dziennika kopiowania.")
    raw = (source / MANIFEST).read_bytes()
    entries = json.loads(raw)["files"]
    for index, entry in enumerate(entries, 1):
        if log and (index % 250 == 0 or index == len(entries)):
            log(f"Kopiuję pliki · {index} / {len(entries)}")
        name = validate_safe_relative_path(entry["path"])
        dest = target / name
        if dest.exists():
            if not maintenance.matches(dest, entry["sha256"]):
                raise Error("Plik zmienił się po przerwaniu kopiowania: " + name)
        else:
            maintenance.atomic(dest, maintenance.verified_bytes(source, name, entry["sha256"]))
        if index % 250 == 0:
            maintenance.checkpoint(target, raw, index)
    manifest = target / MANIFEST
    layout._local(manifest)
    if not manifest.exists():
        maintenance.atomic(manifest, raw)
    if manifest.read_bytes() != raw:
        raise Error("Niezgodny manifest przerwanej instalacji.")
    integrity(target)
    if (target / layout.RECEIPT).exists():
        layout.check_owned(source, target)
    else:
        layout.register(target, raw)
    (target / maintenance.JOURNAL).unlink()
    return target


def invoke(root: Path, command: list[str], timeout: int = 180, *,
           expect_json: bool = False, env: dict[str, str] | None = None) -> dict:
    clean = dict(os.environ if env is None else env)
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "JAZN_DEPENDENCY_BOOTSTRAP_ACTIVE",
                "SSLKEYLOGFILE", "PIP_TARGET", "PIP_PREFIX", "PIP_USER", "PIP_TRUSTED_HOST"):
        clean.pop(key, None)
    clean.update(JAZN_ROOT=str(root), PYTHONUTF8="1")
    try:
        result = subprocess.run(command, cwd=root, env=clean, stdin=subprocess.DEVNULL,
                                capture_output=True, encoding="utf-8", errors="replace",
                                timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise Error(f"Przekroczono limit {timeout} s. Sprawdź stan przed ponowną próbą.") from exc
    label = " ".join(command[1:6]) if expect_json else Path(command[0]).name
    if result.returncode and not result.stdout.strip():
        raise Error(f"{label} (kod {result.returncode}) · {setup.dependency_reason(result.stderr)}")
    if not expect_json:
        if result.returncode:
            raise Error(f"{label}: kod {result.returncode}")
        return {}
    try:
        payload = json.loads(result.stdout)
    except ValueError:
        raise Error(f"{label}: brak raportu JSON (kod {result.returncode}).") from None
    if not isinstance(payload, dict):
        raise Error(f"{label}: nieprawidłowy raport.")
    if result.returncode or payload.get("ok") is not True or payload.get("pending"):
        raise Error(f"{label}: {payload.get('reason') or payload.get('state') or result.returncode}")
    return payload


def verify_model(model: str, api_base: str | None = None) -> None:
    from urllib.error import HTTPError
    from tools.jazn_run_studio.probes import ollama_generation
    try:
        report = (ollama_generation(model, installation=True, api_base=api_base) if api_base else
                  ollama_generation(model, installation=True))
    except HTTPError as exc:
        raise Error(f"Ollama · {model} · błąd HTTP {exc.code}. Sprawdź model i dziennik Ollamy.") from None
    except TimeoutError:
        raise Error(f"Ollama · {model} · przekroczono czas oczekiwania na odpowiedź.") from None
    except (OSError, ValueError) as exc:
        raise Error(f"Ollama · {model} · błąd połączenia lub danych ({type(exc).__name__}).") from None
    if report.get("generation_verified") is not True:
        detail = {"token_limit": "Wyczerpano limit tokenów przed końcem odpowiedzi.",
                  "empty_answer": "Model nie zwrócił tekstu odpowiedzi.",
                  "model_not_visible": "Model nie jest dostępny lokalnie."}
        raise Error(f"Ollama · {model} · " + detail.get(str(report.get("reason")), "Niepełna odpowiedź API."))


def configure_model(root: Path, model: str, download: bool, *, generate: bool = True) -> None:
    from latka_jazn.core.ollama_endpoint import ollama_api_base
    from tools.jazn_run_studio import probes
    from tools.jazn_run_studio.core import load_settings, save_settings
    settings, digest = load_settings(root)
    base = settings.api_base() if settings.ollama_port else ollama_api_base()
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
    def locate() -> str:
        if local.is_absolute() and local.is_file():
            return str(local)
        found = shutil.which("ollama", path=os.environ.get("PATH", ""))
        if not found or not Path(found).is_absolute() or Path(found).resolve().is_relative_to(root):
            return ""
        return found
    exe = settings.ollama or locate()
    if not exe and download and sys.platform == "win32":
        if "--from-jss" in sys.argv:
            raise Error("Skorzystaj z oficjalnego instalatora https://ollama.com/download/windows.")
        winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WindowsApps/winget.exe"
        if not winget.is_absolute() or not winget.is_file() or winget.is_relative_to(root):
            raise Error("Brak WinGet. Zainstaluj Ollamę z https://ollama.com/download/windows.")
        invoke(root, [str(winget), "install", "--id", "Ollama.Ollama", "--exact",
                      "--source", "winget", "--disable-interactivity"], 1800)
        exe = settings.ollama or locate()
    if not exe:
        raise Error("Brak Ollamy. Sprawdź PATH lub wybierz instalację online.")
    env = dict(os.environ, OLLAMA_HOST=base)
    # Only JSS Services owns a CLI server. Wait for the vendor app, never spawn serve.
    for attempt in range(15):
        try:
            info = probes.ollama(model, api_base=base) if settings.ollama_port else probes.ollama(model)
            break
        except OSError:
            if not download or attempt == 14:
                raise Error("Uruchom Ollamę z menu Start lub w Usługach JSS i ponów próbę.") from None
            time.sleep(1)
    else:
        raise Error("Ollama nie odpowiada.")
    if not info["selected_model_present"]:
        if settings.ollama_models:
            raise Error("Działający serwer nie widzi wybranego modelu. Sprawdź jego folder w aplikacji Ollama. Pobieranie pominięto.")
        if not download:
            raise Error("Brak modelu lokalnego. Pobieranie wyłączone.")
        invoke(root, [exe, "pull", model], 7200, env=env)
        info = probes.ollama(model, api_base=base)
        if not info["selected_model_present"]:
            raise Error("Serwer nie potwierdził obecności pobranego modelu.")
    if generate:
        verify_model(model, base if settings.ollama_port else None)
    save_settings(root, replace(settings, model=model, ollama=exe), digest)


def perform(plan: Plan, log: Callable[[str], None]) -> Path:
    from latka_jazn.dependencies.environment_manager import require_operator_managed_environment
    source = setup.ROOT
    plan.validate(source)
    log("Kontrola wydania i środowiska")
    integrity(source)
    require_operator_managed_environment(source)
    root = source
    if plan.bundle:
        log("Weryfikacja biblioteki offline przed instalacją")
        setup._dependency_studio(source, "verify", "--bundle", plan.bundle, "--profile",
                                 ",".join(setup._requested_profiles(source, plan.profiles)))
    if plan.mode == IN_PLACE:
        log("Sprawdzam bieżący SYSTEM bez kopiowania plików programu.")
    elif plan.destination and plan.mode in ("Test", "Wznów", "Odinstaluj", maintenance.REPAIR):
        root = Path(plan.destination)
        require_operator_managed_environment(root)
        if plan.mode not in ("Wznów", maintenance.REPAIR) and root != source:
            integrity(root)
    elif plan.destination or plan.mode in ("Naprawa", "Aktualizacja"):
        log("Tworzę osobną instalację. Poprzedni katalog pozostaje bez zmian.")
        root = deploy(source, Path(plan.previous) if plan.previous else None,
                      Path(plan.destination) if plan.destination else None, log)
    log("Folder programu · " + str(root))
    if plan.mode == "Test":
        return verify_or_install(root, plan, log)
    from latka_jazn.core.operator_settings_transaction import exclusive_settings_lock
    from latka_jazn.core.runtime_root import active_runtime_marker_path
    lock = root / "local_resources/python/desktop-installer"
    layout._local(lock)
    with exclusive_settings_lock(lock, timeout=1):
        if any(m.exists() for m in (active_runtime_marker_path(root),
                                    root / "workspace_runtime/JAZN_ACTIVE_RUNTIME.json")):
            raise Error("Wykryto znacznik runtime. Sprawdź stan w JSS przed konserwacją.")
        if plan.mode == maintenance.REPAIR:
            maintenance.repair(source, root, plan.repair_files, integrity, log)
            log("Zweryfikowano pliki SYSTEM. Środowisko sprawdzisz przez Sprawdź instalację.")
            return root
        if plan.mode == "Wznów" and root != source:
            if maintenance.pending(source, root):
                log("Wznawiam kopiowanie. Sprawdzam każdy istniejący plik.")
                finish_copy(source, root, log)
            else:
                layout.check_owned(source, root)
                integrity(root)
        if plan.mode == "Odinstaluj":
            layout.remove_program(source, root, log, archive_env=plan.archive_env)
            return root
        return verify_or_install(root, plan, log)


def install_profiles(root: Path, plan: Plan, profiles: list[str],
                     log: Callable[[str], None]) -> tuple[list[str], list[str]]:
    """One verified checkpoint per profile. Never drop previously installed coverage."""
    exists = (root / ".venv").exists()
    applied: list[str] = []
    if exists:
        if not setup._probe_venv(root)["ready"]:
            raise Error("Niepełne .venv. Zachowaj je do diagnostyki i użyj naprawy z czystego wydania.")
        state = setup._managed_status(root)
        if state.get("ready") is not True:
            raise Error("Przerwana instalacja lub niezarządzane .venv. Nie będzie modyfikowane. "
                        "Po wyjaśnieniu alertów użyj czystej kopii i naprawy obok.")
        if Path(str(state.get("environment_root") or "")).resolve() != (root / ".venv").resolve():
            raise Error("Aktywny profil wskazuje inne środowisko. Wymagana diagnostyka.")
        applied = list(state.get("resolved_profiles") or state.get("profiles") or [])
    options = ["--online"] if plan.online else (["--bundle", plan.bundle] if plan.bundle else [])
    failures: list[str] = []
    # An offline bundle is already a single verified unit.
    stages = ([["core", "run-studio"]] + [[p] for p in profiles if p not in {"core", "run-studio"}]
              if plan.online else [profiles])
    for index, stage in enumerate(stages, 1):
        wanted = list(dict.fromkeys([*applied, *stage]))
        if set(stage).issubset(applied):
            log(f"{index}/{len(stages)} · już gotowe: {', '.join(stage)}")
            continue
        action = "extend" if exists else "install"
        log(f"{index}/{len(stages)} · {action} · {', '.join(stage)}")
        try:
            invoke(root, [str(setup._base_python()), "-X", "utf8", "-m", "tools.jazn_setup",
                          action, "--profile", ",".join(wanted), "--json", *options, "--yes"],
                   10800, expect_json=True)
        except Error as exc:
            # Only transport and resolver failures BEFORE mutation may be isolated.
            if index == 1 or "· download " not in str(exc) or not any(
                code in str(exc) for code in ("[transport]", "[resolution]")
            ):
                raise
            failures.append(f"{stage[0]} · {exc}")
            log(failures[-1])
            continue
        exists = True
        applied = wanted
        log(f"Zakończono: {', '.join(stage)}")
    return applied, failures


def verify_or_install(root: Path, plan: Plan, log: Callable[[str], None]) -> Path:
    from latka_jazn.dependencies.common import ENVIRONMENT_MARKER_NAME, existing_environment_marker_path
    venv = root / ".venv"
    if venv.is_symlink() or venv.is_junction():
        raise Error("Środowisko .venv jest przekierowane.")
    if venv.exists():
        for marker in (venv / ENVIRONMENT_MARKER_NAME, existing_environment_marker_path(root)):
            if not marker.is_file() or marker.is_symlink() or not marker.resolve().is_relative_to(root):
                raise Error("Przerwana instalacja lub brak potwierdzenia pochodzenia .venv. "
                            "Nie uruchomiono tego Pythona. Zachowaj katalog do diagnostyki.")
    interpreter = setup._venv_python(root)
    profiles = setup._requested_profiles(root, plan.profiles)
    args = ["--profile", ",".join(profiles), "--json"]
    failures: list[str] = []
    if plan.mode != "Test":
        profiles, failures = install_profiles(root, plan, profiles, log)
        args = ["--profile", ",".join(profiles), "--json"]
    if not setup._probe_venv(root)["ready"]:
        if plan.mode == "Test" and not venv.exists():
            raise Error("Środowisko .venv jeszcze nie istnieje. Wybierz Sprawdź i uzupełnij Jaźń w tym folderze.")
        raise Error("Brak sprawnego .venv. Wybierz naprawę z czystego wydania.")
    py = [str(interpreter), "-X", "utf8"]
    log("Weryfikacja profili i zależności")
    invoke(root, [*py, "-m", "tools.jazn_setup", "verify", *args], expect_json=True)
    invoke(root, [*py, "-m", "pip", "--isolated", "check"])
    invoke(root, [*py, "-c", "from PySide6 import QtWidgets; import tools.jazn_run_studio.window"])
    run = [*py, "run.py"]
    log("Test SYSTEM i JSS")
    invoke(root, [*py, "run_studio.py", "--isolated-acceptance", "--gui-smoke"])
    report = invoke(root, [*run, "host-preflight", "--json"], expect_json=True)
    if report.get("bootstrap_allowed") is not True:
        raise Error("Host nie zezwala na uruchomienie.")
    if failures:
        raise Error("Podstawowa instalacja przeszła testy zależności. Nie ukończono: " + "; ".join(failures))
    if plan.daemon_port or plan.memory_root or plan.memory_off:
        configure_installation(root, plan)
    if plan.memory_off:
        log("MEMORY · pamięć trwała wyłączona")
    elif plan.memory_root and not plan.memory:
        from latka_jazn.memory.local_profile import is_profile
        if is_profile(Path(plan.memory_root), verify_schema=True):
            log("MEMORY · " + ("utworzono" if plan.create_memory else "podłączono")
                + " i sprawdzono schemat bazy · " + plan.memory_root)
        else:
            log("MEMORY · zapisano ścieżkę bez potwierdzenia profilu · " + plan.memory_root)
    if plan.model:
        log("Ollama · sprawdzam dostępność modelu")
        if plan.mode == "Test":
            verify_model(plan.model)
        else:
            configure_model(root, plan.model, plan.online, generate=False)
            log("Model · dostępny w API · " + plan.model)
            if plan.test_generation:
                from tools.jazn_run_studio.core import load_settings
                try:
                    verify_model(plan.model, load_settings(root)[0].api_base())
                    log("Generacja · potwierdzona w API Ollamy")
                except Error as exc:
                    log("Generacja · test opcjonalny nieudany · " + str(exc))
            else:
                log("Generacja · pominięto test opcjonalny")
    if plan.memory:
        log("MEMORY · kontrola i dołączenie")
        invoke(root, [*run, "memory-attach", "--parts-dir", plan.memory,
                      "--time-budget-seconds", "1800", "--json"], 1900, expect_json=True)
    log("Końcowa kontrola instalacji")
    integrity(root)
    doctor = invoke(root, [*run, "doctor", "--json"], 300, expect_json=True)
    if doctor.get("installation_ok") is not True or doctor.get("activation_prerequisites_ready") is not True:
        raise Error("SYSTEM nie spełnia warunków aktywacji. Sprawdź run.py doctor --json.")
    log("Instalacja zweryfikowana. " + ("Runtime gotowy." if doctor.get("live_runtime_ready") is True
                                      else "Nie potwierdzono aktywnego runtime."))
    return root


def main() -> None:
    from tools.jazn_wizard import Wizard
    raise SystemExit(Wizard().run())


if __name__ == "__main__":
    main()
