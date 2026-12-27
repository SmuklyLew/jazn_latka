"""Desktop setup from a trusted unpacked release. No automatic daemon lifecycle."""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Callable

from tools import jazn_setup as setup

MANIFEST = "PACKAGE_INTEGRITY_MANIFEST.json"
Error = setup.SetupError


@dataclass(frozen=True)
class Plan:
    mode: str = "Instalacja"
    previous: str = ""
    bundle: str = ""
    online: bool = False
    profiles: tuple[str, ...] = ("run-studio", "test-evidence")
    model: str = ""
    memory: str = ""

    def validate(self, root: Path) -> None:
        if self.mode not in ("Instalacja", "Naprawa", "Aktualizacja", "Test"):
            raise Error("Nieznany tryb.")
        if self.mode == "Test" and (self.online or self.memory or self.bundle):
            raise Error("Test: wyłącz pobieranie i pozostaw oba katalogi pakietów puste.")
        if self.online and self.bundle:
            raise Error("Wybierz internet albo pakiet offline.")
        for path in (self.bundle, self.memory):
            if path and not (Path(path).is_absolute() and Path(path).is_dir()):
                raise Error("Wybierz istniejący katalog z pełną ścieżką.")
        if self.model and (not re.fullmatch(r"[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)?:[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", self.model)
                           or "cloud" in self.model.lower() or len(self.model) > 180):
            raise Error("Podaj nazwę lokalnego modelu z tagiem, np. qwen3:4b.")
        if self.mode in ("Aktualizacja", "Naprawa"):
            old = Path(self.previous)
            if not self.previous or not old.is_absolute() or not (old / "run.py").is_file():
                raise Error("Wskaż poprzedni katalog SYSTEM.")
            old_version = version(old)
            current = version(root)
            if self.mode == "Naprawa" and old_version != current:
                raise Error("Naprawa wymaga źródła tej samej wersji.")
            if self.mode == "Aktualizacja" and current <= old_version:
                raise Error("Uruchom instalator z nowszego wydania SYSTEM.")
        elif self.previous:
            raise Error("Poprzedni katalog dotyczy tylko naprawy i aktualizacji.")


def version(root: Path) -> tuple[int, ...]:
    value = json.loads((root / MANIFEST).read_bytes())["runtime_version"].split("-", 1)[0]
    return tuple(map(int, value.split(".")))


def integrity(root: Path) -> None:
    from latka_jazn.core.source_provenance import read_source_provenance
    from latka_jazn.tools.package_integrity import verify_package_integrity_manifest
    report = verify_package_integrity_manifest(root)
    if not report["ok"]:
        raise Error(f"Integralność SYSTEM: {report['errors'][:2]}")
    profile = "release" if (root / ".git").exists() else "export_without_git"
    if read_source_provenance(root, profile=profile).status not in {
        "clean_checkout_verified", "verified_export_without_git_history"
    }:
        raise Error("Nie potwierdzono pochodzenia wydania. Użyj czystej kopii.")


def deploy(source: Path, previous: Path) -> Path:
    """Never move a venv or copy a previous installation's mutable data."""
    from latka_jazn.tools.package_integrity import validate_safe_relative_path
    raw = (source / MANIFEST).read_bytes()
    target = previous.resolve().with_name("Jazn-" + ".".join(map(str, version(source)))
                                          + "-" + time.strftime("%Y%m%d-%H%M%S"))
    if target.is_relative_to(source) or target.is_relative_to(previous.resolve()):
        raise Error("Katalog docelowy musi być oddzielny.")
    target.mkdir()
    for entry in json.loads(raw)["files"]:
        name = validate_safe_relative_path(entry["path"])
        src = source / name
        if not src.resolve().is_relative_to(source) or src.is_symlink():
            raise Error("Nieprawidłowa ścieżka w wydaniu.")
        data = src.read_bytes()
        if sha256(data).hexdigest() != entry["sha256"] and src.suffix.lower() in {
            ".cmd", ".ps1", ".bat", ".psm1", ".psd1"
        }:
            data = data.replace(b"\r\n", b"\n")
        if sha256(data).hexdigest() != entry["sha256"]:
            raise Error(f"Niezgodny plik: {name}")
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(data)
    (target / MANIFEST).write_bytes(raw)
    integrity(target)
    return target


def invoke(root: Path, command: list[str], timeout: int = 180, *,
           expect_json: bool = False, env: dict[str, str] | None = None) -> dict:
    clean = dict(os.environ if env is None else env)
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "JAZN_DEPENDENCY_BOOTSTRAP_ACTIVE",
                "SSLKEYLOGFILE", "PIP_TARGET", "PIP_PREFIX", "PIP_USER", "PIP_TRUSTED_HOST"):
        clean.pop(key, None)
    clean.update(JAZN_ROOT=str(root), PYTHONUTF8="1")
    result = subprocess.run(command, cwd=root, env=clean, stdin=subprocess.DEVNULL,
                            capture_output=True, encoding="utf-8", errors="replace",
                            timeout=timeout, check=False)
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


def configure_model(root: Path, model: str, download: bool) -> None:
    from latka_jazn.core.ollama_endpoint import ollama_api_base
    from tools.jazn_run_studio import probes
    from tools.jazn_run_studio.core import load_settings, save_settings
    base = ollama_api_base()
    settings, digest = load_settings(root)
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
    def locate() -> str:
        if local.is_absolute() and local.is_file():
            return str(local)
        found = shutil.which("ollama", path=os.environ.get("PATH", ""))
        if not found or not Path(found).is_absolute() or Path(found).resolve().is_relative_to(root):
            return ""
        return found
    exe = locate()
    if not exe and download and sys.platform == "win32":
        if "--from-jss" in sys.argv:
            raise Error("Skorzystaj z oficjalnego instalatora https://ollama.com/download/windows.")
        winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WindowsApps/winget.exe"
        if not winget.is_absolute() or not winget.is_file() or winget.is_relative_to(root):
            raise Error("Brak WinGet. Zainstaluj Ollamę z https://ollama.com/download/windows.")
        invoke(root, [str(winget), "install", "--id", "Ollama.Ollama", "--exact",
                      "--source", "winget", "--disable-interactivity"], 1800)
        exe = locate()
    if not exe:
        raise Error("Brak Ollamy. Sprawdź PATH lub wybierz instalację online.")
    env = dict(os.environ, OLLAMA_HOST=base)
    # Only JSS Services owns a CLI server. Wait for the vendor app, never spawn serve.
    for attempt in range(15):
        try:
            info = probes.ollama(model)
            break
        except OSError:
            if not download or attempt == 14:
                raise Error("Uruchom Ollamę z menu Start lub w Usługach JSS i ponów próbę.") from None
            time.sleep(1)
    else:
        raise Error("Ollama nie odpowiada.")
    if not info["selected_model_present"]:
        if not download:
            raise Error("Brak modelu lokalnego. Pobieranie wyłączone.")
        invoke(root, [exe, "pull", model], 7200, env=env)
    if probes.ollama_generation(model).get("generation_verified") is not True:
        raise Error("Model nie przeszedł próby generacji.")
    save_settings(root, replace(settings, model=model, ollama=exe), digest)


def perform(plan: Plan, log: Callable[[str], None]) -> Path:
    from latka_jazn.dependencies.environment_manager import require_operator_managed_environment
    source = setup.ROOT
    plan.validate(source)
    log("Kontrola wydania i środowiska")
    integrity(source)
    require_operator_managed_environment(source)
    root = source
    if plan.mode in ("Naprawa", "Aktualizacja"):
        log("Tworzę osobną instalację. Poprzedni katalog pozostaje bez zmian.")
        root = deploy(source, Path(plan.previous))
    log(str(root))
    if plan.mode == "Test":
        return verify_or_install(root, plan, log)
    from latka_jazn.core.operator_settings_transaction import exclusive_settings_lock
    from latka_jazn.core.runtime_root import active_runtime_marker_path
    with exclusive_settings_lock(root / "local_resources/python/desktop-installer", timeout=1):
        if any(m.exists() for m in (active_runtime_marker_path(root),
                                    root / "workspace_runtime/JAZN_ACTIVE_RUNTIME.json")):
            raise Error("Wykryto znacznik runtime. Sprawdź stan w JSS przed konserwacją.")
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
    if plan.model:
        log("Ollama · próba generacji")
        if plan.mode == "Test":
            from tools.jazn_run_studio.probes import ollama_generation
            if ollama_generation(plan.model).get("generation_verified") is not True:
                raise Error("Brak potwierdzenia generacji.")
        else:
            configure_model(root, plan.model, plan.online)
    if plan.memory:
        log("MEMORY · kontrola i dołączenie")
        invoke(root, [*run, "memory-attach", "--parts-dir", plan.memory,
                      "--time-budget-seconds", "1800", "--json"], 1900, expect_json=True)
    integrity(root)
    doctor = invoke(root, [*run, "doctor", "--json"], 300, expect_json=True)
    if doctor.get("installation_ok") is not True or doctor.get("activation_prerequisites_ready") is not True:
        raise Error("SYSTEM nie spełnia warunków aktywacji. Sprawdź run.py doctor --json.")
    log("Instalacja zweryfikowana. " + ("Runtime gotowy." if doctor.get("live_runtime_ready") is True
                                      else "Nie potwierdzono aktywnego runtime."))
    return root


def main() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from latka_jazn.version import PACKAGE_VERSION

    window = tk.Tk()
    window.title("Jaźń  •  Instalator")
    window.geometry("760x645")
    window.minsize(630, 545)
    box = ttk.Frame(window, padding=18)
    box.pack(fill="both", expand=True)
    box.columnconfigure(1, weight=1)
    box.rowconfigure(10, weight=1)
    ttk.Label(box, text="Jaźń   /   Serce Systemu", font=("Segoe UI", 17, "bold")).grid(
        row=0, columnspan=3, sticky="w")
    ttk.Label(box, text=f"{PACKAGE_VERSION}    •    Python {sys.version.split()[0]}").grid(
        row=1, columnspan=3, sticky="w", pady=(0, 10))
    mode = tk.StringVar(value="Instalacja")
    ttk.Label(box, text="Tryb").grid(row=2, column=0, sticky="w")
    ttk.Combobox(box, textvariable=mode, state="readonly",
                 values=("Instalacja", "Naprawa", "Aktualizacja", "Test")).grid(
                     row=2, column=1, sticky="ew")

    fields: dict[int, list[ttk.Widget]] = {}
    def field(row: int, title: str, folder: bool = True) -> tk.StringVar:
        value = tk.StringVar()
        ttk.Label(box, text=title).grid(row=row, column=0, sticky="w", padx=(0, 12))
        entry = ttk.Entry(box, textvariable=value)
        entry.grid(row=row, column=1, sticky="ew", pady=5)
        fields[row] = [entry]
        def browse() -> None:
            selection = filedialog.askdirectory(mustexist=True)
            if selection:
                value.set(selection)
        if folder:
            button = ttk.Button(box, text="Wybierz…", command=browse)
            button.grid(row=row, column=2, padx=4)
            fields[row].append(button)
        return value

    previous = field(3, "Poprzedni SYSTEM")
    bundle = field(4, "Biblioteki offline")
    memory = field(5, "Paczka MEMORY (folder)")
    model = tk.StringVar()
    models = ttk.Combobox(box, textvariable=model)
    ttk.Label(box, text="Model Ollamy z tagiem").grid(row=6, column=0, sticky="w")
    models.grid(row=6, column=1, sticky="ew")
    def inventory() -> None:
        from tools.jazn_run_studio.probes import ollama
        try:
            names = ollama()["models"]
        except (OSError, ValueError, RuntimeError):
            messagebox.showwarning("Ollama", "Lokalny serwer nie odpowiada lub zwrócił błędną listę.")
            return
        models.configure(values=names)
        append(f"Lokalne modele: {len(names)}. Wybierz model z listy albo pozostaw pole puste.")
    ttk.Button(box, text="Wykryj", command=inventory).grid(row=6, column=2, padx=4)
    options = ttk.Frame(box)
    options.grid(row=7, columnspan=3, sticky="ew", pady=5)
    ttk.Label(options, text="Core + JSS").pack(side="left")
    flags = {}
    for key, title in (("test-evidence", "TPA"), ("mcp-http", "MCP"), ("polish-nlp", "Polski NLP")):
        flag = tk.BooleanVar(value=key == "test-evidence")
        flags[key] = flag
        ttk.Checkbutton(options, variable=flag, text=title).pack(side="left", padx=10)
    online = tk.BooleanVar()
    consent = ttk.Checkbutton(box, variable=online, text="Zezwalam na pobieranie bibliotek oraz wybranej Ollamy i modelu")
    consent.grid(row=8, columnspan=3, sticky="w")
    def adapt(*_args: str) -> None:
        testing = mode.get() == "Test"
        consent.configure(state="disabled" if testing else "normal")
        if testing and online.get():
            online.set(False)
        for row, value, enabled in ((3, previous, mode.get() in ("Naprawa", "Aktualizacja")),
                                    (4, bundle, not testing and not online.get()),
                                    (5, memory, not testing)):
            for widget in fields[row]:
                widget.configure(state="normal" if enabled else "disabled")
            if not enabled:
                value.set("")
    mode.trace_add("write", adapt)
    online.trace_add("write", adapt)
    adapt()
    ttk.Label(box, wraplength=590, text=(
        "Naprawę uruchom z czystej kopii tej samej wersji, aktualizację z nowszej. "
        "Wskaż poprzedni SYSTEM tylko w tych trybach. Puste pola MEMORY i modelu pomijają te kroki."
    )).grid(row=9, columnspan=3, sticky="w", pady=8)
    progress = ttk.Progressbar(box, mode="indeterminate")
    progress.grid(row=10, columnspan=3, sticky="new")
    output = tk.Text(box, height=8, wrap="word", bg="#102436", fg="#e1f4ef",
                     padx=10, pady=10, state="disabled")
    output.grid(row=10, columnspan=3, sticky="nsew", pady=(22, 0))
    actions = ttk.Frame(box)
    actions.grid(row=11, columnspan=3, sticky="ew", pady=(12, 0))
    events: queue.Queue[tuple[str, str]] = queue.Queue()
    ready: Path | None = None
    busy = False

    def append(line: str) -> None:
        output.configure(state="normal")
        output.insert("end", line + "\n")
        output.see("end")
        output.configure(state="disabled")

    def worker(plan: Plan) -> None:
        try:
            result = perform(plan, lambda s: events.put(("log", s)))
        except Exception as exc:
            message = str(exc) if isinstance(exc, Error) else setup.dependency_reason(str(exc))
            events.put(("error", f"{type(exc).__name__}: {message}"))
        else:
            events.put(("done", str(result)))

    def poll() -> None:
        nonlocal busy, ready
        while not events.empty():
            kind, line = events.get_nowait()
            append(line)
            if kind != "log":
                progress.stop()
                busy = False
                start.configure(state="normal")
                if kind == "done":
                    ready = Path(line)
                    launch.configure(state="normal")
                else:
                    messagebox.showerror("Operacja przerwana", line)
                return
        window.after(100, poll)

    def begin() -> None:
        nonlocal busy, ready
        if busy:
            return
        plan = Plan(mode.get(), previous.get().strip(), bundle.get().strip(), online.get(),
                    ("run-studio", *(k for k, v in flags.items() if v.get())),
                    model.get().strip(), memory.get().strip())
        try:
            plan.validate(setup.ROOT)
        except (ValueError, KeyError, OSError, Error) as exc:
            messagebox.showerror("Sprawdź dane", str(exc))
            return
        details = [plan.mode, str(setup.ROOT), "Core, " + ", ".join(plan.profiles)]
        if plan.previous:
            details.append("Nowy katalog obok " + plan.previous + ". Zachowaj starą instalację i jej ustawienia.")
        if plan.mode != "Test":
            details.append("Pobieranie online" if plan.online else "Offline: " + (plan.bundle or "magazyn lokalny"))
            if plan.memory:
                details.append("Dołącz prywatną pamięć z " + plan.memory)
            if plan.model:
                details.append("Sprawdź model i zapisz ustawienia JSS: " + plan.model)
                if plan.online:
                    details.append("Pobierz model. Samodzielny instalator może zainstalować Ollamę przez WinGet.")
        elif plan.model:
            details.append("Lokalna próba generacji: " + plan.model)
        if not messagebox.askyesno("Potwierdź operację", "\n\n".join(details), default="no"):
            return
        busy, ready = True, None
        progress.start(20)
        start.configure(state="disabled")
        launch.configure(state="disabled")
        threading.Thread(target=worker, args=(plan,), daemon=False).start()
        window.after(100, poll)

    def inspect_source() -> None:
        if busy:
            return
        target = setup._target()
        append("Python: " + target["base_executable"])
        append("Zgodna platforma: " + ("tak" if target["release_wheelhouse_target_supported"] else "nie"))
        for key in ("pip", "ensurepip", "tkinter"):
            append(key + (": dostępny" if target[key + "_available"] else ": brak modułu"))
        folder = setup.ROOT / ".venv"
        if folder.is_symlink() or folder.is_junction():
            append("Przekierowane .venv. Przerwij instalację.")
        elif not folder.exists():
            append("Brak .venv w źródle. To oczekiwany stan czystej kopii.")
        elif not setup._project_markers_valid(setup.ROOT):
            append("Niepotwierdzone .venv. Zachowaj katalog i użyj naprawy z czystego wydania.")
        else:
            append("Zgodne znaczniki .venv. Tryb Test sprawdzi środowisko i SYSTEM.")

    def open_jss() -> None:
        if ready is not None:
            subprocess.Popen([str(setup._venv_python(ready)), "-X", "utf8", "run_studio.py"],
                             cwd=ready, env=dict(os.environ, JAZN_ROOT=str(ready)))

    def close() -> None:
        if busy:
            messagebox.showinfo("Instalacja w toku", "Poczekaj na zakończenie bieżącego kroku i weryfikację.")
        else:
            window.destroy()

    ttk.Button(actions, text="Sprawdź źródło", command=inspect_source).pack(side="left")
    start = ttk.Button(actions, text="Przejrzyj i wykonaj…", command=begin)
    start.pack(side="right")
    launch = ttk.Button(actions, text="Uruchom JSS", command=open_jss, state="disabled")
    launch.pack(side="right", padx=8)
    append("Źródło: " + str(setup.ROOT))
    append(f"Wolne miejsce na dysku SYSTEM: {shutil.disk_usage(setup.ROOT).free / 2**30:.1f} GiB")
    append("TPA — testy i raporty. MCP — transport. Polski NLP — analiza języka, duże pobieranie.")
    append("Po alercie antywirusa przerwij pracę. Nie przywracaj zablokowanych plików.")
    window.protocol("WM_DELETE_WINDOW", close)
    window.mainloop()


if __name__ == "__main__":
    main()
