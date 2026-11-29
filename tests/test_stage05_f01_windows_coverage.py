"""No active F01 regression module may be omitted from Windows release CI."""
from pathlib import Path


def test_all_active_f01_modules_are_in_windows_release_gate() -> None:
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github" / "workflows" / "release-hardening.yml").read_text(encoding="utf-8")
    windows = workflow.split("\n  verify_windows:\n", 1)[1].split("\n  dependency_contract_matrix:", 1)[0]
    step = windows.split("- name: Stage 05 F01-F06 Windows deterministic regressions", 1)[1].split("- name:", 1)[0]
    expected = sorted(path.relative_to(root).as_posix()
                      for path in (root / "tests").glob("test_stage05_f01*.py"))
    assert expected
    for module in expected:
        assert step.count(module) == 1, module

def test_legacy_stage05_modules_are_classified_and_f01_authority_runs_on_windows() -> None:
    """Filename prefix alone cannot establish complete F01 coverage."""
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github" / "workflows" / "release-hardening.yml").read_text(encoding="utf-8")
    windows = workflow.split("\n  verify_windows:\n", 1)[1].split("\n  dependency_contract_matrix:", 1)[0]
    step = windows.split("- name: Stage 05 F01-F06 Windows deterministic regressions", 1)[1].split("- name:", 1)[0]
    qt = windows.split("- name: JSS Ollama onboarding and passive monitor regressions (Windows)", 1)[1].split("- name:", 1)[0]
    # Explicit reviewed legacy names. Adding a new legacy module requires a
    # classification, not a silently widened exception.
    f01_related = {
        "all_projection_recovery",
        "audit_projection",
        "cli_runtime_first",
        "conflicting_executor_evidence",
        "context_rejection_diagnostics",
        "conversation_projection_crash",
        "daemon_owned_finalization",
        "durable_ack_recovery",
        "executor_settlement",
        "jsonl_authority",
        "llm_route_independence",
        "modern_executor_authority",
        "ollama_runtime_first",
        "owning_daemon_projection_recovery",
        "pinned_daemon_admission",
        "public_cli_phase1_authority",
        "public_daemon_ack_authority",
        "public_phase1_recovery",
        "public_phase2_authority",
        "runtime_identity_authority",
        "studio_instance_checkpoint",
        "studio_live_authority",
        "studio_presubmit_hash",
        "terminal_failure_recheck_concurrency",
        "windows_regression_gate",
    }
    qt_authority = {
        "studio_terminal_failure_async_qt",
    }
    # Separate model/egress/circuit/monitor scopes and opt-in performance.
    other_scope = {
        "model_channel_destination",
        "model_circuit_capacity",
        "model_http_egress",
        "model_transport_boundary",
        "monitor_settlement",
        "ollama_cloud_boundary",
        "ollama_presend_metadata_http",
        "paid_factory_authorization",
        "paid_transport_authorization",
        "remaining_model_circuits",
        "runtime_performance",
        "transport_circuit_isolation",
    }
    legacy = {
        path.stem.removeprefix("test_stage05_")
        for path in (root / "tests").glob("test_stage05_*.py")
        if not any(path.stem.startswith(f"test_stage05_f0{n}_") for n in range(1, 9))
    }
    assert not (f01_related & qt_authority or f01_related & other_scope or qt_authority & other_scope)
    assert legacy == f01_related | qt_authority | other_scope
    for name in sorted(f01_related):
        module = f"tests/test_stage05_{name}.py"
        assert step.count(module) == 1, module
    for name in sorted(qt_authority):
        module = f"tests/test_stage05_{name}.py"
        assert qt.count(module) == 1, module
        assert windows.index("Install JSS Qt profile for Windows GUI regressions") < windows.index(module)
