"""Windows installer recovery tests. No network or user environment mutation."""
from pathlib import Path
from unittest.mock import patch
import subprocess

import pytest

from tools import jazn_installer as gui, jazn_setup as setup
from latka_jazn.dependencies import wheelhouse as wh
from latka_jazn.dependencies import wheelhouse_bootstrap as bootstrap


def test_output_redacts_transport_data():
    raw = "pip download failed: Connection broken: https://user:token@example.org/x secret"
    reason = setup.dependency_reason(raw)
    assert "[transport]" in reason and "token" not in reason and "secret" not in reason
    assert "secret" not in setup.dependency_reason("secret")
    assert "[transport]" not in setup.dependency_reason("WinError 225 connection broken")


def test_detail_reaches_operator(tmp_path):
    result = subprocess.CompletedProcess([], 2, stdout='{"ok":false,"error":"SSLerror token"}', stderr="")
    with patch.object(setup, "_run", return_value=result), pytest.raises(gui.Error, match="TLS") as exc:
        setup._dependency_studio(tmp_path, "download")
    assert "token" not in str(exc.value)


def test_partial_environment_not_executed_as_ready(tmp_path):
    (tmp_path / ".venv").mkdir()
    with patch.object(setup, "_probe_venv", return_value={"ready": True}), \
         patch.object(setup, "_managed_status", return_value={"ready": False}), \
         patch.object(gui, "invoke") as invoke, pytest.raises(gui.Error, match="Przerwana"):
        gui.install_profiles(tmp_path, gui.Plan(online=True), ["core", "run-studio"], print)
    invoke.assert_not_called()


def test_optional_network_problem_isolated(tmp_path):
    failure = gui.Error("Dependency Studio · download (kod 2) · [transport]")
    with patch.object(gui, "invoke", side_effect=[{}, failure, {}]) as calls:
        ready, failed = gui.install_profiles(tmp_path, gui.Plan(online=True),
                                            ["core", "run-studio", "mcp-http", "polish-nlp"], print)
    assert ready == ["core", "run-studio", "polish-nlp"]
    assert len(failed) == 1 and "mcp-http" in failed[0]
    assert "core,run-studio,polish-nlp" in calls.call_args_list[-1].args[1]


def test_security_failure_never_retried(tmp_path):
    failure = gui.Error("Dependency Studio · download · CRC failed")
    with patch.object(gui, "invoke", side_effect=[{}, failure]) as calls, pytest.raises(gui.Error):
        gui.install_profiles(tmp_path, gui.Plan(online=True),
                             ["core", "run-studio", "test-evidence", "mcp-http"], print)
    assert calls.call_count == 2


def test_resume_preserves_verified_profiles(tmp_path):
    (tmp_path / ".venv").mkdir()
    managed = {"ready": True, "environment_root": str(tmp_path / ".venv"),
               "resolved_profiles": ["core", "run-studio", "test-evidence"]}
    with patch.object(setup, "_probe_venv", return_value={"ready": True}), \
         patch.object(setup, "_managed_status", return_value=managed), patch.object(gui, "invoke") as call:
        gui.install_profiles(tmp_path, gui.Plan(online=True), ["core", "run-studio", "mcp-http"], print)
    assert call.call_count == 1
    assert "core,run-studio,test-evidence,mcp-http" in call.call_args.args[1]


def test_tampered_bootstrap_fails_before_import(tmp_path: Path):
    wheel = tmp_path / str(wh._VALIDATOR["filename"])
    wheel.write_bytes(bytes(int(str(wh._VALIDATOR["size_bytes"]))))
    with patch.object(bootstrap, "packaging_runtime_available", return_value=False), \
         pytest.raises(wh.DependencyStudioError, match="SHA-256"):
        wh._validated_rows([wheel])


def test_no_shell_launcher():
    assert not (setup.ROOT / "Instaluj.cmd").exists()
