"""Services area of the JSS desktop workbench.

UI-only mixin. The Window owns widgets, the Controller owns processes and runtime.
An explicit dynamic host type prevents importing Window back into this module.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, replace
from pathlib import Path
import queue
import time
from typing import Callable

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QColor, QDesktopServices, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSplashScreen, QSplitter, QStackedWidget, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from latka_jazn.core.ollama_endpoint import configured_ollama_port
from . import STUDIO_VERSION
from .core import ACTIONS, STUDIOS, Controller, Settings, StudioError, discovery, save_settings
from .service_status_dialog import ServiceStatusDialog
from .service_visual_state import COLORS, TITLES, visual_state
from .studio_worker import preview_fingerprint
from .workbench_theme import THEME_CHOICES, workbench_stylesheet

from typing import Any

class ServiceViewMixin:
    def _services(self: Any) -> None:
        layout = self.page("Usługi i procesy", "1. Zaznacz wiersz usługi.   2. Sprawdź nazwę pod tabelą.   3. Wybierz działanie.")
        self.services_table = QTableWidget(6, 7)
        self.services_table.setHorizontalHeaderLabels(["Usługa", "Szczegóły", "PID", "Port", "Gotowość", "Podgląd", "Działanie"])
        self.services_table.horizontalHeader().moveSection(6, 1)
        self.services_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.services_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.services_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.services_table.verticalHeader().hide()
        self.services_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.services_table.horizontalHeader().setStretchLastSection(False)
        self.services_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.services_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.services_table.setMinimumWidth(0)
        self.services_table.setMinimumHeight(350)
        self.service_rows = {}
        self.supervisor_observation: dict = {}
        self.memory_observed = False
        for row, (service, title) in enumerate((("runtime", "Jaźń"), ("ollama", "Ollama"), ("gateway", "MCP lokalne"), ("cloudflare", "MCP HTTPS"), ("supervisor", "Supervisor"), ("memory", "MEMORY"))):
            self.service_rows[service] = row
            self.services_table.setItem(row, 0, QTableWidgetItem(title))
            status = QLabel("Nie sprawdzono")
            status.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            status.setTextFormat(Qt.TextFormat.PlainText)
            status.setWordWrap(True)
            status.setMinimumWidth(0)
            self.statuses[service] = status
            self.services_table.setCellWidget(row, 1, status)
            for column in (2, 3, 4, 6):
                self.services_table.setItem(row, column, QTableWidgetItem("—"))
            # The per-row affordance never starts/stops a service. Explicit
            # lifecycle controls live below the table, with ownership checks.
            button = QPushButton("Odczytaj")
            button.setAccessibleName("Odczytaj stan usługi " + title)
            button.clicked.connect(
                lambda _checked=False, s=service: self.guard(lambda: self.inspect_service(s))
            )
            self.services_table.setCellWidget(row, 5, button)
        self.services_table.setColumnWidth(0, 105)
        self.services_table.setColumnWidth(1, 190)
        for column in (0, 2, 3):
            self.services_table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        metrics = self.services_table.fontMetrics()
        header = self.services_table.horizontalHeader()
        header.setMinimumSectionSize(metrics.horizontalAdvance("9999999") + 26)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.services_table.setColumnWidth(4, metrics.horizontalAdvance("NIEZWERYFIKOWANY") + 36)
        self.services_table.setColumnWidth(5, 85)
        self.services_table.verticalHeader().setDefaultSectionSize(76)
        self.services_table.setAlternatingRowColors(True)
        layout.addWidget(self.services_table)
        control_heading = QLabel("Sterowanie procesami — tylko po świadomym wyborze usługi")
        control_heading.setObjectName("jssServiceOperatorHeading")
        layout.addWidget(control_heading)
        self.service_selected_label = QLabel("Wybierz usługę. Start / Stop / Restart są operacjami operatorskimi, nie funkcją monitora.")
        self.service_selected_label.setWordWrap(True)
        layout.addWidget(self.service_selected_label)
        controls = QHBoxLayout()
        self.service_start_button = self.button("Start", lambda: self.selected_service_action("start"), controls)
        self.service_stop_button = self.button("Stop", lambda: self.selected_service_action("stop"), controls)
        self.service_restart_button = self.button("Restart", lambda: self.selected_service_action("restart"), controls)
        self.button("Odczytaj stan", lambda: self.selected_service_action("inspect"), controls)
        self.button("Logi", lambda: self.show_log(
            "status" if self.selected_service() in {"runtime", "memory"} else
            "supervisor" if self.selected_service() == "supervisor" else
            "service:" + self.selected_service()), controls)
        layout.addLayout(controls)
        self.services_table.itemSelectionChanged.connect(self.refresh_service_controls)
        self.services_table.selectRow(0)
        self.refresh_service_controls()
        self.button("Sprawdź usługę Windows cloudflared", lambda: self.core.probe("tunnel_service"), layout)
        remote_note = QLabel("Cloudflare, supervisor i MEMORY: odczyt bez przejmowania procesów lub prywatnych danych. Lokalny MCP nie jest publikowany publicznie. Nie ma automatycznego Start All/Stop All; zamknięcie Studio nie zatrzymuje daemona.")
        remote_note.setWordWrap(True)
        layout.addWidget(remote_note)
        self.processes = QPlainTextEdit()
        self.processes.setReadOnly(True)
        self.processes.setMaximumHeight(150)
        if self.unified_operator_mode:
            self.processes.hide()
            self.button("Dane techniczne i historia usług", lambda: self.workspace.show(4), layout)
        else:
            layout.addWidget(self.processes)


    def selected_service(self: Any) -> str:
        row = self.services_table.currentRow()
        return next((key for key, index in self.service_rows.items() if index == row), "")


    def inspect_service(self: Any, service: str) -> None:
        """One monitor read for every service; no parallel status-probe loop."""
        if service not in self.service_rows:
            raise StudioError("Nieznana usługa")
        self._ensure_monitor_window().refresh()


    def selected_service_action(self: Any, operation: str) -> None:
        service = self.selected_service()
        if not service:
            raise StudioError("Wybierz moduł")
        if operation == "inspect":
            self.inspect_service(service)
        elif service in {"runtime", "ollama", "gateway"}:
            self.refresh_service_controls()
            button = {"start": self.service_start_button, "stop": self.service_stop_button,
                      "restart": self.service_restart_button}.get(operation)
            if button is None or not button.isEnabled():
                raise StudioError("Operacja niedostępna. Sprawdź stan i właściciela usługi.")
            self.service(service, operation)
        else:
            raise StudioError("Ten moduł ma tylko diagnostykę; nie przejmuj obcego procesu")


    def refresh_service_controls(self: Any) -> None:
        service = self.selected_service()
        with self.core.lock:
            job = self.core.jobs.get("service:" + service)
            owned = (job is not None and job.proc is not None and not job.done.is_set()
                     and job.proc.poll() is None)
        running = service == "runtime" and self.quick_runtime_ready
        managed = service in {"ollama", "gateway"}
        self.service_start_button.setEnabled((service == "runtime" and not running) or (managed and not owned))
        self.service_start_button.setText("Połącz / Start CLI" if service == "ollama" else "Start")
        self.service_stop_button.setEnabled(running or (managed and owned))
        self.service_restart_button.setEnabled(running or (managed and owned))
        note = {
            "runtime": "kanoniczny daemon; Stop/Restart wymagają zweryfikowanej gotowości",
            "ollama": "Stop dotyczy wyłącznie procesu uruchomionego przez Studio",
            "gateway": "lokalny MCP 127.0.0.1, bez publicznej ekspozycji",
            "cloudflare": "publiczny HTTPS, tylko diagnostyka; wdrożenie i OAuth osobno",
            "supervisor": "tożsamość i heartbeat nadzorcy; bez przejmowania procesu",
            "memory": "oddzielna zdolność; stan techniczny nie potwierdza recall",
        }.get(service, "wybierz moduł")
        title = self.services_table.item(self.service_rows[service], 0).text() if service else "Wybierz usługę"
        self.service_selected_label.setText(title + " — " + note)


    def refresh_services(self: Any) -> None:
        """Explicitly refresh the same canonical Monitor Jaźni snapshot."""
        self._ensure_monitor_window().refresh()


    def service(self: Any, service: str, op: str) -> None:
        if service == "runtime":
            # Window.action owns the confirmation for every mutating lifecycle verb.
            self.action(op)
            return
        if op in {"stop", "restart"} or service == "cloudflare":
            if QMessageBox.question(self, "Zmiana usługi",
                    "Wykonać " + op + " dla " + service + "?") != QMessageBox.StandardButton.Yes:
                return
        if op == "start":
            job = self.core.ensure_ollama() if service == "ollama" else self.core.start_service(service)
            if service == "ollama" and job.key == "probe:ollama":
                # Existing app or CLI owns the configured port; observe it, do not adopt or spawn.
                self.show_log(job.key)
                return
        elif op == "stop":
            self.core.stop_owned("service:" + service)
        else:
            self.core.restart_service(service)
        self.show_log("service:" + service)


    def update_service_summary(self: Any, service: str, detail: str) -> None:
        """Legacy operator-job hints cannot override canonical monitor evidence."""
        if self.monitor_report is not None:
            return
        if service in self.statuses:
            self.statuses[service].setText(detail)
        if service in self.dashboard_statuses:
            self.dashboard_statuses[service].setText(service.upper() + ": " + detail)


    def refresh_service_table(self: Any) -> None:
        if self.monitor_report is not None:
            self.render_monitor_service_table()
            return
        from urllib.parse import urlsplit
        ports = {"runtime": str(urlsplit(self.core.settings.daemon_url).port), "ollama": str(self.core.settings.ollama_port or configured_ollama_port() or "—"),
                 "gateway": self.core.settings.mcp_port, "cloudflare": "HTTPS", "supervisor": "—", "memory": "—"}
        for service, row in self.service_rows.items():
            if (activity_item := self.services_table.item(row, 6)) is not None:
                activity_item.setText("—")
            observed = self.supervisor_observation if service == "supervisor" else self.workspace.observations.get(service, {})
            status = visual_state(service, observed if isinstance(observed, dict) else {})
            indicator = self.services_table.item(row, 0)
            if indicator is not None and indicator.data(Qt.ItemDataRole.UserRole) != status:
                indicator.setData(Qt.ItemDataRole.UserRole, status)
                pix = QPixmap(16, 16)
                pix.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pix)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#649ddd" if status == "ready" else COLORS[status]))
                painter.drawEllipse(3, 3, 10, 10)
                painter.end()
                indicator.setIcon(QIcon(pix))
                indicator.setToolTip(TITLES[status] + " (nie jest to dowód zaakceptowanej odpowiedzi)")
            pid = observed.get("pid")
            with self.core.lock:
                job = self.core.jobs.get("service:" + service)
                if job is not None and job.proc is not None and job.proc.poll() is None:
                    pid = job.pid
            ready = status == "ready"
            readiness = "potwierdzona" if ready else "niezweryfikowana"
            if service == "memory":
                if status == "ready":
                    readiness = "recall i ciągłość potwierdzone"
                elif status == "reachable":
                    readiness = "wyszukiwanie dostępne; ciągłość niepotwierdzona"
                elif self.memory_observed:
                    # A status_summary is evidence of a technical observation,
                    # not proof of search, continuity, or autobiographical recall.
                    readiness = "status techniczny"
                else:
                    readiness = "niezweryfikowana"
            if service in {"gateway", "cloudflare"} and status == "reachable":
                readiness = "endpoint/transport; pełna autoryzacja niepotwierdzona"
            if service == "ollama" and observed.get("endpoint_reachable") is True:
                readiness = ("API; generacja potwierdzona" if ready
                             else "API; brak testu generacji")
            for column, value in ((2, str(pid or "—")), (3, ports[service]), (4, readiness)):
                item = self.services_table.item(row, column)
                if item is not None and item.text() != value:
                    item.setText(value)
                    item.setToolTip(value)
            self.statuses[service].setToolTip(self.statuses[service].text())
        models = self.workspace.observations.get("ollama", {})
        if models:
            available = models.get("models", [])
            loaded = models.get("loaded_models", [])
            installed_text = ", ".join(name[:80] for name in available[:8] if isinstance(name, str)) if isinstance(available, list) else "niezweryfikowane"
            if models.get("loaded_models_state") == "verified" and isinstance(loaded, list):
                loaded_text = ", ".join(name[:80] for name in loaded[:8] if isinstance(name, str)) or "brak załadowanych"
            else:
                loaded_text = "brak potwierdzenia /api/ps"
            ownership = ("CLI uruchomione przez JSS" if models.get("jss_owned_process") is True
                         else "proces nieprzejęty przez JSS")
            self.models_summary.setText(
                "Modele zainstalowane: " + installed_text
                + "\nModele załadowane: " + loaded_text
                + "\nProces: " + ownership
                + "\nGeneracja: " + ("potwierdzona" if visual_state("ollama", models) == "ready" else "niezweryfikowana")
            )


    def _ensure_monitor_window(self: Any) -> Any:
        """One in-process MonitorWindow per JSS; no second application/process."""
        if self.monitor_window is None:
            from urllib.parse import urlsplit
            from tools.jazn_monitor.window import MonitorWindow

            port = urlsplit(self.core.settings.daemon_url).port or 8787
            try:
                monitor = MonitorWindow(
                    self.core.root, port, int(self.core.settings.ollama_port) if self.core.settings.ollama_port else None,
                    integrated=True, smoke=self.smoke, parent=self,
                    interval_seconds=int(self.core.settings.service_refresh_seconds),
                )
            except (OSError, ValueError, RuntimeError) as exc:
                raise StudioError(str(exc)) from exc
            monitor.snapshot_observed.connect(self.accept_monitor_snapshot)
            self.monitor_window = monitor
        return self.monitor_window

    def accept_monitor_snapshot(self: Any, report: object) -> None:
        """Accept only observations for this exact SYSTEM root."""
        from .monitor_bridge import validated_snapshot

        valid = validated_snapshot(report, self.core.root)
        if valid is None:
            return
        self.monitor_report = valid
        self.monitor_observed_at = time.monotonic()
        self.refresh_service_table()

    def render_monitor_service_table(self: Any) -> None:
        """No second status calculation: project the canonical monitor report."""
        from urllib.parse import urlsplit
        from tools.jazn_monitor.window import COLORS, LABELS, activity
        from .monitor_bridge import monitor_service, verified_daemon_pid

        report = self.monitor_report
        age = (time.monotonic() - self.monitor_observed_at
               if self.monitor_observed_at is not None else None)
        ports = {
            "runtime": str(urlsplit(self.core.settings.daemon_url).port or 8787),
            "ollama": str(self.core.settings.ollama_port or configured_ollama_port() or "—"), "gateway": self.core.settings.mcp_port,
            "cloudflare": "HTTPS", "supervisor": "—", "memory": "—",
        }
        for service, row in self.service_rows.items():
            state, detail = monitor_service(report, service, age_seconds=age)
            if service == "ollama" and state == "reachable" and self.core.generation_is_current():
                detail = detail.split("generacja niesprawdzona")[0] + "JSS potwierdził generację • " + self.core.settings.model
            daemon = (report.get("services", {}).get("Daemon Jaźni") or {}) if report else {}
            from .monitor_bridge import MAX_MONITOR_AGE_SECONDS, SERVICE_NAMES
            daemon_state = (daemon.get("state") if age is not None and 0 <= age <= MAX_MONITOR_AGE_SECONDS
                            and isinstance(daemon, dict) else "unknown")
            if service == "runtime" and report is not None:
                # Project the same expiring, root-validated snapshot as the row.
                verified = state == "ready" and daemon_state == "ready"
                self.sidebar_footnote.setText("Runtime • gotowy" if verified else "Runtime • gotowość niezweryfikowana")
                self.workbench_status.setText("Lokalne Studio • runtime gotowy" if verified else "Lokalne Studio • status niezweryfikowany")
            live = activity(SERVICE_NAMES.get(service) or "", state, str(daemon_state))
            label = LABELS[state] + " — " + detail
            if live != "—":
                label = live + " • " + label
            self.statuses[service].setText(label)
            self.statuses[service].setToolTip(detail)
            if service in self.dashboard_statuses:
                self.dashboard_statuses[service].setText(service.upper() + ": " + label)
            icon = self.services_table.item(row, 0)
            if icon is not None and icon.data(Qt.ItemDataRole.UserRole) != label:
                icon.setData(Qt.ItemDataRole.UserRole, label)
                pix = QPixmap(16, 16)
                pix.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pix)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
                color = "#42b883" if live in ("Działa", "API działa") else (
                    "#649ddd" if state == "ready" else COLORS[state])
                painter.setBrush(QColor(color))
                painter.drawEllipse(3, 3, 10, 10)
                painter.end()
                icon.setIcon(QIcon(pix))
                icon.setToolTip(label)
            pid = (verified_daemon_pid(report, age_seconds=age)
                   if service == "runtime" else None)
            for col, value in ((2, str(pid) if pid is not None else "—"),
                               (3, str(ports[service])), (4, LABELS[state]), (6, live)):
                item = self.services_table.item(row, col)
                if item is not None:
                    if item.text() != value:
                        item.setText(value)
                    hint = value + "\n" + detail
                    if item.toolTip() != hint:
                        item.setToolTip(hint)
        state, detail = monitor_service(report, "ollama", age_seconds=age)
        self.models_summary.setText(
            "Ollama: " + LABELS[state] + " — " + detail
            + "\nModele załadowane i test generacji wymagają osobnych dowodów. "
              "Podgląd procesów, zadań i finalizacji: Monitor Jaźni."
        )

    def open_service_status(self: Any) -> None:
        """Open the newer Jaźń Monitor itself; no legacy status dialog."""
        try:
            monitor = self._ensure_monitor_window()
        except StudioError as exc:
            QMessageBox.warning(self, "Monitor Jaźni", str(exc))
            return
        monitor.showNormal()
        monitor.raise_()
        monitor.activateWindow()
