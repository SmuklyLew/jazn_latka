"""Regression coverage for JSS identity turns. No live model or private MEMORY."""
import json
from typing import TYPE_CHECKING, cast
if TYPE_CHECKING:
    from latka_jazn.core.engine import JaznEngine
    from latka_jazn.core.turn_pipeline_state import TurnPipelineState
from types import SimpleNamespace as NS

import pytest

from latka_jazn.core.handlers.identity_boundary_handler import IdentityBoundaryHandler
from latka_jazn.core.memory_use_gate import MemoryUseGate
from latka_jazn.core.recovery_policy import RecoveryPolicy
from latka_jazn.core.runtime_response_synthesizer import RuntimeResponseSynthesizer
from latka_jazn.core.runtime_answer_validator import RuntimeAnswerValidator
from latka_jazn.core.system_config import write_system_config
from latka_jazn.memory.memory_root import resolve_memory_root

MESSAGE = "Cześć. Jak się masz? Z kim rozmawiam?"
INTENT = "identity_boundary_question"
ANSWER = "Cześć! Jestem Łatką, odpowiadam przez model Ollama. Teraz skupiam się na naszej rozmowie."


def test_identity_repair_preserves_model():
    result = RuntimeResponseSynthesizer().synthesize(
        user_text=MESSAGE, detected_intent=INTENT, route="identity_boundary",
        original_body=ANSWER, validation={"accepted": True})
    assert not result.should_override and result.body == ANSWER


def test_recovery_keeps_verified_origin():
    handler = IdentityBoundaryHandler().handle(MESSAGE, {"intent": INTENT})
    assert handler.data["requires_model_language_realization"]
    assert handler.data["self_state_requested"]
    state = NS(handler_result=handler, detected_dialogue_intent=INTENT,
               model_synthesis=NS(used=True), template_origin={}, body=ANSWER,
               decision_dict={"model_generated": True}, repair_used=False,
               first_validation=NS(accepted=True), request=NS(text=MESSAGE))
    from latka_jazn.core.template_registry import TemplateRegistry
    policy = RecoveryPolicy(cast("JaznEngine", NS(template_registry=TemplateRegistry(), continuity_badge_policy=NS(apply=lambda body, _: (body, {})))))
    pipeline = cast("TurnPipelineState", state)
    policy.resolve(pipeline)
    policy.classify_result(pipeline)
    assert state.body == ANSWER and state.decision_dict["fallback_classification"] == "not_fallback"


@pytest.mark.parametrize("body,valid", [(ANSWER, True), ("Jestem Łatką.", False),
                                         ("Jestem ChatGPT, działam jako Łatka.", False),
                                         ("Cześć, skupiam się na rozmowie.", False)])
def test_composite_candidate(body, valid):
    result = RuntimeAnswerValidator().validate_model_candidate(
        user_text=MESSAGE, response={"text": body, "status": "completed", "provider": "ollama"},
        route="identity_boundary", detected_intent=INTENT)
    assert result.accepted is valid


def test_explicit_memory_survives_launch_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("JAZN_MEMORY_ROOT", raising=False)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "system"
    root.mkdir()
    external = tmp_path / "private"
    write_system_config(root, {"JAZN_MEMORY_ROOT": str(external)}, {}, expected_digest=None)
    assert resolve_memory_root(root) == external
    assert not external.exists()
    monkeypatch.setenv("JAZN_MEMORY_ROOT", str(tmp_path / "override"))
    assert resolve_memory_root(root) == tmp_path / "override"


def test_memory_only_for_requested_content():
    gate = MemoryUseGate()
    assert not gate.decide(MESSAGE, detected_intent=INTENT).allow_memory_content
    assert gate.decide("Z kim rozmawiam? Co pamiętasz o mnie?", detected_intent=INTENT).allow_memory_content
    assert not gate.decide("Nie przeszukuj pamięci. Z kim rozmawiam?", detected_intent=INTENT).allow_memory_content


def test_rejected_gate_detail_is_bounded():
    from tools.jazn_run_studio.validation_worker import _terminal_failure_proof
    from latka_jazn.core.runtime_truth_gate import evaluate_final_response_contract

    gate = evaluate_final_response_contract({
        "fallback_classification": "repair_fallback",
        "final_visible_integrity": {"valid": True, "timestamp_present": True,
                                    "timestamp_trusted": True, "timestamp_source": "network",
                                    "origin_truth_valid": False},
    })
    assert not gate.normal_response_allowed
    result = {"ok": False, "error_code": "runtime_turn_not_accepted",
              "runtime_truth_gate": gate.to_dict()}
    job = dict(accepted=True, ok=False, job_status="failed", done=True, phase_result_ready=False,
               awaiting_host_finalization=False, daemon_instance_id="test", request_id="r",
               user_text_sha256="b" * 64, session_id="s", result=result,
               completed_at_utc="2026-12-28T08:41:04+00:00")
    proof = _terminal_failure_proof(job, "r", "s", "http://127.0.0.1:38787")
    assert proof is not None
    assert proof["failure_reason_code"] == "classified_non_dynamic_response"
    result["runtime_truth_gate"]["error_code"] = "private_content"
    redacted = _terminal_failure_proof(job, "r", "s", "http://127.0.0.1:38787")
    assert redacted is not None and "failure_reason_code" not in redacted


def test_late_timeout_cannot_replace_confirmed_failure():
    from threading import RLock
    from tools.jazn_run_studio.chat import ChatClient
    events = []
    client = NS(lock=RLock(), core=NS(emit=lambda *args: events.append(args)),
                pending="r", started_at=-1000, _confirmed_failed={"request_id": "r"},
                _awaiting_gui_ack=None)
    ChatClient._check_wait_timeout(cast(ChatClient, client))
    assert not events
    client._confirmed_failed = None
    ChatClient._check_wait_timeout(cast(ChatClient, client))
    ChatClient._check_wait_timeout(cast(ChatClient, client))
    assert len(events) == 1


@pytest.mark.parametrize("model,intent,direct", [
    ("qwen3.8:27b", INTENT, True), ("gemma3:latest", INTENT, False),
    ("qwen3:latest", "ordinary_conversation", True)])
def test_identity_request(monkeypatch, model, intent, direct):
    from io import BytesIO
    from latka_jazn.model_adapters.base import ModelAdapterRequest
    from latka_jazn.model_adapters.local_llm_adapter import LocalLlmAdapter
    from latka_jazn.core.model_guided_response_synthesizer import ModelGuidedResponseSynthesizer

    captured = {}
    def respond(req, **kwargs):
        captured.update(json.loads(req.data))
        return BytesIO(json.dumps({"model": model, "message": {"content": ANSWER},
                                   "done": True, "done_reason": "stop"}).encode())
    monkeypatch.setattr("latka_jazn.model_adapters.local_llm_adapter.urlopen", respond)
    context = ModelGuidedResponseSynthesizer._build_context(
        user_text=MESSAGE, draft_body="", detected_intent=intent,
        route="identity_boundary", cognitive_frame={}, response_policy={})
    adapter = LocalLlmAdapter(model=model, timeout_seconds=5, max_output_tokens=100)
    text, _, error = adapter._chat_once(ModelAdapterRequest(prompt=MESSAGE, system_context=context),
                                       strict_retry=False)
    assert error is None and text
    assert (captured.get("think") is False) is direct
    if intent == "ordinary_conversation":
        assert captured["options"]["num_predict"] == 100
    if direct and intent == INTENT:
        assert "samopoczucie" in captured["messages"][0]["content"]


def test_full_turn_with_isolated_ollama(tmp_path, monkeypatch):
    from io import BytesIO
    from latka_jazn.config import JaznConfig
    from latka_jazn.core.runtime_session import JaznRuntimeSession

    for key in ("NETWORK_TIME_FIRST", "NETWORK_TIME_IN_TURN", "ALLOW_NETWORK", "DICTIONARY_ALLOW_NETWORK"):
        monkeypatch.setenv("JAZN_" + key, "0")
    model = "qwen3.8:27b"
    monkeypatch.setenv("JAZN_RUNTIME_TURN_TIMEOUT_SECONDS", "180")
    monkeypatch.setenv("JAZN_MODEL_ADAPTER", "local")
    monkeypatch.setenv("JAZN_LLM_ROUTE", "local")
    monkeypatch.setenv("JAZN_OLLAMA_MODEL", model)
    monkeypatch.setenv("JAZN_MEMORY_ROOT", str(tmp_path / "memory"))
    monkeypatch.setenv("JAZN_MEMORY_MODE", "optional")
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(tmp_path / "workspace_runtime"))
    (tmp_path / "main.py").write_text("# isolated turn", encoding="utf-8")
    calls = []

    def respond(req, **kwargs):
        if req.full_url.endswith("/api/tags"):
            return BytesIO(json.dumps({"models": [{"name": model}]}).encode())
        assert req.full_url.endswith("/api/chat")
        calls.append(json.loads(req.data))
        return BytesIO(json.dumps({"model": model, "message": {"role": "assistant", "content": ANSWER},
                                   "done": True, "done_reason": "stop"}).encode())
    monkeypatch.setattr("latka_jazn.model_adapters.local_llm_adapter.urlopen", respond)
    session = JaznRuntimeSession(JaznConfig(root=tmp_path), session_id="identity-test",
                                 no_carryover=True, source_client="ollama_local_bridge")
    try:
        result = session.process_user_text(MESSAGE, client="ollama_local_bridge",
                                           lifecycle="persistent_daemon_async_job", process_reused=True)
        assert len(calls) == 1, str(result.get("runtime_truth_gate"))
        assert calls[0]["think"] is False
        assert result["answer_ok"] and result["canonical_persistence_ok"]
        assert ANSWER in result["final_visible_text"]
    finally:
        session.close()


@pytest.mark.parametrize("mode", ["off", "required", "optional"])
def test_direct_config_respects_mode_and_shared_root(tmp_path, monkeypatch, mode):
    from latka_jazn.config import JaznConfig
    from latka_jazn.memory.availability import build_memory_availability_status
    for name in ("JAZN_MEMORY_ROOT", "JAZN_MEMORY_MODE"):
        monkeypatch.delenv(name, raising=False)
    shared = tmp_path / "shared"
    (shared / "raw").mkdir(parents=True)
    (shared / "raw" / "dziennik.json").write_text("[]", encoding="utf-8")
    for folder in ("first", "second"):
        root = tmp_path / folder
        root.mkdir()
        write_system_config(root, {"JAZN_MEMORY_ROOT": str(shared), "JAZN_MEMORY_MODE": mode},
                            {}, expected_digest=None)
        config = JaznConfig(root=root)
        assert config.memory_root == shared
        assert config.memory_mode == mode
        assert build_memory_availability_status(root).persistent_memory_enabled == (mode != "off")
        assert (config.runtime_memory_storage_root == shared) == (mode != "off")


def test_hard_block_takes_priority_over_degraded_disclosure():
    from latka_jazn.core.runtime_truth_gate import evaluate_final_response_contract
    gate = evaluate_final_response_contract({"fallback_classification": "repair_fallback",
                                             "final_visible_integrity": {"timestamp_present": False}})
    assert not gate.ok and not gate.normal_response_allowed
    assert gate.active_state == "active_blocked"
    assert gate.error_code == "runtime_truth_gate_blocked"


def test_failure_report_qt_redacts_unknown_reasons(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QPlainTextEdit
    from tools.jazn_run_studio.core import Controller, Settings, settings_path
    from tools.jazn_run_studio.window import Window

    app = QApplication.instance() or QApplication([])
    (tmp_path / "latka_jazn").mkdir()
    for name in ("latka_jazn/version.py", "run.py", "main.py"):
        (tmp_path / name).touch()
    window = Window(Controller(tmp_path, Settings(theme="dark")), smoke=True)
    folder = settings_path(tmp_path).parent
    folder.mkdir(parents=True, exist_ok=True)
    for i, reason in enumerate(("classified_non_dynamic_response", "sensitive_value")):
        path = folder / f"chat-terminal-failure-studio-turn-{i:032x}.json"
        path.write_text(json.dumps({"schema_version": "jss_chat_failed_ack/v1",
                                    "error_code": "runtime_turn_not_accepted",
                                    "failure_reason_code": reason,
                                    "completed_at_utc": "2026-12-28T08:41:04+00:00",
                                    "operator_acknowledged_at_utc": f"2026-12-28T09:00:0{i}+00:00"}))
    def inspect(dialog):
        selector = dialog.findChild(QComboBox)
        assert selector.count() == 2
        report = dialog.findChild(QPlainTextEdit)
        assert "sensitive_value" not in report.toPlainText()
        selector.setCurrentIndex(1)
        assert "classified_non_dynamic_response" in report.toPlainText()
        assert "zastępczą" in report.toPlainText()
        assert "08:41:04" in report.toPlainText() and "09:00:00" in report.toPlainText()
        return 0
    monkeypatch.setattr(QDialog, "exec", inspect)
    try:
        window.show_failure_reports()
    finally:
        window.close()
        app.processEvents()


def test_sqlite_readonly_paths_with_fragment_and_percent(tmp_path):
    import sqlite3
    from contextlib import closing
    from latka_jazn.memory.conversation_archive import _connect_ro
    from latka_jazn.memory.memory_tier_status import _read_only_uri

    path = tmp_path / "Jaźń #1 %23.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE marker(value INTEGER)")
        db.execute("INSERT INTO marker VALUES (42)")
        db.commit()
    uri, error = _read_only_uri(path)
    assert not error and uri is not None
    for connection in (sqlite3.connect(uri, uri=True), _connect_ro(path), _connect_ro(path, immutable=True)):
        with closing(connection) as db:
            assert db.execute("SELECT value FROM marker").fetchone()[0] == 42
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                db.execute("DELETE FROM marker")
    assert list(tmp_path.iterdir()) == [path]
