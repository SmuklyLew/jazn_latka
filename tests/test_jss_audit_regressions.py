"""Offline JSS regressions. Temporary roots only, no running services or model."""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.jazn_run_studio.chat import ChatClient
from tools.jazn_run_studio.core import Controller, Settings, StudioError, daemon_evidence, settings_path
from tools.jazn_run_studio.monitor_bridge import validated_snapshot


def snapshot(root):
    return {"selected_root": str(root), "schema_version": "jazn_monitor_snapshot/v1",
            "observation_only": True, "services": {"Runtime Core": {"state": "ready"}}}


class LocalRoot(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "Studio"
        (self.root / "latka_jazn").mkdir(parents=True)
        for name in ("run.py", "main.py", "latka_jazn/version.py"):
            (self.root / name).touch()
        self.core = Controller(self.root, Settings(model="local", theme="dark"))
        self.addCleanup(self.core.close)


class TestDiagnostics(LocalRoot):
    def test_different_case_distinct_roots(self):
        other = self.root.with_name("studio")
        if other.exists():
            self.skipTest("case-insensitive filesystem")
        other.mkdir()
        self.assertIsNone(validated_snapshot(snapshot(other), self.root))
        self.assertIsNotNone(validated_snapshot(snapshot(self.root), self.root))

    def test_relative_root_is_not_installation_identity(self):
        self.assertIsNone(validated_snapshot(snapshot("."), Path.cwd()))
        self.assertFalse(daemon_evidence({"root": "."}, expected_root=Path.cwd())["root_matches"])

    def test_invalid_root_does_not_abort_status_worker(self):
        self.assertFalse(daemon_evidence({"root": "/bad\0path"}, expected_root=self.root)["root_matches"])

    def test_explicit_chat_denial_wins_over_legacy_fallback(self):
        data = {"operational_state": "active_ready", "runtime_core_ready": True,
                "daemon": {"readiness_state": "ready"}}
        self.assertTrue(daemon_evidence(data)["conversation_ready"])
        for flag in (False, None, "false"):
            data["capability_matrix"] = {"conversation_ready": flag}
            self.assertFalse(daemon_evidence(data)["conversation_ready"])

    def test_bad_checkpoint_is_controlled_and_preserved(self):
        path = settings_path(self.root).with_name("chat-checkpoint.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        for data in ([], 1, None, {}, {"session_id": 42}, {"session_id": "valid", "request_id": []},
                     {"daemon_url": self.core.settings.daemon_url}, {"session_id": None}):
            with self.subTest(data=data):
                raw = json.dumps(data).encode()
                path.write_bytes(raw)
                with self.assertRaises(StudioError):
                    ChatClient(self.core)
                self.assertEqual(path.read_bytes(), raw)

    def test_settings_endpoint_works_in_session_catalog(self):
        from tools.jazn_run_studio.chat_session_catalog import remember_session
        settings = Settings.validate({"daemon_url": "http://127.0.0.1:8787/"})
        row = remember_session(self.root, "studio-123", settings.daemon_url)[0]
        self.assertEqual(row["daemon_url"], "http://127.0.0.1:8787")


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6
except ModuleNotFoundError:
    PySide6 = None


@unittest.skipIf(PySide6 is None, "requires Qt for Python")
class TestWindow(LocalRoot):
    def setUp(self):
        super().setUp()
        from PySide6.QtWidgets import QApplication
        from tools.jazn_run_studio.window import Window
        self.app = QApplication.instance() or QApplication([])
        self.w = Window(self.core, smoke=True)
        self.addCleanup(self.w.close)

    def test_versions_menu_reaches_native_page(self):
        action = next(a for a in self.w.workbench.commands if a.text() == "Wersje i metadane")
        action.trigger()
        self.assertEqual(self.w.current_section.text(), "Wersje Qt")

    def test_inactive_never_green(self):
        data = dict.fromkeys(("endpoint_reachable", "process_identity_confirmed", "endpoint_identity_matches",
                              "heartbeat_fresh", "conversation_ready", "root_matches", "version_matches"), True)
        for state, ready in (("active_trusted", True), ("inactive", False)):
            self.core.emit("status", "evidence", {"active_state": state, **data})
            self.w.poll()
            self.assertEqual(self.w.quick_runtime_ready, ready)
            self.assertEqual("runtime zweryfikowany" in self.w.workbench_status.text(), ready)
            row = self.w.service_rows["runtime"]
            cell = self.w.services_table.item(row, 4)
            assert cell is not None
            self.assertEqual(cell.text() == "potwierdzona", ready)

    def test_model_change_rejects_delayed_probe(self):
        self.core.emit("probe:ollama_generate", "probe", {
            "service": "ollama", "selected_model": "other", "models": ["other"],
            "endpoint_reachable": True, "selected_model_present": True, "generation_verified": True})
        self.w.poll()
        self.assertFalse(self.w.quick_generation_ready)
        self.assertNotIn("ollama", self.w.workspace.observations)

    def test_monitor_change_drops_old_port(self):
        monitor = self.w._ensure_monitor_window()
        monitor.apply_snapshot(snapshot(self.root))
        self.w.apply_settings(replace(self.core.settings, daemon_url="http://127.0.0.1:9898"))
        self.assertEqual(monitor.daemon_port, 9898)
        self.assertIsNone(self.w.monitor_report)
        self.assertNotIn("Gotowe", self.w.statuses["runtime"].text())

    def test_idle_poll_preserves_text_selection(self):
        self.w.navigate("Developer")
        self.w.poll()
        self.w.developer_details.selectAll()
        self.w.poll()
        self.assertTrue(self.w.developer_details.textCursor().hasSelection())

    def test_bad_checkpoint_does_not_break_sidebar(self):
        path = settings_path(self.root).with_name("chat-checkpoint.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[]", encoding="utf-8")
        self.w.refresh_local_conversations()
        self.assertEqual(path.read_text(encoding="utf-8"), "[]")

    def test_preview_error_ends_pending_state(self):
        key = str(self.w.studio_choice.currentData())
        self.w.schema_key = key
        self.w.preview_note.setText("Walidacja planu przez kanoniczny parser trwa…")
        self.core.emit("helper:preview:" + key, "state", {"state": "failed", "error": "invalid"})
        self.w.poll()
        self.assertNotIn("trwa", self.w.preview_note.text())
        self.assertFalse(self.w.preview_approved)

    def test_recheck_plan_after_confirmation(self):
        from PySide6.QtWidgets import QMessageBox
        from tools.jazn_run_studio.studio_worker import preview_fingerprint
        key = str(self.w.studio_choice.currentData())
        self.core.emit("helper:schema:" + key, "helper", [{"path": ["read"], "fields": []}])
        self.w.poll()
        self.w.preview_approved = preview_fingerprint(self.w.operation_payload())

        def confirm(*args):
            self.w.invalidate_operation_preview()
            return QMessageBox.StandardButton.Yes

        with patch.object(QMessageBox, "question", confirm), patch.object(self.core, "studio_helper") as launch:
            with self.assertRaises(StudioError):
                self.w.execute_operation()
            launch.assert_not_called()

    def test_chat_search_shows_matching_pages(self):
        self.w.navigate("Czat lokalny")
        self.w.section_search.setText("wersje")
        self.assertFalse(self.w.nav.isHidden())
        self.w.select_search_result()
        self.assertEqual(self.w.current_section.text(), "Wersje Qt")

    def test_menu_cannot_bypass_runtime_stop_control(self):
        self.w.services_table.selectRow(self.w.service_rows["runtime"])
        self.assertFalse(self.w.service_stop_button.isEnabled())
        with patch.object(self.w, "service") as operation:
            with self.assertRaises(StudioError):
                self.w.selected_service_action("stop")
            operation.assert_not_called()

    def test_monitor_shutdown_never_waits_on_ui_thread(self):
        from unittest.mock import Mock
        monitor = self.w._ensure_monitor_window()
        worker = Mock()
        worker.isRunning.return_value = True
        monitor._worker = worker
        try:
            self.assertFalse(monitor.shutdown())
            worker.wait.assert_not_called()
        finally:
            monitor._worker = None
        self.assertTrue(monitor.shutdown())

    def test_expired_generation_is_not_a_chat_permit(self):
        import time
        from tools.jazn_run_studio.core import OLLAMA_GENERATION_PROOF_SECONDS
        from latka_jazn.core.ollama_endpoint import configured_ollama_port
        self.w.quick_runtime_ready = self.w.quick_generation_ready = True
        self.core.ollama_generation_endpoint = str(configured_ollama_port())
        self.core.ollama_generation_proof = ("local", time.monotonic())
        self.assertTrue(self.core.generation_is_current())
        self.core.ollama_generation_proof = ("local", time.monotonic() - OLLAMA_GENERATION_PROOF_SECONDS - 1)
        with patch.object(self.core, "connect_chat") as connect:
            with self.assertRaises(StudioError):
                self.w.connect_local_chat()
            connect.assert_not_called()
        self.w.poll()
        self.assertFalse(self.w.quick_generation_ready)

    def test_queued_old_endpoint_cannot_restore_ready(self):
        data = dict.fromkeys(("endpoint_reachable", "process_identity_confirmed", "endpoint_identity_matches",
                              "heartbeat_fresh", "conversation_ready", "root_matches", "version_matches"), True)
        self.core.emit("status", "evidence", {**data, "active_state": "active_trusted",
                                                 "observed_daemon_url": "http://127.0.0.1:9999"})
        self.w.poll()
        self.assertFalse(self.w.quick_runtime_ready)

    def test_preserve_unsaved_draft_on_chat_model_selection(self):
        self.w.fields["mcp_port"].setText("8999")
        self.w.chat_model_selector.addItem("other", "other")
        self.w.chat_model_selector.setCurrentIndex(self.w.chat_model_selector.findData("other"))
        with self.assertRaises(StudioError):
            self.w.select_local_model()
        self.assertEqual(self.w.fields["mcp_port"].text(), "8999")
        self.assertEqual(self.core.settings.model, "local")

    def test_history_result_cannot_overwrite_newer_send(self):
        from unittest.mock import Mock
        self.core.chat = Mock(session_id="test", pending=None)
        self.core.chat.send.return_value = "turn"
        self.w._selected_chat_session_id = "test"
        generation = self.w._chat_history_generation
        self.w.message.setPlainText("test")
        with patch.object(self.w, "_remember_active_chat_session"):
            self.w.send_chat()
        with patch.object(self.w.conversation, "clear") as clear:
            self.w._present_chat_history("test", generation, {"session_id": "test", "turns": []})
            clear.assert_not_called()

    def test_inflight_probe_cannot_restore_previous_port(self):
        from threading import Event
        from time import monotonic
        from PySide6.QtTest import QTest
        monitor = self.w._ensure_monitor_window()
        entered, release = Event(), Event()

        def probe(*args, **kwargs):
            entered.set()
            release.wait(3)
            return snapshot(self.root)

        with patch("tools.jazn_monitor.window.snapshot", probe):
            monitor.refresh()
            try:
                self.assertTrue(entered.wait(2))
                self.w.apply_settings(replace(self.core.settings, daemon_url="http://127.0.0.1:9898"))
            finally:
                release.set()
            deadline = monotonic() + 4
            while monitor._worker is not None and monotonic() < deadline:
                QTest.qWait(20)
        self.assertIsNone(monitor._worker)
        self.assertIsNone(self.w.monitor_report)

    def test_route_change_during_pending_chat_is_rejected_before_save(self):
        from types import SimpleNamespace
        self.core.chat = SimpleNamespace(pending="existing-request")
        with patch("tools.jazn_run_studio.view_settings.save_settings") as save:
            with self.assertRaises(StudioError):
                self.w.apply_settings(replace(self.core.settings, daemon_url="http://127.0.0.1:9898"))
            save.assert_not_called()
        self.assertEqual(self.core.chat.pending, "existing-request")
        self.core.chat = None

    def test_status_fields_display_literal_text(self):
        from PySide6.QtCore import Qt
        for label in (self.w.quick_memory_status, self.w.models_summary, *self.w.dashboard_statuses.values(),
                      *self.w.connection_checks.values()):
            self.assertEqual(label.textFormat(), Qt.TextFormat.PlainText)
