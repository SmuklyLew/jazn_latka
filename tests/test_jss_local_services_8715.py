"""Operator configuration, passive status and process isolation."""
from pathlib import Path
import os
import socket

import pytest

from tools.jazn_run_studio import core
from tools.jazn_installer import Plan, configure_installation


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "system"
    (folder / "latka_jazn").mkdir(parents=True)
    for name in ("run.py", "main.py", "latka_jazn/version.py"):
        (folder / name).touch()
    return folder


@pytest.mark.parametrize("data", [
    {"ollama_port": "99999"}, {"ollama_port": "0"}, {"ollama_port": "8080"},
    {"ollama_port": "8787"}, {"ollama_host": "0.0.0.0"}, {"ollama_auto": "yes"},
    {"ollama_models": "relative"}
])
def test_bad_options(data):
    with pytest.raises(core.StudioError):
        core.Settings.validate(data)


def test_installer_and_cli(root, tmp_path, monkeypatch):
    from latka_jazn.core.system_config import apply_system_config
    monkeypatch.delenv("JAZN_MEMORY_ROOT", raising=False)
    monkeypatch.delenv("JAZN_RUNTIME_WORKSPACE_DIR", raising=False)
    models = tmp_path / "models Ł"
    models.mkdir()
    memory = tmp_path / "memory"
    memory.mkdir()
    with socket.socket() as a, socket.socket() as b:
        a.bind(("127.0.0.1", 0))
        b.bind(("127.0.0.1", 0))
        ports = str(a.getsockname()[1]), str(b.getsockname()[1])
    plan = Plan(destination=str(root), memory_root=str(memory), daemon_port=ports[0],
                mcp_port=ports[1], ollama_port="12420", ollama_models=str(models), ollama_auto="0")
    configure_installation(root, plan)
    settings, _ = core.load_settings(root)
    assert settings.ollama_auto == "0"
    assert settings.api_base() == "http://127.0.0.1:12420"
    env = {}
    apply_system_config(root, env)
    assert env["JAZN_MEMORY_ROOT"] == str(memory)
    assert list(memory.iterdir()) == []
    controller = core.Controller(root, settings)
    assert controller.child_environment(profile=True)["JAZN_OLLAMA_BASE_URL"] == settings.api_base()
    original = os.environ.get("OLLAMA_MODELS")
    child = {}
    def capture(argv, **kwargs):
        child.update(kwargs["env"])
        raise OSError("no real process")
    monkeypatch.setattr(core, "spawn", capture)
    controller._run(core.Job("service:ollama"), ["ollama", "serve"], None)
    assert child["OLLAMA_MODELS"] == str(models)
    assert child["OLLAMA_HOST"] == "127.0.0.1:12420"
    assert os.environ.get("OLLAMA_MODELS") == original
    models.rmdir()
    assert core.load_settings(root)[0].ollama_models == str(models)
    with pytest.raises(core.StudioError):
        settings.validate_ollama()


def test_existing_api_is_only_probed(root, monkeypatch):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        settings = core.Settings(ollama_port=str(sock.getsockname()[1]))
        controller = core.Controller(root, settings)
        monkeypatch.setattr(controller, "start_service", lambda *_: pytest.fail("duplicate service"))
        monkeypatch.setattr(controller, "probe", lambda key: key)
        assert controller.ensure_ollama() == "ollama"


def test_qt_options_and_activity(root, tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    from tools.jazn_run_studio.window import Window
    from tools.jazn_monitor.window import activity
    app = QApplication.instance() or QApplication([])
    window = Window(core.Controller(root, core.Settings()), smoke=True)
    try:
        header = window.services_table.horizontalHeaderItem(6)
        assert header is not None and header.text() == "Działanie"
        assert activity("Runtime Core", "ready", "unknown") == "Brak potwierdzenia"
        assert activity("Runtime Core", "unavailable", "ready") == "Działa"
        assert activity("Ollama", "reachable", "unknown") == "API działa"
        memory = tmp_path / "my memory"
        memory.mkdir()
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(memory))
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
        window.pick_memory_root()
        assert window.memory_location.text() == str(memory)
        window.fields["ollama_port"].setText("12421")
        window.ollama_auto.setChecked(False)
        window.save()
        settings, _ = core.load_settings(root)
        assert settings.ollama_port == "12421" and settings.ollama_auto == "0"
        assert core.read_system_config(root).values["JAZN_MEMORY_ROOT"] == str(memory)
    finally:
        window.close()
        app.processEvents()
