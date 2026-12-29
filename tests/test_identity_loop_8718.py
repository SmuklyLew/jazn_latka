"""Identity replies must be validated before acceptance and persistence."""
from io import BytesIO
import json

import pytest

from latka_jazn.core.handlers.identity_boundary_handler import identity_output_issue
from latka_jazn.core.runtime_answer_validator import RuntimeAnswerValidator
from latka_jazn.core.runtime_truth_gate import evaluate_final_response_contract
from tests.test_identity_turn_8714 import ANSWER, MESSAGE, INTENT

BLOCK = "Oto kolejny fragment. Czy dobrze mnie słyszysz? "
LOOP = ANSWER + " " + BLOCK * 4
META = ANSWER + " Zaraz, czy mam powiedzieć, że jestem gotowa?"


@pytest.mark.parametrize("text,reason", [(LOOP, "identity_repetition_loop"),
                                         (META, "identity_drafting_commentary")])
def test_bad_identity_reply(text, reason):
    verdict = RuntimeAnswerValidator().validate_model_candidate(
        user_text=MESSAGE, response={"text": text, "status": "completed", "provider": "ollama"},
        route="identity_boundary", detected_intent=INTENT)
    assert not verdict.accepted and reason in verdict.checks
    contract = dict(runtime_route="identity_boundary", final_visible_text=text,
                    final_visible_integrity=dict(valid=True, timestamp_present=True, origin_truth_valid=True))
    gate = evaluate_final_response_contract(contract)
    assert not gate.ok and reason in gate.errors
    assert contract["final_visible_text"] == text


def test_normal_identity_response_and_emphasis():
    assert identity_output_issue(ANSWER) is None
    assert identity_output_issue(BLOCK * 2) is None
    assert identity_output_issue(BLOCK + BLOCK.upper() + BLOCK) == "identity_repetition_loop"


@pytest.mark.parametrize("retry", [ANSWER, LOOP])
def test_isolated_semantic_repair(tmp_path, monkeypatch, retry):
    from latka_jazn.config import JaznConfig
    from latka_jazn.core.runtime_session import JaznRuntimeSession

    for key in ("NETWORK_TIME_FIRST", "NETWORK_TIME_IN_TURN", "ALLOW_NETWORK", "DICTIONARY_ALLOW_NETWORK"):
        monkeypatch.setenv("JAZN_" + key, "0")
    model = "qwen3.8:27b"
    for key, value in dict(MODEL_ADAPTER="local", LLM_ROUTE="local", OLLAMA_MODEL=model,
                           MEMORY_ROOT=str(tmp_path / "memory"), MEMORY_MODE="optional",
                           RUNTIME_WORKSPACE_DIR=str(tmp_path / "workspace_runtime")).items():
        monkeypatch.setenv("JAZN_" + key, value)
    (tmp_path / "main.py").write_text("# isolated", encoding="utf8")
    calls = []

    def respond(req, **kwargs):
        if req.full_url.endswith("/api/tags"):
            return BytesIO(json.dumps({"models": [{"name": model}]}).encode())
        assert req.full_url.endswith("/api/chat")
        calls.append(json.loads(req.data))
        text = LOOP if len(calls) == 1 else retry
        return BytesIO(json.dumps({"model": model, "message": {"role": "assistant", "content": text},
                                   "done": True, "done_reason": "stop"}).encode())

    monkeypatch.setattr("latka_jazn.model_adapters.local_llm_adapter.urlopen", respond)
    session = JaznRuntimeSession(JaznConfig(root=tmp_path), session_id="loop-test",
                                 no_carryover=True, source_client="ollama_local_bridge")
    try:
        result = session.process_user_text(MESSAGE, client="ollama_local_bridge",
                                           lifecycle="persistent_daemon_async_job", process_reused=True)
        assert len(calls) == 2
        assert BLOCK not in json.dumps(calls[1], ensure_ascii=False)
        assert calls[0]["options"]["repeat_penalty"] > 1
        assert BLOCK not in result.get("final_visible_text", "")
        if retry == ANSWER:
            assert result["answer_ok"] and result["canonical_persistence_ok"]
            assert ANSWER in result["final_visible_text"]
        else:
            assert not result.get("answer_ok")
    finally:
        session.close()


@pytest.mark.parametrize("question", ["Cześć! Jak się czujesz? Z kim rozmawiam?",
                                       "Z kim rozmawiam i jak sie czujesz?"])
def test_compound_identity_priority(question):
    from latka_jazn.nlp.dialogue_intent_classifier import DialogueIntentClassifier
    classifier = DialogueIntentClassifier()
    assert classifier.classify(question).primary_intent == INTENT
    assert classifier.classify("Jak się czujesz?").primary_intent == "self_state_question"
