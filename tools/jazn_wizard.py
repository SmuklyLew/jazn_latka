"""Desktop setup view. Tk runs on its owner thread, installation runs in a worker."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import re
import os
import queue
import shutil
import subprocess
import sys
import threading
import platform
import time
from tools import jazn_maintenance as maintenance
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from latka_jazn.version import PACKAGE_VERSION
from tools import jazn_installer as engine
from tools import jazn_installation as layout
from tools import jazn_setup as setup

NAVY, BLUE, CYAN = "#151E29", "#164E86", "#70CADC"
INK, MUTED, PAPER = "#14283D", "#475D72", "#F5F8FC"
OPTIONS = {"test-evidence": "Testy i raporty", "mcp-http": "Integracja MCP",
           "polish-nlp": "Analiza języka polskiego"}
MODES = {engine.IN_PLACE: "Sprawdź i uzupełnij Jaźń w tym folderze",
         "Instalacja": "Utwórz osobną kopię programu", "Wznów": "Wznów pracę lub dodaj składniki",
         maintenance.REPAIR: "Napraw pliki zarejestrowanej kopii",
         "Naprawa": "Odtwórz tę samą wersję w nowym folderze", "Aktualizacja": "Aktualizuj w osobnym folderze",
         "Test": "Sprawdź instalację", "Odinstaluj": "Odinstaluj zarejestrowaną kopię"}
TITLES = {"start": "Witaj w świecie Jaźni", "host": "Twój komputer", "folder": "Miejsce instalacji",
          "options": "Składniki", "model": "Model lokalny", "memory": "Pamięć",
          "review": "Podsumowanie", "progress": "Przebieg", "done": "Wynik"}


def route(mode: str, custom: bool) -> list[str]:
    pages = ["start"]
    if mode not in ("Odinstaluj", maintenance.REPAIR):
        pages += ["host"]
    pages += ["folder"]
    if mode not in ("Test", "Odinstaluj", maintenance.REPAIR):
        if custom:
            pages += ["options"]
        pages += ["model", "memory"]
    return pages + ["review", "progress", "done"]


def desktop_ollama() -> Path | None:
    """Only offer the installed Windows desktop app. JSS owns its services."""
    if sys.platform != "win32" or "--from-jss" in sys.argv:
        return None
    from latka_jazn.core.ollama_endpoint import DEFAULT_OLLAMA_BASE, ollama_api_base
    if ollama_api_base() != DEFAULT_OLLAMA_BASE:
        return None
    app = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama app.exe"
    if app.is_absolute() and app.is_file() and app.resolve() == app and not app.is_relative_to(setup.ROOT):
        return app
    return None


def local_models(start: bool = False, api_base: str | None = None) -> tuple[str, str]:
    from tools.jazn_run_studio.probes import ollama
    import time
    try:
        names = (ollama(api_base=api_base) if api_base else ollama())["models"]
    except OSError as exc:
        # Never launch a second server because of a timeout or malformed response.
        if not isinstance(getattr(exc, "reason", exc), ConnectionRefusedError):
            return "offline", "Brak odpowiedzi Ollamy. Sprawdź połączenie i spróbuj ponownie."
        app = desktop_ollama() if api_base in (None, "http://127.0.0.1:11434") else None
        if not app:
            return "offline", "API Ollamy jest niedostępne. Sprawdź aplikację lub Usługi JSS."
        if not start:
            return "offer", "Ollama jest zainstalowana, ale nie odpowiada."
        subprocess.Popen([str(app)], cwd=app.parent)
        for _ in range(20):
            time.sleep(1)
            try:
                names = (ollama(api_base=api_base) if api_base else ollama())["models"]
                break
            except OSError:
                continue
        else:
            return "offline", "Ollama jeszcze nie odpowiada. Ponów wykrywanie."
    return "models", "\n".join(n for n in names if "\n" not in n and "cloud" not in n.lower())


class Wizard:
    def __init__(self) -> None:
        w = self.window = tk.Tk()
        w.title("Jaźń   ·   Instalator")
        w.configure(bg=PAPER)
        w.geometry(f"{min(948, w.winfo_screenwidth()-32)}x{min(664, w.winfo_screenheight()-90)}")
        w.minsize(660, 460)
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.family = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure(".", font=(self.family, 10), background=PAPER, foreground=INK)
        style.configure("TButton", padding=(12, 8), background="#E1EBF5", borderwidth=0)
        style.configure("Go.TButton", background=BLUE, foreground="white", padding=(20, 9))
        style.map("Go.TButton", background=[("disabled", "#64798F"), ("active", "#1164A6")])
        style.configure("TRadiobutton", padding=(3, 5))
        style.configure("TCheckbutton", padding=(3, 6))
        style.configure("TEntry", padding=6)
        style.configure("TCombobox", padding=5)
        style.configure("TProgressbar", background=BLUE, troughcolor="#D9E5F0")
        self.base = layout.suggested_folder()
        self.preserve = engine.configured_root(setup.ROOT)
        self.mode = tk.StringVar(w, "Test" if "--from-jss" in sys.argv else engine.IN_PLACE)
        self.custom = tk.BooleanVar(w)
        self.online = tk.BooleanVar(w, True)
        self.destination = tk.StringVar(w)
        self.previous = tk.StringVar(w)
        self.bundle = tk.StringVar(w)
        self.model = tk.StringVar(w)
        from latka_jazn.core.ollama_endpoint import configured_ollama_port
        self.ollama_host = tk.StringVar(w, "127.0.0.1")
        self.ollama_port = tk.StringVar(w, str(configured_ollama_port() or 11434))
        self.ollama_auto = tk.BooleanVar(w, True)
        local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
        self.ollama_exe = tk.StringVar(w, str(local) if local.is_absolute() and local.is_file()
                                       else shutil.which("ollama") or "")
        self.ollama_models = tk.StringVar(w, os.environ.get("OLLAMA_MODELS", ""))
        self.memory = tk.StringVar(w)
        self.daemon_port = tk.StringVar(w, "38787")
        self.mcp_port = tk.StringVar(w, "38788")
        self.memory_root = tk.StringVar(w)
        self.bundle_root = tk.StringVar(w)
        self.memory_choice = tk.StringVar(w)
        self.test_generation = tk.BooleanVar(w)
        self.attach = tk.BooleanVar(w)
        self.create_memory = tk.BooleanVar(w)
        self.suggested_for = ""
        self.new_folder = tk.StringVar(w, value=str(Path.home() / "Jazn-MEMORY"))
        self.flags = {k: tk.BooleanVar(w) for k in OPTIONS}
        self.archive_env = tk.BooleanVar(w)
        self.migrate = tk.BooleanVar(w)
        self.partial = False
        self.last_target = ""
        self.repair_files: tuple[str, ...] = ()
        self.started_at = 0.0
        self.last_mode = ""
        self.page = "start"
        self.busy = False
        self.plan: engine.Plan | None = None
        self.completed = False
        self.result: Path | None = None
        self.error = ""
        self.logs: list[str] = []
        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.models: list[str] = []
        self.scanning = False
        self.side = tk.Frame(w, bg=NAVY, width=194)
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        footer = tk.Frame(w, bg="white", padx=18, pady=14)
        footer.pack(side="bottom", fill="x")
        self.cancel = ttk.Button(footer, text="Anuluj", command=self.close)
        self.cancel.pack(side="left")
        self.next = ttk.Button(footer, style="Go.TButton", command=self.advance)
        self.next.pack(side="right")
        self.back = ttk.Button(footer, text="Wstecz", command=self.previous_page)
        self.back.pack(side="right", padx=10)
        self.scroll = tk.Canvas(w, background=PAPER, highlightthickness=0)
        bar = ttk.Scrollbar(w, command=self.scroll.yview)
        bar.pack(side="right", fill="y")
        self.scroll.pack(fill="both", expand=True)
        self.scroll.configure(yscrollcommand=bar.set)
        self.body = tk.Frame(self.scroll, bg=PAPER, padx=28, pady=24)
        self.host = self.scroll.create_window(0, 0, window=self.body, anchor="nw")
        self.scroll.bind("<Configure>", self.resize)
        self.body.bind("<Configure>", lambda _: self.scroll.configure(scrollregion=self.scroll.bbox("all")))
        w.bind("<MouseWheel>", lambda e: self.scroll.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        w.bind("<Escape>", lambda _: self.close())
        self.render()

    def resize(self, event: tk.Event) -> None:
        self.scroll.itemconfigure(self.host, width=event.width)
        for child in self.body.winfo_children():
            if isinstance(child, tk.Label):
                child.configure(wraplength=max(240, event.width - 64))

    def text(self, value: str, *, size: int = 11, bold: bool = False, color: str = MUTED) -> tk.Label:
        label = tk.Label(self.body, text=value, bg=PAPER, fg=color, justify="left", anchor="w",
                         wraplength=max(260, self.scroll.winfo_width()-64),
                         font=(self.family, size, "bold" if bold else "normal"))
        label.pack(fill="x", pady=(2, 8))
        return label

    def heading(self, value: str) -> None:
        self.text(value, bold=True, color=INK)

    def radio(self, name: str, variable: tk.Variable, value: str | bool) -> None:
        ttk.Radiobutton(self.body, text=name, variable=variable, value=value,
                        command=self.render).pack(anchor="w")

    def field(self, value: tk.StringVar, *, new: bool = False) -> None:
        def choose() -> None:
            folder = filedialog.askdirectory(parent=self.window, mustexist=True,
                                              title="Wybierz folder nadrzędny" if new else "Wybierz folder")
            if folder:
                value.set(str(Path(folder) / "Jazn" if new else Path(folder)))
        row = ttk.Frame(self.body)
        row.pack(fill="x", pady=(0, 10))
        ttk.Button(row, text="Wybierz…", command=choose).pack(side="right", padx=(6, 0))
        ttk.Entry(row, textvariable=value).pack(fill="x", expand=True)

    def render(self) -> None:
        for parent in (self.side, self.body):
            for child in parent.winfo_children():
                child.destroy()
        self.scroll.yview_moveto(0)
        self.pages = route(self.mode.get(), self.custom.get())
        if (self.mode.get() == engine.IN_PLACE and self.preserve) or (self.mode.get() == "Wznów" and not self.partial):
            self.pages = [p for p in self.pages if p not in ("model", "memory")]
        i = self.pages.index(self.page)
        def nav(value: str, color: str, size: int = 10) -> None:
            tk.Label(self.side, text=value, anchor="w", bg=NAVY, fg=color, padx=18,
                     font=(self.family, size, "bold" if color == CYAN else "normal")).pack(fill="x", pady=6)
        nav("Jaźń", "white", 23)
        nav("SERCE SYSTEMU", CYAN, 9)
        ttk.Separator(self.side).pack(fill="x", padx=18, pady=14)
        for n, page in enumerate(self.pages):
            title = {"start": "Początek", "folder": "Folder"}.get(page, TITLES[page])
            nav(f"{n+1:02}   {title}", CYAN if n == i else "#C1D1E2", 9)
        self.text(f"KROK {i+1} Z {len(self.pages)}     /     {MODES[self.mode.get()].upper()}",
                  size=9, bold=True, color=BLUE)
        title = "Bieżąca instalacja" if self.page == "folder" and self.mode.get() == engine.IN_PLACE else TITLES[self.page]
        self.text(title, size=20, bold=True, color=INK)
        self.back.configure(text="Wstecz")
        self.back.state(["disabled"] if i == 0 or self.busy else ["!disabled"])
        self.next.configure(text="Dalej")
        self.next.state(["disabled"] if self.busy else ["!disabled"])
        self.cancel.configure(text="Zamknij" if self.page == "done" else "Anuluj")
        self.cancel.state(["disabled"] if self.busy else ["!disabled"])
        getattr(self, "show_" + self.page)()

    def show_start(self) -> None:
        self.text("Bieżący folder Jaźni · " + str(setup.ROOT))
        env = setup.ROOT / ".venv"
        state = ("znaczniki zgodne" if setup._project_markers_valid(setup.ROOT) else
                 "wymaga diagnostyki" if env.exists() else "brak")
        self.text(f"Python {platform.python_version()}  •  .venv: {state}  •  "
                  + ("wykryto ustawienia" if self.preserve else "pierwsza konfiguracja"), color=BLUE)
        if not env.exists():
            self.text("Pierwsze przygotowanie · wybierz Sprawdź i uzupełnij, aby utworzyć .venv.")
        elif not setup._project_markers_valid(setup.ROOT):
            self.text("Nie potwierdzono pochodzenia .venv. Zachowaj folder i sprawdź instalację.", color="#864608")
        else:
            self.text("Środowisko rozpoznane. Wybierz Sprawdź instalację, aby zweryfikować zależności.")
        if (setup.ROOT / "workspace_runtime/JAZN_ACTIVE_RUNTIME.json").exists():
            self.text("Wykryto znacznik runtime. Sprawdź stan usług w JSS przed konserwacją.", color="#864608")
        if (self.base / maintenance.JOURNAL).is_file():
            self.text("Przerwane kopiowanie · wybierz Wznów i wskaż " + str(self.base), color=BLUE)
        if (self.base / layout.RECEIPT).is_file():
            self.text("Wykryto wcześniejszą instalację · " + str(self.base), color=BLUE)
        for mode, desc in MODES.items():
            self.radio(desc, self.mode, mode)
        self.text("Wydanie testowe  •  " + PACKAGE_VERSION, size=9)
        self.text("Jeśli program ochronny zgłosił zagrożenie, zakończ pracę i pozostaw plik w kwarantannie.",
                  size=10, color="#864608")

    def show_host(self) -> None:
        for name, value in layout.computer():
            self.text(f"{name}   ·   {value}", color=INK)
        target = setup._target()
        self.text(str(target["base_executable"]), size=9)
        if not target["release_wheelhouse_target_supported"]:
            self.heading("Wymagany CPython 3.12–3.14 i zgodny system x64.")
            self.next.state(["disabled"])
        if self.mode.get() != "Test":
            if not target["ensurepip_available"] or not target["pip_available"]:
                self.text("Brak pip lub ensurepip. Sprawdź instalację Pythona.", color="#9B321B")
                self.next.state(["disabled"])
            self.heading("Konfiguracja")
            self.radio("Zalecana — Jaźń i panel sterowania JSS", self.custom, False)
            self.radio("Niestandardowa — dodatki lub biblioteki offline", self.custom, True)
            self.text("Wariant zalecany pobierze biblioteki po Twoim potwierdzeniu. Model i pamięć wybierzesz osobno.")

    def clear_memory(self) -> None:
        self.memory_choice.set("")
        self.test_generation.set(False)
        self.attach.set(False)
        self.create_memory.set(False)
        self.memory_root.set("")
        self.memory.set("")
        self.bundle_root.set("")
        self.new_folder.set(str(Path.home() / "Jazn-MEMORY"))
        self.suggested_for = ""

    def show_folder(self) -> None:
        mode = self.mode.get()
        existing = mode in ("Test", "Odinstaluj", "Wznów", maintenance.REPAIR)
        if self.last_mode != mode:
            self.last_mode = mode
            self.clear_memory()
            self.archive_env.set(False)
            self.migrate.set(False)
            self.partial = False
            self.last_target = ""
            self.model.set("")
            self.repair_files = ()
            self.previous.set("")
            if mode in ("Naprawa", "Aktualizacja") and (self.base / engine.MANIFEST).is_file():
                self.previous.set(str(self.base))
            default = self.base
            if mode in (engine.IN_PLACE, "Test") or (mode == "Wznów" and not (self.base / maintenance.JOURNAL).is_file()
                                                       and not (self.base / layout.RECEIPT).is_file()):
                default = setup.ROOT
            elif not existing and default.exists():
                default = self.base.with_name("Jazn-" + ".".join(PACKAGE_VERSION.split(".")[-2:]))
                number = 2
                while default.exists():
                    default = self.base.with_name(f"Jazn-{number}")
                    number += 1
            self.destination.set(str(default))
        if mode in ("Naprawa", "Aktualizacja"):
            self.heading("Poprzednia instalacja")
            self.field(self.previous)
            self.text("Poprzedni folder pozostanie bez zmian. Zweryfikowaną pamięć zewnętrzną zaproponujemy w kroku Pamięć.")
            if mode == "Aktualizacja":
                ttk.Checkbutton(self.body, text="Przenieś wygląd JSS i częstotliwość monitorowania",
                                variable=self.migrate).pack(anchor="w")
                self.text("Model i porty wybierzesz osobno. Nie przenosimy interpreterów, tuneli ani sekretów.", size=10)
        if mode == engine.IN_PLACE:
            self.heading("Bieżący folder programu")
            self.text(str(setup.ROOT), color=BLUE)
            self.text("Sprawdzimy SYSTEM i środowisko .venv. Uzupełnimy brakujące profile bez kopiowania programu.")
            if self.preserve:
                self.text("Zachowamy ustawienia, porty, model i pamięć. Zmienisz je w JSS.")
                return
        else:
            self.heading("Folder programu" if existing else "Nowy folder programu")
            self.field(self.destination, new=not existing)
        if not existing:
            if mode != engine.IN_PLACE:
                self.text("Wybierz katalog nadrzędny lub wpisz pełną ścieżkę nowego folderu. Instalator niczego nie nadpisze.")
            disk = self.text("", color=BLUE)
            def refresh() -> None:
                try:
                    free = shutil.disk_usage(setup.ROOT if mode == engine.IN_PLACE else Path(self.destination.get()).parent).free
                    disk.configure(text=f"Dostępne miejsce na dysku docelowym   ·   {free / 2**30:.1f} GiB")
                except (OSError, ValueError):
                    disk.configure(text="Nie udało się odczytać wolnego miejsca.")
            refresh()
            ttk.Button(self.body, text="Sprawdź miejsce", command=refresh).pack(anchor="w")
            self.heading("Porty lokalne   •   127.0.0.1")
            for title, var in (("Jaźń", self.daemon_port), ("MCP (opcjonalne)", self.mcp_port)):
                row = ttk.Frame(self.body)
                row.pack(anchor="w", pady=2)
                ttk.Label(row, text=title, width=22).pack(side="left")
                ttk.Entry(row, textvariable=var, width=10).pack(side="left")
            self.text("Sprawdzimy dostępność obu portów. Adres Ollamy pozostaje bez zmian.")
        else:
            if mode in ("Test", "Wznów"):
                self.text("Wskaż bieżący folder lub kopię z tego wydania. Wznów rozpoznaje też przerwane kopiowanie.")
                if mode == "Wznów":
                    self.text("Przy przerwanej kopii wybierz ponownie składniki, model i pamięć. Domyślne porty to 38787 i 38788.")
            else:
                self.text("Wybierz osobną kopię z tego wydania. Bieżące źródło pozostanie bez zmian.")
            if mode == "Odinstaluj":
                ttk.Checkbutton(self.body, text="Przenieś również zarządzane .venv do archiwum obok kopii",
                                variable=self.archive_env).pack(anchor="w")
                self.text("Zachowamy MEMORY, ustawienia, logi i modele. Archiwum nie zwalnia miejsca na dysku.")
            if mode == maintenance.REPAIR:
                self.text("Porównamy pliki z manifestem i pokażemy listę przed zmianą. Zmienione pliki zachowamy w kopii.")

    def show_options(self) -> None:
        self.heading("Jaźń i JSS są zawsze instalowane")
        for key, name in OPTIONS.items():
            ttk.Checkbutton(self.body, text=name, variable=self.flags[key]).pack(anchor="w")
        self.text("MCP wymaga osobnego uwierzytelnienia. Analiza języka może wymagać dużego pobrania.")
        self.heading("Źródło bibliotek")
        self.radio("Pobierz z internetu", self.online, True)
        self.radio("Użyj zweryfikowanego zestawu offline", self.online, False)
        if not self.online.get():
            self.field(self.bundle)

    def show_model(self) -> None:
        self.text("Możesz używać panelu JSS bez modelu. Do rozmowy lokalnej wybierz model Ollamy lub skonfiguruj go później.")
        if not shutil.which("ollama") and not (Path(os.environ.get("LOCALAPPDATA", "")) /
                                               "Programs/Ollama/ollama.exe").is_file():
            self.text("Nie wykryto programu Ollama w typowych lokalizacjach.", size=10, color=BLUE)
        if self.mode.get() != "Wznów" or self.partial:
            self.heading("Program Ollama")
            row = ttk.Frame(self.body)
            row.pack(fill="x")
            def pick_exe() -> None:
                selected = filedialog.askopenfilename(parent=self.window, title="Wybierz program Ollama")
                if selected:
                    self.ollama_exe.set(str(Path(selected)))
            ttk.Button(row, text="Wybierz…", command=pick_exe).pack(side="right")
            ttk.Entry(row, textvariable=self.ollama_exe).pack(fill="x")
            self.heading("Folder modeli dla usługi uruchamianej przez JSS")
            self.field(self.ollama_models)
            self.text("Wybierz folder z blobs i manifests. Istniejący serwer zachowuje własne ustawienia.")
            self.heading("Adres lokalny i port Ollamy")
            address = ttk.Frame(self.body)
            address.pack(fill="x")
            ttk.Combobox(address, textvariable=self.ollama_host, values=("127.0.0.1", "localhost"),
                         state="readonly", width=16).pack(side="left")
            ttk.Entry(address, textvariable=self.ollama_port, width=9).pack(side="left", padx=8)
            ttk.Checkbutton(self.body, text="Automatycznie wykrywaj modele", variable=self.ollama_auto).pack(anchor="w")
        self.heading("Nazwa modelu z wersją")
        self.combo = ttk.Combobox(self.body, textvariable=self.model, values=self.models)
        self.combo.pack(fill="x", pady=6)
        self.detect = ttk.Button(self.body, text="Wykryj modele lokalne", command=self.inventory)
        self.detect.pack(anchor="w", pady=8)
        self.hint = self.text("Przykład nazwy: qwen3:4b. Wybierz model albo potwierdź konfigurację później.")
        if self.network():
            self.text("Po potwierdzeniu instalator może pobrać Ollamę i model. Sprawdzi dostępność modelu w API.")
        else:
            self.text("W trybie offline wybierz model dostępny na tym komputerze.")

        ttk.Checkbutton(self.body, text="Wykonaj też próbę generacji (opcjonalna, może potrwać kilka minut)",
                            variable=self.test_generation).pack(anchor="w")
        if self.ollama_auto.get():
            self.inventory()

    def inventory(self, start: bool = False) -> None:
        self.detect.state(["disabled"])
        self.hint.configure(text="Uruchamiam Ollamę…" if start else "Sprawdzam lokalną Ollamę…")
        if self.scanning:
            return
        from latka_jazn.core.ollama_endpoint import ollama_api_base
        try:
            base = ollama_api_base("http://127.0.0.1:" + self.ollama_port.get().strip())
        except ValueError:
            self.detect.state(["!disabled"])
            self.hint.configure(text="Podaj port od 1024 do 65535.")
            return
        self.scanning = True
        events = self.events

        def query() -> None:
            try:
                event = local_models(start, base)
            except Exception as exc:
                event = ("offline", f"Nie udało się odczytać listy modeli ({type(exc).__name__}).")
            events.put(event)
        threading.Thread(target=query, daemon=True).start()

    def launch_ollama(self) -> None:
        if messagebox.askyesno("Ollama", "Uruchomić aplikację Ollama i odświeżyć modele? "
                               "Aplikacja może pozostać aktywna po zamknięciu kreatora.",
                               parent=self.window, default="no"):
            self.inventory(True)

    def show_memory(self) -> None:
        target = setup.ROOT if self.mode.get() == engine.IN_PLACE else Path(self.destination.get().strip())
        default = target / "memory"
        previous = self.previous.get().strip()
        if os.environ.get("JAZN_MEMORY_ROOT") or os.environ.get("JAZN_RUNTIME_WORKSPACE_DIR"):
            self.attach.set(False)
            self.create_memory.set(False)
            self.memory_root.set("")
            self.memory_choice.set("keep")
            self.heading("Pamięcią lub katalogiem roboczym steruje środowisko uruchomienia")
            self.text("Zachowamy ustawienia. Aby zmienić pamięć, sprawdź JAZN_MEMORY_ROOT i "
                      "JAZN_RUNTIME_WORKSPACE_DIR, a następnie otwórz instalator ponownie.")
            return
        if not self.memory_choice.get() or self.memory_choice.get() == "keep":
            self.new_folder.set(str(default))
            self.memory_choice.set("new")
            if previous and self.mode.get() in ("Aktualizacja", "Naprawa"):
                try:
                    self.memory_root.set(engine.previous_profile(Path(previous)))
                except (engine.Error, OSError, ValueError):
                    self.memory_root.set("")
                self.memory_choice.set("existing")
            elif (default / "JAZN_LOCAL_MEMORY.json").is_file():
                self.memory_choice.set("existing")
                self.memory_root.set(str(default))
        for value, label in (("new", "Utwórz nową pamięć"), ("existing", "Użyj istniejącego folderu pamięci"),
                             ("import", "Importuj paczkę MEMORY"), ("off", "Wyłącz pamięć trwałą")):
            self.radio(label, self.memory_choice, value)
        choice = self.memory_choice.get()
        self.attach.set(choice == "import")
        self.create_memory.set(choice == "new")
        if choice == "new":
            self.heading("Nowy lub pusty folder pamięci")
            self.field(self.new_folder)
            self.text("Domyślnie użyjemy folderu memory w Jaźni. Możesz wybrać osobny folder lokalny.")
            self.text("Zachowaj folder pamięci przy zmianie wersji. Jego usunięcie spowoduje utratę danych.")
        elif choice == "existing":
            self.heading("Folder zawierający istniejącą bazę")
            self.field(self.memory_root)
            self.text("Baza pozostanie w tym folderze. Jeśli należy do poprzedniej instalacji, zachowaj jej katalog.")
        elif choice == "import":
            self.heading("Źródło · folder z manifestem i wszystkimi częściami paczki")
            self.field(self.memory)
            self.heading("Cel · opcjonalny pusty folder na dysku programu")
            self.field(self.bundle_root)
            self.text("Domyślny cel · " + str(default))
        else:
            self.text("Wyłączysz prywatną pamięć. Dzienniki techniczne i stan pracy mogą pozostać na dysku.")

    def network(self) -> bool:
        return self.mode.get() not in ("Test", "Odinstaluj") and (not self.custom.get() or self.online.get())

    def build_plan(self) -> engine.Plan:
        mode = self.mode.get()
        install = mode not in ("Test", "Odinstaluj")
        extras = [k for k, v in self.flags.items() if v.get() and self.custom.get() and install]
        path = str(setup.ROOT) if mode == engine.IN_PLACE else self.destination.get().strip()
        if mode == "Wznów" and not self.partial and path:
            return engine.Plan(mode=mode, destination=path, online=self.network(), profiles=("run-studio", *extras),
                               bundle="" if self.network() else self.bundle.get().strip())
        if mode == engine.IN_PLACE and self.preserve:
            return engine.Plan(mode=mode, destination=path, online=self.network(), profiles=("run-studio", *extras),
                               bundle="" if self.network() else self.bundle.get().strip())
        if not path:
            raise engine.Error("Wybierz folder.")
        if mode == maintenance.REPAIR:
            return engine.Plan(mode=mode, destination=path, repair_files=self.repair_files)
        if mode == "Odinstaluj":
            return engine.Plan(mode=mode, destination=path, archive_env=self.archive_env.get())
        if mode == "Test" and Path(path) == setup.ROOT:
            path = ""
        fresh = install and (mode != "Wznów" or self.partial)
        return engine.Plan(mode=mode, migrate_preferences=mode == "Aktualizacja" and self.migrate.get(), previous=self.previous.get().strip() if mode in ("Naprawa", "Aktualizacja") else "",
                           destination=path, online=self.network(), profiles=("run-studio", *extras),
                           bundle=self.bundle.get().strip() if install and not self.network() else "",
                           model=self.model.get().strip() if install else "",
                           daemon_port=self.daemon_port.get().strip() if fresh else "",
                           mcp_port=self.mcp_port.get().strip() if fresh else "",
                           ollama=self.ollama_exe.get().strip() if fresh else "",
                           ollama_host=self.ollama_host.get(),
                           ollama_port=self.ollama_port.get().strip() if fresh else "",
                           ollama_models=self.ollama_models.get().strip() if fresh else "",
                           ollama_auto="1" if self.ollama_auto.get() else "0",
                           test_generation=bool(fresh and self.model.get().strip() and self.test_generation.get()),
                           memory_off=fresh and self.memory_choice.get() == "off",
                           create_memory=bool(fresh and not self.attach.get() and self.create_memory.get()),
                           memory_root=((self.bundle_root if self.attach.get() else self.new_folder if self.create_memory.get()
                                         else self.memory_root).get().strip() if fresh and self.memory_choice.get() != "off" else ""),
                           memory=self.memory.get().strip() if install and self.attach.get() else "")

    def show_review(self) -> None:
        plan = self.build_plan()
        self.heading(MODES[plan.mode])
        self.text(plan.destination or str(setup.ROOT))
        if plan.mode == engine.IN_PLACE:
            self.text("Pliki programu pozostaną na miejscu. Sprawdzimy zależności, JSS i gotowość SYSTEM.")
            if self.preserve:
                self.text("Zachowamy bieżącą konfigurację i MEMORY.")
        if plan.mode == "Wznów" and Path(plan.destination) != setup.ROOT and maintenance.pending(setup.ROOT, Path(plan.destination)):
            self.text("Wznowimy kopiowanie po sprawdzeniu istniejących plików.", color=BLUE)
        if plan.migrate_preferences:
            self.text("Przeniesiemy motyw, kolor akcentu i częstotliwość monitorowania JSS.")
        if plan.previous:
            self.text("Zachowana kopia · " + plan.previous)
        if plan.mode == maintenance.REPAIR:
            self.text(f"Pliki do odtworzenia: {len(plan.repair_files)}. Pamięć i ustawienia pozostaną bez zmian.")
            if len(plan.repair_files) > 15:
                listing = tk.Text(self.body, height=10, wrap="word")
                listing.insert("1.0", "\n".join(plan.repair_files))
                listing.configure(state="disabled")
                listing.pack(fill="x")
            else:
                for name in plan.repair_files:
                    self.text(name, size=9)
            self.next.configure(text="Napraw" if plan.repair_files else "Zweryfikuj")
        elif plan.mode == "Odinstaluj":
            self.text("Usuniemy pliki programu. Zachowamy pamięć, ustawienia, logi i modele.")
            self.text("Środowisko .venv zostanie przeniesione do archiwum." if plan.archive_env
                      else "Środowisko .venv i jego biblioteki pozostaną na miejscu.")
            self.next.configure(text="Odinstaluj")
        elif plan.mode == "Test":
            self.text("Test obejmuje biblioteki, okno JSS i gotowość systemu. Nie pobiera pakietów.")
            self.next.configure(text="Sprawdź")
        else:
            self.text("Jaźń, JSS" + "".join(", " + OPTIONS[k] for k in plan.profiles if k in OPTIONS))
            self.text("Biblioteki · " + ("pobieranie z internetu" if plan.online else plan.bundle))
            self.text("Model · " + (plan.model or "bez wyboru • dotychczasowe ustawienia pozostają bez zmian"))
            if plan.ollama_port:
                self.text("Ollama · " + plan.ollama_host + ":" + plan.ollama_port + " • " + (plan.ollama_models or "folder domyślny"))
            if plan.model:
                self.text("Próba generacji · " + ("tak" if plan.test_generation else "pominięta"))
            self.text("Pamięć · " + ("wyłączona" if plan.memory_off else "nowa baza lokalna" if plan.create_memory else plan.memory or ("istniejący folder" if plan.memory_root else "bez zmian")))
            if plan.memory_root:
                self.text("Folder MEMORY · " + plan.memory_root)
            if plan.daemon_port:
                self.text(f"Porty lokalne · Jaźń {plan.daemon_port}   /   MCP {plan.mcp_port}")
            if plan.model and plan.online:
                self.text("Zgoda obejmuje instalację Ollamy i pobranie modelu, jeśli ich brakuje.")
            self.next.configure(text={engine.IN_PLACE: "Sprawdź i uzupełnij", "Instalacja": "Zainstaluj", "Naprawa": "Napraw",
                                      "Aktualizacja": "Aktualizuj", "Wznów": "Wznów"}[plan.mode])
        if plan.mode != "Test":
            self.text("Kontynuuj tylko po zamknięciu używanych usług Jaźni. Instalator nie zatrzyma ich automatycznie.", size=10)

    def advance(self) -> None:
        if self.busy or self.next.instate(["disabled"]):
            return
        try:
            if self.page == "done":
                if self.result:
                    self.launch()
                return
            if self.page == "options" and not self.network() and not self.bundle.get().strip():
                raise engine.Error("Wskaż folder bibliotek offline.")
            if self.page == "memory" and self.memory_choice.get() == "existing" and not self.memory_root.get().strip():
                raise engine.Error("Wskaż istniejący folder lub wybierz inny sposób korzystania z pamięci.")
            if self.page == "memory" and self.attach.get() and not self.memory.get().strip():
                raise engine.Error("Wskaż paczkę MEMORY lub wybierz instalację bez dołączania.")
            if self.page in ("folder", "model", "memory", "review"):
                if self.page == "folder":
                    target_key = self.previous.get().strip() + "\n" + self.destination.get().strip()
                    if self.last_target and self.last_target != target_key:
                        self.clear_memory()
                        self.model.set("")
                    self.last_target = target_key
                    folder = Path(self.destination.get().strip())
                    self.partial = (self.mode.get() == "Wznów" and folder != setup.ROOT
                                    and folder.is_absolute() and maintenance.pending(setup.ROOT, folder))
                    if self.mode.get() == "Wznów":
                        self.pages = route(self.mode.get(), self.custom.get())
                        if not self.partial:
                            self.pages = [p for p in self.pages if p not in ("model", "memory")]
                plan = self.build_plan()
                if self.page == "memory" and plan.memory_root and not plan.memory and not plan.create_memory:
                    engine.check_memory_destination(plan, setup.ROOT)
                    if not any(Path(plan.memory_root).iterdir()):
                        choice = messagebox.askyesnocancel(
                            "Pusty folder MEMORY",
                            f"{plan.memory_root} jest pusty. Utworzyć niezależną bazę przy instalacji?\n"
                            "Tak — nowa baza. Nie lub Anuluj — wróć do wyboru.",
                            parent=self.window)
                        if choice is not True:
                            return
                        if choice:
                            self.memory_choice.set("new")
                            self.new_folder.set(plan.memory_root)
                            self.create_memory.set(True)
                            plan = self.build_plan()
                if self.page == "folder" and plan.daemon_port and plan.mode in (engine.IN_PLACE, "Instalacja", "Aktualizacja", "Naprawa"):
                    engine.check_ports(plan.daemon_port, plan.mcp_port)
                if self.page == "folder":
                    plan = replace(plan, model="", memory="", create_memory=False, memory_root="", bundle="")
                elif self.page == "model":
                    if not plan.model:
                        if not messagebox.askyesno(
                            "Brak wybranego modelu",
                            "Nie wybrano modelu do czatu. Możesz skonfigurować go później w JSS.\n"
                            "Kontynuować bez wyboru modelu?", default="no", parent=self.window
                        ):
                            self.combo.focus_set()
                            return
                        self.test_generation.set(False)
                    plan = replace(plan, memory="", create_memory=False, memory_root="")
                plan.validate(setup.ROOT)
                if self.page == "folder" and plan.mode == maintenance.REPAIR:
                    self.repair_files = tuple(maintenance.damaged(setup.ROOT, Path(plan.destination)))
                if self.page == "review":
                    self.begin(plan)
                    return
            self.page = self.pages[self.pages.index(self.page)+1]
            self.render()
        except (engine.Error, OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Sprawdź dane", str(exc), parent=self.window)

    def previous_page(self) -> None:
        if self.busy or self.page == "start":
            return
        if self.page == "done":
            self.preserve = engine.configured_root(setup.ROOT)
            self.model.set("")
            self.clear_memory()
            self.suggested_for = ""
            self.memory.set("")
            self.memory_root.set("")
            self.bundle_root.set("")
            self.daemon_port.set("38787")
            self.mcp_port.set("38788")
            self.bundle.set("")
            self.page = "start"
            self.last_mode = ""
        else:
            self.page = self.pages[self.pages.index(self.page)-1]
        self.render()

    def begin(self, plan: engine.Plan) -> None:
        if not messagebox.askyesno("Potwierdź", MODES[plan.mode] + "\n\n" + (plan.destination or str(setup.ROOT))
                                   + "\n\nCzy wykonać opisane operacje?", default="no", parent=self.window):
            return
        self.plan, self.result, self.error = plan, None, ""
        self.completed = False
        self.logs.clear()
        self.started_at = time.monotonic()
        self.page, self.busy = "progress", True
        self.render()
        def execute() -> None:
            try:
                folder = engine.perform(plan, lambda line: self.events.put(("log", line)))
            except Exception as exc:
                detail = str(exc) if isinstance(exc, engine.Error) else setup.dependency_reason(str(exc))
                self.events.put(("error", detail))
            else:
                self.events.put(("done", str(folder)))
        threading.Thread(target=execute, daemon=False).start()

    def show_progress(self) -> None:
        self.timer = self.text("Czas operacji · 00:00", size=10)
        self.status = self.text("Przygotowanie…", bold=True, color=INK)
        self.stage = self.text("Kontrola źródła", color=BLUE, size=10, bold=True)
        self.progress = ttk.Progressbar(self.body, mode="indeterminate")
        self.progress.pack(fill="x", pady=12)
        self.progress.start(30)
        self.text("Nie zamykaj okna podczas zapisu i weryfikacji.")
        self.details()

    def details(self) -> None:
        box = tk.Text(self.body, height=8, wrap="word", bg=NAVY, fg="#F5F8FC", relief="flat",
                      font=(self.family, 10), padx=10, pady=8, state="disabled")
        self.output = box
        def toggle() -> None:
            if box.winfo_manager():
                box.pack_forget()
                button.configure(text="Pokaż szczegóły")
            else:
                button.configure(text="Ukryj szczegóły")
                box.pack(fill="x", pady=8)
                box.see("end")
        button = ttk.Button(self.body, text="Pokaż szczegóły", command=toggle)
        button.pack(anchor="w")
        for line in self.logs:
            self.append(line)

    def append(self, line: str) -> None:
        self.output.configure(state="normal")
        self.output.insert("end", line + "\n")
        self.output.see("end")
        self.output.configure(state="disabled")

    def poll(self) -> None:
        if self.busy and self.started_at and self.page == "progress":
            elapsed = int(time.monotonic() - self.started_at)
            self.timer.configure(text=f"Czas operacji · {elapsed // 60:02d}:{elapsed % 60:02d}")
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind in ("models", "offline", "offer"):
                self.scanning = False
                self.models = value.splitlines() if kind == "models" else []
                if self.page == "model":
                    self.combo.configure(values=self.models)
                    self.detect.state(["!disabled"])
                    if kind == "offer":
                        self.detect.configure(text="Uruchom Ollamę i wykryj modele", command=self.launch_ollama)
                    else:
                        self.detect.configure(text="Odśwież modele lokalne", command=self.inventory)
                    if kind == "models":
                        value = (f"Dostępne modele: {len(self.models)}. Wybierz z listy."
                                 if self.models else "Ollama działa. Brak lokalnych modeli.")
                    self.hint.configure(text=value + " Możesz też potwierdzić konfigurację później.")
            elif kind == "log":
                self.logs.append(value)
                count = re.fullmatch(r"Kopiuję pliki · ([0-9]+) / ([0-9]+)", value)
                if count:
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=int(count[2]), value=int(count[1]))
                elif str(self.progress["mode"]) == "determinate":
                    self.progress.configure(mode="indeterminate", maximum=100, value=0)
                    self.progress.start(30)
                for prefix, stage in (("Kopiuję", "Pliki programu"), ("Folder programu", "Środowisko"),
                                      ("Weryfikacja profili", "Biblioteki"), ("Test SYSTEM", "Test okna i usług"),
                                      ("Ollama", "Model"), ("MEMORY", "Pamięć"),
                                      ("Końcowa", "Weryfikacja końcowa"), ("Usuwam", "Odinstalowanie")):
                    if value.startswith(prefix):
                        self.stage.configure(text=stage)
                        break
                self.status.configure(text=value)
                self.append(value)
            else:
                self.progress.stop()
                self.busy = False
                if kind == "done":
                    self.result = Path(value)
                    self.completed = True
                else:
                    self.error = value
                    self.logs.append(value)
                self.page = "done"
                self.render()
        self.window.after(100, self.poll)

    def show_done(self) -> None:
        self.back.configure(text="Początek")
        if self.error:
            self.text("Operacja przerwana", bold=True, color="#9B321B")
            self.text(self.error)
            if self.plan and self.plan.destination:
                self.text("Folder: " + self.plan.destination)
            if self.plan and self.plan.destination and (Path(self.plan.destination) / maintenance.JOURNAL).is_file():
                self.text("Nie ukończono kopiowania. Po wyjaśnieniu przyczyny wybierz Wznów i wskaż ten sam folder.")
            self.text("Zachowaj folder do diagnostyki. Po alercie ochrony nie ponawiaj instalacji.")
            self.next.state(["disabled"])
        elif self.plan and self.plan.mode == "Odinstaluj":
            self.heading("Usunięto pliki programu. Dane i biblioteki pozostały na dysku.")
            if self.plan.archive_env:
                self.text("Ścieżka archiwum .venv znajduje się w szczegółach.")
            self.next.state(["disabled"])
        elif self.plan and self.plan.mode == maintenance.REPAIR:
            self.heading("Pliki SYSTEM zweryfikowane.")
            self.text("Liczba odtworzonych plików: " + str(len(self.plan.repair_files)))
            self.text("Użyj opcji Sprawdź instalację, aby przetestować także środowisko i JSS.")
            self.next.state(["disabled"])
        else:
            self.heading("Instalacja przeszła testy.")
            if self.logs and self.logs[-1].startswith("Instalacja zweryfikowana. "):
                self.text(self.logs[-1].split(". ", 1)[1])
            self.text(str(self.result))
            self.text("SYSTEM, środowisko Python i JSS · testy zakończone")
            for line in self.logs:
                if line.startswith(("MEMORY ·", "Model ·", "Generacja ·")):
                    self.text(line, color="#864608" if "nieudany" in line else INK)
            self.text("Możesz otworzyć JSS. Stan usług sprawdzisz w panelu sterowania.")
            self.next.configure(text="Uruchom JSS")
        self.details()

    def launch(self) -> None:
        if not self.result:
            return
        try:
            if not setup._project_markers_valid(self.result):
                raise engine.Error("Brak zgodnych znaczników. Wykonaj ponowny test.")
            env = dict(os.environ, JAZN_ROOT=str(self.result))
            for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "SSLKEYLOGFILE"):
                env.pop(key, None)
            subprocess.Popen([str(setup._venv_python(self.result)), "-E", "-s", "-X", "utf8", "run_studio.py"],
                             cwd=self.result, env=env)
        except (OSError, engine.Error) as exc:
            messagebox.showerror("JSS", str(exc), parent=self.window)
        else:
            self.window.destroy()

    def close(self) -> None:
        if self.busy:
            messagebox.showinfo("Operacja w toku", "Poczekaj na zakończenie bieżącej operacji.", parent=self.window)
        else:
            self.window.destroy()

    def run(self) -> int:
        self.poll()
        self.window.mainloop()
        return 0 if self.completed else (1 if self.error else 2)
