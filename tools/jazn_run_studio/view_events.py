"""Events area of the JSS desktop workbench.

UI-only mixin. The Window owns widgets, the Controller owns processes and runtime.
An explicit dynamic host type prevents importing Window back into this module.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, replace
from pathlib import Path
from datetime import datetime, timezone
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

from .service_visual_state import visual_state


def _show_document(view: QPlainTextEdit, text: str) -> None:
    # setPlainText resets the selection, cursor and scroll position.
    if view.toPlainText() != text:
        scroll = view.verticalScrollBar()
        position = scroll.value()
        view.setPlainText(text)
        scroll.setValue(position)


def invalidate_runtime(host: Any) -> None:
    host.quick_runtime_ready = False
    host.quick_generation_ready = False
    host.workspace.observations.pop("runtime", None)
    host.update_service_summary("runtime", "Wymaga ponownego sprawdzenia")
    host.evidence.setText("Runtime: wymaga ponownego sprawdzenia")
    host.workbench_status.setText("Lokalne Studio • status niezweryfikowany")
    host.sidebar_footnote.setText("Runtime • gotowość niezweryfikowana")
    host.refresh_quick_start()


class EventViewMixin:
    def poll(self: Any) -> None:
        for _ in range(150):
            # A saturated log queue must not delay terminal state / chat-final
            # delivery. Overflow critical events are consumed first.
            try:
                key, kind, value = self.core.critical_events.get_nowait()
            except queue.Empty:
                try:
                    key, kind, value = self.core.events.get_nowait()
                except queue.Empty:
                    break
            if kind in {"evidence", "status_summary", "memory_evidence"}:
                if value.get("observed_daemon_url", self.core.settings.daemon_url) != self.core.settings.daemon_url:
                    continue
            if kind == "probe" and value.get("service") == "ollama":
                if value.get("selected_model", self.core.settings.model) != self.core.settings.model:
                    continue
                if value.get("generation_verified") is True and not self.core.generation_is_current():
                    value = {**value, "generation_verified": False}
            self.workspace.observe(key, kind, value)
            # The canonical MonitorWindow owns the one read-only snapshot.
            # Controller events remain technical diagnostics, never a second
            # JSS monitor feed or another source of readiness.
            if kind == "log":
                self.log_view(key).appendPlainText(str(value))
            elif kind == "memory_report":
                self.memory_panel.receive(key, value)
            elif kind == "status_summary":
                for name, label in self.dashboard_summary.items():
                    label.setText(self.core.redactor.text(str(value.get(name, "niezweryfikowane"))))
                self.quick_memory_status.setText(
                    "MEMORY: " + self.core.redactor.text(str(value.get("continuity", "niezweryfikowana")))
                )
                self.memory_observed = True
                self.update_service_summary("memory", str(value.get("memory", "niezweryfikowane")))
            elif kind == "evidence":
                yes = lambda flag: "tak" if flag is True else "niepotwierdzone"
                state = visual_state("runtime", value)
                ready = state == "ready"
                heading = ("Pracuje — zweryfikowany runtime" if ready else
                           "Zatrzymane — runtime nieaktywny" if state == "stopped" else
                           "Gotowość niezweryfikowana")
                detail = (heading + " • endpoint: " + yes(value.get("endpoint_reachable")) +
                    " • tożsamość procesu: " + yes(value.get("process_identity_confirmed")) +
                    " • gotowość rozmowy: " + yes(value.get("conversation_ready")))
                self.quick_runtime_ready = ready
                self.quick_generation_ready = ready and self.core.generation_is_current()
                if not ready:
                    self.step_hint.setToolTip(detail)
                self.refresh_quick_start()
                if value.get("root_matches") is False:
                    detail += " • BŁĄD: daemon należy do innego katalogu (np. aktywnego master)"
                if value.get("version_matches") is False:
                    detail += " • BŁĄD: uruchomiony daemon ma inną wersję SYSTEM"
                self.evidence.setText("Runtime: " + detail)
                self.update_service_summary("runtime", detail)
                # Header and sidebar show the *same* most recent runtime observation.
                self.sidebar_footnote.setText(
                    "Runtime • zweryfikowany; odpowiedź wymaga akceptacji"
                    if ready else "Runtime • gotowość niezweryfikowana"
                )
                self.workbench_status.setText(
                    "Lokalne Studio • runtime zweryfikowany"
                    if ready else "Lokalne Studio • status niezweryfikowany"
                )
            elif kind == "supervisor_evidence":
                self.supervisor_observation = dict(value) if isinstance(value, dict) else {}
                detail = ("Pracuje • potwierdzona tożsamość i heartbeat"
                          if self.supervisor_observation.get("ready") is True
                          else "Niezweryfikowany • sprawdź tożsamość i heartbeat")
                self.update_service_summary("supervisor", detail)
            elif kind == "probe":
                if key == "probe:ollama_generate":
                    self.quick_generation_ready = (
                        value.get("selected_model") == self.core.settings.model
                        and visual_state("ollama", value) == "ready"
                        and self.core.generation_is_current()
                    )
                    self.refresh_quick_start()
                service = value.get("service")
                if service in self.statuses:
                    visual = visual_state(str(service), value)
                    if visual == "error":
                        detail = "BŁĄD • potwierdzona awaria usługi"
                    elif visual == "ready":
                        detail = "Pracuje • gotowość usługi potwierdzona; finalizacja Jaźni osobno"
                    elif visual == "reachable":
                        detail = ("Ollama API odpowiada • generacja osobno"
                                  if service == "ollama" else
                                  "Usługa dostępna technicznie • pełna gotowość niepotwierdzona")
                    elif visual == "stopped":
                        detail = "Usługa zatrzymana • nie oznacza awarii SYSTEM"
                    else:
                        detail = "Nieskonfigurowana / niezweryfikowana • sprawdź ustawienia i probe"
                    self.update_service_summary(str(service), detail)
                if value.get("monitor_only") is True:
                    if service == "ollama" and self.core.settings.ollama_auto == "1" and isinstance(value.get("models"), list):
                        self.set_settings_installed_models(value["models"])
                    # A passive service ping is not a model-selection or
                    # chat-generation event. It must never replace the
                    # pending chat state or erase an explicit generation gate.
                    continue
                if service == "ollama":
                    names = value.get("models", [])
                    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                        self._record_chat_diagnostic("Nieprawidłowa lista modeli Ollama.")
                        continue
                    selector = self.chat_model_selector
                    previous = selector.blockSignals(True)
                    try:
                        selector.clear()
                        selector.addItem("Wybierz dostępny model…", "")
                        for name in names:
                            selector.addItem(name, name)
                        index = selector.findData(self.core.settings.model)
                        selector.setCurrentIndex(max(0, index))
                    finally:
                        selector.blockSignals(previous)
                    self.local_acceptance_panel.set_installed_models(names, self.core.settings.model)
                    self.set_settings_installed_models(names)
                    if self.setup_wizard is not None:
                        self.setup_wizard.set_installed_models(names)
                    if not names:
                        self._record_chat_diagnostic(
                            "Ollama odpowiada, lecz nie widzi żadnego modelu. W JSS wybierz Ustawienia → Modele → Katalog modeli Ollama. Dla zewnętrznej aplikacji sprawdź Model location w Ollamie.")
                    else:
                        self._record_chat_diagnostic(
                            "Modele Ollama: " + ", ".join(names) + ". Generacja: " +
                            ("potwierdzona w API (nie jest to odpowiedź Jaźni)." if value.get("generation_verified") is True
                             else "niezweryfikowana.")
                        )
            elif kind == "chat_state":
                message = str(value)
                self._record_chat_diagnostic(message)
                chat = self.core.chat
                self.close_failed_chat_button.setEnabled(bool(
                    chat and self._terminal_failure_inflight is None and chat.can_resolve_terminal_failure()))
                if (chat is not None and self._chat_activity_request is not None
                        and message == "Nie wysłano wiadomości — brak dowodu przyjęcia: " + self._chat_activity_request):
                    self._end_chat_activity("Nie wysłano wiadomości — sprawdź Historię operacji.")
                elif (chat is not None and self._chat_activity_request == chat.pending
                        and self._chat_activity_request is not None):
                    # A finished/uncertain attempt is not ongoing generation.
                    # Keep the original request and checkpoint for manual
                    # settlement; never present unaccepted text as Łatka.
                    if chat.can_resolve_terminal_failure():
                        self.chat_controls_toggle.setChecked(True)
                        self.chat_history_toggle.setChecked(True)
                        reason = "Model nie odpowiedział na czas." if "model_request_timeout" in message else (
                            "Model osiągnął limit tokenów. Odpowiedź była niepełna." if "model_output_limit_reached" in message else "Rozmowa przerwana.")
                        self._end_chat_activity(reason + " Wybierz Zamknij nieudaną turę, aby zapisać raport. Szczegóły w Historii operacji.")
                    elif message.startswith((
                        "Błąd transportu", "Runtime zgłosił błąd",
                        "Brak zaakceptowanej", "Transport zamknięty",
                        "Oczekiwanie przekroczyło", "Wynik nadal oczekuje",
                        "Potwierdzona nieudana tura",
                    )):
                        self._end_chat_activity(
                            "Wynik nierozstrzygnięty — sprawdź Historię operacji.")
            elif kind == "chat_final":
                self._chat_history_generation += 1
                self.conversation.append_message(
                    "assistant", value["text"],
                    timestamp=datetime.now(timezone.utc),
                    timestamp_kind="odebrano i wyświetlono")
                # A checkpoint is acknowledged only after the actual GUI append.
                # Without this ACK a restart can poll the same canonical result.
                try:
                    if self.core.chat is None:
                        raise StudioError("Transport rozmowy nie jest dostępny")
                    self.core.chat.acknowledge_final(value["request_id"])
                except (OSError, StudioError):
                    self._end_chat_activity(
                        "Potwierdzenie wyświetlenia nieudane — zobacz Historię operacji.")
                    self._record_chat_diagnostic(
                        "Wynik pokazano, lecz nie zapisano potwierdzenia. Wznów ten sam request_id.")
                else:
                    self.core.confirm_visible_turn(value)
                    self._end_chat_activity()
                    self._record_chat_diagnostic(
                        "Zaakceptowano wynik • tura " + str(value["turn_id"]) +
                        " • ślad " + str(value["trace_id"]))
            elif kind == "helper":
                if key == "helper:version-inspect:":
                    self.version_panel.receive(value)
                    continue
                if key in {
                    "helper:profile-paths:", "helper:profile-validate:",
                    "helper:profile-preview:", "helper:profile-restore:", "helper:profile-migrate:",
                }:
                    self.configuration_panel.receive(key, value)
                    continue
                if key in {"helper:profile-read:", "helper:profile-save:"}:
                    self.configuration_panel.receive(key, value)
                    # Preserve the existing Settings profile editor compatibility.
                if key.startswith("helper:preview:"):
                    if key.removeprefix("helper:preview:") != self.schema_key:
                        continue
                    try:
                        current = self.operation_payload()
                        fingerprint = preview_fingerprint(current)
                    except ValueError:
                        continue
                    if (isinstance(value, dict) and value.get("schema") == "jazn_studio_command_preview/v1"
                            and value.get("fingerprint") == fingerprint
                            and value.get("path") == current["path"]
                            and type(value.get("argument_count")) is int
                            and value.get("execution_performed") is False
                            and value.get("requires_confirmation") is True):
                        self.preview_approved = fingerprint
                        self.preview_note.setText("Plan sprawdzony: " + " / ".join(value["path"]) +
                            " • argumentów: " + str(value["argument_count"]) +
                            ". Przed wykonaniem zostaniesz poproszony o potwierdzenie.")
                    continue
                if key.startswith("helper:schema:"):
                    if key.split(":", 2)[2] != self.studio_choice.currentData():
                        continue
                    self.schema_key = key.split(":", 2)[2]
                    self.command_schema = value
                    self.operation.blockSignals(True)
                    self.operation.clear()
                    self.operation.addItems([" / ".join(c["path"]) for c in value])
                    self.operation.blockSignals(False)
                    self.render_operation()
                    self.execute_button.setEnabled(bool(value))
                elif key in {"helper:profile-read:", "helper:profile-save:"}:
                    self.profile_digest = value["digest"]
                    while self.profile_form.rowCount():
                        self.profile_form.removeRow(0)
                    self.profile_widgets.clear()
                    for field in value["fields"]:
                        if field["choices"]:
                            widget = QComboBox()
                            widget.addItems([""] + field["choices"])
                            widget.setCurrentText(value["values"].get(field["key"], ""))
                        else:
                            widget = QLineEdit(value["values"].get(field["key"], ""))
                        widget.setToolTip(field["hint"])
                        self.profile_widgets[field["key"]] = widget
                        self.profile_form.addRow(field["title"], widget)
            elif kind == "state":
                if key == "helper:preview:" + self.schema_key and value.get("state") in {"failed", "stopped"}:
                    self.invalidate_operation_preview()
                    self.preview_note.setText("Nie zatwierdzono planu. Sprawdź argumenty i panel problemów.")
                if key == "helper:version-inspect:":
                    self.version_panel.receive_state(value)
                if key.startswith("helper:profile-"):
                    self.configuration_panel.receive_state(key, value)
                if value.get("state") in {"succeeded", "failed", "stopped"}:
                    result = ("Ukończono" if value["state"] == "succeeded"
                              else "Zatrzymano" if value["state"] == "stopped" else "BŁĄD")
                    reason = self.core.redactor.text(str(value.get("error") or ""))
                    line = key + " • " + result + ((" • " + reason) if reason else "")
                    self.dashboard_last_operation.setText("Ostatnia operacja: " + line)
                    self.log_view("Zdarzenia").appendPlainText(line)
                    if value["state"] == "failed":
                        self.log_view("Błędy").appendPlainText(line)
                if (key in {"chat", "chat:resume"} and
                        value.get("state") in {"failed", "stopped"} and
                        self._chat_activity_request is not None):
                    self._end_chat_activity(
                        "Transport przerwany — sprawdź Historię operacji.")
                if key.startswith("service:ollama"):
                    self.quick_generation_ready = False
                    self.refresh_quick_start()
                if key in {"start", "stop", "restart"}:
                    # A lifecycle transition invalidates previously observed readiness.
                    invalidate_runtime(self)
                if key.startswith("probe:ollama_generate") and value.get("state") == "failed":
                    self.quick_generation_ready = False
                    self.refresh_quick_start()
                if key.startswith("memory:p1:"):
                    self.memory_panel.receive_state(key, value)
                self.statusBar().showMessage(key + ": " + value["state"] + (" / " + value["error"] if value["error"] else ""))
                service = key.removeprefix("service:")
                if service in self.statuses and key.startswith("service:"):
                    state = str(value["state"])
                    if state == "failed":
                        detail = "BŁĄD • " + str(value.get("error") or "niepowodzenie")
                    elif state == "stopped":
                        detail = "Zatrzymane • proces należący do Studio; stan obcej usługi niezweryfikowany"
                    else:
                        detail = ("Pracuje proces" if state == "running" else "Proces: " + state) + " • PID " + str(value.get("pid")) + " • gotowość funkcji niezweryfikowana"
                    self.update_service_summary(service, detail)
                elif key in {"start", "stop", "restart"}:
                    state = str(value["state"])
                    if state == "failed":
                        detail = "BŁĄD • " + str(value.get("error") or "operacja nieudana")
                    else:
                        detail = "Operacja " + key + ": " + state + " • odśwież status, aby potwierdzić gotowość"
                    self.update_service_summary("runtime", detail)
                elif key == "supervisor" and value["state"] == "failed":
                    self.supervisor_observation = {}
                    self.update_service_summary("supervisor", "BŁĄD odczytu • niezweryfikowany")
                elif key.startswith("probe:") and value["state"] == "failed":
                    service = key.removeprefix("probe:")
                    self.update_service_summary(service, "BŁĄD testu • " + str(value.get("error") or "niepowodzenie"))
        with self.core.lock:
            snapshots = [j.snapshot() for j in self.core.jobs.values()]
        if not self.unified_operator_mode:
            _show_document(self.processes, json.dumps(snapshots, ensure_ascii=False, indent=2))
        models = self.workspace.observations.get("ollama", {})
        if (self.quick_generation_ready or models.get("generation_verified") is True) and not self.core.generation_is_current():
            self.quick_generation_ready = False
            if models.get("generation_verified") is True:
                models["generation_verified"] = False
                self.update_service_summary("ollama", "Test generacji nieaktualny")
            self.refresh_quick_start()
        self.workspace.refresh()
        self.refresh_service_table()
        self.refresh_service_controls()
        self.refresh_connection_checks()
        if self.pages.currentWidget() is self.developer_page:
            public = {"jobs": snapshots, "services": self.workspace.observations,
                      "accepted_visible_turn": True if self.core.accepted_turn_proof else None}
            _show_document(self.developer_details, self.core.redactor.text(json.dumps(public, ensure_ascii=False, indent=2)))
