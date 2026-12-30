"""In-place provisioning must not deploy or replace a fetched SYSTEM."""
import sys
import pytest
from tools import jazn_installer as engine


@pytest.fixture(autouse=True)
def isolated_memory(monkeypatch):
    for key in ("JAZN_MEMORY_ROOT", "JAZN_RUNTIME_WORKSPACE_DIR", "JAZN_MEMORY_TIER_DB"):
        monkeypatch.delenv(key, raising=False)


def test_perform_stays_at_source(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    monkeypatch.setattr(engine.setup, "ROOT", root)
    monkeypatch.chdir(tmp_path)
    checked = []
    monkeypatch.setattr(engine, "integrity", checked.append)
    monkeypatch.setattr(engine, "deploy", lambda *a: pytest.fail("unexpected copy"))
    monkeypatch.setattr(engine, "verify_or_install", lambda folder, plan, log: folder)
    plan = engine.Plan(mode=engine.IN_PLACE, destination=str(root))
    assert engine.perform(plan, print) == root
    assert checked == [root]
    assert list(tmp_path.iterdir()) == [root]
    with pytest.raises(engine.Error):
        engine.Plan(mode=engine.IN_PLACE, destination=str(tmp_path)).validate(root)
    with pytest.raises(engine.Error):
        engine.Plan(mode=engine.IN_PLACE, destination=str(root), memory_root=str(root / "private"),
                    create_memory=True).validate(root)


def test_configured_root_keeps_memory(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "main.py").write_text("# test")
    external = tmp_path / "memory"
    plan = engine.Plan(mode=engine.IN_PLACE, destination=str(root),
                       memory_root=str(external), create_memory=True)
    plan.validate(root)
    engine.configure_installation(root, plan)
    assert engine.configured_root(root)
    engine.Plan(mode=engine.IN_PLACE, destination=str(root)).validate(root)
    with pytest.raises(engine.Error, match="ustawienia"):
        engine.Plan(mode=engine.IN_PLACE, destination=str(root), model="other:1").validate(root)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop")
def test_root_wizard(tmp_path, monkeypatch):
    from tools import jazn_wizard as ui
    monkeypatch.setattr(ui.setup, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["install.py"])
    app = ui.Wizard()
    try:
        app.window.withdraw()
        assert app.mode.get() == engine.IN_PLACE
        app.page = "folder"
        app.render()
        app.destination.set(str(tmp_path / "elsewhere"))
        assert app.build_plan().destination == str(tmp_path)
        app.preserve = True
        app.model.set("test:1")
        app.page = "review"
        app.render()
        assert "memory" not in app.pages and "model" not in app.pages
        assert not app.build_plan().daemon_port and not app.build_plan().model
    finally:
        app.window.destroy()


def test_incomplete_system_never_installs(tmp_path, monkeypatch):
    monkeypatch.setattr(engine.setup, "ROOT", tmp_path)
    monkeypatch.setattr(engine, "deploy", lambda *a: pytest.fail("unexpected copy"))
    monkeypatch.setattr(engine, "verify_or_install", lambda *a: pytest.fail("unexpected mutation"))
    with pytest.raises(engine.Error, match="Integralność"):
        engine.perform(engine.Plan(mode=engine.IN_PLACE, destination=str(tmp_path)), print)
    assert not (tmp_path / ".venv").exists()
