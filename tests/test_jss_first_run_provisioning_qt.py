"""First-run JSS offers only official Ollama download and explicit model pull.

The original v127.23.1 installer tests are preserved in tests/archive.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
from tools.jazn_run_studio import first_run
from tools.jazn_run_studio.core import Controller, Settings
from tools.jazn_run_studio.window import Window
from tools.jazn_run_studio.first_run import SetupWizard


@pytest.fixture
def window(tmp_path: Path):
    app = QApplication.instance() or QApplication([])
    (tmp_path / "latka_jazn").mkdir()
    (tmp_path / "latka_jazn" / "version.py").touch()
    (tmp_path / "run.py").touch()
    (tmp_path / "main.py").touch()
    core = Controller(tmp_path, Settings(theme="dark"))
    widget = Window(core, smoke=True)
    widget.show()
    yield widget
    widget.close()
    app.processEvents()


def _wizard(window) -> SetupWizard:
    wizard = SetupWizard(window.core, lambda _settings: None, lambda _scope: None, window)
    wizard.timer.stop()
    return wizard


def test_wizard_has_no_python_package_or_duplicate_ollama_server_installers(window) -> None:
    wizard = _wizard(window)
    labels = {button.text() for button in wizard.findChildren(QPushButton)}
    assert wizard.table.columnCount() == 4
    assert len(wizard.pageIds()) == 2
    assert not hasattr(wizard, "models_to_download")
    assert not any(label.startswith(("Pobierz", "Zainstaluj")) for label in labels)
    assert not hasattr(wizard, "open_official_ollama_download")
    assert not any(
        label in labels for label in (
            "Zainstaluj Python 3.14 (WinGet)",
            "Utwórz lub sprawdź ROOT/.venv",
            "Pobierz biblioteki terminala + JSS (online)",
            "Zainstaluj zweryfikowane biblioteki (offline)",
            "Zainstaluj Ollamę (WinGet)",
            "Uruchom Ollamę jako usługę CLI",
            "Uruchom aplikację Ollama",
        )
    )
    wizard.close()


def test_only_installed_model_selection_without_provisioning(window):
    wizard = _wizard(window)
    assert not hasattr(wizard, "provision")
    assert not hasattr(wizard, "_start_provision_process")
    wizard.set_installed_models(["gemma3:latest", "qwen3.8:27b"])
    wizard.model_selector.setCurrentIndex(wizard.model_selector.findData("qwen3.8:27b"))
    assert wizard.model.text() == "qwen3.8:27b"
    assert not wizard.consent.isChecked()
    wizard.close()


def test_dashboard_only_offers_chat_after_both_checks(window):
    window.refresh_quick_start()
    assert window.next_step.text().startswith("1.")
    window.quick_runtime_ready = True
    window.refresh_quick_start()
    assert window.next_step.text().startswith("2.")
    window.core.settings = Settings(model="qwen3.8:27b")
    window.quick_generation_ready = True
    window.refresh_quick_start()
    assert window.next_step.text().startswith("3.")


def test_qwen_budget_preserves_explicit_limits(window, monkeypatch):
    for key in ("JAZN_MODEL_TIMEOUT", "JAZN_TURN_TIMEOUT", "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS"):
        monkeypatch.delenv(key, raising=False)
    window.core.settings = Settings(model="qwen3.8:27b")
    env = window.core.child_environment(profile=True)
    model = int(env["JAZN_MODEL_TIMEOUT"])
    assert model == 515
    assert model < int(env["JAZN_RUNTIME_TURN_TIMEOUT_SECONDS"]) < model + 30
    monkeypatch.setenv("JAZN_MODEL_MAX_OUTPUT_TOKENS", "256")
    assert int(window.core.child_environment(profile=True)["JAZN_MODEL_TIMEOUT"]) == 379
    assert "JAZN_MODEL_TIMEOUT" not in window.core.child_environment()
    monkeypatch.setenv("JAZN_TURN_TIMEOUT", "30")
    assert "JAZN_MODEL_TIMEOUT" not in window.core.child_environment(profile=True)


def test_reports_do_not_expose_conversation_or_session(window, monkeypatch):
    from PySide6.QtWidgets import QDialog, QPlainTextEdit
    from tools.jazn_run_studio.core import settings_path
    import json
    folder = settings_path(window.core.root).parent
    folder.mkdir(parents=True, exist_ok=True)
    name = "chat-terminal-failure-studio-turn-" + "a" * 32 + ".json"
    (folder / name).write_text(json.dumps({
        "schema_version": "jss_chat_failed_ack/v1", "error_code": "model_request_timeout",
        "operator_acknowledged_at_utc": "2026-12-27T18:55:30+00:00", "session_id": "DO_NOT_COPY",
        "message": "PRIVATE_TEXT",
    }), encoding="utf-8")
    outputs = []
    monkeypatch.setattr(QDialog, "exec", lambda d: outputs.append(d.findChild(QPlainTextEdit).toPlainText()))
    window.show_failure_reports()
    assert "model_request_timeout" in outputs[0] and name in outputs[0]
    assert "DO_NOT_COPY" not in outputs[0] and "PRIVATE_TEXT" not in outputs[0]
