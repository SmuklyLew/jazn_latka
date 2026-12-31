"""Tests for the portable operator installer; no network, live daemon or MEMORY."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from tools import jazn_setup as setup


def _fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "SYSTEM"
    root.mkdir()
    for name in ("run.py", "main.py", "AGENTS.md"):
        (root / name).write_text("# fixture\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nrequires-python=">=3.12"\ndependencies=["tzdata>=2024.1", "packaging>=24.2,<27"]\n',
        encoding="utf-8",
    )
    profiles = root / "latka_jazn/resources/dependencies/profiles.json"
    profiles.parent.mkdir(parents=True)
    profiles.write_text(json.dumps({"profiles": {
        "core": {}, "run-studio": {}, "mcp-http": {}, "polish-nlp": {},
        "test-evidence": {}, "all": {},
    }}), encoding="utf-8")
    monkeypatch.setattr(setup, "ROOT", root)
    return root


def test_doctor_read_only_without_any_venv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(setup, "_managed_status", lambda _root: {"ready": False, "status": "missing"})
    result = setup.execute(setup.build_parser().parse_args(["doctor"]))
    assert result["mode"] == "doctor"
    assert result["local_venv"]["state"] == "missing"
    assert not (root / ".venv").exists()
    assert not (root / "workspace_runtime").exists()
    assert not (root / "memory").exists()


def test_unknown_profile_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture(tmp_path, monkeypatch)
    with pytest.raises(setup.SetupError, match="Unsupported dependency profile"):
        setup.execute(setup.build_parser().parse_args(["install", "--profile", "../bad", "--yes"]))
    assert not (root / ".venv").exists()


def test_no_implicit_network_or_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(setup, "_target", lambda: {"release_wheelhouse_target_supported": True})
    monkeypatch.setattr(setup, "_managed_status", lambda _root: {"ready": False})
    with pytest.raises(setup.SetupError, match="No compatible verified offline wheelhouse"):
        setup.execute(setup.build_parser().parse_args(["install", "--yes"]))
    assert not (root / ".venv").exists()


def test_incomplete_venv_is_not_destroyed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture(tmp_path, monkeypatch)
    venv = root / ".venv"
    venv.mkdir()
    sentinel = venv / "keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    with pytest.raises(setup.SetupError, match="never overwrite"):
        setup._create_venv(root)
    assert sentinel.read_text(encoding="utf-8") == "preserve"


def test_offline_install_uses_canonical_dependency_studio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _fixture(tmp_path, monkeypatch)
    bundle = tmp_path / "verified-wheelhouse"
    bundle.mkdir()
    python = tmp_path / "env" / "python.exe"
    python.parent.mkdir()
    python.write_text("interpreter fixture", encoding="utf-8")
    monkeypatch.setattr(setup, "_target", lambda: {
        "release_wheelhouse_target_supported": True, "python": "3.14",
    })
    counts = {"status": 0}
    def managed(_root: Path) -> dict:
        counts["status"] += 1
        if counts["status"] == 1:
            return {"ready": False}
        return {"ready": True, "resolved_profiles": ["core", "run-studio"], "python_executable": str(python)}
    monkeypatch.setattr(setup, "_managed_status", managed)
    calls: list[tuple[str, tuple[str, ...]]] = []
    def studio(_root: Path, operation: str, *args: str, timeout: int = 1800) -> dict:
        calls.append((operation, args))
        if operation == "verify":
            return {"ok": True}
        if operation == "install":
            return {"ok": True, "python_executable": str(python), "state": "environment_ready",
                    "activation_marker_updated": True}
        raise AssertionError(f"unexpected command: {operation}")
    monkeypatch.setattr(setup, "_dependency_studio", studio)
    args = setup.build_parser().parse_args([
        "install", "--profile", "run-studio", "--bundle", str(bundle), "--yes",
    ])
    result = setup.execute(args)
    assert result["ok"] is True
    assert result["profiles"] == ["core", "run-studio"]
    assert [item[0] for item in calls] == ["verify", "install"]
    assert "--offline" in calls[-1][1]
    assert "--bundle" in calls[-1][1]
    assert not (root / ".venv").exists()


def test_reuse_managed_environment_without_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _fixture(tmp_path, monkeypatch)
    python = tmp_path / "ready" / "python.exe"
    python.parent.mkdir()
    python.write_text("fixture", encoding="utf-8")
    monkeypatch.setattr(setup, "_target", lambda: {"release_wheelhouse_target_supported": True})
    monkeypatch.setattr(setup, "_managed_status", lambda _root: {
        "ready": True, "resolved_profiles": ["core"], "python_executable": str(python),
    })
    monkeypatch.setattr(setup, "_dependency_studio", lambda *_args, **_kwargs: pytest.fail("unexpected mutation"))
    result = setup.execute(setup.build_parser().parse_args(["install"]))
    assert result["state"] == "already_ready"
    assert result["python_executable"] == str(python)
    assert not (root / ".venv").exists()


def test_optional_profiles_must_not_reuse_core_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(setup, "_target", lambda: {"release_wheelhouse_target_supported": True})
    monkeypatch.setattr(setup, "_managed_status", lambda _root: {
        "ready": True, "resolved_profiles": ["core"], "python_executable": "unused",
    })
    with pytest.raises(setup.SetupError, match="No compatible verified offline wheelhouse"):
        setup.execute(setup.build_parser().parse_args(["install", "--profile", "mcp-http", "--yes"]))


def test_doctor_invalid_python_status_is_not_fabricated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture(tmp_path, monkeypatch)
    venv = root / ".venv"
    venv.mkdir()
    (venv / "pyvenv.cfg").write_text("home=elsewhere", encoding="utf-8")
    assert setup._probe_venv(root)["ready"] is False
    assert setup._probe_venv(root)["state"] == "incomplete"


def test_cli_returns_nonzero_for_unsupported_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(setup, "_target", lambda: {"release_wheelhouse_target_supported": False})
    assert setup.main(["install", "--yes", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error_type"] == "SetupError"


def test_powershell_and_sh_preserve_installation_root() -> None:
    source_root = Path(__file__).resolve().parents[1]
    sh = (source_root / "setup.sh").read_text(encoding="utf-8")
    ps = (source_root / "setup.ps1").read_text(encoding="utf-8")
    assert 'dirname -- "$0"' in sh
    assert "Split-Path -Parent $MyInvocation.MyCommand.Path" in ps
    assert "pip install" not in sh and "pip install" not in ps
    assert "wizard" in ps
    assert "wizard" in (source_root / "tools/jazn_setup.py").read_text(encoding="utf-8")


def test_extend_uses_only_existing_root_venv_and_verified_wheelhouse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: a mismatched previous activation marker cannot redirect setup."""
    root = _fixture(tmp_path, monkeypatch)
    bundle = tmp_path / "verified-wheelhouse"
    bundle.mkdir()
    python = setup._venv_python(root)
    python.parent.mkdir(parents=True)
    python.write_text("synthetic", encoding="utf-8")
    monkeypatch.setattr(setup, "_probe_venv", lambda _root: {"ready": True})
    monkeypatch.setattr(setup, "_target", lambda: {
        "release_wheelhouse_target_supported": True, "python": "3.14",
    })
    calls = {"status": 0}
    def managed(_root):
        calls["status"] += 1
        if calls["status"] == 1:
            return {
                "ready": True, "resolved_profiles": ["core", "run-studio", "test-evidence"],
                "python_executable": str(tmp_path / "old-managed" / "python.exe"),
                "environment_root": str(tmp_path / "old-managed"),
            }
        return {
            "ready": True, "resolved_profiles": ["core", "run-studio", "test-evidence"],
            "python_executable": str(python),
            "environment_root": str(root / ".venv"),
        }
    monkeypatch.setattr(setup, "_managed_status", managed)
    operations = []
    def studio(_root, operation, *args, timeout=1800):
        operations.append((operation, args))
        if operation == "verify":
            return {"ok": True}
        if operation == "extend":
            return {"ok": True, "python_executable": str(python),
                    "state": "private_environment_extended", "activation_marker_updated": True}
        raise AssertionError(operation)
    monkeypatch.setattr(setup, "_dependency_studio", studio)
    result = setup.execute(setup.build_parser().parse_args([
        "extend", "--profile", "run-studio", "--profile", "test-evidence",
        "--bundle", str(bundle), "--yes",
    ]))
    assert result["ok"] is True and result["mode"] == "extend"
    assert result["python_executable"] == str(python)
    assert [item[0] for item in operations] == ["verify", "extend"]
    assert "--offline" in operations[-1][1]
    assert "--layout" not in operations[-1][1]
    assert str(python) in operations[-1][1]


def test_extend_refuses_missing_or_unverified_root_venv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(setup, "_target", lambda: {"release_wheelhouse_target_supported": True})
    monkeypatch.setattr(setup, "_managed_status", lambda _root: {"ready": False})
    with pytest.raises(setup.SetupError, match="verified ROOT/.venv"):
        setup.execute(setup.build_parser().parse_args(["extend", "--yes"]))


def test_first_run_jss_profiles_include_pytest_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """First-run choice 3 produces Core + JSS + MCP + pytest in one venv."""
    import builtins
    from types import SimpleNamespace
    _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    selections = iter(("3", ""))
    monkeypatch.setattr(builtins, "input", lambda *_args: next(selections))
    monkeypatch.setattr(setup, "_probe_venv", lambda _root: {"ready": False})
    monkeypatch.setattr(setup, "execute", lambda args: {
        "mode": args.mode, "profiles": args.profile, "online": args.online,
    })
    result = setup._wizard(setup.build_parser().parse_args(["wizard"]))
    assert result["mode"] == "install"
    assert result["profiles"] == ["core", "run-studio", "mcp-http", "test-evidence"]
    assert result["online"] is True


def test_windows_desktop_wizard_navigation(tmp_path, monkeypatch):
    """Drive real Tk screens on Windows, with no installation or service access."""
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows desktop")
    from tools import jazn_wizard as ui
    monkeypatch.setattr(ui.messagebox, "showerror", lambda *a, **k: pytest.fail(str(a)))
    monkeypatch.setattr(ui.messagebox, "askyesno", lambda *a, **k: False)
    monkeypatch.setattr(ui, "local_models", lambda start: ("models", "test:local"))
    app = ui.Wizard()
    try:
        app.window.withdraw()
        app.mode.set("Instalacja")
        app.render()
        for custom in (False, True):
            app.custom.set(custom)
            app.page = "start"
            app.render()
            pages = ui.route("Instalacja", custom)
            for page in pages[:pages.index("review")]:
                assert app.page == page
                app.window.update_idletasks()
                if page == "folder":
                    # A running production daemon may own the installation defaults.
                    # Exercise real port validation with two test-only local ports.
                    import socket
                    with socket.socket() as first, socket.socket() as second:
                        first.bind(("127.0.0.1", 0))
                        second.bind(("127.0.0.1", 0))
                        app.daemon_port.set(str(first.getsockname()[1]))
                        app.mcp_port.set(str(second.getsockname()[1]))
                    app.destination.set(str(tmp_path / "Nowa Jaźń"))
                if page == "model":
                    app.model.set("")
                    monkeypatch.setattr(ui.messagebox, "askyesno", lambda *a, **k: False)
                    app.advance()
                    assert app.page == "model"
                    monkeypatch.setattr(ui.messagebox, "askyesno",
                                        lambda title, *a, **k: title == "Brak wybranego modelu")
                app.advance()
            assert app.page == "review"
            app.advance()
            assert app.page == "review" and not app.busy
            assert not (tmp_path / "Nowa Jaźń").exists()
            app.previous_page()
            assert app.page == "memory"
        for mode in ui.MODES:
            app.mode.set(mode)
            for page in ("start", "folder", "progress", "done"):
                app.page = page
                app.busy = page == "progress"
                app.error = "Test" if page == "done" else ""
                app.render()
                app.window.update_idletasks()
                if app.busy:
                    assert app.next.instate(["disabled"])
                    app.progress.stop()
    finally:
        app.window.destroy()


def test_python_installer_entrypoint(tmp_path, monkeypatch):
    """Probe the real root script from an unrelated directory, without installing anything."""
    import os
    import sys
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("PYTHON", str(Path(getattr(sys, "_base_executable", sys.executable))))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    result = subprocess.run([sys.executable, "-I", "-B", str(root / "install.py"), "--check", "--json"],
                            cwd=tmp_path, capture_output=True, timeout=60, check=False)
    report = json.loads(result.stdout)
    assert not list(tmp_path.iterdir())
    if os.name == "nt":
        assert result.returncode == 0, report
        assert report["gui_checked"] is True
    if result.returncode == 0:
        assert report["ok"] is True
        assert report["version"] == f"{sys.version_info.major}.{sys.version_info.minor}"
    else:
        assert report["ok"] is False and "tk" in report["reason"].lower()


def test_explicit_missing_python_does_not_fall_back(tmp_path, monkeypatch):
    import sys
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("PYTHON", str(tmp_path / "missing" / "python.exe"))
    result = subprocess.run([sys.executable, str(root / "install.py"), "--check", "--json"],
                            cwd=tmp_path, capture_output=True, timeout=30, check=False)
    assert result.returncode != 0
    assert json.loads(result.stdout)["ok"] is False



@pytest.mark.parametrize("reason,content,valid", [
    ("length", "", False), ("length", "O", False), ("stop", "", False), ("stop", "OK", True),
])
def test_qwen_installation_probe(monkeypatch, reason, content, valid):
    from unittest.mock import MagicMock
    from tools.jazn_run_studio import probes
    from tools import jazn_installer as engine
    monkeypatch.setattr(probes, "ollama", lambda _: {"selected_model_present": True})
    opener = MagicMock()
    response = opener.open.return_value.__enter__.return_value
    response.status = 200
    response.read.return_value = json.dumps({"done": True, "done_reason": reason,
        "message": {"content": content, "thinking": "private"}}).encode()
    monkeypatch.setattr(probes, "build_opener", lambda *_: opener)
    if valid:
        engine.verify_model("qwen3.8:27b")
    else:
        with pytest.raises(engine.Error) as failure:
            engine.verify_model("qwen3.8:27b")
        assert "private" not in str(failure.value)
    request = opener.open.call_args.args[0]
    body = json.loads(request.data)
    assert body["think"] is False and body["options"]["num_predict"] == 64
    assert body["keep_alive"] == "10m" and body["options"]["num_ctx"] >= 4096
    assert opener.open.call_args.kwargs["timeout"] == 180
    assert opener.open.call_count == 1


def test_vendor_app_needs_consent_and_no_duplicate(monkeypatch, tmp_path):
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows desktop")
    from unittest.mock import Mock
    from urllib.error import URLError
    from tools import jazn_wizard as ui
    from tools.jazn_run_studio import probes
    app = tmp_path / "ollama app.exe"
    monkeypatch.setattr(ui, "desktop_ollama", lambda: app)
    offline = URLError(ConnectionRefusedError())
    online = {"models": ["qwen3.8:27b", "demo:cloud"]}
    monkeypatch.setattr(probes, "ollama", Mock(side_effect=[offline, offline, online, online, TimeoutError()]))
    launch = Mock()
    monkeypatch.setattr(ui.subprocess, "Popen", launch)
    monkeypatch.setattr("time.sleep", lambda _: None)
    assert ui.local_models()[0] == "offer"
    launch.assert_not_called()
    assert ui.local_models(True) == ("models", "qwen3.8:27b")
    assert ui.local_models(True) == ("models", "qwen3.8:27b")
    assert ui.local_models(True)[0] == "offline"
    launch.assert_called_once_with([str(app)], cwd=app.parent)


def test_installer_loopback_ports_and_memory_shared_with_cli(tmp_path, monkeypatch):
    for key in ("JAZN_MEMORY_ROOT", "JAZN_RUNTIME_WORKSPACE_DIR", "JAZN_STUDIO_ACCEPTANCE_PROFILE"):
        monkeypatch.delenv(key, raising=False)
    from tools.jazn_installer import Plan, configure_installation, check_ports, Error
    from latka_jazn.core.system_config import local_ports, apply_system_config
    from tools.jazn_run_studio.core import load_settings
    import socket
    root = tmp_path / "system"
    (root / ".settings").mkdir(parents=True)
    target = tmp_path / "separate"
    with socket.socket() as sock, socket.socket() as other:
        sock.bind(("127.0.0.1", 0))
        other.bind(("127.0.0.1", 0))
        a, b = str(sock.getsockname()[1]), str(other.getsockname()[1])
        with pytest.raises(Error):
            check_ports(a, b)
    for invalid in ("0", "99999", "abc", a):
        with pytest.raises(Error):
            check_ports(a, invalid)
    configure_installation(root, Plan(destination=str(root), memory_root=str(target),
                                      memory=str(tmp_path / "package"), daemon_port=a, mcp_port=b))
    assert local_ports(root) == (int(a), int(b))
    assert load_settings(root)[0].daemon_url == "http://127.0.0.1:" + a
    env = {}
    apply_system_config(root, env)
    assert env["JAZN_MEMORY_ROOT"] == str(target)
    assert not target.exists()
    target.mkdir()
    (target / "existing").touch()
    with pytest.raises(Error):
        configure_installation(root, Plan(destination=str(root), memory_root=str(target)))
