"""Dashboard area of the JSS desktop workbench.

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
    QPushButton, QScrollArea, QSplashScreen, QSplitter, QStackedWidget, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from . import STUDIO_VERSION
from .core import ACTIONS, STUDIOS, Controller, Settings, StudioError, discovery, save_settings
from .service_status_dialog import ServiceStatusDialog
from .studio_worker import preview_fingerprint
from .workbench_theme import THEME_CHOICES, workbench_stylesheet

from typing import Any

INSTALL_LINKS = {
    "Python": "https://www.python.org/downloads/",
    "Qt / PySide6": "https://doc.qt.io/qtforpython-6/gettingstarted.html",
    "Ollama": "https://ollama.com/download",
    "Cloudflare Tunnel": "https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/",
}


class DashboardViewMixin:
    def _dashboard(self: Any) -> None:
        layout = self.page("Pulpit", "Pierwsza rozmowa   •   Wykonaj kolejne kroki poniżej.")
        self.dashboard_summary: dict[str, QLabel] = {}
        self.quick_runtime_ready = False
        self.quick_generation_ready = False
        self.quick_start_status = QLabel()
        self.quick_start_status.setWordWrap(True)
        layout.addWidget(self.quick_start_status)
        self.next_step = self.button("1. Sprawdź Jaźń", self.advance_to_chat, layout)
        self.next_step.setObjectName("jssPrimaryAction")
        self.step_hint = QLabel()
        self.step_hint.setWordWrap(True)
        layout.addWidget(self.step_hint)
        self.refresh_quick_start()
        self.button("Sterowanie procesami (Start / Stop / Restart) — osobny panel",
                    lambda: self.navigate("Usługi i procesy"), layout)
        self.button("Status pamięci i ciągłości", lambda: self.navigate("Dowody MEMORY"), layout)
        self.quick_memory_status = QLabel(
            "MEMORY: sprawdź status runtime; obecność bazy nie potwierdza ciągłości."
        )
        self.quick_memory_status.setTextFormat(Qt.TextFormat.PlainText)
        self.quick_memory_status.setWordWrap(True)
        layout.addWidget(self.quick_memory_status)
        details = QWidget()
        toggle = QCheckBox("Pokaż diagnostykę i dodatkowe testy")
        toggle.toggled.connect(details.setVisible)
        details.hide()
        layout.addWidget(toggle)
        layout.addWidget(details)
        layout.addStretch(1)
        layout = QVBoxLayout(details)
        self.button("Sprawdź gotowość lokalną (bez uruchamiania usług)", self.check_local_readiness, layout)
        self.button("Sprawdź generację Ollama", lambda: self.core.probe("ollama_generate"), layout)
        summary = QFormLayout()
        for key, title in (("version", "Wersja SYSTEM"), ("integrity", "Integralność SYSTEM"),
                           ("provenance", "Pochodzenie źródeł"), ("memory", "MEMORY"),
                           ("continuity", "Ciągłość / wake-state"), ("model", "Adapter językowy")):
            field = QLabel("Nie wykonano kontroli statusu.")
            field.setTextFormat(Qt.TextFormat.PlainText)
            field.setWordWrap(True)
            field.setAccessibleName("Pulpit: " + title)
            self.dashboard_summary[key] = field
            summary.addRow(title, field)
        layout.addLayout(summary)
        self.dashboard_last_operation = QLabel("Ostatnia operacja: brak wykonanych zadań.")
        self.dashboard_last_operation.setTextFormat(Qt.TextFormat.PlainText)
        self.dashboard_last_operation.setWordWrap(True)
        layout.addWidget(self.dashboard_last_operation)
        self.button("Problemy i ostrzeżenia", lambda: self.workspace.show(0), layout)
        self.evidence = QLabel("Runtime: jeszcze nie sprawdzono. Gotowość rozmowy wymaga osobnego potwierdzenia.")
        self.evidence.setWordWrap(True)
        layout.addWidget(self.evidence)
        layout.addWidget(QLabel("Stan usług (ostatnio potwierdzony; brak testu ≠ zatrzymanie)"))
        for service, title in (("runtime", "Jaźń"), ("ollama", "Ollama"),
                               ("gateway", "Brama MCP"), ("cloudflare", "Cloudflare Tunnel")):
            label = QLabel(title + ": Nie sprawdzono")
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setAccessibleName("Pulpit: " + title)
            self.dashboard_statuses[service] = label
            layout.addWidget(label)
        row = QHBoxLayout()
        self.button("Sprawdź status runtime", lambda: self.action("status"), row)
        self.button("Monitor Jaźni", self.open_service_status, row)
        self.button("Uruchom diagnostykę krok po kroku", self.core.run_batch, row)
        layout.addLayout(row)
        layout.addWidget(QLabel("Wykryte programy i zależności"))
        self.setup = QTableWidget(0, 3)
        self.setup.setHorizontalHeaderLabels(["Składnik", "Stan", "Lokalizacja / szczegóły"])
        self.setup.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setup.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.setup)
        self.button("Odśwież wykrywanie", self.render_discovery, layout)

    def advance_to_chat(self: Any) -> None:
        if not self.quick_runtime_ready:
            self.action("status")
        elif not self.core.settings.model:
            self.navigate("Czat lokalny")
            self.chat_controls_toggle.setChecked(True)
        elif not self.quick_generation_ready or not self.core.generation_is_current():
            self.core.probe("ollama_generate")
            self.step_hint.setText("Trwa próba modelu. Pierwsze ładowanie może potrwać kilka minut.")
        else:
            self.connect_local_chat()
            self.navigate("Czat lokalny")


    def check_local_readiness(self: Any) -> None:
        """Read-only checks, never starts a second daemon or downloads a model."""
        self.core.start_action("status")
        self.core.probe("ollama")
        self.quick_start_status.setText(
            "Sprawdzam osobno status daemona i listę modeli Ollama. "
            "Nie uruchamiam usług ani nie zmieniam MEMORY."
        )


    def refresh_quick_start(self: Any) -> None:
        """Only actual runtime identity and explicit Ollama generation unlock chat."""
        ready = (self.quick_runtime_ready and self.quick_generation_ready
                 and bool(self.core.settings.model))
        self.quick_start_status.setText(
            "1. Jaźń   ·   " + ("gotowa" if self.quick_runtime_ready else "wymaga sprawdzenia") +
            "\n2. Model   ·   " + ("generacja potwierdzona" if self.quick_generation_ready else "do sprawdzenia") +
            "\n3. Czat   ·   " + ("możesz połączyć" if ready else "czeka na oba testy"))
        if not self.quick_runtime_ready:
            action, hint = "1. Sprawdź Jaźń", "Jeśli Jaźń jest wyłączona, wybierz Sterowanie procesami → Jaźń → Start. Wróć tutaj i ponów sprawdzenie."
        elif not self.core.settings.model:
            action, hint = "2. Wybierz model", "Wybierz Wykryj modele, zapisz wybór i wróć na Pulpit."
        elif not ready:
            action, hint = "2. Sprawdź model", "Model wykona krótką próbę. Wiadomość do Jaźni wyślesz w czacie."
        else:
            action, hint = "3. Połącz i otwórz czat", "Po połączeniu wpisz wiadomość i wybierz Wyślij."
        self.next_step.setText(action)
        self.step_hint.setText(hint)


    def render_discovery(self: Any) -> None:
        data = discovery(self.core.settings)
        rows = [(name, "Dostępny" if data.get(name) else "Brak", str(data.get(name) or "Wskaż plik w ustawieniach"))
                for name in ("python", "ollama", "cloudflared", "git")]
        rows += [(name, "Dostępna" if present else "Brak", "Biblioteka Pythona") for name, present in data["dependencies"].items()]
        self.setup.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.setup.setItem(row, column, QTableWidgetItem(value))
        self.setup.resizeColumnsToContents()
