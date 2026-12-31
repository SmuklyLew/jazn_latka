"""Isolated regression tests for 87.24. Never read a live operator store."""
import pytest

from latka_jazn.core.session_fact import fact_request, resolve_fact
from latka_jazn.core.local_observations import observe_turn, safe_metrics, snapshot
from tools import jazn_installer as install


TEXT = ("Cześć Łatko. Jak się masz? Chciałbym, żebyś zapamiętała kilka informacji. "
        "Nasz nowy projekt nazywa się Zielony Port, jego numer identyfikacyjny to 00743, "
        "a rozpoczęcie prac zaplanowałem na 17 lutego 2027 roku. Za dokumentację odpowiada Alicja, "
        "natomiast za testy odpowiada Marek. Powiedz mi przy okazji, co sądzisz o nazwie tego projektu?")


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for key in ("MEMORY_ROOT", "MEMORY_MODE", "RUNTIME_WORKSPACE_DIR", "MEMORY_TIER_DB"):
        monkeypatch.delenv("JAZN_" + key, raising=False)


QUESTION = ("Łatko, przypomnij mi, proszę, wszystkie szczegóły naszego projektu. "
            "Jak się nazywa, jaki ma numer, kiedy rozpoczynamy pracę i kto za co odpowiada?")


def test_scoped_question():
    assert fact_request(QUESTION) == ("szczegóły projektu", "user")
    for extra in (" Dopisz plan.", " Z poprzedniej sesji.", " I oceń ryzyko."):
        assert not fact_request(QUESTION + extra)
    records = [dict(user_text=TEXT, turn_id="x", trace_id="y"),
               dict(user_text=TEXT.replace("00743", "789"), turn_id="z", trace_id="t")]
    assert resolve_fact(("szczegóły projektu", "user"), records)["status"] == "ambiguous"


def test_new_runtime_recalls_compound_request(tmp_path, monkeypatch):
    from latka_jazn.config import JaznConfig
    from latka_jazn.core.conversation_state_store import ConversationStateStore
    from latka_jazn.core.runtime_session import JaznRuntimeSession
    for key in ("NETWORK_TIME_FIRST", "NETWORK_TIME_IN_TURN", "ALLOW_NETWORK", "DICTIONARY_ALLOW_NETWORK"):
        monkeypatch.setenv("JAZN_" + key, "0")
    (tmp_path / "main.py").touch()
    install.configure_installation(tmp_path, install.Plan(destination=str(tmp_path), create_memory=True,
                                                        memory_root=str(tmp_path / "memory")))
    ConversationStateStore(tmp_path).append_finalized_turn(session_id="test", turn_id="first", trace_id="trace",
        user_text=TEXT, assistant_text="Dziękuję.", source="studio")
    session = JaznRuntimeSession(JaznConfig(root=tmp_path), session_id="test", no_carryover=False,
                                 source_client="ollama_local_bridge")
    try:
        metrics = {}
        with observe_turn(metrics):
            result = session.process_user_text(QUESTION, client="ollama_local_bridge",
                                           lifecycle="persistent_daemon_async_job", process_reused=True)
        assert metrics.get("found") == 1 and not metrics.get("model_attempts")
        assert result["answer_ok"] and result["canonical_persistence_ok"]
        assert all(v in result["final_visible_text"] for v in ("Zielony Port", "00743", "17 lutego 2027",
                                                               "Alicja", "Marek"))
    finally:
        session.close()



def test_rejection_telemetry_does_not_grant_acceptance():
    from latka_jazn.core.runtime_truth_gate import evaluate_final_response_contract
    from latka_jazn.core.local_observations import FALLBACK_CODES
    for category in ("technical_fallback", "private arbitrary text"):
        metrics = {}
        with observe_turn(metrics):
            result = evaluate_final_response_contract(dict(
                fallback_classification=category, final_visible_integrity=dict(
                    valid=True, timestamp_present=True, origin_truth_valid=False, validation_passed=False)))
        assert not result.normal_response_allowed
        assert "classified_non_dynamic_response" in result.errors
        index = safe_metrics(metrics)["fallback_code"]
        assert type(index) is int
        assert FALLBACK_CODES[index] == (
            "technical_fallback" if category == "technical_fallback" else "other")
        assert "private" not in repr(metrics)


def test_native_policy():
    from latka_jazn.ollama_policy import direct_options
    assert direct_options("library/Qwen3.8:27b") == {"think": False}
    assert not direct_options("gemma3:latest")


def test_recall_in_separate_worker_after_upgrade(tmp_path, monkeypatch):
    from latka_jazn.config import JaznConfig
    from latka_jazn.core.conversation_state_store import ConversationStateStore
    from latka_jazn.core.runtime_session import JaznRuntimeSession
    from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker
    for key in ("NETWORK_TIME_FIRST", "NETWORK_TIME_IN_TURN", "ALLOW_NETWORK", "DICTIONARY_ALLOW_NETWORK"):
        monkeypatch.setenv("JAZN_" + key, "0")
    old, new, memory = tmp_path / "before", tmp_path / "after", tmp_path / "external"
    for folder in (old, new):
        folder.mkdir()
        (folder / "main.py").touch()
    install.configure_installation(old, install.Plan(destination=str(old), create_memory=True, memory_root=str(memory)))
    ConversationStateStore(old).append_finalized_turn(session_id="test", turn_id="first", trace_id="trace",
        user_text=TEXT, assistant_text="Dziękuję.", source="studio")
    install.configure_installation(new, install.Plan(destination=str(new), previous=str(old), memory_root=str(memory)))
    before = snapshot(new)["session_events"]
    worker = HardIsolatedRuntimeSessionWorker(session_factory=JaznRuntimeSession,
        config=JaznConfig(root=new, rest_cycle_enabled=False, hard_worker_process_isolation=True),
        session_id="test", no_carryover=False, source_client="ollama_local_bridge", command="chat",
        timeout_seconds=45.0, cancel_grace_seconds=0.1, startup_timeout_seconds=30.0)
    try:
        metrics = {}
        with observe_turn(metrics):
            result = worker.process_user_text(QUESTION, client="ollama_local_bridge",
                lifecycle="persistent_daemon_async_job", process_reused=True)
        assert result["answer_ok"] and result["canonical_persistence_ok"]
        assert all(v in result["final_visible_text"] for v in ("Zielony Port", "00743", "17 lutego 2027", "Alicja", "Marek"))
        after = snapshot(new)
        assert after["session_events"]["found"] == after["session_events"]["read"] == 1
        assert after["session_events"]["committed"] == before["committed"] + 1
        assert "lookup" in after["last_steps_ms"] and not metrics.get("model_attempts")
        assert "Zielony" not in repr(after)
    finally:
        worker.close()
