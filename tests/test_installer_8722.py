"""Fault injection for maintenance operations. No production data or executables."""
import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from tools import jazn_installer as engine
from tools import jazn_installation as layout
from tools import jazn_maintenance as maintenance


@pytest.fixture
def tree(tmp_path, monkeypatch):
    src = tmp_path / "source"
    src.mkdir()
    rows = []
    for name in ("run.py", "tools/example.py"):
        path = src / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"fixture")
        rows.append(dict(path=name, sha256=sha256(b"fixture").hexdigest(), size_bytes=7))
    (src / engine.MANIFEST).write_text(json.dumps(dict(files=rows, runtime_version="1.0")))
    monkeypatch.setattr(engine.setup, "ROOT", src)
    monkeypatch.setattr(engine, "integrity", lambda root: None)
    return src, tmp_path / "copy"


def interrupt(line):
    raise OSError("interruption")


def test_resume(tree, monkeypatch):
    src, dst = tree
    with pytest.raises(OSError):
        engine.deploy(src, None, dst, interrupt)
    assert maintenance.pending(src, dst)
    before = (dst / "run.py").stat().st_mtime_ns
    monkeypatch.setattr(engine, "verify_or_install", lambda root, plan, log: root)
    assert engine.perform(engine.Plan("Wznów", destination=str(dst)), print) == dst
    assert (dst / "run.py").stat().st_mtime_ns == before
    assert not maintenance.pending(src, dst)
    layout.check_owned(src, dst)


def test_partial_conflict(tree):
    src, dst = tree
    with pytest.raises(OSError):
        engine.deploy(src, None, dst, interrupt)
    (dst / "run.py").write_bytes(b"private")
    with pytest.raises(engine.Error):
        engine.finish_copy(src, dst, print)
    assert (dst / "run.py").read_bytes() == b"private"
    with pytest.raises(engine.Error):
        layout.check_owned(src, dst)


def test_restore_and_rollback(tree):
    src, dst = tree
    engine.deploy(src, None, dst)
    (dst / "run.py").write_bytes(b"bad")
    (dst / "tools/example.py").unlink()
    files = tuple(maintenance.damaged(src, dst))
    assert files == ("run.py", "tools/example.py")
    with pytest.raises(OSError):
        maintenance.repair(src, dst, files, interrupt, print)
    assert (dst / "run.py").read_bytes() == b"bad"
    assert not (dst / "tools/example.py").exists()
    with pytest.raises(engine.Error):
        engine.perform(engine.Plan(maintenance.REPAIR, destination=str(dst)), print)
    engine.perform(engine.Plan(maintenance.REPAIR, destination=str(dst), repair_files=files), print)
    assert not maintenance.damaged(src, dst)
    assert list(dst.parent.glob("Jazn-recovery-*/run.py"))


def test_removal_rolls_back(tree, monkeypatch):
    src, dst = tree
    engine.deploy(src, None, dst)
    rename = Path.rename
    def fail_second(self, target):
        if self == dst / "tools/example.py":
            raise OSError("busy file")
        return rename(self, target)
    monkeypatch.setattr(Path, "rename", fail_second)
    with pytest.raises(OSError):
        layout.remove_program(src, dst, print)
    layout.check_owned(src, dst)
    assert not maintenance.damaged(src, dst)


def test_unknown_environment_never_moved(tree):
    src, dst = tree
    engine.deploy(src, None, dst)
    (dst / ".venv").mkdir()
    with pytest.raises(engine.Error):
        layout.remove_program(src, dst, print, archive_env=True)
    layout.check_owned(src, dst)
    assert (dst / ".venv").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop")
def test_switch_resets_memory(tree, monkeypatch):
    from tools import jazn_wizard as ui
    src, dst = tree
    app = ui.Wizard()
    try:
        app.window.withdraw()
        app.page = "folder"
        app.mode.set("Aktualizacja")
        app.render()
        app.memory_root.set(str(dst))
        app.create_memory.set(True)
        app.mode.set("Instalacja")
        app.render()
        assert not app.build_plan().memory_root and not app.create_memory.get()
        app.mode.set("Wznów")
        app.render()
        app.destination.set(str(src))
        app.build_plan().validate(src)
    finally:
        app.window.destroy()


def test_real_checkpoint_boundary(tree):
    src, dst = tree
    rows = []
    for index in range(251):
        name = f"data-{index}.txt"
        data = str(index).encode()
        (src / name).write_bytes(data)
        rows.append(dict(path=name, size_bytes=len(data), sha256=sha256(data).hexdigest()))
    (src / engine.MANIFEST).write_text(json.dumps(dict(files=rows)))
    with pytest.raises(OSError):
        engine.deploy(src, None, dst, interrupt)
    assert len(list(dst.glob("data-*.txt"))) == 249
    engine.finish_copy(src, dst, print)
    assert len(list(dst.glob("data-*.txt"))) == 251
    layout.check_owned(src, dst)


def test_upgrade_only_migrates_ui_preferences(tree, monkeypatch):
    from tools.jazn_run_studio import core
    src, dst = tree
    old = core.Settings(theme="dark", model="previous:1", secrets_file="private", service_refresh_seconds="30")
    saved = []
    monkeypatch.setattr(core, "load_settings", lambda p: (old if p == src else core.Settings(), None))
    monkeypatch.setattr(core, "save_settings", lambda p, settings, digest: saved.append(settings))
    monkeypatch.setattr(engine, "check_ports", lambda *args: None)
    engine.configure_installation(dst, engine.Plan("Aktualizacja", previous=str(src), daemon_port="38787",
                                  mcp_port="38788", migrate_preferences=True))
    assert saved[0].theme == "dark" and saved[0].service_refresh_seconds == "30"
    assert not saved[0].secrets_file and not saved[0].model


def test_resume_rejects_foreign_journal(tree):
    src, dst = tree
    with pytest.raises(OSError):
        engine.deploy(src, None, dst, interrupt)
    moved = dst.with_name("another")
    dst.rename(moved)
    with pytest.raises(engine.Error):
        engine.Plan("Wznów", destination=str(moved)).validate(src)
