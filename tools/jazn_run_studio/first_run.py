"""Nonblocking first-run wizard; uses existing controller and settings owner."""
from __future__ import annotations

from dataclasses import asdict, replace
from pathlib import Path
import json
import os
import sys
from typing import Callable

from PySide6.QtCore import QProcess, QTimer, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWizard, QWizardPage, QWidget,
)

from .core import Controller, Settings, StudioError

# Installation and dependency management belong to Dependency Studio, not onboarding.


class CheckPage(QWizardPage):
    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setTitle(title)
        self.complete = False

    def isComplete(self) -> bool:
        return self.complete

    def mark(self, value: bool) -> None:
        self.complete = value
        self.completeChanged.emit()


def _provision_result_ok(command: str, result: dict, *, exit_code: int,
                         native_winget: bool) -> bool:
    """Validate the per-command contract; inspection is read-only evidence."""
    if exit_code != 0:
        return False
    if native_winget:
        return True
    if command == "inspect":
        return (
            result.get("schema_version") == "jazn_jss_prerequisites/v1"
            and isinstance(result.get("ready"), bool)
            and isinstance(result.get("python_314_ready"), bool)
            and isinstance(result.get("ollama_api_ready"), bool)
            and isinstance(result.get("models"), list)
        )
    return result.get("ok") is True


class SetupWizard(QWizard):
    def __init__(self, core: Controller, save: Callable[[Settings], None],
                 completed: Callable[[str], None], parent: QWidget | None = None):
        super().__init__(parent)
        self.core, self.save, self.completed = core, save, completed
        self._original_python_setting = core.settings.python
        self._original_mcp_python_setting = core.settings.mcp_python
        # Retain the rollback contract even when the wizard does not install Python.
        self._provisional_python_setting = ""
        self._provisional_mcp_python_setting = ""
        self.setWindowTitle("Jaźń — Serce Systemu / Pierwsze uruchomienie")
        self.resize(780, 590)
        self.setButtonText(QWizard.WizardButton.BackButton, "Wstecz")
        self.setButtonText(QWizard.WizardButton.NextButton, "Dalej")
        self.setButtonText(QWizard.WizardButton.FinishButton, "Zakończ")
        self.setButtonText(QWizard.WizardButton.CancelButton, "Anuluj")
        self.requirements = CheckPage("1 z 2   •   Sprawdź gotowość Studio")
        layout = QVBoxLayout(self.requirements)
        self.stage = QLabel("Kontrola nie została rozpoczęta.")
        self.stage.setWordWrap(True)
        self.stage.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.stage)
        self.setup_action = QPushButton("Otwórz instalator Jaźni…")
        self.setup_action.hide()
        self.setup_action.clicked.connect(self._open_setup)
        layout.addWidget(self.setup_action)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Wymaganie", "Stan", "Wynik", "Naprawa"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        from PySide6.QtWidgets import QHeaderView
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.optional_rows = QCheckBox("Pokaż też usługi opcjonalne i narzędzia testowe")
        self.optional_rows.toggled.connect(lambda _: self._render_setup_rows(self.report.get("rows", [])))
        layout.addWidget(self.optional_rows)
        layout.addWidget(self.table)
        retry = QPushButton("Ponów kontrolę")
        retry.clicked.connect(self.retry)
        layout.addWidget(retry)
        self.addPage(self.requirements)


        self.configuration = QWizardPage()
        self.configuration.setTitle("2 z 2   •   Wybierz model i wygląd")
        config = QVBoxLayout(self.configuration)
        note = QLabel(
            "Możesz zachować obecny model. Po zapisaniu ustawień przejdź do Pulpitu. "
            "Pamięcią zarządza uruchomiona Jaźń. Zapis ustawień nie uruchamia usług."
        )
        note.setWordWrap(True)
        config.addWidget(note)
        self.setting_fields: dict[str, QLineEdit] = {}
        self.theme_choice = QComboBox()
        from .workbench_theme import THEME_CHOICES
        for label, key in THEME_CHOICES:
            self.theme_choice.addItem(label, key)
        self.theme_choice.setCurrentIndex(self.theme_choice.findData(core.settings.theme))
        self.runtime_profile_choice = QComboBox()
        self.runtime_profile_choice.addItem("Bez profilu", "off")
        self.runtime_profile_choice.addItem("Walidowany profil operatora", "operator")
        self.runtime_profile_choice.setCurrentIndex(
            1 if core.settings.runtime_profile == "operator" else 0
        )
        group_fields = (
            ("Lokalne uruchomienie", (
                ("python", "Python dla Jaźni"), ("ollama", "Plik Ollama"),
                ("model", "Nazwa modelu Ollama"),
                ("ollama_host", "Adres lokalny Ollamy"),
                ("ollama_port", "Port Ollamy"),
                ("ollama_models", "Katalog modeli"),
                ("ollama_auto", "Wykrywanie przy starcie (1 = tak, 0 = nie)"),
                ("daemon_url", "Adres daemona (loopback)"),
            )),
            ("Integracja ChatGPT — ustawienia opcjonalne", (
                ("mcp_python", "Python dla MCP"),
                ("mcp_port", "Port lokalnego MCP"),
                ("cloudflared", "Plik cloudflared"),
                ("tunnel_config", "Konfiguracja tunelu"),
                ("tunnel_id", "Nazwa lub UUID tunelu"),
                ("cloudflare_url", "Publiczny HTTPS (tylko do testu)"),
            )),
            ("Bezpieczeństwo i wygląd", (
                ("secrets_file", "Ścieżka do prywatnego pliku sekretów"),
                ("accent", "Akcent (#RRGGBB)"),
                ("service_refresh_seconds", "Odstęp monitorowania usług (1/10/30/60 s)"),
            )),
        )
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(150)
        surface = QWidget()
        surface_layout = QVBoxLayout(surface)
        for title, items in group_fields:
            box = QGroupBox(title)
            form = QFormLayout(box)
            for key, label in items:
                field = QLineEdit(str(getattr(core.settings, key)))
                field.setAccessibleName(label)
                if key in {"secrets_file", "tunnel_config"}:
                    field.setToolTip("Podaj ścieżkę absolutną do istniejącego pliku; nie wprowadzaj tokenu.")
                if key.startswith("ollama_"):
                    field.setReadOnly(True)
                    field.setToolTip("Zmienisz w Ustawieniach → Modele po otwarciu JSS.")
                self.setting_fields[key] = field
                form.addRow(label, field)
            surface_layout.addWidget(box)
        from latka_jazn.dependencies.environment_manager import load_environment_policy
        external_policy = load_environment_policy(core.root)
        if external_policy is not None:
            selected = external_policy["python_executable"]
            self.setting_fields["python"].setText(selected)
            if not self.setting_fields["mcp_python"].text().strip():
                self.setting_fields["mcp_python"].setText(selected)
            note.setText(
                note.text() + " Tryb External: Python jest wybierany przez operatora "
                "w .settings_local/python_environment.json, bez instalacji pakietów przez Jaźń."
            )
        else:
            from latka_jazn.dependencies.private_python import private_python_path
            candidate = private_python_path(core.root)
            if candidate.is_file():
                for key in ("python", "mcp_python"):
                    if not self.setting_fields[key].text().strip():
                        self.setting_fields[key].setText(str(candidate))
        appearance = QGroupBox("Profil i motyw")
        appearance_form = QFormLayout(appearance)
        appearance_form.addRow("Motyw", self.theme_choice)
        appearance_form.addRow("Przyszłe uruchomienia", self.runtime_profile_choice)
        config.addWidget(appearance)
        advanced = QCheckBox("Ustawienia zaawansowane i integracje")
        config.addWidget(advanced)
        scroll.hide()
        advanced.toggled.connect(scroll.setVisible)
        surface_layout.addStretch()
        scroll.setWidget(surface)
        config.addWidget(scroll, 1)
        self.model = self.setting_fields["model"]  # Existing public wizard field.
        self.model.setReadOnly(True)
        self.model.setPlaceholderText("Wybierz model po wykryciu Ollamy")
        self.model_selector = QComboBox()
        self.model_selector.setEditable(False)
        self.model_selector.setAccessibleName("Model Ollama z lokalnej listy zainstalowanych")
        self.model_selector.addItem(self.model.text() or "Bez modelu • możesz wybrać później", self.model.text())
        self.model_selector.currentIndexChanged.connect(self._selected_model)
        model_box = QGroupBox("Zainstalowane modele Ollama")
        model_layout = QVBoxLayout(model_box)
        model_layout.addWidget(self.model_selector)
        model_refresh = QPushButton("Wykryj modele")
        model_refresh.clicked.connect(lambda _checked=False: self.probe("ollama"))
        model_layout.addWidget(model_refresh)
        config.addWidget(model_box)
        self.probe_result = QLabel()
        self.probe_result.setWordWrap(True)
        config.addWidget(self.probe_result)
        self.consent = QCheckBox("Zapisz te ustawienia na tym komputerze")
        config.addWidget(self.consent)
        self.notice = QLabel("Zaznacz zgodę na zapis, aby zakończyć konfigurację.")
        self.notice.setWordWrap(True)
        config.addWidget(self.notice)
        self.addPage(self.configuration)
        self.finished_setup = False
        self.report: dict = {}
        self.job = None
        self.probe_job = None
        self.provision_process: QProcess | None = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(100)
        QTimer.singleShot(0, self.retry)

    def _setup_python(self) -> str:
        from .core import python_executable
        return python_executable(self.core.settings, root=self.core.root)

    def _render_setup_rows(self, rows: list[dict]) -> None:
        """Display verified facts without first-run package-install buttons."""
        if not self.optional_rows.isChecked():
            rows = [r for r in rows if r.get("required", True)]
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, key in enumerate(("name", "state", "detail", "remedy")):
                value = str(row.get(key, ""))
                if key == "state":
                    value = {"PASS": "Gotowe", "OPTIONAL_MISSING": "Opcjonalne", "FAIL": "Do poprawy"}.get(value, value)
                item = QTableWidgetItem(value)
                if key == "state":
                    code = str(row.get(key, ""))
                    item.setData(Qt.ItemDataRole.UserRole, code)
                    item.setToolTip(f"{value} ({code})")
                else:
                    item.setToolTip(value)
                self.table.setItem(i, j, item)
        self.table.resizeRowsToContents()


    def set_installed_models(self, names: object) -> None:
        """Only offer model names returned by the live Ollama API."""
        items = sorted({name for name in names if isinstance(name, str) and name.strip()}) if isinstance(names, list) else []
        previous = self.model.text().strip()
        self.model_selector.blockSignals(True)
        self.model_selector.clear()
        self.model_selector.addItem("Wybierz zainstalowany model…" if items else "Brak dostępnych modeli", "")
        for item in items:
            self.model_selector.addItem(item, item)
        index = self.model_selector.findData(previous)
        self.model_selector.setCurrentIndex(index if index >= 0 else 0)
        self.model_selector.blockSignals(False)

    def _selected_model(self, _index: int) -> None:
        selected = self.model_selector.currentData()
        if isinstance(selected, str) and selected:
            self.model.setText(selected)

    def _open_setup(self) -> None:
        if self.finished_setup or self.job is not None or not self.setup_action.isVisible():
            return
        launch = getattr(getattr(self.parentWidget(), "workbench", None), "open_installer", None)
        if callable(launch):
            self.reject()
            launch()

    def retry(self) -> None:
        if self.finished_setup:
            return
        self.setup_action.hide()
        self.report = {}
        self.requirements.mark(False)
        try:
            # Form edits are provisional until explicitly saved, but the audit
            # must test the interpreter currently shown to the operator.
            proposed_python = self.setting_fields["python"].text().strip()
            proposed_mcp = self.setting_fields["mcp_python"].text().strip()
            if proposed_python:
                selected = replace(
                    self.core.settings, python=proposed_python,
                    mcp_python=proposed_mcp or proposed_python,
                )
                self.core.settings = Settings.validate(asdict(selected))
                self._provisional_python_setting = self.core.settings.python
                self._provisional_mcp_python_setting = self.core.settings.mcp_python
            self.job = self.core.check_setup()
        except (OSError, ValueError, RuntimeError) as exc:
            self.stage.setText("Nie rozpoczęto kontroli: " + type(exc).__name__)
            return
        self.requirements.mark(False)
        self.progress.show()
        self.stage.setText("Sprawdzanie deklaracji projektu, interpretera i integralności SYSTEM…")

    def probe(self, key: str) -> None:
        try:
            self.probe_job = self.core.probe(key)
            self.probe_result.setText("Trwa test: " + key)
        except StudioError as exc:
            self.probe_result.setText(self.core.redactor.text(str(exc)))

    def poll(self) -> None:
        if self.job is not None and self.job.done.is_set():
            job, self.job = self.job, None
            self.progress.hide()
            report = self.core.setup_observation
            self.report = report
            ok = job.state == "succeeded" and report.get("required_ok") is True
            rows = list(report.get("rows", []))
            integrity = next((r for r in rows if r.get("name") == "Integralność SYSTEM"), {})
            verified = integrity.get("state") == "PASS"
            missing = report.get("profile_ready") is False
            if missing:
                rows.append(dict(name="Środowisko Jaźni", state="FAIL", required=True,
                                 detail="Brak gotowego Pythona dla tej instalacji.",
                                 remedy="Użyj instalatora lub zweryfikowanego trybu External."))
            can_continue = ok and verified and not missing
            self.report = {**report, "rows": rows, "required_ok": can_continue}
            self.requirements.mark(can_continue)
            launch = getattr(getattr(self.parentWidget(), "workbench", None), "open_installer", None)
            self.setup_action.setVisible(verified and not can_continue and callable(launch))
            if integrity.get("state") == "FAIL":
                message = ("Pliki programu nie zgadzają się z manifestem wydania. "
                           "Nie instaluj tej kopii. Pobierz kompletne wydanie lub zaktualizuj repozytorium, "
                           "uruchom JSS ponownie i sprawdź integralność.")
            elif not verified:
                message = "Nie udało się potwierdzić integralności programu. Wybierz Ponów kontrolę."
            elif missing:
                message = ("Ta kopia nie ma gotowego środowiska do zapisu ustawień. "
                           "Otwórz instalator i wybierz osobny folder. Po instalacji uruchom JSS z nowego folderu.")
            elif not ok:
                message = "Wymagane składniki wymagają naprawy. Sprawdź tabelę lub otwórz instalator."
            else:
                message = "Wszystkie wymagane składniki działają. Wybierz Dalej."
            self.stage.setText(message)
            self._render_setup_rows(rows)
        if self.probe_job is not None and self.probe_job.done.is_set():
            job, self.probe_job = self.probe_job, None
            self.probe_result.setText("Lista odświeżona. Wybierz model powyżej." if job.state == "succeeded"
                                      else "Nie udało się odczytać listy. Sprawdź Ollamę w panelu Usługi i procesy.")

    def suggest_paths(self) -> None:
        """Discover installed executable paths without installation or implicit writes."""
        from .core import discovery
        from pathlib import Path
        found = discovery(self.core.settings)
        updated: list[str] = []
        for key in ("python", "ollama", "cloudflared"):
            candidate = found.get(key)
            field = self.setting_fields[key]
            if (not field.text().strip() and isinstance(candidate, str)
                    and Path(candidate).is_file()):
                field.setText(candidate)
                updated.append(key)
        self.notice.setText(
            "Propozycje w formularzu, bez zapisu: " +
            (", ".join(updated) if updated else "brak wykrytych programów")
        )

    def accept(self) -> None:
        if not self.report.get("required_ok") or not self.consent.isChecked():
            self.notice.setText("Wymagana pozytywna kontrola Studio i zgoda na zapis konfiguracji.")
            return
        try:
            from .requirements_worker import setup_scope
            from latka_jazn.dependencies.environment_manager import (
                inspect_external_environment, load_environment_policy,
            )
            from latka_jazn.dependencies.private_python import (
                private_python_path, private_python_status,
            )
            data = asdict(self.core.settings)
            data.update({key: field.text().strip() for key, field in self.setting_fields.items()})
            selected_python = Path(str(data.get("python") or "")).absolute()
            selected_mcp = Path(str(data.get("mcp_python") or data.get("python") or "")).absolute()
            policy = load_environment_policy(self.core.root)
            if policy is not None:
                external = inspect_external_environment(self.core.root, policy)
                if not external["ready"]:
                    raise StudioError("External nie jest gotowy: " + ", ".join(external["errors"]))
                canonical = Path(external["python_executable"]).absolute()
                if os.path.normcase(str(selected_python)) != os.path.normcase(str(canonical)):
                    raise StudioError("Jaźń musi używać wskazanego interpretera External.")
                if not selected_mcp.is_file():
                    raise StudioError("Interpreter MCP nie istnieje.")
                data["python"], data["mcp_python"] = str(canonical), str(selected_mcp)
            else:
                if private_python_status(self.core.root).get("ready") is not True:
                    raise StudioError(
                        "ROOT/.venv nie jest gotowe. Użyj Studia Zależności "
                        "albo skonfiguruj i zweryfikuj tryb External."
                    )
                canonical = private_python_path(self.core.root).resolve()
                if selected_python.resolve() != canonical or selected_mcp.resolve() != canonical:
                    raise StudioError(
                        "Jaźń i MCP muszą używać jednego ROOT/.venv. "
                        "Dla zewnętrznego Pythona wybierz zweryfikowany tryb External."
                    )
                data["python"], data["mcp_python"] = str(canonical), str(canonical)
            if self.report.get("scope") != setup_scope(self.core.root, str(canonical)):
                raise StudioError("Interpreter zmieniono od ostatniej kontroli; ponów kontrolę.")
            report_mcp = str((self.report.get("mcp") or {}).get("interpreter") or "")
            if report_mcp and os.path.normcase(os.path.abspath(report_mcp)) != os.path.normcase(str(selected_mcp)):
                raise StudioError("Interpreter MCP zmieniono; ponów kontrolę.")
            data["theme"] = str(self.theme_choice.currentData())
            data["runtime_profile"] = str(self.runtime_profile_choice.currentData())
            self.save(Settings.validate(data))
            self.completed(str(self.report["scope"]))
        except (OSError, ValueError, RuntimeError) as exc:
            # Validation failures are ordinary form errors. A modal warning
            # starts a nested Qt event loop and can freeze headless tests.
            # Keep the refusal but report it within the wizard instead.
            self.notice.setText("Nie zapisano konfiguracji: " + self.core.redactor.text(str(exc)))
            return
        self.finished_setup = True
        self.timer.stop()
        super().accept()

    def reject(self) -> None:
        if (self._provisional_python_setting
                and self.core.settings.python == self._provisional_python_setting):
            self.core.settings = replace(self.core.settings, python=self._original_python_setting)
        if (self._provisional_mcp_python_setting
                and self.core.settings.mcp_python == self._provisional_mcp_python_setting):
            self.core.settings = replace(self.core.settings, mcp_python=self._original_mcp_python_setting)
        self.finished_setup = True
        self.timer.stop()
        # The shared read may finish normally; closing a dialog does not stop
        # another operator's diagnostic or an existing runtime.
        super().reject()
