"""Local profile continuity with isolated roots, no model or private history."""
from pathlib import Path
import subprocess
import sys
import uuid

import pytest

from latka_jazn.memory.availability import build_memory_availability_status
from latka_jazn.memory.local_profile import is_profile, session_directory
from latka_jazn.memory.runtime_memory_install import DEFAULT_TIER_DB, initialize_transactional_memory_store
from tools.jazn_installer import Error, Plan, check_memory_destination, configure_installation


@pytest.fixture
def profile(tmp_path, monkeypatch):
    for key in ("JAZN_MEMORY_ROOT", "JAZN_RUNTIME_WORKSPACE_DIR", "JAZN_MEMORY_MODE", "JAZN_MEMORY_TIER_DB"):
        monkeypatch.delenv(key, raising=False)
    first, second, memory = tmp_path / "old/Jazn", tmp_path / "new/Jazn", tmp_path / "my memory"
    for root in (first, second):
        root.mkdir(parents=True)
        (root / "main.py").write_text("# isolated", encoding="utf-8")
        configure_installation(root, Plan(destination=str(root.parent), memory_root=str(memory),
                                           create_memory=root == first))
    return first, second, memory


def test_profile(profile):
    first, second, memory = profile
    assert is_profile(memory)
    for root in (first, second):
        status = build_memory_availability_status(root)
        assert status.persistent_memory_enabled and not status.recall_candidate_present
        result = initialize_transactional_memory_store(root)
        assert result["ok"] and Path(result["database_path"]) == memory / DEFAULT_TIER_DB
        assert not build_memory_availability_status(root, mode="off").persistent_memory_enabled


def test_restart(profile):
    first, second, memory = profile
    script = """
import sys
from pathlib import Path
from latka_jazn.core.conversation_state_store import ConversationStateStore
from latka_jazn.core.session_fact import fact_request
from tools.jazn_run_studio.chat_session_catalog import remember_session, load_sessions
root = Path(sys.argv[1])
store = ConversationStateStore(root)
sid = "studio-test"
if len(sys.argv) == 3:
    remember_session(root, sid, "http://127.0.0.1:38787")
    store.append_finalized_turn(session_id=sid, turn_id="first", trace_id="trace",
        user_text="Kod projektu to " + sys.argv[2] + ".", assistant_text="Dziękuję.", source="studio")
else:
    assert load_sessions(root)[0]["session_id"] == sid
    query = fact_request("Jaki kod projektu podałem?")
    assert query and not store.lookup_session_fact("other", query)["ok"]
    result = store.lookup_session_fact(sid, query)
    assert result["turn_id"] == "first" and result["record_sha256"]
    print(result["text"])
"""
    code = uuid.uuid4().hex
    for root, args in ((first, [code]), (second, [])):
        output = subprocess.check_output([sys.executable, "-X", "utf8", "-c", script, str(root), *args],
                                         cwd=Path(__file__).resolve().parents[1], timeout=60, encoding="utf-8")
        if root == second:
            assert output.strip() == code


def test_no_overwrite_or_overlap(profile, monkeypatch):
    first, second, memory = profile
    for folder in (memory, first, first / "child", first.parent):
        with pytest.raises(Error):
            check_memory_destination(Plan(destination=str(first.parent), memory_root=str(folder),
                                          create_memory=True), second)
    monkeypatch.setenv("JAZN_MEMORY_MODE", "off")
    assert session_directory(first) is None
    monkeypatch.delenv("JAZN_MEMORY_MODE")
    (memory / DEFAULT_TIER_DB).unlink()
    with pytest.raises(ValueError):
        session_directory(first)


def test_verified_runtime_recall(profile, monkeypatch):
    from latka_jazn.config import JaznConfig
    from latka_jazn.core.conversation_state_store import ConversationStateStore
    from latka_jazn.core.runtime_session import JaznRuntimeSession

    first, second, memory = profile
    for key in ("NETWORK_TIME_FIRST", "NETWORK_TIME_IN_TURN", "ALLOW_NETWORK", "DICTIONARY_ALLOW_NETWORK"):
        monkeypatch.setenv("JAZN_" + key, "0")
    code = uuid.uuid4().hex
    ConversationStateStore(first).append_finalized_turn(
        session_id="studio-probe", turn_id="first", trace_id="trace",
        user_text="Kod projektu to " + code + ".", assistant_text="Dziękuję.", source="studio")
    session = JaznRuntimeSession(JaznConfig(root=second), session_id="studio-probe",
                                 no_carryover=False, source_client="ollama_local_bridge")
    try:
        result = session.process_user_text("Jaki kod projektu podałem?", client="ollama_local_bridge",
                                           lifecycle="persistent_daemon_async_job", process_reused=True)
        assert result["answer_ok"] and result["canonical_persistence_ok"], result.get("runtime_truth_gate")
        assert code in result["final_visible_text"]
    finally:
        session.close()


def test_latest_session_after_upgrade(profile):
    from latka_jazn.core.runtime_session_state import RuntimeSessionStateStore
    from tools.jazn_installer import previous_profile

    first, second, memory = profile
    assert previous_profile(first) == str(memory)
    wake = dict(status="hydrated", ok=True, snapshot_id="test", snapshot_sha256="a" * 64,
                source_run_id="probe", validation_status="valid")
    writer = RuntimeSessionStateStore(first)
    state = writer.load_or_create(source_client="cli")
    state.update(user_text="Kontynuuj wątek", intent="continuity", route="memory")
    assert writer.save(state, continuity_context=wake, turn_count=1)["latest_session_pointer_saved"]
    reader = RuntimeSessionStateStore(second)
    restored = reader.load_or_create(source_client="cli")
    assert restored.session_id == state.session_id
    assert reader.verify_loaded_continuity(restored, wake)["verified"]


def test_mcp_owner_and_daemon_session_isolation(profile):
    from latka_jazn.core.admission_owner_context import admission_session_id, public_owner_digest
    from latka_jazn.core.conversation_state_store import ConversationStateStore
    from latka_jazn.mcp.developer_mode_surface import JAZN_TURN_TOOL, translate_developer_mode_tool_call

    first, second, memory = profile
    _, args, _ = translate_developer_mode_tool_call(
        JAZN_TURN_TOOL, dict(sessionId="studio-demo", clientTurnId="req", message="Kolor to błękit."))

    def identity(owner, request_id):
        return admission_session_id(args["session_id"], request_id=request_id,
                                    owner_sha256=public_owner_digest(owner) if owner else None)

    sid = identity("one", "req")
    assert sid
    ConversationStateStore(first).append_finalized_turn(
        session_id=sid, turn_id="first", trace_id="trace", user_text=args["message"],
        assistant_text="Dziękuję.", source="mcp")
    reader = ConversationStateStore(second)
    for owner in ("one", "two", None):
        key = identity(owner, "another")
        assert key
        answer = reader.lookup_session_fact(key, ("kolor", "user"))
        assert answer["ok"] == (owner == "one")
        if answer["ok"]:
            assert answer["text"] == "błękit"
