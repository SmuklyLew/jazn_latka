"""Isolated regression tests for 87.23. Never read a live operator store."""
from unittest.mock import patch
import pytest

from latka_jazn.core.session_fact import fact_request, project_statements, resolve_fact
from latka_jazn.core.local_observations import model_sample, observe_turn, safe_metrics
from tools import jazn_installer as install


TEXT = ("Cześć Łatko. Jak się masz? Chciałbym, żebyś zapamiętała kilka informacji. "
        "Nasz nowy projekt nazywa się Srebrna Dolina, jego numer identyfikacyjny to 48273, "
        "a rozpoczęcie prac zaplanowałem na 17 lutego 2027 roku. Za dokumentację odpowiada Alicja, "
        "natomiast za testy odpowiada Marek. Powiedz mi przy okazji, co sądzisz o nazwie tego projektu?")


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for key in ("MEMORY_ROOT", "MEMORY_MODE", "RUNTIME_WORKSPACE_DIR", "MEMORY_TIER_DB"):
        monkeypatch.delenv("JAZN_" + key, raising=False)


@pytest.mark.parametrize("question,value", [
    ("Podaj nazwę projektu.", "Srebrna Dolina"),
    ("Jaki jest numer identyfikacyjny projektu?", "48273"),
    ("Na kiedy zaplanowałem rozpoczęcie prac?", "17 lutego 2027"),
    ("Kto odpowiada za dokumentację?", "Alicja"),
    ("Kto odpowiada za testy?", "Marek"),
    ("Kto odpowiada za dokumentację i testy?", "dokumentacja – Alicja, testy – Marek"),
])
def test_fields(question, value):
    req = fact_request(question)
    assert req
    result = resolve_fact(req, [dict(user_text=TEXT, turn_id="first", trace_id="trace")])
    assert result["text"] == value and result["turn_id"] == "first"


def test_guard():
    assert not project_statements("Nie zapamiętuj tego. " + TEXT)
    assert not project_statements("Gdyby projekt nazywał się Las, jego kod to 001.")
    assert project_statements(TEXT.replace("48273", "00482")) == [("Srebrna Dolina", "00482")]
    request = fact_request("Podaj szczegóły projektu.")
    assert request
    assert not resolve_fact(request, [dict(user_text=TEXT.replace("17 lutego", "31 lutego"))])["ok"]


def test_reopen_after_upgrade(tmp_path):
    from latka_jazn.core.conversation_state_store import ConversationStateStore
    from latka_jazn.memory.local_profile import is_profile
    from latka_jazn.memory.memory_root import resolve_memory_root
    old, new = tmp_path / "old", tmp_path / "new"
    for folder in (old, new):
        folder.mkdir()
        (folder / "main.py").touch()
    memory = old / "memory"
    plan = install.Plan(mode=install.IN_PLACE, destination=str(old), memory_root=str(memory), create_memory=True)
    plan.validate(old)
    install.configure_installation(old, plan)
    assert is_profile(memory, verify_schema=True) and resolve_memory_root(old) == memory
    ConversationStateStore(old).append_finalized_turn(session_id="test", turn_id="first", trace_id="trace",
        user_text=TEXT, assistant_text="Dziękuję.", source="studio")
    assert install.previous_profile(old) == str(memory)
    install.configure_installation(new, install.Plan(destination=str(new), previous=str(old), memory_root=str(memory)))
    request = fact_request("Podaj szczegóły projektu.")
    assert request
    for root in (old, new):
        store = ConversationStateStore(root)
        result = store.lookup_session_fact("test", request)
        assert result["turn_id"] == "first" and result["record_sha256"]
        assert all(v in result["text"] for v in ("Srebrna Dolina", "48273", "17 lutego 2027", "Alicja", "Marek"))
        assert not store.lookup_session_fact("unrelated", request)["ok"]


def test_no_overwrite(tmp_path):
    folder = tmp_path / "memory"
    folder.mkdir()
    (folder / "mine").write_text("protected")
    with pytest.raises(install.Error):
        install.Plan(mode=install.IN_PLACE, destination=str(tmp_path), memory_root=str(folder),
                     create_memory=True).validate(tmp_path)
    assert (folder / "mine").read_text() == "protected"


def test_off(tmp_path):
    from latka_jazn.memory.availability import build_memory_availability_status
    install.configure_installation(tmp_path, install.Plan(memory_off=True))
    assert build_memory_availability_status(tmp_path).mode == "off"


def test_metrics_scoped():
    first, second = {}, {}
    with observe_turn(first):
        model_sample(dict(prompt_eval_count=101, eval_count=40, eval_duration=2_000_000_000,
                          num_predict=40, thinking_disabled=True, prompt="private"))
    with observe_turn(second):
        pass
    assert "eval_count" not in second and "prompt" not in first
    assert first["tokens_per_second"] == 20 and first["thinking_disabled"] == 1
    assert safe_metrics({"prompt": "private", "eval_count": -1, "num_predict": False}) == {}


def test_model_inventory_only(tmp_path):
    with patch.object(install.shutil, "which", return_value=str(tmp_path.parent / "ollama.exe")), \
            patch("tools.jazn_run_studio.probes.ollama", return_value={"selected_model_present": True}), \
            patch("tools.jazn_run_studio.probes.ollama_generation") as generate, \
            patch("tools.jazn_run_studio.core.save_settings") as save:
        install.configure_model(tmp_path, "qwen3:4b", False, generate=False)
    generate.assert_not_called()
    save.assert_called_once()


def test_local_generation_cutoff(tmp_path):
    import json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from latka_jazn.model_adapters.base import ModelAdapterRequest
    from latka_jazn.model_adapters.local_llm_adapter import LocalLlmAdapter
    calls = []
    model = "qwen3.8:27b"

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body):
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self.reply({"models": [dict(model=model, name=model, size=12000, digest="a" * 64)]})

        def do_POST(self):
            calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.reply(dict(done=True, done_reason="length", eval_duration=3_000_000_000,
                            eval_count=384, prompt_eval_count=120, load_duration=9000000,
                            message=dict(role="assistant", content="Niepełny tekst")))

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            adapter = LocalLlmAdapter(model=model, api_base=f"http://127.0.0.1:{server.server_port}", root=tmp_path)
            metrics = {}
            with observe_turn(metrics):
                result = adapter.generate(ModelAdapterRequest(prompt=TEXT))
            assert not result.generated
            assert len(calls) == 1 and calls[0]["think"] is False
            assert calls[0]["options"]["num_predict"] == 384
            assert metrics["num_predict"] == metrics["eval_count"] == 384
            assert metrics["thinking_disabled"] == 1 and metrics["tokens_per_second"] == 128
        finally:
            server.shutdown()
            thread.join(3)


class _MeasuredSession:
    def __init__(self, config, **kwargs):
        self.config = config
        self.session_id = kwargs["session_id"]
        self.state = self

    def to_dict(self):
        return {"session_id": self.session_id}

    def process_user_text(self, user_text, **kwargs):
        model_sample({"eval_count": 32, "prompt": user_text, "eval_duration": 2000000000})
        return {"ok": False, "error_code": "model_output_limit_reached"}

    def close(self):
        pass


def test_worker_metrics(tmp_path):
    from latka_jazn.config import JaznConfig
    from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker
    worker = HardIsolatedRuntimeSessionWorker(
        session_factory=_MeasuredSession, config=JaznConfig(root=tmp_path, rest_cycle_enabled=False,
            hard_worker_process_isolation=True), session_id="measured", no_carryover=False,
        source_client="process-test", command="process-test", timeout_seconds=10.0,
        cancel_grace_seconds=0.1, startup_timeout_seconds=20.0)
    try:
        metrics = {}
        with observe_turn(metrics):
            result = worker.process_user_text("synthetic")
        assert result["error_code"] == "model_output_limit_reached"
        assert metrics["eval_count"] == 32 and "prompt" not in metrics
    finally:
        worker.close()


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
        result = session.process_user_text("Podaj szczegóły projektu.", client="ollama_local_bridge",
                                           lifecycle="persistent_daemon_async_job", process_reused=True)
        assert result["answer_ok"] and result["canonical_persistence_ok"]
        assert all(v in result["final_visible_text"] for v in ("Srebrna Dolina", "48273", "17 lutego 2027",
                                                               "Alicja", "Marek"))
    finally:
        session.close()


def test_wizard_memory_choices(tmp_path, monkeypatch):
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows desktop")
    from tools import jazn_wizard as ui
    monkeypatch.setattr(ui.setup, "ROOT", tmp_path)
    app = ui.Wizard()
    try:
        app.window.withdraw()
        app.mode.set(install.IN_PLACE)
        app.page = "memory"
        app.render()
        plan = app.build_plan()
        assert plan.memory_root == str(tmp_path / "memory") and plan.create_memory
        assert not plan.test_generation
        app.memory_choice.set("off")
        app.render()
        off = app.build_plan()
        assert off.memory_off and not off.memory_root and not off.create_memory
        app.memory_choice.set("import")
        app.memory.set(str(tmp_path / "parts"))
        app.render()
        assert app.build_plan().memory and not app.build_plan().memory_root
        app.memory_choice.set("existing")
        app.memory_root.set(str(tmp_path / "memory"))
        app.render()
        assert app.build_plan().memory_root and not app.build_plan().memory
        assert not (tmp_path / "memory").exists()
    finally:
        app.window.destroy()


def test_combined_question_and_drafting():
    from latka_jazn.core.handlers.identity_boundary_handler import dialogue_output_issue
    request = fact_request("Podaj nazwę, numer, termin rozpoczęcia prac oraz podział obowiązków.")
    assert request and request[0] == "szczegóły projektu"
    assert fact_request("Kto odpowiada za dokumentację, a kto za testy?") == ("zespół projektu", "user")
    assert dialogue_output_issue("Plan odpowiedzi: najpierw powitam użytkownika.", identity=False)
    assert not dialogue_output_issue("Analiza: wyniki projektu.", identity=False)
