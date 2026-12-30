"""87.20 regression coverage with synthetic accepted turns only."""
import pytest

from latka_jazn.core.handlers.identity_boundary_handler import dialogue_output_issue
from latka_jazn.core.local_budget import qwen_budget
from latka_jazn.core.session_fact import fact_request, resolve_fact
from tools.jazn_monitor.probe import local_memory_observation, model_diagnostics

TEXT = ("Cześć Łatko. Jak się masz? Chciałbym, żebyś zapamiętała, że nasz projekt "
        "nosi nazwę Srebrna Dolina, a jego kod to 00172.")


def record(text):
    return dict(user_text=text, assistant_text="OK", turn_id="first", trace_id="proof")


@pytest.mark.parametrize("question,expected", [
    ("Jaki kod projektu podałem?", "00172"),
    ("Jak się nazywa nasz projekt?", "Srebrna Dolina"),
    ("Podaj nazwę i kod projektu.", "Srebrna Dolina — 00172"),
    ("Czy możesz przypomnieć mi nazwę i kod projektu?", "Srebrna Dolina — 00172"),
])
def test_pair(question, expected):
    request = fact_request(question)
    assert request
    result = resolve_fact(request, [record(TEXT)])
    assert result["text"] == expected and result["turn_id"] == "first"
    assert not resolve_fact(request, [record("Nie " + TEXT.split("? ")[1])])["ok"]
    assert resolve_fact(request, [record(TEXT), record(TEXT.replace("00172", "00999").replace("Dolina", "Góra"))])["status"] == "ambiguous"


def test_recall_in_runtime_after_update(tmp_path, monkeypatch):
    from latka_jazn.config import JaznConfig
    from latka_jazn.core.conversation_state_store import ConversationStateStore
    from latka_jazn.core.local_observations import snapshot
    from latka_jazn.core.runtime_session import JaznRuntimeSession
    from tools.jazn_installer import Plan, configure_installation

    for key in ("MEMORY_ROOT", "RUNTIME_WORKSPACE_DIR", "MEMORY_MODE", "MEMORY_TIER_DB"):
        monkeypatch.delenv("JAZN_" + key, raising=False)
    for key in ("NETWORK_TIME_FIRST", "NETWORK_TIME_IN_TURN", "ALLOW_NETWORK", "DICTIONARY_ALLOW_NETWORK"):
        monkeypatch.setenv("JAZN_" + key, "0")
    for name in ("before", "after"):
        root = tmp_path / name / "Jazn"
        root.mkdir(parents=True)
        (root / "main.py").write_text("# isolated")
        configure_installation(root, Plan(destination=str(root), memory_root=str(tmp_path / "external"),
                                           create_memory=name == "before"))
        if name == "before":
            ConversationStateStore(root).append_finalized_turn(session_id="studio-one", turn_id="first",
                trace_id="trace", user_text=TEXT, assistant_text="Dziękuję.", source="studio")
            continue
        for sid in ("studio-one", "studio-two"):
            session = JaznRuntimeSession(JaznConfig(root=root), session_id=sid, no_carryover=False,
                                         source_client="ollama_local_bridge")
            try:
                result = session.process_user_text("Podaj nazwę i kod projektu.", client="ollama_local_bridge",
                                                   lifecycle="persistent_daemon_async_job", process_reused=True)
                assert result["answer_ok"] and result["canonical_persistence_ok"]
                assert ("Srebrna Dolina — 00172" in result["final_visible_text"]) == (sid == "studio-one")
            finally:
                session.close()
        obs = snapshot(root)
        assert obs["session_events"]["found"] == 1
        assert obs["session_events"]["committed"] >= 1
        report = local_memory_observation(dict(local_observations=obs, runtime_write_ready=True))
        assert report.state == "reachable" and "trafienia 1" in report.detail


def test_observations():
    assert local_memory_observation({}).state == "unknown"
    assert local_memory_observation({"local_observations": {"enabled": False}}).state == "disabled"
    assert "1.25 s" in model_diagnostics(dict(local_observations={"last_model_ms": {"eval_duration_ms": 1250}}))
    assert qwen_budget("800") == 285 and qwen_budget("99999") == 540


def test_dialogue_guard():
    assert dialogue_output_issue("Muszę sformułować odpowiedź użytkownikowi.", identity=False)
    assert dialogue_output_issue("To samo zdanie pada tu kolejny raz. " * 3, identity=False)
    assert not dialogue_output_issue("Tak, tak, rozumiem.", identity=False)


def test_separate_fields():
    text = "Zapamiętaj, że kolor to granatowy, a numer to 045."
    assert resolve_fact(("kolor", "user"), [record(text)])["text"] == "granatowy"
    assert resolve_fact(("numer", "user"), [record(text)])["text"] == "045"
    assert not resolve_fact(("numer", "user"), [record("Nie " + text)])["ok"]


def test_self_state_boundary_in_project_reply():
    from latka_jazn.core.runtime_answer_validator import RuntimeAnswerValidator
    evidence = RuntimeAnswerValidator._self_state_truth_boundary_evidence
    assert evidence("Jestem w stanie gotowości do rozmowy, bez biologicznego samopoczucia.")
    assert not evidence("Jestem w stanie gotowości do rozmowy.")
    assert not evidence("Mam biologiczne samopoczucie.")
