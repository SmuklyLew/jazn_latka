"""Settings area of the JSS desktop workbench.

UI-only mixin. The Window owns widgets, the Controller owns processes and runtime.
An explicit dynamic host type prevents importing Window back into this module.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, replace
from pathlib import Path
import queue
from typing import Callable

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QColor, QDesktopServices, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSplashScreen, QSplitter, QStyle, QStackedWidget, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from . import STUDIO_VERSION
from .core import ACTIONS, STUDIOS, Controller, Settings, StudioError, discovery, save_settings
from .service_status_dialog import ServiceStatusDialog
from .studio_worker import preview_fingerprint
from .workbench_theme import THEME_CHOICES, workbench_stylesheet

from typing import Any

class SettingsViewMixin:
    def _settings(self: Any) -> None:
        layout = self.page("Ustawienia", "Profil lokalny Studio jest ignorowany przez Git. Sekrety nie są polami tego profilu. Zmiana ścieżek nie przejmuje działających procesów.")
        self.settings_search = QLineEdit()
        self.settings_search.setPlaceholderText("Szukaj ustawienia…")
        layout.addWidget(self.settings_search)
        self.settings_category = QComboBox()
        self.settings_category.addItems(["Wszystkie", "Środowisko", "Runtime", "Modele", "Pamięć", "MCP", "Cloudflare", "Bezpieczeństwo", "Wygląd"])
        layout.addWidget(self.settings_category)
        self.settings_hint = QLabel("Zmiany dotyczą przyszłych uruchomień. Nie uruchamiają usług.")
        self.settings_hint.setWordWrap(True)
        layout.addWidget(self.settings_hint)
        form = QFormLayout()
        self.settings_form = form
        self.settings_group_headers: dict[str, QLabel] = {}
        labels = {
            "python": "Interpreter Python",
            "mcp_python": "Python MCP (opcjonalny, z mcp/uvicorn)",
            "ollama": "Plik Ollama",
            "ollama_models": "Katalog modeli Ollama",
            "ollama_host": "Adres Ollama (lokalny)",
            "ollama_port": "Port Ollama",
            "cloudflared": "Plik cloudflared",
            "tunnel_config": "Konfiguracja tunelu (plik)",
            "tunnel_id": "Nazwa / UUID tunelu",
            "model": "Model Ollama",
            "accent": "Kolor własny (#RRGGBB)",
            "cloudflare_url": "Adres HTTPS Workera Cloudflare",
            "mcp_port": "Port lokalnej bramy MCP (127.0.0.1)",
            "daemon_url": "URL lokalnego daemona (127.0.0.1)",
            "secrets_file": "Plik sekretów JSON (ignorowany przez Git)",
        }
        sections = (
            ("Środowisko", "ŚRODOWISKO I PYTHON", ("python", "mcp_python")),
            ("Runtime", "RUNTIME I URUCHOMIENIE", ("daemon_url",)),
            ("Modele", "MODEL I OLLAMA", ("ollama", "ollama_models", "ollama_host", "ollama_port", "model")),
            ("MCP", "LOKALNA BRAMA MCP", ("mcp_port",)),
            ("Cloudflare", "CLOUDFLARE / HTTPS", ("cloudflared", "tunnel_config", "tunnel_id", "cloudflare_url")),
            ("Bezpieczeństwo", "BEZPIECZEŃSTWO", ("secrets_file",)),
            ("Wygląd", "WYGLĄD I MOTYW", ("accent",)),
        )
        for category, title, keys in sections:
            header = QLabel(title)
            header.setObjectName("jssSettingsSectionHeader")
            font = header.font()
            font.setBold(True)
            header.setFont(font)
            self.settings_group_headers[category] = header
            form.addRow(header)
            for key in keys:
                field = QLineEdit(str(getattr(self.core.settings, key)))
                if key == "model":
                    field.setReadOnly(True)
                    field.setToolTip("Nazwa tylko z listy wykrytych lokalnie modeli Ollama; nie wpisuj jej ręcznie.")
                field.setAccessibleName(labels[key])
                self.fields[key] = field
                if key in ("ollama", "ollama_models"):
                    action = field.addAction(self.style().standardIcon(
                        QStyle.StandardPixmap.SP_DirOpenIcon), QLineEdit.ActionPosition.TrailingPosition)
                    action.setToolTip("Wybierz folder" if key == "ollama_models" else "Wybierz plik")
                    action.triggered.connect(lambda _checked=False, name=key: self.pick_ollama_path(name))
                    if key == "ollama_models":
                        field.setPlaceholderText("Folder z blobs i manifests • puste pole zachowuje ustawienia Ollamy")
                    elif not field.text():
                        field.setText(str(discovery(self.core.settings).get("ollama") or ""))
                if key == "ollama_port":
                    from latka_jazn.core.ollama_endpoint import configured_ollama_port
                    field.setPlaceholderText(str(configured_ollama_port() or "Sprawdź adres Ollamy"))
                    self.ollama_auto = QCheckBox("Wykrywaj modele przy otwieraniu JSS")
                    self.ollama_auto.setChecked(self.core.settings.ollama_auto == "1")
                    self.ollama_auto.toggled.connect(self.settings_changed)
                    form.addRow("Wykrywanie", self.ollama_auto)
                form.addRow(labels[key], field)
                if key in {"daemon_url", "mcp_port"}:
                    default = "http://127.0.0.1:38787" if key == "daemon_url" else "38788"
                    restore = QPushButton("Wstaw wartość dla nowej instalacji • " + default)
                    restore.clicked.connect(lambda _checked=False, f=field, v=default: f.setText(v))
                    form.addRow("", restore)
                if key == "daemon_url":
                    self.profile_mode = QComboBox()
                    self.profile_mode.addItem("Bez dodatkowego profilu", "off")
                    self.profile_mode.addItem("Walidowany profil operator", "operator")
                    self.profile_mode.setCurrentIndex(1 if self.core.settings.runtime_profile == "operator" else 0)
                    form.addRow("Przyszłe uruchomienia runtime", self.profile_mode)
                if key == "model":
                    self.settings_model_selector = QComboBox()
                    self.settings_model_selector.setEditable(False)
                    self.settings_model_selector.addItem("Wykryj zainstalowane modele…", "")
                    self.settings_model_selector.setAccessibleName("Wybierz zainstalowany model Ollama")
                    self.settings_model_selector.currentIndexChanged.connect(self.settings_model_selected)
                    form.addRow("Wybierz model z Ollamy", self.settings_model_selector)
                    self.settings_model_refresh = QPushButton("Wykryj modele Ollama")
                    self.settings_model_refresh.clicked.connect(lambda _checked=False: self.core.probe("ollama"))
                    form.addRow("Wykryj modele", self.settings_model_refresh)
                if key == "accent":
                    self.theme = QComboBox()
                    for theme_label, theme_key in THEME_CHOICES:
                        self.theme.addItem(theme_label, theme_key)
                    self.theme.setCurrentIndex(self.theme.findData(self.core.settings.theme))
                    form.addRow("Motyw", self.theme)
        from latka_jazn.core.system_config import read_system_config
        config = read_system_config(self.core.root)
        self.memory_location = QLineEdit(config.values.get("JAZN_MEMORY_ROOT", ""))
        self.memory_location.setReadOnly(True)
        self.memory_location.setPlaceholderText("Domyślna lokalizacja tej instalacji")
        self.memory_pick = QPushButton("Wybierz i zapisz folder MEMORY…")
        self.memory_pick.clicked.connect(self.pick_memory_root)
        form.addRow("Katalog MEMORY Jaźni", self.memory_location)
        form.addRow("Pamięć", self.memory_pick)
        layout.addLayout(form)
        self.button("Wybierz kolor z palety…", self.choose_custom_color, layout)
        self.button("Uzupełnij bezpieczne wartości domyślne (bez zapisu)", self.fill_discovered_defaults, layout)
        self.button("Zapisz i zastosuj", self.save, layout)
        self.button("Przywróć domyślne w formularzu", self.reset_settings_draft, layout)
        self.settings_search.textChanged.connect(self.filter_settings)
        self.settings_category.currentIndexChanged.connect(self.filter_settings)
        for field in self.fields.values():
            field.textChanged.connect(self.settings_changed)
        self.theme.currentTextChanged.connect(self.settings_changed)
        self.profile_mode.currentIndexChanged.connect(self.settings_changed)
        layout.addWidget(QLabel("ZALEŻNOŚCI I DIAGNOSTYKA"))
        self.dependency_audit_status = QLabel("Sprawdzanie środowisk Python i profili zależności…")
        self.dependency_audit_status.setWordWrap(True)
        self.dependency_audit_status.setAccessibleName("Stan bibliotek GUI i lokalnej bramy MCP")
        layout.addWidget(self.dependency_audit_status)
        self.button("Sprawdź biblioteki ponownie (tylko odczyt)", self.audit_dependencies, layout)
        self.button("Otwórz Studio Zależności — instalacja za zgodą operatora",
                    lambda: self.core.start_studio("dependencies"), layout)
        self.dependency_audit_job = None
        self.dependency_audit_timer = QTimer(self)
        self.dependency_audit_timer.timeout.connect(self.poll_dependency_audit)
        # The GUI remains responsive; missing optional MCP cannot block the
        # window or trigger network installation at startup.
        if not self.smoke:
            QTimer.singleShot(0, self.audit_dependencies)

        layout.addWidget(QLabel("PROFILE PRZYSZŁYCH URUCHOMIEŃ"))
        layout.addWidget(QLabel("Profile środowiska runtime są obsługiwane przez kanoniczne Studio Konfiguracji."))
        self.button("Klasyczne Studio Konfiguracji (do przeglądu)", lambda: self.core.start_studio("configuration"), layout)
        self.button("Wczytaj profil środowiska runtime", lambda: self.core.studio_helper("profile-read"), layout)
        self.profile_form = QFormLayout()
        self.profile_widgets: dict[str, QLineEdit | QComboBox] = {}
        self.profile_digest: str | None = None
        layout.addLayout(self.profile_form)
        self.button("Zapisz profil przyszłych uruchomień runtime", self.save_profile, layout)
        layout.addStretch()


    def audit_dependencies(self: Any) -> None:
        """Start one bounded operator audit; never install or start services."""
        try:
            self.dependency_audit_job = self.core.check_setup()
        except (OSError, ValueError, RuntimeError) as exc:
            self.dependency_audit_status.setText(
                "Nie można wykonać kontroli: " + self.core.redactor.text(type(exc).__name__)
            )
            return
        self.dependency_audit_status.setText("Kontrola w tle: wymagania GUI i interpreter MCP…")
        self.dependency_audit_timer.start(250)

    def poll_dependency_audit(self: Any) -> None:
        job = self.dependency_audit_job
        if job is None or not job.done.is_set():
            return
        self.dependency_audit_timer.stop()
        self.dependency_audit_job = None
        report = self.core.setup_observation
        if job.state != "succeeded" or report.get("schema") != "jazn_studio_setup/v1":
            self.dependency_audit_status.setText(
                "Kontrola niekompletna: " + self.core.redactor.text(str(job.error or job.state))
            )
            return
        required = [row for row in report.get("rows", [])
                    if row.get("required") and row.get("state") != "PASS"]
        mcp = report.get("mcp", {})
        interpreter = self.core.redactor.text(str(mcp.get("interpreter") or "nieustalony"))
        modules = mcp.get("modules", {})
        missing = [name for name in ("mcp", "uvicorn", "starlette", "pydantic", "packaging", "tzdata")
                   if modules.get(name) is not True]
        gui = "gotowe" if not required else "braki: " + ", ".join(
            str(item.get("name")) for item in required[:8]
        )
        gateway = "gotowe do próby uruchomienia" if mcp.get("ready") is True else (
            "brak lub niezgodna wersja: " + ", ".join(missing)
        )
        self.dependency_audit_status.setText(
            "GUI: " + gui + "\nMCP Python: " + interpreter + "\nMCP: " + gateway +
            "\nBrama i daemon wymagają oddzielnych testów /readyz oraz statusu runtime. "
            "Instalacja wymaga jawnej zgody w Studiu Zależności."
        )

    def settings_model_selected(self: Any, _index: int) -> None:
        selected = self.settings_model_selector.currentData()
        if isinstance(selected, str) and selected:
            self.fields["model"].setText(selected)


    def set_settings_installed_models(self: Any, names: object) -> None:
        items = sorted({name for name in names if isinstance(name, str) and name.strip()}) if isinstance(names, list) else []
        selected = self.fields["model"].text().strip()
        self.settings_model_selector.blockSignals(True)
        self.settings_model_selector.clear()
        self.settings_model_selector.addItem("Wybierz zainstalowany model…" if items else "Brak dostępnych modeli", "")
        for name in items:
            self.settings_model_selector.addItem(name, name)
        idx = self.settings_model_selector.findData(selected)
        self.settings_model_selector.setCurrentIndex(idx if idx >= 0 else 0)
        self.settings_model_selector.blockSignals(False)


    def fill_discovered_defaults(self: Any) -> None:
        """Suggest detected executables only in empty draft fields; never start services."""
        found = discovery(self.core.settings)
        changed: list[str] = []
        for name in ("python", "ollama", "cloudflared"):
            candidate = found.get(name)
            if (not self.fields[name].text().strip()
                    and isinstance(candidate, str) and Path(candidate).is_file()):
                self.fields[name].setText(candidate)
                changed.append(name)
        self.statusBar().showMessage(
            "Propozycje w formularzu (nie zapisano): " + (", ".join(changed) if changed else "brak nowych")
        )


    def detect_configured_models(self: Any) -> None:
        if not self.core.closed and self.core.settings.ollama_auto == "1":
            try:
                self.core.probe("ollama", observe_only=True)
            except StudioError as exc:
                self.settings_hint.setText(str(exc))

    def pick_ollama_path(self: Any, key: str) -> None:
        field = self.fields[key]
        if key == "ollama":
            path, _ = QFileDialog.getOpenFileName(self, "Wybierz program Ollama", field.text())
        else:
            path = QFileDialog.getExistingDirectory(self, "Wybierz katalog modeli Ollama", field.text())
        if path:
            field.setText(str(Path(path)))

    def pick_memory_root(self: Any) -> None:
        from latka_jazn.core.system_config import read_system_config, write_system_config
        selected = QFileDialog.getExistingDirectory(self, "Katalog MEMORY", self.memory_location.text())
        if not selected:
            return
        try:
            path = Path(selected)
            current = read_system_config(self.core.root)
            if current.values.get("JAZN_MEMORY_ROOT", "") != self.memory_location.text():
                raise StudioError("Lokalizacja MEMORY zmieniła się. Otwórz ponownie JSS.")
            if (not path.is_dir() or path.parent == path or path.resolve().is_relative_to(self.core.root.resolve())
                    or self.core.root.resolve().is_relative_to(path.resolve())
                    or path.resolve() == Path(self.fields["ollama_models"].text() or self.core.root).resolve()):
                raise StudioError("Wybierz osobny lokalny folder poza programem i modelami.")
            from latka_jazn.memory.memory_root import memory_root_has_payload
            from latka_jazn.memory.local_profile import is_profile
            is_profile(path, verify_schema=True)
            if (any(path.iterdir()) and not memory_root_has_payload(path)
                    and not (path / "sqlite/runtime_write_v2/runtime_memory.sqlite3").is_file()):
                raise StudioError("Wybierz pusty folder lub rozpoznany katalog MEMORY.")
            if QMessageBox.question(self, "Zmiana lokalizacji MEMORY",
                    f"{path}\nZmiana dotyczy kolejnych uruchomień Jaźni z tej instalacji. "
                    "Nie przenosi danych ani nie potwierdza ciągłości. Zapisać?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            write_system_config(self.core.root, {**current.values, "JAZN_MEMORY_ROOT": str(path)},
                                current.studio, expected_digest=current.digest)
            self.memory_location.setText(str(path))
            self.settings_hint.setText("Zapisano folder MEMORY dla kolejnego uruchomienia Jaźni.")
        except (ValueError, StudioError, OSError) as exc:
            self.settings_hint.setText(str(exc))

    def choose_custom_color(self: Any) -> None:
        """Only the user's explicit acceptance changes the draft settings."""
        initial = QColor(self.fields["accent"].text())
        if not initial.isValid():
            initial = QColor(self.core.settings.accent)
        selected = QColorDialog.getColor(initial, self, "Kolor akcentu Jaźni")
        if selected.isValid():
            self.fields["accent"].setText(selected.name())
            self.theme.setCurrentText("custom")


    def save_profile(self: Any) -> None:
        if not self.profile_widgets:
            raise StudioError("Najpierw wczytaj profil środowiska")
        if QMessageBox.question(self, "Profil środowiska", "Zapisać walidowany profil przyszłych uruchomień? Działający daemon zachowuje swoją konfigurację.") != QMessageBox.StandardButton.Yes:
            return
        values = {key: widget.currentText() if isinstance(widget, QComboBox) else widget.text()
                  for key, widget in self.profile_widgets.items()}
        self.core.studio_helper("profile-save", data={"values": {k: v for k, v in values.items() if v}, "digest": self.profile_digest})


    def save(self: Any) -> None:
        data = {k: field.text().strip() for k, field in self.fields.items()}
        data["ollama_auto"] = "1" if self.ollama_auto.isChecked() else "0"
        data["service_refresh_seconds"] = self.core.settings.service_refresh_seconds
        data["theme"] = str(self.theme.currentData())
        data["runtime_profile"] = str(self.profile_mode.currentData())
        settings = Settings.validate(data)
        self.apply_settings(settings)


    def apply_settings(self: Any, settings: Settings, *, appearance_only: bool = False) -> None:
        previous = self.core.settings
        route_changed = previous.daemon_url != settings.daemon_url
        chat = self.core.chat
        if route_changed and chat is not None and (chat.pending or
                (chat.job is not None and not chat.job.done.is_set())):
            raise StudioError("Rozstrzygnij oczekującą turę i rozłącz czat przed zmianą adresu daemona.")
        self.digest = save_settings(self.core.root, settings, self.digest)
        self.core.settings = settings
        if route_changed:
            from urllib.parse import urlsplit
            self.monitor_report = None
            self.monitor_observed_at = None
            self.core.chat = None
            self._chat_history_generation += 1
            self._selected_chat_session_id = None
            self.conversation.clear()
            self.workspace.observations.pop("memory", None)
            self.memory_observed = False
            for field in self.dashboard_summary.values():
                field.setText("Wymaga odczytu dla nowego adresu.")
            self.quick_memory_status.setText("MEMORY: wymaga odczytu dla nowego adresu")
            for service in self.statuses:
                self.update_service_summary(service, "Wymaga ponownego odczytu")
            if self.monitor_window is not None:
                self.monitor_window.set_daemon_port(urlsplit(settings.daemon_url).port or 8787)
            self.refresh_local_conversations()
        if previous.ollama_port != settings.ollama_port:
            self.monitor_report = None
            if self.monitor_window is not None:
                self.monitor_window.set_ollama_port(int(settings.ollama_port) if settings.ollama_port else None)
        if (previous.model != settings.model or previous.ollama_port != settings.ollama_port
                or previous.ollama_models != settings.ollama_models):
            # A success for a different Ollama model cannot certify this one.
            with self.core.lock:
                self.core.ollama_generation_proof = None
            self.workspace.observations.pop("ollama", None)
            self.update_service_summary("ollama", "Model zmieniony. Wymaga nowego testu generacji.")
            if self.monitor_report is None:
                self.models_summary.setText("Model zmieniony. Wymaga nowego testu generacji.")
            if getattr(self, "service_status_dialog", None) is not None:
                self.service_status_dialog.invalidate_ollama_model()
        if not appearance_only:
            from .view_events import invalidate_runtime
            invalidate_runtime(self)
            self.refresh_service_table()
            self.refresh_connection_checks()
        for key, field in self.fields.items():
            field.setText(str(getattr(settings, key)))
        self.ollama_auto.setChecked(settings.ollama_auto == "1")
        self.theme.setCurrentIndex(self.theme.findData(settings.theme))
        self.style_selector.blockSignals(True)
        self.style_selector.setCurrentIndex(self.style_selector.findData(settings.theme))
        self.style_selector.blockSignals(False)
        self.profile_mode.setCurrentIndex(1 if settings.runtime_profile == "operator" else 0)
        self.apply_theme()
        self.settings_baseline = self.settings_draft()
        self.settings_hint.setText("Zapisano. Folder modeli obowiązuje po ponownym uruchomieniu Ollamy przez JSS."
                                   if previous.ollama_models != settings.ollama_models else
                                   "Zapisano. Konfiguracja usług obowiązuje przy ich kolejnym uruchomieniu.")
        if settings.ollama_auto == "1" and (previous.ollama_port != settings.ollama_port or previous.ollama_auto != "1"):
            self.detect_configured_models()
        self.statusBar().showMessage("Zapisano ustawienia Studio")


    def select_style(self: Any, theme: str) -> None:
        index = self.style_selector.findData(theme)
        if index >= 0:
            self.style_selector.setCurrentIndex(index)


    def style_selected(self: Any, index: int) -> None:
        """Persist a visual profile only; do not rewrite unsaved configuration."""
        selected = self.style_selector.itemData(index)
        if not isinstance(selected, str) or selected == self.core.settings.theme:
            return
        if self.settings_draft() != self.settings_baseline:
            self.style_selector.blockSignals(True)
            self.style_selector.setCurrentIndex(self.style_selector.findData(self.core.settings.theme))
            self.style_selector.blockSignals(False)
            self.statusBar().showMessage("Najpierw zapisz lub odrzuć niezapisane ustawienia.", 5000)
            return
        self.guard(lambda: self.apply_settings(replace(self.core.settings, theme=selected), appearance_only=True))


    def apply_theme(self: Any) -> None:
        app = QApplication.instance()
        system_dark = (isinstance(app, QApplication)
                       and app.styleHints().colorScheme() == Qt.ColorScheme.Dark)
        from .visual_system import VisualSystem
        if not hasattr(self, "visual_system"):
            self.visual_system = VisualSystem(self)
        self.visual_system.apply(self.core.settings.theme, self.core.settings.accent, system_dark=system_dark)
        if hasattr(self, "workbench"):
            self.workbench.refresh_activity_icons()


    def settings_draft(self: Any) -> dict[str, str]:
        values = {key: field.text().strip() for key, field in self.fields.items()}
        values["ollama_auto"] = "1" if self.ollama_auto.isChecked() else "0"
        values["theme"] = str(self.theme.currentData())
        values["runtime_profile"] = str(self.profile_mode.currentData())
        return values


    def settings_changed(self: Any, *_args: object) -> None:
        if hasattr(self, "settings_baseline"):
            dirty = self.settings_draft() != self.settings_baseline
            self.settings_hint.setText("Niezapisane zmiany. Ustawienia usług wymagają ponownego uruchomienia usługi." if dirty else
                                       "Formularz zgodny z ostatnio zapisanym profilem.")


    def reset_settings_draft(self: Any) -> None:
        defaults = Settings()
        for key, field in self.fields.items():
            field.setText(str(getattr(defaults, key)))
        self.theme.setCurrentIndex(self.theme.findData(defaults.theme))
        self.ollama_auto.setChecked(True)
        self.profile_mode.setCurrentIndex(0)
        self.settings_model_selector.setCurrentIndex(0)


    def filter_settings(self: Any, *_args: object) -> None:
        categories = {"model_selector": "Modele", "python": "Środowisko", "mcp_python": "Środowisko", "ollama": "Modele",
                      "model": "Modele", "daemon_url": "Runtime", "mcp_port": "MCP",
                      "cloudflared": "Cloudflare", "tunnel_config": "Cloudflare", "tunnel_id": "Cloudflare",
                      "cloudflare_url": "Cloudflare", "secrets_file": "Bezpieczeństwo", "accent": "Wygląd"}
        query = self.settings_search.text().casefold().strip()
        category = self.settings_category.currentText()
        widgets = {**self.fields, "model_selector": self.settings_model_selector, "model_refresh": self.settings_model_refresh, "theme": self.theme, "runtime_profile": self.profile_mode}
        categories.update({"theme": "Wygląd", "runtime_profile": "Runtime", "model_refresh": "Modele"})
        widgets.update(ollama_auto=self.ollama_auto, memory_location=self.memory_location, memory_pick=self.memory_pick)
        categories.update(ollama_host="Modele", ollama_auto="Modele", ollama_models="Modele", ollama_port="Modele",
                          memory_location="Pamięć", memory_pick="Pamięć")
        visible_sections: set[str] = set()
        for key, widget in widgets.items():
            label = self.settings_form.labelForField(widget)
            title = label.text() if isinstance(label, QLabel) else key
            visible = (category == "Wszystkie" or categories.get(key) == category) and query in (key + " " + title).casefold()
            widget.setVisible(visible)
            if visible:
                visible_sections.add(categories.get(key, ""))
            if label is not None:
                label.setVisible(visible)
        for category, heading in self.settings_group_headers.items():
            heading.setVisible(category in visible_sections)
