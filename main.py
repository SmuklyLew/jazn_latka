from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import io
import json
import os
import sys
from pathlib import Path
from typing import Any

from latka_jazn.version import PACKAGE_VERSION, PACKAGE_VERSION_FULL, schema_version

ACTIVE_PACKAGE_VERSION = PACKAGE_VERSION


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")


# ``main.py`` is the single control-plane entrypoint. ``run.py`` is only a thin
# user launcher and forwards its original argv here unchanged. Keep the
# dependency-free/version and host-preflight gates before importing the full
# runtime graph so portable/offline bootstrap semantics remain intact.
_ACTIVATION_COMMANDS = {
    "start",
    "restart",
    "reload",
    "chat",
    "chat-gpt",
    "chat-ollama",
    "runtime-bootstrap",
    "mcp-http",        # explicit MCP HTTP listener: a process-start command
    "supervisor-run",  # persistent supervisor: a process-start command
    "host-op-submit", # may submit daemon/supervisor start operations
    "__daemon-run-hotfix",
}


def _requested_command(argv: list[str]) -> str:
    return str(argv[0]).strip() if argv else "chat"


def _version_fast_path_requested(argv: list[str]) -> bool:
    return argv == ["--version"]


def _bootstrap_entrypoint_environment(argv: list[str]) -> None:
    from latka_jazn.dependencies.runtime import (
        DependencyStudioError,
        handoff_to_managed_python,
        prepare_entrypoint_environment,
    )

    root = Path(__file__).resolve().parent
    command = _requested_command(argv)
    try:
        result = prepare_entrypoint_environment(
            root, auto_install=command in _ACTIVATION_COMMANDS
        )
    except DependencyStudioError as exc:
        result = {
            "ok": False,
            "state": "dependency_bootstrap_error",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "reexec_python": None,
        }

    target = str(result.get("reexec_python") or "").strip()
    if target:
        exit_code = handoff_to_managed_python(
            target,
            [str(Path(__file__).resolve()), *argv],
            replace_process=True,
        )
        raise SystemExit(exit_code)

    if result.get("ok") is True:
        return

    os.environ["JAZN_DEPENDENCY_BOOTSTRAP_ERROR"] = json.dumps(
        result, ensure_ascii=False, sort_keys=True, default=str
    )
    if command not in _ACTIVATION_COMMANDS:
        return

    payload = {
        "ok": False,
        "error_code": "required_python_dependencies_not_ready",
        "command": command,
        "dependency_bootstrap": result,
        "recovery_hint": (
            "Uruchom tools/Start-JaznDependencyStudio.ps1 audit, następnie download/verify/install -Offline. "
            "Automatyczny bootstrap runtime nigdy nie pobiera pakietów z sieci."
        ),
        "truth_boundary": (
            "Runtime activation is blocked because activation-required core Python dependencies are not verified. "
            "Diagnostic/operator commands remain available."
        ),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), file=sys.stderr)
    raise SystemExit(78)


if __name__ == "__main__" and _version_fast_path_requested(sys.argv[1:]):
    _configure_stdio_utf8()
    print(PACKAGE_VERSION_FULL)
    raise SystemExit(0)

if __name__ == "__main__" and _requested_command(sys.argv[1:]) == "mcp-auth-preflight":
    from latka_jazn.mcp.oauth_preflight import run_oauth_preflight_cli

    _configure_stdio_utf8()
    raise SystemExit(run_oauth_preflight_cli(sys.argv[2:]))

if __name__ == "__main__" and _requested_command(sys.argv[1:]) == "operator-exec":
    # Dependency-free, allowlisted diagnostics; cannot activate Jaźń or expose shell.
    from latka_jazn.runtime.operator_executor import run_operator_executor_cli

    _configure_stdio_utf8()
    raise SystemExit(run_operator_executor_cli(sys.argv[2:]))

if __name__ == "__main__" and _requested_command(sys.argv[1:]) == "host-preflight":
    from latka_jazn.bootstrap.chatgpt_host_preflight import run_host_preflight_cli

    _configure_stdio_utf8()
    raise SystemExit(run_host_preflight_cli(sys.argv[2:]))

if __name__ == "__main__":
    # Direct main.py must honor the same UTF-8 wire contract as run.py,
    # including activation refusal before the full runtime is imported.
    _configure_stdio_utf8()
    _bootstrap_entrypoint_environment(list(sys.argv[1:]))
    # Dependency-empty cleanroom must reach its established exit contract
    # before resolving optional project-local configuration modules.
    from latka_jazn.core.system_config import SystemConfigError, apply_system_config
    try:
        apply_system_config(Path(__file__).resolve().parent, os.environ)
    except SystemConfigError as exc:
        print(json.dumps({"ok": False, "error_code": "system_config_invalid",
                          "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(78) from exc

# Install runtime-wide compatibility overlays before any import can transitively
# load runtime_daemon/chat_command_contract. This was previously owned by
# run.py; centralizing it here keeps every direct or wrapped main.py execution
# on the same system graph.
from latka_jazn.core.runtime_daemon_lifecycle_hotfix import install_runtime_daemon_lifecycle_hotfix
from latka_jazn.core.turn_authority_runtime_overlay import install_turn_authority_runtime_overlay

install_runtime_daemon_lifecycle_hotfix()
install_turn_authority_runtime_overlay()


from latka_jazn.config import JaznConfig
from latka_jazn.bootstrap.chatgpt_recovery import (
    DEFAULT_CHATGPT_PARTS_DIR,
    DEFAULT_CHATGPT_ROOT,
    recover_chatgpt_runtime,
    runtime_preflight,
)
from latka_jazn.core.canon.extraction import run_canon_extraction
from latka_jazn.core.clock import (
    TRUSTED_HOST_TIME_ISO_ENV_NAMES,
    TRUSTED_HOST_TIME_MONOTONIC_ANCHOR_ENV_NAMES,
    WarsawClock,
)
from latka_jazn.core.emotions import AffectiveState
from latka_jazn.core.identity_guard import IdentityPerspectiveGuard
from latka_jazn.core.renderer import ResponseRenderer
from latka_jazn.core.runtime_status import build_runtime_status
from latka_jazn.core.startup_contract import build_startup_status, build_startup_summary, build_self_check, build_truth_boundary_check, classify_fallback_text
from latka_jazn.core.self_knowledge_contract import build_self_knowledge_packet
from latka_jazn.core.runtime_composition import RuntimeCompositionRoot
from latka_jazn.core.memory_search_planner import MemorySearchPlanner
from latka_jazn.core.runtime_chat import run_persistent_chat
from latka_jazn.core.conversation_channel import (
    CANONICAL_OLLAMA_COMMAND,
    CANONICAL_OPENAI_COMMAND,
    model_channel_config_from_config,
    resolve_canonical_chat_session_id,
)
from latka_jazn.core.daemon_conversation_session import DaemonConversationSession
from latka_jazn.core.runtime_truth_gate import apply_runtime_truth_gate
from latka_jazn.memory.raw_memory_status import RawMemoryInspector
from latka_jazn.memory.normalization_sidecar import MemoryNormalizationSidecar
from latka_jazn.memory.conversation_archive import ConversationArchiveStore
from latka_jazn.cli_commands.export import export_payload
from latka_jazn.cli_commands.diagnostics import doctor_payload
from latka_jazn.tools.dedup_manifest import write_dedup_report
from latka_jazn.tools.active_extraction_cache import build_active_runtime_status, write_active_runtime_marker, visible_preview_contract_version
from latka_jazn.core.polish_understanding import PolishUnderstandingEngine
from latka_jazn.core.lexical_semantics import LexicalSemanticUnderstanding
from latka_jazn.nlp.polish_lemmatizer import PolishLemmatizationEngine
from latka_jazn.integrations.github_repository_plan import build_github_repository_plan, write_github_repository_plan
from latka_jazn.core.project_index import build_project_startup_index
from latka_jazn.nlp.topic_mismatch_guard import TopicMismatchGuard
from latka_jazn.nlp.dialogue_intent_classifier import DialogueIntentClassifier
from latka_jazn.core.route_registry import RouteRegistry
from latka_jazn.core.module_responsibility_map import ModuleResponsibilityMap
from latka_jazn.memory.requirements_ledger import RequirementsLedger
from latka_jazn.core.turn_trace_reader import TurnTraceReader
from latka_jazn.core.runtime_visible_answer_comparator import RuntimeVisibleAnswerComparator
from latka_jazn.nlp.external_dictionary_adapter import ExternalDictionaryAdapter
from latka_jazn.nlp.language_resource_registry import LanguageResourceRegistry
from latka_jazn.core.voice_source_contract import VoiceSourceContract
from latka_jazn.core.runtime_rendering_modes import RuntimeRenderingModeSelector
from latka_jazn.memory.raw_chat_importer import RawChatImporter
from latka_jazn.memory.runtime_write_access_contract import build_runtime_write_access_status
from latka_jazn.model_adapters.factory import build_model_adapter_status
from latka_jazn.nlp_reasoning.diagnostics import build_polish_morphology_diagnostics, build_polish_reasoning_diagnostics
from latka_jazn.nlp_reasoning.source_registry import PolishReasoningSourceRegistry
from latka_jazn.nlp_reasoning.adapters.online_lookup import PolishOnlineLookupPlanner
from latka_jazn.core.turn_route_trace import TurnRouteTrace
from latka_jazn.nlp_reasoning.lexical_resource_registry import LexicalResourceRegistry
from latka_jazn.core.chat_command_contract import (
    BridgeOutputMode, public_phase1_authorization_error, public_phase1_diagnostic,
    build_chatgpt_host_presentation_packet, chatgpt_result_has_displayable_runtime_final,
)
from latka_jazn.core.conversation_entrypoint_contract import auto_route_priority_text
from latka_jazn.core.chat_command_contract import apply_chat_cli_settings, apply_chatgpt_cli_settings, apply_ollama_cli_settings, apply_openai_cli_settings, attach_chatgpt_host_contract, attach_cli_flag_warning, build_chatgpt_host_bridge_turn_contract, guard_cli_flags_in_user_text, persist_chatgpt_host_visible_reply, resolve_ollama_cli_settings, run_jsonl_chat_bridge, write_chat_bridge_payload, write_local_ollama_visible_reply, runtime_owned_visible_reply_verified
from latka_jazn.core.host_visible_finalization import sha256_host_visible_text
from latka_jazn.core.bridge_discovery import discover_runtime_bridges
from latka_jazn.core.llm_route_resolver import ROUTE_CHATGPT_BRIDGE, apply_llm_route_to_config, build_llm_route_status
from latka_jazn.core.cli_normalization import normalize_cli_argv
from latka_jazn.core.model_guided_speech_runtime import build_model_guided_speech_status
from latka_jazn.core.daemon_autostart import DaemonEnsureResult
from latka_jazn.core.daemon_autostart import daemon_autostart_policy_status, ensure_daemon_for_runtime_turn
from latka_jazn.core.runtime_daemon import (
    DEFAULT_DAEMON_CHAT_CLI_WAIT_BUDGET_SECONDS,
    DEFAULT_DAEMON_CHAT_POLL_INTERVAL_SECONDS,
    DEFAULT_DAEMON_CHAT_TIMEOUT_SECONDS,
    DEFAULT_DAEMON_HOST,
    DEFAULT_DAEMON_PORT,
    DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    DEFAULT_START_TIMEOUT_SECONDS,
    apply_daemon_trusted_time_env,
    chat_daemon,
    chat_daemon_result,
    chat_daemon_submit,
    inject_daemon_trusted_time,
    init_runtime_write_v1_daemon,
    refresh_daemon_time,
    run_daemon,
    start_daemon,
    status_daemon,
    stop_daemon,
    trusted_host_time_env_available,
)

def _render_readonly_status(root: Path | None = None) -> str:
    cfg = JaznConfig(root=root or Path(__file__).resolve().parent)
    clock = WarsawClock(cfg.timezone)
    renderer = ResponseRenderer(clock, IdentityPerspectiveGuard())
    body = build_runtime_status(cfg, store=None, readonly=True)
    return renderer.render(body, AffectiveState(), clock.now(network_first=cfg.network_time_first, allow_fallback=cfg.local_time_fallback))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Runtime Jaźni Łatki: rozmowa bezpośrednia, cognitive-frame, diagnostyka i eksport paczek.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=PACKAGE_VERSION_FULL)
    parser.add_argument("--doctor", action="store_true", help="Uruchom diagnostykę pakietu i kontraktów bez rozpoczynania rozmowy.")
    parser.add_argument("--package-smoke", action="store_true", dest="package_smoke", help="Uruchom kontrolę gotowości paczki.")
    parser.add_argument("--package-profile", choices=("development", "system", "release", "export-without-git", "memory", "full"), default="system")
    parser.add_argument("--release-build", action="store_true", dest="release_build", help="Zbuduj atomowo zweryfikowaną paczkę release z czystego bieżącego commita.")
    parser.add_argument("--root", type=Path, default=None, help="Folder główny aktywnej paczki Jaźni.")
    parser.add_argument("--status", "--status-readonly", "--diagnostics-readonly", action="store_true", dest="status_readonly", help="Pokaż diagnostykę bez zapisu do pamięci. --status jest jawnym aliasem, nie skrótem argparse.")
    parser.add_argument("--cognitive-frame", "--chatgpt-frame", "--brain-frame", action="store_true", dest="cognitive_frame", help="Zwróć wewnętrzny pakiet poznawczy JSON dla ChatGPT, nie gotową odpowiedź użytkownikowi.")
    parser.add_argument("--debug-direct", action="store_true", dest="debug_direct", help="Pokaż techniczną ścieżkę bezpośrednią i fallback diagnostyczny zamiast rozmownej odpowiedzi.")
    parser.add_argument("--chat", "--loop", action="store_true", dest="chat_loop", help="Uruchom klienta stałej rozmowy z jedną daemon-owned sesją Jaźni; /exit lub EOF odłącza klienta bez zatrzymywania persistent runtime.")
    parser.add_argument("--chat-gpt", "--chatgpt", action="store_true", dest="chat_gpt", help="Kanoniczny most ChatGPT. Z wiadomością po -- zwraca zwarty pakiet hosta z jednoznaczną akcją; stdin zachowuje pełny JSONL. Jawne --final-only pokazuje tekst tylko po przejściu bramy prezentacji.")
    parser.add_argument("--chat-gpt-final-only", action="store_true", dest="chat_gpt_final_only", help=argparse.SUPPRESS)
    parser.add_argument("--final-only", action="store_true", dest="final_only", help=argparse.SUPPRESS)
    parser.add_argument("--chat-open-ai", "--openai-api", action="store_true", dest="chat_open_ai", help="Uruchom lokalny runtime Jaźni z model_adapter przez OpenAI Responses API; wymaga OPENAI_API_KEY i nie udaje połączenia bez klucza.")
    parser.add_argument("--openai-model", default=None, help="Model dla --chat-open-ai; domyślnie JAZN_MODEL_NAME albo konfiguracja runtime.")
    parser.add_argument("--openai-api-base", default=None, help="Bazowy URL API dla --chat-open-ai; domyślnie https://api.openai.com/v1.")
    parser.add_argument("--openai-timeout", type=float, default=None, help="Timeout sekund dla adaptera OpenAI w --chat-open-ai.")
    parser.add_argument("--openai-max-output-tokens", type=int, default=None, help="Limit output tokens dla adaptera OpenAI w --chat-open-ai.")
    parser.add_argument("--chat-openai", action="store_true", dest="chat_open_ai", help=argparse.SUPPRESS)
    parser.add_argument("--chat-ollama", "--ollama", action="store_true", dest="local_llm", help="Uruchom lokalny runtime Jaźni z Ollamą. W TTY otwiera rozmowę, stdin pozostaje JSONL; pojedynczy model z /api/tags jest wybierany automatycznie.")
    parser.add_argument("--ollama-api-base", "--local-llm-api-base", dest="ollama_api_base", default=None, help="Bazowy URL Ollamy; domyślnie http://127.0.0.1:11434.")
    parser.add_argument("--ollama-model", "--local-llm-model", dest="ollama_model", default=None, help="Nazwa lokalnego modelu Ollama.")
    parser.add_argument("--ollama-timeout", type=float, default=None, help="Timeout sekund dla adaptera Ollama.")
    parser.add_argument("--ollama-max-output-tokens", type=int, default=None, help="Limit tokenów odpowiedzi dla adaptera Ollama.")
    parser.add_argument("--bridge-discovery", action="store_true", dest="bridge_discovery", help="Pokaż wykryte mosty runtime: --chat, --chat-gpt, --chat-open-ai i daemon.")
    parser.add_argument("--daemon-run", action="store_true", dest="daemon_run", help="Uruchom foreground daemon stałej aktywnej Jaźni: lokalny HTTP loopback + PID + heartbeat + marker JAZN_ACTIVE_RUNTIME.json.")
    parser.add_argument("--daemon-start", action="store_true", dest="daemon_start", help="Uruchom daemon Jaźni w tle i zwróć status startu.")
    parser.add_argument("--daemon-status", action="store_true", dest="daemon_status", help="Sprawdź marker, PID, heartbeat i endpoint /status daemonu Jaźni.")
    parser.add_argument("--daemon-snapshot", action="store_true", dest="daemon_snapshot", help="Z --daemon-status nie sonduj endpointu; pokaż marker, PID i heartbeat.")
    parser.add_argument("--daemon-stop", action="store_true", dest="daemon_stop", help="Poproś działający lokalny daemon Jaźni o zatrzymanie i zamknięcie sesji.")
    parser.add_argument("--daemon-host", default=DEFAULT_DAEMON_HOST, help="Adres bindowania daemonu; domyślnie tylko loopback 127.0.0.1.")
    from latka_jazn.core.system_config import local_ports
    parser.add_argument("--daemon-port", type=int, default=local_ports(Path(__file__).resolve().parent)[0], help="Port lokalnego daemonu Jaźni.")
    parser.add_argument("--daemon-heartbeat-interval", type=float, default=DEFAULT_HEARTBEAT_INTERVAL_SECONDS, help="Co ile sekund daemon odświeża marker aktywnego runtime.")
    parser.add_argument("--daemon-console", choices=("hidden", "visible"), default=None, help="Windows: hidden nie tworzy migającego okna; visible utrzymuje jedno stałe okno diagnostyczne daemona.")
    parser.add_argument("--daemon-start-timeout", type=float, default=DEFAULT_START_TIMEOUT_SECONDS, help="Ile sekund --daemon-start czeka na odpowiedź /status.")
    parser.add_argument("--daemon-marker-output", type=Path, default=None, help="Opcjonalna ścieżka markera JAZN_ACTIVE_RUNTIME.json dla daemonu.")
    parser.add_argument("--daemon-instance-id", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--daemon-refresh-time", action="store_true", dest="daemon_refresh_time", help="Poproś daemon o odświeżenie trusted/degraded timestamp cache i zwróć status.")
    parser.add_argument("--runtime-write-status", action="store_true", dest="runtime_write_status", help="Pokaż kontrakt dostępu do memory/sqlite/runtime_write_v1 bez zapisu.")
    parser.add_argument("--runtime-write-init", action="store_true", dest="runtime_write_init", help="Utwórz czysty memory/sqlite/runtime_write_v1 i shard manifesty, jeśli ich brakuje.")
    parser.add_argument("--daemon-send", action="store_true", dest="daemon_send", help="Wyślij jedną wiadomość przez działający daemon HTTP; jeśli daemon nie działa, spróbuj go uruchomić.")
    parser.add_argument("--daemon-submit", action="store_true", dest="daemon_submit", help="Dodaj turę do kolejki daemonu i natychmiast zwróć request_id bez czekania na wynik.")
    parser.add_argument("--daemon-result", default=None, metavar="REQUEST_ID", help="Pobierz stan lub gotowy wynik wcześniej zleconej tury daemonu.")
    parser.add_argument("--daemon-request-id", default=None, help="Jawny idempotentny request_id dla --daemon-send/--daemon-submit/--chat-gpt.")
    parser.add_argument("--daemon-channel", choices=("chatgpt", "ollama"), default="chatgpt", help="Jawny kanał --daemon-send/--daemon-submit. Domyślnie most ChatGPT, nie Ollama z env.")
    parser.add_argument("--daemon-final-only", action="store_true", dest="daemon_final_only", help="Z --daemon-send wypisz tylko final_visible_text, gdy runtime zwróci finalną odpowiedź.")
    parser.add_argument("--daemon-chat-timeout", type=float, default=DEFAULT_DAEMON_CHAT_TIMEOUT_SECONDS, help="Timeout sekund dla jednej tury POST /chat przez daemon.")
    parser.add_argument("--daemon-wait-budget", type=float, default=DEFAULT_DAEMON_CHAT_CLI_WAIT_BUDGET_SECONDS, help="Maksymalny czas jednego procesu CLI na oczekiwanie na wynik asynchronicznej tury; po nim zwracany jest request_id do późniejszego odczytu.")
    parser.add_argument("--daemon-poll-interval", type=float, default=DEFAULT_DAEMON_CHAT_POLL_INTERVAL_SECONDS, help="Odstęp sekund między odczytami /chat-result podczas oczekiwania CLI.")
    parser.add_argument("--ensure-daemon", action="store_true", dest="ensure_daemon", help="Przed trasą rozmowy zapewnij żywy daemon: status -> start -> /ready -> heartbeat.")
    parser.add_argument("--no-ensure-daemon", action="store_true", dest="no_ensure_daemon", help="Wyłącz autostart daemonu tylko dla tej komendy.")
    parser.add_argument("--daemon-autostart-policy", action="store_true", dest="daemon_autostart_policy", help="Pokaż politykę JAZN_DAEMON_AUTOSTART bez uruchamiania daemonu.")
    parser.add_argument("--trusted-time-iso", default=None, help="Zaufany timestamp ISO wstrzyknięty przez host/loader ChatGPT; aktywuje trusted time bez sieci w sandboxie.")
    parser.add_argument("--trusted-time-source", default=None, help="Opis źródła dla --trusted-time-iso / JAZN_TRUSTED_TIME_ISO.")
    parser.add_argument("--trusted-time-max-age-seconds", type=int, default=None, help="Maksymalny wiek wstrzykniętego trusted timestampu; domyślnie polityka czasu runtime.")
    parser.add_argument("--runtime-preflight", action="store_true", dest="runtime_preflight", help="Sprawdź folder, manifest i marker przed użyciem runtime; bez automatycznej naprawy.")
    parser.add_argument("--recover-chatgpt-runtime", action="store_true", dest="recover_chatgpt_runtime", help="Odtwórz runtime po resecie ChatGPT z części ZIP, zweryfikuj i aktywuj atomowo.")
    parser.add_argument("--auto-recover-runtime", action="store_true", dest="auto_recover_runtime", help="Dla trasy rozmowy automatycznie uruchom recovery, gdy preflight wykryje brak pełnego runtime.")
    parser.add_argument("--no-runtime-preflight", action="store_true", dest="no_runtime_preflight", help="Wyłącz preflight tylko dla jawnej diagnostyki/development; niezalecane dla rozmowy.")
    parser.add_argument("--recovery-parts-dir", type=Path, default=DEFAULT_CHATGPT_PARTS_DIR, help="Folder części ZIP i sidecarów recovery.")
    parser.add_argument("--recovery-zip-name", default=None, help="Bazowa nazwa ZIP-a; domyślnie wykrywana z manifestu.")
    parser.add_argument("--recovery-destination", type=Path, default=DEFAULT_CHATGPT_ROOT, help="Docelowy aktywny folder runtime po recovery.")
    parser.add_argument("--recovery-work-dir", type=Path, default=None, help="Folder roboczy recovery z kanonicznymi linkami, ZIP-em i postępem.")
    parser.add_argument("--recovery-budget-seconds", type=float, default=25.0, help="Budżet jednego wywołania ekstrakcji; recovery jest resumowalne między plikami.")
    parser.add_argument("--recovery-unbounded", action="store_true", help="Nie ograniczaj czasu ekstrakcji w lokalnym środowisku.")
    parser.add_argument("--recovery-skip-crc", action="store_true", help="Pomiń pełny test CRC ZIP-a; tylko do diagnostyki.")
    parser.add_argument("--recovery-force-reextract", action="store_true", help="Nie używaj istniejącego poprawnego folderu; rozpocznij czyste staging extraction.")
    parser.add_argument("--recovery-no-daemon", action="store_true", help="Po recovery nie uruchamiaj daemonu.")
    parser.add_argument("--session-id", default=None, help="Opcjonalny identyfikator sesji. Dla tras rozmowy brak wartości oznacza wspólną kanoniczną sesję jazn-main, aby --chat i --chat-* zachowywały continuity.")
    parser.add_argument("--no-carryover", action="store_true", dest="no_carryover", help="Rozpocznij czystą sesję bez wczytywania checkpointu poprzedniego uruchomienia; bieżąca pętla nadal zachowuje kontekst między turami.")
    parser.add_argument("--github-plan", action="store_true", dest="github_plan", help="Zapisz i pokaż plan repozytoriów Latka.Jazn oraz Latka.Jazn.Memory bez wykonywania pushu.")
    parser.add_argument("--dedup-report", action="store_true", dest="dedup_report", help="Zbuduj raport duplikatów treści i SHA-256 bez usuwania plików.")
    parser.add_argument("--lexical-frame", action="store_true", dest="lexical_frame", help="Pokaż raport leksykalny aktualnej Jaźni: polskie rozumienie + rozszerzona semantyka słów i fraz.")
    parser.add_argument("--nlp-frame", action="store_true", dest="nlp_frame", help="Pokaż raport NLP aktualnej Jaźni: tokeny, lemma_candidates, selected_lemma, confidence i provider.")
    parser.add_argument("--runtime-preview", action="store_true", dest="runtime_preview", help="Pokaż krótki, czytelny podgląd jednej tury runtime: final_visible_text + kluczowe pola diagnostyczne. Nie wypisuje pełnej koperty cognitive-frame do terminala.")
    parser.add_argument("--preview-persist", action="store_true", dest="preview_persist", help="Jawnie zezwól --runtime-preview/--dev-preview na zapis zwykłej pamięci rozmownej. Domyślnie preview jest read-only dla pamięci użytkowej.")
    parser.add_argument("--dev-preview", action="store_true", dest="dev_preview", help="Tryb deweloperski: pokaż pełny payload runtime-preview/cognitive-frame na stdout albo zapisz go przez --runtime-preview-output.")
    parser.add_argument("--preview-local-ollama", action="store_true", dest="preview_local_ollama", help="Jawnie użyj lokalnego adaptera Ollama w jednorazowym --dev-preview/--runtime-preview; nie wybieraj host_bridge po nazwie klienta.")
    parser.add_argument("--runtime-preview-output", type=Path, default=None, help="Opcjonalna ścieżka pliku JSON dla --runtime-preview/--dev-preview; pełny payload trafia do pliku, a stdout zwraca tylko krótki, czytelny wynik.")
    parser.add_argument("--active-cache-status", action="store_true", dest="active_cache_status", help="Pokaż status aktywnego rozpakowanego folderu i decyzję, czy trzeba ponownie rozpakować ZIP.")
    parser.add_argument("--project-startup-index", action="store_true", dest="project_startup_index", help="Zbuduj i pokaż mapę plików oraz modułów/funkcji Jaźni przy rozruchu.")
    parser.add_argument("--topic-guard", action="store_true", dest="topic_guard", help="Pokaż raport TopicMismatchGuard dla wiadomości bez generowania pełnej odpowiedzi.")
    parser.add_argument("--dialogue-intent", action="store_true", dest="dialogue_intent", help="Pokaż klasyfikację aktu rozmowy aktywnego runtime bez generowania odpowiedzi.")
    parser.add_argument("--module-responsibility-map", action="store_true", dest="module_responsibility_map", help="Zbuduj semantyczną mapę odpowiedzialności modułów i funkcji.")
    parser.add_argument("--seed-requirements-ledger", action="store_true", dest="seed_requirements_ledger", help="Dopisz wymagania aktywnego manifestu do requirements ledger.")
    parser.add_argument("--last-turn", action="store_true", dest="last_turn", help="Pokaż ostatni turn checkpoint: exact_runtime_text, visible_text, route, template_origin i source-origin.")
    parser.add_argument("--compare-runtime-visible", action="store_true", dest="compare_runtime_visible", help="Porównaj exact runtime text z widoczną odpowiedzią ChatGPT dla ostatniej tury albo --trace-id.")
    parser.add_argument("--dictionary-lookup", action="store_true", dest="dictionary_lookup", help="Sprawdź termin przez cache/mini-leksykon/adaptory słowników; nie udawaj lookupu online bez providera.")
    parser.add_argument("--language-resources", action="store_true", dest="language_resources", help="Pokaż rejestr dostępnych i opcjonalnych zasobów językowych/słownikowych.")
    parser.add_argument("--polish-reasoning-frame", action="store_true", dest="polish_reasoning_frame", help="Pokaż warstwowy frame Polish Reasoning: normalizacja, morfologia, semantyka, reply policy i status providerów.")
    parser.add_argument("--polish-reasoning-sources", action="store_true", dest="polish_reasoning_sources", help="Pokaż rejestr źródeł/licencji/cache dla warstwy Polish Reasoning.")
    parser.add_argument("--polish-reasoning-bootstrap-plan", action="store_true", dest="polish_reasoning_bootstrap_plan", help="Pokaż komendy lokalnej instalacji providerów NLP bez ich automatycznego pobierania.")
    parser.add_argument("--nlp-resource-status", action="store_true", dest="nlp_resource_status", help="Pokaż status lexical resource registry/cache: źródła, licencje, dostępność i projektowy leksykon bez pobierania dużych danych.")
    parser.add_argument("--polish-morphology", action="store_true", dest="polish_morphology", help="Pokaż szczegółową analizę morfologiczną poprzednia linia runtime: Morfeusz/PoliMorf, kandydaci i selected_lemma.")
    parser.add_argument("--morfeusz-status", action="store_true", dest="morfeusz_status", help="Pokaż status realnego providera Morfeusz2/SGJP w Polish Reasoning.")
    parser.add_argument("--polimorf-status", action="store_true", dest="polimorf_status", help="Pokaż status opcjonalnego lokalnego providera PoliMorf.")
    parser.add_argument("--wsjp-lookup-plan", action="store_true", dest="wsjp_lookup_plan", help="Zbuduj bezpieczny plan lookupu WSJP dla terminu; nie scrapuje masowo strony.")
    parser.add_argument("--nkjp-lookup-plan", action="store_true", dest="nkjp_lookup_plan", help="Zbuduj bezpieczny plan lookupu NKJP/concordance dla terminu; nie pobiera pełnego korpusu.")
    parser.add_argument("--voice-source-contract", action="store_true", dest="voice_source_contract", help="Pokaż kontrakt: Jaźń jako źródło, ChatGPT/model jako kanał głosu.")
    parser.add_argument("--rendering-mode", action="store_true", dest="rendering_mode", help="Pokaż decyzję naturalna odpowiedź vs exact runtime/diagnostyka.")
    parser.add_argument("--raw-chat-status", action="store_true", dest="raw_chat_status", help="Pokaż status memory/raw/chat.html i istniejącego indeksu SQLite.")
    parser.add_argument("--raw-chat-status-json", action="store_true", dest="raw_chat_status_json", help="Pokaż uczciwy status raw memory/indexu jako JSON aktywnego runtime.")
    parser.add_argument("--conversation-archive-status", action="store_true", dest="conversation_archive_status", help="Pokaż status conversation_archive/FTS/staging zbudowanych z raw_chats/*.html.")
    parser.add_argument("--conversation-archive-search", action="store_true", dest="conversation_archive_search", help="Szukaj w osobnym conversation_fts i zwróć UID/provenance do archive/staging.")
    parser.add_argument("--conversation-archive-limit", type=int, default=8, help="Limit trafień dla --conversation-archive-search.")
    parser.add_argument("--conversation-archive-show-snippets", action="store_true", dest="conversation_archive_show_snippets", help="Dołącz krótkie excerpt z prywatnego archive do wyników wyszukiwania.")
    parser.add_argument("--status-json", action="store_true", dest="status_json", help="Pokaż startup/runtime status jako JSON bez parsowania prozy.")
    parser.add_argument("--model-adapter-status", action="store_true", dest="model_adapter_status", help="Pokaż status adapterów modeli: skonfigurowane/nieudawane.")
    parser.add_argument("--model-guided-speech-status", action="store_true", dest="model_guided_speech_status", help="Pokaż status adaptera mowy model-guided: trasa LLM, adapter, host bridge, blokada kosztów i zdolność generacji.")
    parser.add_argument("--llm-route-status", action="store_true", dest="llm_route_status", help=f"Pokaż decyzję routingu LLM: {auto_route_priority_text()}.")
    parser.add_argument("--startup-status", action="store_true", dest="startup_status", help="Pokaż własny kontrakt startowy runtime: lekki loader ChatGPT + obowiązki przejęte przez Jaźń.")
    parser.add_argument("--startup-status-fast", action="store_true", dest="startup_status_fast", help="Pokaż szybki startup status bez deep SQLite i bez sieci.")
    parser.add_argument("--startup-status-deep", action="store_true", dest="startup_status_deep", help="Pokaż pełny deep startup audit; może trwać długo.")
    parser.add_argument("--turn-trace", action="store_true", dest="turn_trace", help="Pokaż lekki ślad trasy tury: classifier -> guard -> route -> handler -> validator.")
    parser.add_argument("--network-time-check", action="store_true", dest="network_time_check", help="Jawna diagnostyka czasu sieciowego; zwykła rozmowa wymaga trusted network time albo blokuje normalną odpowiedź.")
    parser.add_argument("--sqlite-integrity-audit", action="store_true", dest="sqlite_integrity_audit", help="Jawny deep audit SQLite z integrity_check/foreign_key_check.")
    parser.add_argument("--self-check", action="store_true", dest="self_check", help="Pokaż skrócony self-check runtime i potwierdzenie, że procedura startowa jest własnością systemu Jaźni.")
    parser.add_argument("--self-knowledge-status", action="store_true", dest="self_knowledge_status", help="Pokaż operacyjny kontrakt: kim jest Łatka, co może pamiętać, czego się uczy, co umie i jak mówi o emocjach bez zmyślania.")
    parser.add_argument("--self-knowledge-deep", action="store_true", dest="self_knowledge_deep", help="Z --self-knowledge-status wykonaj głębszą diagnostykę SQLite warstw pamięci.")
    parser.add_argument("--truth-boundary-check", action="store_true", dest="truth_boundary_check", help="Pokaż granicę prawdy runtime/ChatGPT/pliki/pamięć/ZIP.")
    parser.add_argument("--fallback-audit", action="store_true", dest="fallback_audit", help="Zbadaj tekst jako możliwy fallback, stale route albo kontrakt zamiast odpowiedzi.")
    parser.add_argument("--memory-plan", action="store_true", dest="memory_plan", help="Pokaż plan wyszukiwania pamięci i trafienia plików kanonicznych bez generowania zwykłej odpowiedzi.")
    parser.add_argument("--canon-extraction-preview", action="store_true", dest="canon_extraction_preview", help="Przeskanuj prywatne źródła kanonu i zapisz raport/progress bez modyfikowania kanonu runtime.")
    parser.add_argument("--canon-extraction-write-private", action="store_true", dest="canon_extraction_write_private", help="Przeskanuj źródła i zapisz lokalny prywatny moduł .py canon extension; nie commitować bez recenzji.")
    parser.add_argument("--canon-extraction-progress", type=Path, default=None, help="Opcjonalna ścieżka JSONL postępu dla ekstrakcji kanonu.")
    parser.add_argument("--canon-extraction-verbose-progress", action="store_true", dest="canon_extraction_verbose_progress", help="Wypisuj zdarzenia progress JSONL na stdout oprócz zapisu do pliku.")
    parser.add_argument("--canon-extra-source", action="append", default=[], help="Dodatkowe źródło kanonu względne wobec root; można powtórzyć.")
    parser.add_argument("--memory-normalization-status", action="store_true", dest="memory_normalization_status", help="Pokaż status niedestrukcyjnego sidecara normalizacji pamięci.")
    parser.add_argument("--normalize-memory-sidecar", action="store_true", dest="normalize_memory_sidecar", help="Zbuduj lub zaktualizuj sidecar normalizacji pamięci bez modyfikowania aktywnej bazy rozmów.")
    parser.add_argument("--wake-state-status", action="store_true", dest="wake_state_status", help="Pokaż status aktywnego wake_state z sidecara pamięci.")
    parser.add_argument("--build-wake-state", action="store_true", dest="build_wake_state", help="Zbuduj wake_state z istniejących rekordów sidecara normalizacji.")
    parser.add_argument("--dedupe-memory-sidecar", action="store_true", dest="dedupe_memory_sidecar", help="Zbuduj warstwowe grupy duplikatów w sidecarze bez kasowania rekordów źródłowych.")
    parser.add_argument("--dry-run", action="store_true", dest="dry_run", help="Tryb kontrolny dla operacji normalizacji/wake_state bez zapisu.")
    parser.add_argument("--normalization-limit", type=int, default=None, help="Opcjonalny limit rekordów dla sidecara normalizacji, używany głównie w testach i audytach.")
    parser.add_argument("--dedupe-min-group-size", type=int, default=2, help="Minimalny rozmiar grupy dla warstwowej deduplikacji sidecara.")
    parser.add_argument("--write-active-runtime-marker", action="store_true", dest="write_active_runtime_marker", help="Zapisz JAZN_ACTIVE_RUNTIME.json dla aktywnego folderu i cache rozpakowania.")
    parser.add_argument("--source-zip", type=Path, default=None, help="Opcjonalna ścieżka ZIP-a źródłowego do porównania checksum w aktywnym cache.")
    parser.add_argument("--marker-output", type=Path, default=None, help="Opcjonalna ścieżka pliku JAZN_ACTIVE_RUNTIME.json.")
    parser.add_argument("--record-final-reply", action="store_true", dest="record_final_reply", help="Zgodnościowa druga faza hosta; wymaga niezużytego host_request_contract_hash i przechodzi tę samą bramę co helper.")
    parser.add_argument("--turn-id", default=None, help="turn_id z cognitive_turn_envelope dla --record-final-reply.")
    parser.add_argument("--trace-id", default=None, help="trace_id z cognitive_turn_envelope dla --record-final-reply.")
    parser.add_argument("--host-request-contract-hash", default=None, help="Hash niezużytego kontraktu phase-1 wymagany przez --record-final-reply.")
    parser.add_argument("--timestamp-header", default=None, help="timestamp_header z cognitive_turn_envelope dla --record-final-reply.")
    parser.add_argument("--timestamp-sample-iso", default=None)
    parser.add_argument("--timestamp-source", default=None)
    parser.add_argument("--timestamp-trusted", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--author-id", default=None)
    parser.add_argument("--author-label", default=None)
    parser.add_argument("--author-source", default=None)
    parser.add_argument("--state-emoticon", default=None, help="Zweryfikowany emotikon stanu dla bieżącej tury.")
    parser.add_argument("--final-text-file", type=Path, default=None, help="Opcjonalny plik z finalną widoczną odpowiedzią do zapisania w ledgerze.")
    export_group = parser.add_mutually_exclusive_group()
    export_group.add_argument("--export-system", action="store_true", help="Utwórz paczkę system-only bez memory/ i workspace_runtime/.")
    export_group.add_argument("--export-memory", action="store_true", help="Utwórz paczkę memory-only z memory/ i workspace_runtime/.")
    export_group.add_argument("--export-full", action="store_true", help="Utwórz pełną paczkę systemu wraz z pamięcią.")
    export_group.add_argument("--export-nlp", action="store_true", help="Utwórz paczkę NLP-resources-only bez pamięci i bez ciężkich modeli.")
    export_group.add_argument("--export-github-source-safe", action="store_true", help="Utwórz paczkę źródłową bez surowej pamięci i aktywnych baz SQLite.")
    parser.add_argument("--export-preview", action="store_true", help="Pokaż plan prywatnego eksportu bez tworzenia ZIP.")
    parser.add_argument("--confirm-private-data", default=None, help="Jednorazowy token potwierdzenia dla eksportu memory/full.")
    parser.add_argument("--output", type=Path, default=None, help="Opcjonalna ścieżka ZIP dla eksportu.")
    parser.add_argument("message", nargs=argparse.REMAINDER, help="Treść wiadomości dla runtime.")
    return parser


def _message_from_remainder(parts: list[str]) -> str:
    if parts and parts[0] == "--":
        parts = parts[1:]
    return " ".join(parts).strip()


def _env_flag_enabled(name: str, *, default: bool = True) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "nie", "off"}


def _optional_positive_env_int(name: str) -> int | None:
    raw = str(os.environ.get(name, "")).strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _chatgpt_daemon_marker_path(cfg: JaznConfig) -> Path:
    return cfg.active_runtime_marker_path


def _daemon_status_allows_chatgpt_fast_path(status: dict[str, object]) -> bool:
    active_state = str(status.get("active_state") or "")
    return active_state == "active_trusted" and status.get("endpoint_reachable") is True


def _sync_supplied_trusted_time_to_daemon(
    *,
    cfg: JaznConfig,
    host: str,
    port: int,
    trusted_time_iso: str | None,
    trusted_time_source: str | None,
    trusted_time_max_age_seconds: int | None,
    required: bool = False,
) -> dict[str, object] | None:
    """Synchronize an explicitly host-supplied timestamp into a live daemon.

    ``apply_daemon_trusted_time_env`` updates only the current CLI process.  A
    daemon that was started earlier is a separate process and therefore cannot
    observe that environment change.  This helper closes that process boundary
    through the existing loopback-only ``/trusted-time`` endpoint.

    The helper never derives trusted time from the local machine clock.  When no
    explicit host timestamp is present it returns ``None`` and leaves the daemon
    time state unchanged.
    """
    normalized_iso = str(trusted_time_iso or "").strip()
    if not normalized_iso:
        return None

    # Environment aliases can outlive an earlier in-process CLI call in test
    # harnesses or embedded hosts.  Synchronize only a timestamp that the
    # canonical clock currently accepts as fresh trusted host time.
    validation_sample = WarsawClock(cfg.timezone).now(network_first=False)
    if validation_sample.trusted is not True:
        if required:
            return {
                "ok": False,
                "error_code": "trusted_host_time_invalid_or_stale",
                "trusted_time_iso": normalized_iso,
                "source": trusted_time_source,
            }
        return None

    return inject_daemon_trusted_time(
        cfg,
        trusted_time_iso=normalized_iso,
        source=str(trusted_time_source or "chatgpt_loader_time").strip() or "chatgpt_loader_time",
        max_age_seconds=trusted_time_max_age_seconds,
        host=host,
        port=port,
    )


def _try_chat_gpt_one_shot_via_daemon(
    *,
    cfg: JaznConfig,
    text: str,
    session_id: str | None,
    no_carryover: bool,
    host: str,
    port: int,
    timeout: float,
    output_mode: BridgeOutputMode,
    request_id: str | None = None,
    wait_budget: float | None = None,
    poll_interval: float = DEFAULT_DAEMON_CHAT_POLL_INTERVAL_SECONDS,
    trusted_time_iso: str | None = None,
    trusted_time_source: str | None = None,
    trusted_time_max_age_seconds: int | None = None,
    trusted_time_required: bool = False,
    transport_observability: dict[str, Any] | None = None,
) -> int | None:
    """Prefer a live daemon for `--chat-gpt -- <text>` without exposing a second public flag.

    The daemon owns the initialized runtime session. If its identity cannot be
    verified or transport fails, the caller must stop rather than start a local
    conversation or replay a possibly accepted turn.
    """
    if not text.strip() or not _env_flag_enabled("JAZN_CHATGPT_PREFER_DAEMON", default=True):
        return None
    marker_path = _chatgpt_daemon_marker_path(cfg)
    if not marker_path.exists():
        return None
    try:
        status = status_daemon(cfg, host=host, port=port)
    except Exception:
        return None
    if not isinstance(status, dict) or not _daemon_status_allows_chatgpt_fast_path(status):
        return None
    trusted_time_sync = _sync_supplied_trusted_time_to_daemon(
        cfg=cfg,
        host=host,
        port=port,
        trusted_time_iso=trusted_time_iso,
        trusted_time_source=trusted_time_source,
        trusted_time_max_age_seconds=trusted_time_max_age_seconds,
        required=trusted_time_required,
    )
    if trusted_time_sync is not None and trusted_time_sync.get("ok") is not True:
        # A rejected timestamp cannot authorize a separate local conversation.
        # Preserve the daemon boundary and return a host diagnostic.
        return None
    daemon_session_id = resolve_canonical_chat_session_id(
        session_id or os.environ.get("JAZN_CHATGPT_DAEMON_SESSION_ID")
    )
    classification_text, input_warning = guard_cli_flags_in_user_text(text)
    if not classification_text:
        classification_text = text
    try:
        result = chat_daemon(
            cfg,
            classification_text,
            host=host,
            port=port,
            session_id=daemon_session_id,
            no_carryover=no_carryover,
            client="chatgpt_daemon_bridge",
            command="--chat-gpt",
            model_channel_config=model_channel_config_from_config(cfg),
            reset_session=bool(no_carryover),
            request_id=request_id,
            timeout=min(float(timeout), float(wait_budget)) if wait_budget is not None else float(timeout),
            poll_interval=poll_interval,
        )
    except Exception as exc:
        if _env_flag_enabled("JAZN_CHATGPT_DAEMON_FALLBACK_DEBUG", default=False):
            print(f"[daemon_chat_failed_fallback] {type(exc).__name__}: {exc}", file=sys.stderr)
        return None
    attach_cli_flag_warning(result, input_warning)
    if transport_observability is not None:
        result["transport_observability"] = dict(transport_observability)
    result["host_pre_response_gate_context"] = {
        "runtime_turn_invoked": True,
        "requested_runtime_root": str(
            (transport_observability or {}).get("requested_runtime_root")
            or cfg.root
        ),
    }
    result.setdefault("chat_bridge", {})
    if isinstance(result["chat_bridge"], dict):
        result["chat_bridge"].update({
            "command": "--chat-gpt",
            "canonical_command": "--chat-gpt",
            "daemon_fast_path": True,
            "daemon_marker_path": str(marker_path),
            "daemon_status_active_state": status.get("active_state"),
            "daemon_session_id": daemon_session_id,
            "fallback_if_unavailable": "host_diagnostic",
            "trusted_time_sync": trusted_time_sync,
            "transport_observability": dict(transport_observability or {}),
            "truth_boundary": "--chat-gpt używa daemon fast path tylko gdy marker i lokalny endpoint potwierdzają żywy runtime; jawnie dostarczony czas hosta jest najpierw synchronizowany do procesu daemonu, a przy odrzuceniu most nie inicjuje lokalnej tury.",
        })
    result["chatgpt_bridge"] = result.get("chat_bridge")
    if result.get("error_code") == "daemon_chat_pending":
        pending_request_id = str(result.get("request_id") or "")
        result["chatgpt_host_bridge"] = {
            "phase": "runtime_result_pending",
            "host_must_poll_runtime": True,
            "host_must_generate_visible_reply": False,
            "daemon_request_id": pending_request_id,
            "poll_command": f"python -X utf8 main.py --chat-gpt --daemon-result {pending_request_id}",
            "truth_boundary": "Tura została przyjęta przez żywy daemon i działa niezależnie od połączenia CLI. Host nie może uruchamiać tej samej wiadomości ponownie; powinien pobrać wynik po request_id.",
        }
        result["chat_bridge_output"] = {
            "requested_mode": output_mode,
            "effective_mode": "jsonl_runtime_pending_envelope",
            "reason": "runtime_turn_outlived_single_cli_wait_budget",
        }
        write_chat_bridge_payload(sys.stdout, result, output_mode=output_mode)
        return 0
    attach_chatgpt_host_contract(
        result,
        config=cfg,
        user_text=text,
        chat_bridge_meta=result["chat_bridge"],
    )
    write_chat_bridge_payload(sys.stdout, result, output_mode=output_mode)
    return 0


def _verified_daemon_poll_transport(
    *,
    cfg: JaznConfig,
    host: str,
    port: int,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Re-attest the transport used to read a prior daemon result.

    This is retrieval evidence, not a recreation of the original submit
    envelope. Never turn a saved PID or a clock-degraded status into proof of
    a live endpoint without checking package, identity and heartbeat.
    """
    if not _chatgpt_daemon_marker_path(cfg).is_file():
        return {}
    try:
        status = status_daemon(cfg, host=host, port=port)
    except (OSError, ValueError, RuntimeError):
        return {}
    if not isinstance(status, dict):
        return {}
    if not (
        status.get("active_state") in {"active_trusted", "active_degraded"}
        and status.get("endpoint_reachable") is True
        and status.get("endpoint_identity_matches") is True
        and status.get("process_identity_confirmed") is True
        and status.get("heartbeat_fresh") is True
        and status.get("package_integrity_verified") is True
        and status.get("source_provenance_verified") is True
        and str(status.get("daemon_instance_id") or "").strip()
        and str(status.get("runtime_version_full") or status.get("runtime_version") or "")
        == PACKAGE_VERSION_FULL
    ):
        return {}
    fetched = _as_dict(payload)
    fetched_result = _as_dict(fetched.get("result"))
    recorded_instance = str(
        fetched_result.get("daemon_instance_id")
        or fetched.get("daemon_instance_id")
        or ""
    ).strip()
    if recorded_instance and recorded_instance != str(status["daemon_instance_id"]):
        return {}
    resolved_root = str(status.get("resolved_active_root") or "")
    if not resolved_root or Path(resolved_root).resolve() != Path(cfg.root).resolve():
        return {}
    return {
        "selected_transport": "persistent_daemon",
        "fallback_reason": "daemon_result_live_reverified",
        "requested_runtime_root": str(cfg.root),
        "resolved_active_root": resolved_root,
        "daemon_identity_verified": True,
        "daemon_instance_id": status["daemon_instance_id"],
        "transport_evidence_origin": "retrieval_live_status",
    }


def _prepare_chatgpt_daemon_presentation(
    *,
    cfg: JaznConfig,
    payload: dict[str, Any],
    request_id: str | None,
    user_text: str = "",
    retrieval_transport_observability: dict[str, Any] | None = None,
    public_transport: bool = False,
) -> dict[str, Any]:
    """Normalize daemon submit/poll output into the canonical ChatGPT host contract.

    Daemon HTTP payloads are transport envelopes, not user-visible answers.  This
    helper makes the transport state explicit and routes completed jobs through
    the same presentation/finalization gate as the local JSONL bridge.
    """
    outer = dict(payload) if isinstance(payload, dict) else {}
    # A fresh poll may independently reverify the live transport. Preserve an
    # existing origin envelope, and label the new evidence as retrieval-only.
    poll_transport = _as_dict(retrieval_transport_observability)
    outer.setdefault(
        "host_pre_response_gate_context",
        {
            "runtime_turn_invoked": True,
            "requested_runtime_root": str(cfg.root),
        },
    )
    normalized_request_id = str(
        outer.get("request_id")
        or request_id
        or _as_dict(outer.get("daemon_job")).get("request_id")
        or ""
    )
    raw_result = outer.get("result")
    daemon_job = _as_dict(outer.get("daemon_job"))
    daemon_job_result = _as_dict(daemon_job.get("result"))
    terminal_error_code = str(
        outer.get("error_code")
        or daemon_job_result.get("error_code")
        or ""
    ).strip()
    terminal_job_status = str(
        outer.get("job_status")
        or daemon_job.get("job_status")
        or ""
    ).strip()
    if terminal_error_code == "execution_timeout" or terminal_job_status == "execution_timeout":
        bridge_meta = _as_dict(outer.get("chat_bridge"))
        bridge_meta.update({
            "command": "--chat-gpt",
            "canonical_command": "--chat-gpt",
            "daemon_poll_path": True,
            "daemon_request_id": normalized_request_id,
        })
        outer["chat_bridge"] = bridge_meta
        outer["chatgpt_bridge"] = bridge_meta
        timeout_seconds = (
            outer.get("execution_timeout_seconds")
            or daemon_job_result.get("execution_timeout_seconds")
            or daemon_job.get("execution_timeout_seconds")
        )
        timeout_owner = outer.get("timeout_owner") or daemon_job_result.get("timeout_owner")
        outer["chatgpt_host_bridge"] = {
            "schema_version": schema_version("chatgpt_host_bridge_turn_contract"),
            "runtime_version": str(outer.get("runtime_version") or PACKAGE_VERSION_FULL),
            "phase": "host_diagnostic_required",
            "status": "daemon_turn_execution_timeout",
            "host_must_poll_runtime": False,
            "host_must_generate_visible_reply": False,
            "host_reply_finalization_required": False,
            "daemon_request_id": normalized_request_id,
            "diagnostic_reason": "execution_timeout",
            "execution_timeout_seconds": timeout_seconds,
            "timeout_owner": timeout_owner,
            "turn_telemetry": daemon_job.get("turn_telemetry"),
            "truth_boundary": (
                "Żywy daemon pozostał aktywny, ale bieżąca tura przekroczyła limit wykonania. "
                "Host ma pokazać dokładną diagnozę timeoutu i nie może zamieniać jej na ogólne runtime_final_not_displayable ani imitować Łatki."
            ),
        }
        return outer
    # A daemon turn that reached host-visible phase-1 is intentionally not
    # terminal yet: it waits for host-visible phase-2 finalization. Treat
    # phase_result_ready as a deliverable runtime result before the generic
    # done=false polling branch, otherwise generate_then_finalize is hidden.
    if (
        (outer.get("done") is True or outer.get("phase_result_ready") is True)
        and isinstance(raw_result, dict)
    ):
        result = dict(raw_result)
        result["daemon_job"] = outer
    elif outer.get("error_code") == "daemon_chat_pending" or outer.get("done") is False:
        result = outer
        bridge_meta = _as_dict(result.get("chat_bridge"))
        bridge_meta.update({
            "command": "--chat-gpt",
            "canonical_command": "--chat-gpt",
            "daemon_poll_path": True,
            "daemon_request_id": normalized_request_id,
        })
        result["chat_bridge"] = bridge_meta
        result["chatgpt_bridge"] = bridge_meta
        result["chatgpt_host_bridge"] = {
            "schema_version": schema_version("chatgpt_host_bridge_turn_contract"),
            "runtime_version": str(result.get("runtime_version") or PACKAGE_VERSION_FULL),
            "phase": "runtime_result_pending",
            "status": "runtime_result_pending",
            "host_must_poll_runtime": True,
            "host_must_generate_visible_reply": False,
            "host_reply_finalization_required": False,
            "daemon_request_id": normalized_request_id,
            "poll_command": f"python -X utf8 main.py --chat-gpt --daemon-result {normalized_request_id}",
            "truth_boundary": (
                "Tura działa już w daemonie. Host nie może ponownie wysłać wiadomości ani tworzyć odpowiedzi; "
                "ma pobrać istniejący wynik przez request_id."
            ),
        }
        return result
    elif any(key in outer for key in ("final_visible_text", "runtime", "trace", "conversation_decision")):
        # `chat_daemon()` already unwraps completed jobs.
        result = outer
    else:
        result = outer
        bridge_meta = _as_dict(result.get("chat_bridge"))
        bridge_meta.update({
            "command": "--chat-gpt",
            "canonical_command": "--chat-gpt",
            "daemon_poll_path": True,
            "daemon_request_id": normalized_request_id,
        })
        result["chat_bridge"] = bridge_meta
        result["chatgpt_bridge"] = bridge_meta
        result["chatgpt_host_bridge"] = {
            "schema_version": schema_version("chatgpt_host_bridge_turn_contract"),
            "runtime_version": str(result.get("runtime_version") or PACKAGE_VERSION_FULL),
            "phase": "host_diagnostic_required",
            "status": "daemon_result_not_accepted",
            "host_must_generate_visible_reply": False,
            "host_reply_finalization_required": False,
            "daemon_request_id": normalized_request_id,
            "diagnostic_reason": str(result.get("error_code") or "daemon_result_not_accepted"),
            "truth_boundary": "Transport daemonu nie zwrócił zweryfikowanej finalnej tury. Host nie może imitować Łatki.",
        }
        return result

    bridge_meta = _as_dict(result.get("chat_bridge"))
    bridge_meta.update({
        "command": "--chat-gpt",
        "canonical_command": "--chat-gpt",
        "daemon_poll_path": True,
        "daemon_request_id": normalized_request_id,
    })
    origin_transport = _as_dict(result.get("transport_observability"))
    if not origin_transport:
        origin_transport = _as_dict(bridge_meta.get("transport_observability"))
    if not origin_transport and poll_transport:
        # Only fresh status evidence may fill the missing origin envelope.
        # Keep its provenance distinct: it attests this retrieval, not submit.
        origin_transport = dict(poll_transport)
        result["retrieval_transport_observability"] = dict(poll_transport)
    if origin_transport:
        result["transport_observability"] = dict(origin_transport)
        bridge_meta["transport_observability"] = dict(origin_transport)
    result["chat_bridge"] = bridge_meta
    result["chatgpt_bridge"] = bridge_meta
    resolved_user_text, user_text_binding_error = _resolve_daemon_user_text_binding(
        outer=outer,
        result=result,
        explicit_user_text=user_text,
    )
    existing_host_bridge = _as_dict(result.get("chatgpt_host_bridge"))
    if public_transport and (not existing_host_bridge or user_text_binding_error is not None):
        if not chatgpt_result_has_displayable_runtime_final(result):
            return public_phase1_diagnostic(normalized_request_id, user_text_binding_error or "public_daemon_contract_missing")
        # A completed runtime-owned final may have no host bridge. Derive
        # presentation only; never persist a new host generation contract.
        result["chatgpt_host_bridge"] = build_chatgpt_host_bridge_turn_contract(
            result, user_text=resolved_user_text or "", chat_bridge_meta=bridge_meta,
        )
        result["chatgpt_host_presentation"] = build_chatgpt_host_presentation_packet(result)
    elif public_transport:
        result["chatgpt_host_presentation"] = build_chatgpt_host_presentation_packet(result)
    elif user_text_binding_error is None:
        attach_chatgpt_host_contract(
            result,
            config=cfg,
            user_text=resolved_user_text or "",
            chat_bridge_meta=bridge_meta,
        )
    else:
        if existing_host_bridge:
            result["chatgpt_host_bridge"] = existing_host_bridge
        else:
            result["chatgpt_host_bridge"] = build_chatgpt_host_bridge_turn_contract(
                result,
                user_text=resolved_user_text or "",
                chat_bridge_meta=bridge_meta,
            )
        if result["chatgpt_host_bridge"].get("phase") == "host_visible_generation_requested":
            result["chatgpt_host_bridge"].update({
                "phase": "host_diagnostic_required",
                "status": user_text_binding_error,
                "host_must_generate_visible_reply": False,
                "host_reply_finalization_required": False,
                "diagnostic_reason": user_text_binding_error,
                "truth_boundary": (
                    "Asynchroniczny wynik daemonu nie zachował jednoznacznego związania z dokładnym tekstem "
                    "wiadomości użytkownika. Host nie może wygenerować odpowiedzi ani imitować Łatki."
                ),
            })
    return result


def _resolve_daemon_user_text_binding(
    *,
    outer: dict[str, Any],
    result: dict[str, Any],
    explicit_user_text: str,
) -> tuple[str | None, str | None]:
    """Recover one exact, hash-consistent input for a completed daemon job."""

    daemon_job = _as_dict(result.get("daemon_job"))
    decision = _as_dict(result.get("conversation_decision"))
    turn_logic_audit = _as_dict(decision.get("turn_logic_audit"))
    candidates: list[tuple[str, str, str | None]] = []
    for source, container in (
        ("explicit", {"user_text": explicit_user_text}),
        ("daemon_transport", outer),
        ("daemon_job", daemon_job),
        ("turn_logic_audit", turn_logic_audit),
    ):
        value = container.get("user_text")
        if not isinstance(value, str) or not value:
            continue
        digest = container.get("user_text_sha256")
        candidates.append((source, value, str(digest).strip().lower() if digest else None))
    if not candidates:
        return None, "daemon_user_text_binding_missing"
    selected = candidates[0][1]
    if any(value != selected for _source, value, _digest in candidates[1:]):
        return None, "daemon_user_text_binding_conflict"
    actual_sha256 = hashlib.sha256(selected.encode("utf-8")).hexdigest()
    if any(digest and digest != actual_sha256 for _source, _value, digest in candidates):
        return None, "daemon_user_text_hash_mismatch"
    return selected, None


_SUCCESSFUL_CHATGPT_PRESENTATION_PHASES = frozenset({
    "runtime_result_pending",
    "runtime_final_available",
    "host_visible_generation_requested",
    "host_visible_reply_recorded",
})


def _runtime_command_from_cli_args(ns: argparse.Namespace) -> str | None:
    """Return the canonical explicit visible runtime command selected by CLI flags."""
    if getattr(ns, "chat_gpt_final_only", False):
        return "--chat-gpt"
    if getattr(ns, "chat_gpt", False):
        return "--chat-gpt"
    if getattr(ns, "chat_loop", False):
        return "--chat"
    if getattr(ns, "chat_open_ai", False):
        return "--chat-open-ai"
    if getattr(ns, "local_llm", False):
        return "--chat-ollama"
    return None


def _build_light_turn_trace(cfg: JaznConfig, text: str) -> dict:
    intent = DialogueIntentClassifier().classify(text)
    guard = TopicMismatchGuard().analyse(text, runtime_version=cfg.version).to_dict()
    entry = RouteRegistry().resolve(intent.primary_intent, confidence=intent.confidence)
    return TurnRouteTrace(
        user_text_preview=(text or "")[:240],
        speech_act=intent.speech_act,
        question_object=intent.question_object,
        primary_intent_initial=intent.primary_intent,
        primary_intent_final=intent.primary_intent,
        secondary_intents=list(intent.secondary_intents),
        topic_guard=guard,
        selected_route=entry.route,
        selected_handler=entry.handler_name,
        startup_status_mode="fast",
        sqlite_health_mode="metadata",
        network_time_used=False,
        deep_audit_used=False,
        runtime_answer_validation={
            "status": "not_run_without_response",
            "truth_boundary": "--turn-trace alone does not generate a final answer; combine with --runtime-preview to inspect validator output.",
        },
        final_text_source="not_generated",
    ).to_dict()


def _as_dict(value: object) -> dict[str, Any]:
    """Return a mapping only when the runtime value is actually a dictionary."""
    return value if isinstance(value, dict) else {}


def _bridge_text_output_mode(
    ns: object,
    bridge_text: str,
) -> BridgeOutputMode:
    """One-shot ChatGPT calls default to an action-first host packet."""
    if getattr(ns, "chat_gpt_final_only", False) or getattr(ns, "final_only", False):
        return "final_visible_text"
    if bridge_text:
        return "host_packet"
    return "jsonl"




def _ensure_daemon_for_cli_turn(
    ns: argparse.Namespace,
    cfg: JaznConfig,
    command: str,
    *,
    explicit: bool = False,
) -> DaemonEnsureResult:
    return ensure_daemon_for_runtime_turn(
        cfg,
        command=command,
        host=ns.daemon_host,
        port=ns.daemon_port,
        marker_output=ns.daemon_marker_output,
        heartbeat_interval=ns.daemon_heartbeat_interval,
        startup_timeout=ns.daemon_start_timeout,
        explicit_ensure=bool(explicit or getattr(ns, "ensure_daemon", False)),
        disabled_for_turn=bool(getattr(ns, "no_ensure_daemon", False)),
    )


def _ensure_daemon_or_error(
    ns: argparse.Namespace,
    cfg: JaznConfig,
    command: str,
    *,
    explicit: bool = False,
) -> tuple[DaemonEnsureResult, int | None]:
    result = _ensure_daemon_for_cli_turn(ns, cfg, command, explicit=explicit)
    decision = result.decision if isinstance(result.decision, dict) else {}
    if result.ok:
        return result, None
    # Do not turn a transport/root identity failure into a memory failure.
    # A second daemon on the same endpoint must never be treated as this runtime.
    diagnostic = {
        "reason_code": result.reason,
        "memory_is_not_the_cause": result.reason == "daemon_identity_root_mismatch",
    }
    if result.reason == "daemon_identity_root_mismatch":
        diagnostic["operator_action"] = (
            "Endpoint jest zajęty przez inny katalog runtime. Użyj --daemon-port "
            "z wolnym portem albo po weryfikacji zatrzymaj obcy daemon; "
            "nie omijaj sprawdzania tożsamości."
        )
    print(json.dumps({
        "ok": False,
        "error_code": "daemon_ensure_failed",
        "action": "host_diagnostic",
        "must_not_claim_runtime_voice": True,
        "command": command,
        "diagnostic": diagnostic,
        "daemon_autostart": result.to_dict(),
        "truth_boundary": "Trasa rozmowy wymaga działającego daemonu; ponieważ ensure nie potwierdził active_trusted/active_degraded, runtime nie udaje rozmowy z aktywną Jaźnią.",
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return result, 1


def _runtime_config_for_transport(
    config: JaznConfig,
    transport: dict[str, Any],
) -> JaznConfig:
    raw_root = transport.get("resolved_active_root")
    if raw_root in (None, ""):
        return config
    try:
        subject = Path(str(raw_root)).expanduser()
        if not subject.is_absolute():
            return config
        return replace(config, root=subject.resolve())
    except (OSError, RuntimeError, ValueError):
        return config
def _handle_failed_daemon_turn_transport(
    daemon_ensure: DaemonEnsureResult,
    transport_observability: dict[str, Any],
    *,
    request_id: str,
) -> int:
    decision = daemon_ensure.decision if isinstance(daemon_ensure.decision, dict) else {}
    # The submit may already have been accepted. Never replay the message or
    # start a separate local runtime after losing the transport.
    explicit = bool(decision.get("explicit_ensure") or decision.get("env_force"))
    print(json.dumps({
        "ok": False,
        "error_code": (
            "daemon_turn_transport_failed_after_explicit_ensure"
            if explicit else "daemon_turn_transport_unavailable"
        ),
        "action": "host_diagnostic",
        "request_id": request_id,
        "request_acceptance": "unknown",
        "must_not_claim_runtime_voice": True,
        "must_not_replay": True,
        "transport_observability": {
            **transport_observability,
            "selected_transport": "host_diagnostic",
            "fallback_reason": "daemon_turn_transport_unavailable",
            "one_shot_allowed": False,
            "one_shot_verified": False,
        },
        "truth_boundary": "Brak potwierdzonego wyniku daemonu. Sprawdź ten sam request_id; nie generuj odpowiedzi w imieniu Jaźni ani nie ponawiaj wiadomości.",
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 1


def _run_chat_command_one_shot(
    *,
    cfg: JaznConfig,
    text: str,
    session_id: str | None,
    no_carryover: bool,
    source_client: str,
    lifecycle: str,
    command: str,
    output_mode: BridgeOutputMode = "final_visible_text",
    host: str = DEFAULT_DAEMON_HOST,
    port: int = DEFAULT_DAEMON_PORT,
) -> int:
    """Send one CLI turn to the same persistent daemon-owned conversation.

    The CLI process is only a transport client. It never constructs a competing
    JaznRuntimeSession/JaznEngine when the canonical daemon route was selected.
    """
    session = DaemonConversationSession(
        cfg,
        session_id=session_id,
        no_carryover=no_carryover,
        source_client=source_client,
        command=command,
        host=host,
        port=port,
        model_channel_config=model_channel_config_from_config(cfg),
    )
    try:
        result = session.process_user_text(
            text,
            client=source_client,
            lifecycle=lifecycle,
            session_id_source="cli_arg" if session_id else "canonical_default",
            process_reused=True,
            command=command,
            model_channel_config=model_channel_config_from_config(cfg),
        )
        result.setdefault("chat_bridge", {})
        if isinstance(result["chat_bridge"], dict):
            result["chat_bridge"].update({
                "command": command,
                "canonical_command": command,
                "persistent_runtime_owner": "daemon",
                "one_shot_shared_runtime_pipeline": True,
                "truth_boundary": "Ta komenda jest jednorazowym klientem transportowym tej samej daemon-owned sesji Jaźni; adapter zmienia kanał modelu/widoczności, nie pamięć, tożsamość ani lifecycle runtime.",
            })
        if command == "--chat-ollama" and output_mode == "final_visible_text":
            return 0 if write_local_ollama_visible_reply(sys.stdout, result) else 1
        write_chat_bridge_payload(sys.stdout, result, output_mode=output_mode)
        return 0
    finally:
        session.close()


def _select_ollama_model_for_tty(
    probe: dict[str, Any],
    *,
    stdin: Any | None = None,
    stdout: Any | None = None,
) -> str:
    """Show one human-only numbered model picker for ``--chat-ollama``."""

    input_stream = stdin if stdin is not None else sys.stdin
    output_stream = stdout if stdout is not None else sys.stdout
    running = [str(item).strip() for item in (probe.get("running_models") or []) if str(item).strip()]
    installed = [str(item).strip() for item in (probe.get("installed_models") or []) if str(item).strip()]
    models = list(dict.fromkeys([*running, *installed]))
    if not models:
        return ""

    configured = str(probe.get("model") or probe.get("configured_model") or "").strip()
    default_index = models.index(configured) + 1 if configured in models else 1
    output_stream.write("Dostępne modele Ollama:\n")
    for index, model_name in enumerate(models, start=1):
        suffix = " (uruchomiony)" if model_name in running else ""
        output_stream.write(f"  {index}. {model_name}{suffix}\n")
    output_stream.write(f"Wybierz model [1-{len(models)}] (Enter = {default_index}): ")
    output_stream.flush()

    while True:
        raw = input_stream.readline()
        if raw == "":
            selected = models[default_index - 1]
            break
        choice = raw.strip()
        if not choice:
            selected = models[default_index - 1]
            break
        if choice.isdigit() and 1 <= int(choice) <= len(models):
            selected = models[int(choice) - 1]
            break
        if choice in models:
            selected = choice
            break
        output_stream.write(f"Nieprawidłowy wybór. Podaj numer 1-{len(models)} albo dokładną nazwę modelu: ")
        output_stream.flush()

    output_stream.write(f"Wybrano model Ollama: {selected}\n")
    output_stream.flush()
    return selected

def _daemon_cli_channel_settings(
    ns: argparse.Namespace, cfg: JaznConfig,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Select one explicit turn channel before daemon submission.

    Environment variables alone do not change the legacy ChatGPT default.
    """
    channel = str(getattr(ns, "daemon_channel", "chatgpt") or "chatgpt")
    if channel == "chatgpt":
        return {
            "client": "chatgpt_daemon_bridge",
            "command": "--chat",
            "model_channel_config": {},
        }, None
    if channel != "ollama":
        return {}, {"ok": False, "error_code": "unsupported_daemon_channel"}
    if getattr(ns, "daemon_final_only", False):
        return {}, {
            "ok": False,
            "error_code": "ollama_daemon_final_only_unsupported",
            "suggested_command": "run.py chat-ollama --ollama-model <model> -- <wiadomość>",
        }
    selected_cfg, probe = resolve_ollama_cli_settings(
        cfg,
        model=getattr(ns, "ollama_model", None),
        api_base=getattr(ns, "ollama_api_base", None),
        timeout_seconds=getattr(ns, "ollama_timeout", None),
        max_output_tokens=getattr(ns, "ollama_max_output_tokens", None),
    )
    if not probe.get("available"):
        return {}, {
            "ok": False,
            "error_code": str(probe.get("reason") or "ollama_unavailable"),
            "selected_channel": "ollama",
            "suggested_command": "run.py chat-ollama --ollama-model <model>",
        }
    return {
        "client": "ollama_terminal_one_shot",
        "command": "--chat-ollama",
        "model_channel_config": model_channel_config_from_config(selected_cfg),
    }, None


def _runtime_owned_daemon_completion(
    payload: dict[str, Any], job: dict[str, Any]
) -> bool:
    """Verify completion evidence for an explicit runtime-owned model channel.

    The predecessor's host gate is not proof of this turn's finalization.
    This is a read-only CLI projection, not another finalization authority.
    Ollama and direct provider API execution have the same evidence contract;
    neither implies a particular physical location of model inference.
    """
    if (
        job.get("command") not in (CANONICAL_OLLAMA_COMMAND, CANONICAL_OPENAI_COMMAND)
        or job.get("client") in ("chatgpt_daemon_bridge", "secure_mcp_gateway")
        or job.get("awaiting_host_finalization") is not False
        or job.get("phase_result_ready") is not False
        or type(job.get("host_finalization_attempt_count")) is not int
        or job.get("host_finalization_attempt_count") != 0
        or job.get("host_finalization_gate_state") not in (
            "not_required", "released", "released_after_predecessor_abandoned"
        )
        or any(job.get(key) is not None for key in (
            "host_request_contract_hash", "host_turn_id", "host_trace_id",
            "host_finalization_error_code",
        ))
        or payload.get("host_visible_finalization") is not None
        or payload.get("chatgpt_host_bridge") is not None
        or payload.get("canonical_persistence_ok") is not True
        or not runtime_owned_visible_reply_verified(payload)
    ):
        return False

    contract = payload.get("final_response_contract")
    integrity = payload.get("final_visible_integrity")
    persistence = payload.get("conversation_state_persistence")
    trace = payload.get("trace")
    daemon = payload.get("daemon")
    if not (
        isinstance(contract, dict) and contract.get("requires_host_model") is False
        and isinstance(integrity, dict) and integrity.get("message_envelope_valid") is True
        and isinstance(persistence, dict) and persistence.get("ok") is True
        and isinstance(trace, dict) and isinstance(daemon, dict)
    ):
        return False

    record_hash = persistence.get("record_sha256")
    return bool(
        isinstance(record_hash, str) and len(record_hash) == 64
        and all(ch in "0123456789abcdef" for ch in record_hash)
        and isinstance(job.get("request_id"), str) and job["request_id"]
        and daemon.get("request_id") == job["request_id"]
        and isinstance(job.get("session_id"), str) and job["session_id"]
        and persistence.get("session_id") == job["session_id"]
        and all(
            isinstance(trace.get(key), str) and trace[key]
            and persistence.get(key) == trace[key]
            for key in ("turn_id", "trace_id")
        )
    )


def _runtime_owned_daemon_poll_completion(payload: dict[str, Any], job: dict[str, Any]) -> bool:
    """A read-only /chat-result snapshot contains the final evidence under result."""
    if (
        job is not payload
        or payload.get("accepted") is not True
        or payload.get("ok") is not True
        or payload.get("job_status") != "completed"
        or payload.get("done") is not True
        or any(key in payload for key in (
            "execution_state", "host_finalization_pending", "host_visible_finalization",
            "chatgpt_host_bridge", "final_visible_text", "final_visible_integrity",
            "final_response_contract", "conversation_state_persistence",
            "runtime_truth_gate", "canonical_persistence_ok", "answer_ok",
        ))
    ):
        return False
    result = payload.get("result")
    if not isinstance(result, dict) or "daemon_job" in result:
        return False
    # Reuse the same verification as the flat send response. Never synthesize
    # or merge missing proof from a different result, or authorize host phase-2.
    return _runtime_owned_daemon_completion(result, job)


def _daemon_cli_completion(payload: dict[str, Any]) -> dict[str, Any]:
    """Expose job vs finalization without treating ready phase-1 as success."""
    nested = payload.get("daemon_job")
    job = nested if isinstance(nested, dict) else payload
    status = str(job.get("job_status") or job.get("status") or "").strip()
    done = job.get("done") if isinstance(job.get("done"), bool) else None
    phase_ready = (
        job.get("phase_result_ready")
        if isinstance(job.get("phase_result_ready"), bool) else None
    )
    integrity = payload.get("final_visible_integrity")
    final = payload.get("host_visible_finalization")
    runtime_poll_verified = _runtime_owned_daemon_poll_completion(payload, job)
    accepted_finalization = runtime_poll_verified or (
        status == "completed" and done is True
        and payload.get("ok") is True
        and payload.get("execution_state") == "final_visible_answer"
        and payload.get("host_finalization_pending") is False
        and isinstance(integrity, dict)
        and integrity.get("valid") is True
        and integrity.get("consensus") is True
        and (
            (isinstance(final, dict) and final.get("status") == "completed")
            or _runtime_owned_daemon_completion(payload, job)
        )
    )
    finalization = (
        "accepted" if accepted_finalization
        else "completed_job_unverified" if status == "completed"
        else "expired" if status == "host_finalization_expired"
        else "rejected" if status == "host_finalization_rejected"
        else "awaiting_host" if status == "awaiting_host_finalization"
        else "not_final" if done is False
        else "unverified"
    )
    return {
        "job_status": status or None,
        "done": done,
        "phase_result_ready": phase_ready,
        "finalization": finalization,
        "finalized_successfully": accepted_finalization,
        "finalization_evidence_source": (
            "runtime_owned_poll" if runtime_poll_verified
            else "runtime_owned_result" if accepted_finalization and not isinstance(final, dict)
            else "host_finalization_result" if accepted_finalization
            else None
        ),
        "truth_boundary": "Processing completion, runtime-owned finalization and host finalization are distinct.",
    }


def _run_chat_ollama_command(ns: argparse.Namespace, cfg: JaznConfig) -> int:
    """Run Ollama in terminal-chat, one-shot, or JSONL mode.

    TTY without a trailing message is a human conversation loop. Redirected
    stdin remains the machine JSONL contract. Model discovery is conservative:
    exactly one available model may be selected automatically; ambiguity is a
    startup error instead of an arbitrary first-model choice.
    """
    bridge_text = _message_from_remainder(ns.message)
    stdin_is_tty = bool(getattr(sys.stdin, "isatty", lambda: False)())
    effective_ollama_timeout = (
        float(ns.ollama_timeout)
        if ns.ollama_timeout is not None
        else max(float(getattr(cfg, "model_timeout_seconds", 45.0)), 120.0)
    )
    cfg.runtime_turn_timeout_seconds = max(
        float(getattr(cfg, "runtime_turn_timeout_seconds", 45.0)),
        effective_ollama_timeout + 30.0,
    )
    # Establish the runtime independently of the requested language executor.
    # Model discovery is a client capability, not a prerequisite for core startup.
    _daemon_ensure, daemon_exit = _ensure_daemon_or_error(ns, cfg, "--chat-ollama")
    if daemon_exit is not None:
        return daemon_exit
    cfg, ollama_probe = resolve_ollama_cli_settings(
        cfg,
        model=ns.ollama_model,
        api_base=ns.ollama_api_base,
        timeout_seconds=effective_ollama_timeout,
        max_output_tokens=ns.ollama_max_output_tokens,
    )
    if stdin_is_tty and not bridge_text and not ns.ollama_model:
        selected_model = _select_ollama_model_for_tty(ollama_probe)
        if selected_model:
            apply_ollama_cli_settings(cfg, model=selected_model)
            ollama_probe = {
                **ollama_probe,
                "model": selected_model,
                "available": True,
                "reason": "interactive_model_selection",
                "selection_mode": "interactive",
            }
    if not ollama_probe.get("available"):
        reason = str(ollama_probe.get("reason") or "ollama_unavailable")
        installed_models = list(ollama_probe.get("installed_models") or [])
        running_models = list(ollama_probe.get("running_models") or [])
        model_candidates = list(dict.fromkeys([*running_models, *installed_models]))
        configured_model = str(ollama_probe.get("configured_model") or "").strip()
        if reason == "ollama_model_ambiguous":
            suggested_command = 'python -X utf8 main.py --chat-ollama --ollama-model "<nazwa-z-listy>"'
        elif reason == "configured_model_not_installed" and configured_model:
            suggested_command = f'ollama pull "{configured_model}"'
        elif reason == "ollama_has_no_models":
            suggested_command = 'ollama pull "<nazwa-modelu>"'
        else:
            suggested_command = "ollama serve"
        error_payload = {
            "schema_version": schema_version("ollama_cli_startup_error"),
            "ok": False,
            "error_code": reason,
            "error": (
                "Nie można uruchomić --chat-ollama bez jednoznacznie dostępnego modelu. "
                "Przy wielu modelach wskaż --ollama-model <nazwa>; gdy endpoint nie odpowiada, uruchom Ollamę."
            ),
            "ollama_probe": ollama_probe,
            "daemon_preflight": _daemon_ensure.to_dict(),
            "suggested_command": suggested_command,
            "truth_boundary": "Brak modelu blokuje wyłącznie tę trasę Ollama. Nie zatrzymuje daemonu; jego stan przed probe opisuje daemon_preflight. Tura nie została przekazana.",
        }
        if stdin_is_tty:
            print(error_payload["error"], file=sys.stderr)
            if model_candidates:
                print("Dostępne modele: " + ", ".join(model_candidates), file=sys.stderr)
            print("Następny krok: " + str(error_payload["suggested_command"]), file=sys.stderr)
        else:
            print(json.dumps(error_payload, ensure_ascii=False, sort_keys=True))
        return 3

    daemon_bound = getattr(_daemon_ensure, "selected_transport", None) == "persistent_daemon"
    if bridge_text:
        return _run_chat_command_one_shot(
            cfg=cfg,
            text=bridge_text,
            session_id=ns.session_id,
            no_carryover=ns.no_carryover,
            source_client="ollama_terminal_one_shot",
            lifecycle="ollama_terminal_one_shot",
            command="--chat-ollama",
            output_mode="final_visible_text",
            host=ns.daemon_host,
            port=ns.daemon_port,
        )
    if stdin_is_tty:
        if not daemon_bound:
            print(json.dumps({
                "ok": False, "action": "host_diagnostic",
                "error_code": "ollama_verified_daemon_required",
                "must_not_claim_runtime_voice": True,
            }, ensure_ascii=False))
            return 1
        session = DaemonConversationSession(
            cfg,
            session_id=ns.session_id,
            no_carryover=ns.no_carryover,
            source_client="ollama_terminal_chat",
            command="--chat-ollama",
            host=ns.daemon_host,
            port=ns.daemon_port,
            model_channel_config=model_channel_config_from_config(cfg),
        )
        try:
            run_persistent_chat(
                session,
                session_id=getattr(getattr(session, "state", None), "session_id", ns.session_id),
                no_carryover=ns.no_carryover,
            )
        finally:
            session.close()
        return 0

    return run_jsonl_chat_bridge(
        config=cfg,
        session_id=ns.session_id,
        no_carryover=ns.no_carryover,
        command="--chat-ollama",
        stdin=None,
        require_openai_api_key=False,
        output_mode="final_visible_text" if ns.final_only else "jsonl",
        daemon_bound=daemon_bound,
        daemon_host=ns.daemon_host,
        daemon_port=ns.daemon_port,
    )


def _build_memory_plan_payload(cfg: JaznConfig, text: str) -> dict[str, Any]:
    planner = MemorySearchPlanner(cfg.root)
    plan = planner.plan(text)
    archive_store = ConversationArchiveStore(cfg.root)
    archive_query = " ".join((plan.search_terms or plan.focus_terms or [])[:8])
    if not archive_query and not plan.temporal_scope:
        archive_query = text
    archive_options: dict[str, Any] = {"limit": 8, "include_snippets": False}
    if plan.temporal_scope:
        archive_options["temporal_scope"] = plan.temporal_scope
    return {
        "schema_version": schema_version("memory_plan_cli"),
        "runtime_version": cfg.version,
        "memory_search_plan": plan.to_dict(),
        "source_file_hits": [hit.to_dict() for hit in planner.search_source_files(plan, limit=8)],
        "conversation_archive_status": archive_store.status(check_integrity=False).to_dict(),
        "conversation_archive_hits": archive_store.search(archive_query, **archive_options).to_dict(),
        "truth_boundary": "To jest plan, kanoniczne trafienia plików i metadane trafień conversation_archive/FTS, nie pełna rozmowna odpowiedź ani dowód pełnego odczytu całej pamięci.",
    }


def legacy_main(argv: list[str] | None = None) -> int:
    """Execute the mature flag-based runtime implementation behind the central dispatcher."""

    _configure_stdio_utf8()
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _build_parser()
    argv = normalize_cli_argv(argv, parser)
    if "--chat-jsonl" in argv:
        sys.stderr.write("Flaga --chat-jsonl została usunięta z aktywnego CLI. Użyj: python main.py --chat-gpt --session-id <id>\n")
        return 2
    ns = parser.parse_args(argv)
    if ns.daemon_console:
        os.environ["JAZN_DAEMON_CONSOLE"] = ns.daemon_console
    if ns.runtime_preview_output is None and "--runtime-preview-output" in ns.message:
        idx = ns.message.index("--runtime-preview-output")
        if idx + 1 >= len(ns.message):
            parser.error("--runtime-preview-output requires a path")
        ns.runtime_preview_output = Path(ns.message[idx + 1])
        ns.message = ns.message[:idx] + ns.message[idx + 2:]
    root = ns.root.resolve() if ns.root else None
    supplied_time_env_name = next(
        (name for name in TRUSTED_HOST_TIME_ISO_ENV_NAMES if str(os.environ.get(name, "")).strip()),
        None,
    )
    canonical_anchor_present = bool(
        str(os.environ.get(TRUSTED_HOST_TIME_MONOTONIC_ANCHOR_ENV_NAMES[0], "")).strip()
    )
    trusted_time_required_for_turn = bool(ns.trusted_time_iso) or bool(
        supplied_time_env_name
        and (supplied_time_env_name != TRUSTED_HOST_TIME_ISO_ENV_NAMES[0] or not canonical_anchor_present)
    )
    trusted_time_env = None
    if ns.trusted_time_iso or trusted_host_time_env_available():
        trusted_time_env = apply_daemon_trusted_time_env(
            trusted_time_iso=ns.trusted_time_iso,
            source=ns.trusted_time_source,
            max_age_seconds=ns.trusted_time_max_age_seconds,
        )

    runtime_root = (root or Path(__file__).resolve().parent).resolve()

    if ns.doctor:
        payload = doctor_payload(runtime_root)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if payload.get("ok") else 1

    if ns.package_smoke:
        from latka_jazn.tools.release_readiness import build_release_readiness_report

        payload = build_release_readiness_report(runtime_root, profile=ns.package_profile)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return int(payload.get("exit_code", 2))

    if ns.release_build:
        from latka_jazn.tools.release_bundle import build_release_bundle

        payload = build_release_bundle(runtime_root, ns.output)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return int(payload.get("exit_code", 2))

    if ns.runtime_preflight:
        report = runtime_preflight(runtime_root)
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if report.ok else 3

    if ns.recover_chatgpt_runtime:
        result = recover_chatgpt_runtime(
            parts_dir=ns.recovery_parts_dir,
            destination=ns.recovery_destination,
            base_zip_name=ns.recovery_zip_name,
            work_dir=ns.recovery_work_dir,
            time_budget_seconds=None if ns.recovery_unbounded else ns.recovery_budget_seconds,
            run_crc=not ns.recovery_skip_crc,
            force_reextract=ns.recovery_force_reextract,
            start_runtime_daemon=not ns.recovery_no_daemon,
            daemon_host=ns.daemon_host,
            daemon_port=ns.daemon_port,
            heartbeat_interval=ns.daemon_heartbeat_interval,
            startup_timeout=ns.daemon_start_timeout,
            trusted_time_iso=ns.trusted_time_iso or os.environ.get("JAZN_TRUSTED_TIME_ISO"),
            trusted_time_source=ns.trusted_time_source or os.environ.get("JAZN_TRUSTED_TIME_SOURCE"),
            trusted_time_max_age_seconds=ns.trusted_time_max_age_seconds,
        )
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
        return int(result.exit_code)

    read_only_status_requested = bool(
        ns.status_readonly
        or ns.daemon_status
        or ns.runtime_write_status
        or ns.active_cache_status
        or ns.raw_chat_status
        or ns.raw_chat_status_json
        or ns.conversation_archive_status
        or ns.status_json
        or ns.model_adapter_status
        or ns.model_guided_speech_status
        or ns.llm_route_status
        or ns.startup_status
        or ns.startup_status_fast
        or ns.startup_status_deep
        or ns.self_knowledge_status
        or ns.memory_normalization_status
        or ns.wake_state_status
    )
    runtime_turn_requested = bool(
        ns.chat_loop
        or ns.chat_gpt
        or ns.chat_gpt_final_only
        or ns.chat_open_ai
        or ns.local_llm
        or ns.daemon_send
        or ns.daemon_submit
    ) and not (read_only_status_requested and not ns.message)
    if runtime_turn_requested and not ns.no_runtime_preflight:
        preflight = runtime_preflight(runtime_root)
        if preflight.needs_recovery:
            auto_recover = ns.auto_recover_runtime or str(os.environ.get("JAZN_AUTO_RECOVER_RUNTIME", "")).strip().lower() in {"1", "true", "yes", "tak", "on"}
            if not auto_recover:
                print(json.dumps({
                    "ok": False,
                    "error_code": "runtime_preflight_failed",
                    "preflight": preflight.to_dict(),
                    "recovery_command": "python -X utf8 main.py --recover-chatgpt-runtime",
                    "truth_boundary": "Trasa rozmowy jest zamknięta, dopóki pełny runtime nie zostanie odtworzony i zweryfikowany.",
                }, ensure_ascii=False, indent=2, sort_keys=True), file=sys.stderr)
                return 3
            recovery = recover_chatgpt_runtime(
                parts_dir=ns.recovery_parts_dir,
                destination=ns.recovery_destination,
                base_zip_name=ns.recovery_zip_name,
                work_dir=ns.recovery_work_dir,
                time_budget_seconds=None if ns.recovery_unbounded else ns.recovery_budget_seconds,
                run_crc=not ns.recovery_skip_crc,
                force_reextract=ns.recovery_force_reextract,
                start_runtime_daemon=not ns.recovery_no_daemon,
                daemon_host=ns.daemon_host,
                daemon_port=ns.daemon_port,
                heartbeat_interval=ns.daemon_heartbeat_interval,
                startup_timeout=ns.daemon_start_timeout,
                trusted_time_iso=ns.trusted_time_iso or os.environ.get("JAZN_TRUSTED_TIME_ISO"),
                trusted_time_source=ns.trusted_time_source or os.environ.get("JAZN_TRUSTED_TIME_SOURCE"),
                trusted_time_max_age_seconds=ns.trusted_time_max_age_seconds,
            )
            if not recovery.ok:
                print(json.dumps(recovery.to_dict(), ensure_ascii=False, indent=2, sort_keys=True), file=sys.stderr)
                return int(recovery.exit_code)
            root = Path(recovery.active_root).resolve()
            runtime_root = root
        elif preflight.needs_marker_refresh:
            write_active_runtime_marker(runtime_root, action="runtime_preflight_marker_refresh")

    if ns.status_readonly:
        print(_render_readonly_status(root))
        return 0

    config = JaznConfig(root=root) if root else None

    if ns.runtime_preview_output and not (ns.runtime_preview or ns.dev_preview):
        parser.error("--runtime-preview-output wymaga --runtime-preview albo --dev-preview")
    if ns.preview_persist and not (ns.runtime_preview or ns.dev_preview):
        parser.error("--preview-persist wymaga --runtime-preview albo --dev-preview")
    if ns.preview_local_ollama and not (ns.runtime_preview or ns.dev_preview):
        parser.error("--preview-local-ollama wymaga --dev-preview albo --runtime-preview")
    if ns.chat_gpt_final_only:
        ns.chat_gpt = True
    if ns.final_only and not ns.chat_gpt:
        parser.error("--final-only jest legacy aliasem i wymaga kanonicznego --chat-gpt")

    if ns.bridge_discovery:
        cfg = config or JaznConfig()
        print(json.dumps(discover_runtime_bridges(cfg), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.daemon_run:
        cfg = config or JaznConfig()
        return run_daemon(
            cfg,
            host=ns.daemon_host,
            port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
            heartbeat_interval=ns.daemon_heartbeat_interval,
            execution_timeout_seconds=ns.daemon_chat_timeout,
            daemon_instance_id=ns.daemon_instance_id,
        )

    if ns.daemon_start:
        cfg = config or JaznConfig()
        payload = start_daemon(
            cfg,
            host=ns.daemon_host,
            port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
            heartbeat_interval=ns.daemon_heartbeat_interval,
            startup_timeout=ns.daemon_start_timeout,
            execution_timeout_seconds=ns.daemon_chat_timeout,
        )
        if trusted_time_env is not None:
            payload["trusted_time_env"] = trusted_time_env
            injected = inject_daemon_trusted_time(
                cfg,
                trusted_time_iso=ns.trusted_time_iso or os.environ.get("JAZN_TRUSTED_TIME_ISO", ""),
                source=ns.trusted_time_source or os.environ.get("JAZN_TRUSTED_TIME_SOURCE", "chatgpt_loader_time"),
                max_age_seconds=ns.trusted_time_max_age_seconds,
                host=ns.daemon_host,
                port=ns.daemon_port,
            )
            payload["trusted_time_injection"] = injected
        if payload.get("ok") is True and payload.get("trusted") is True:
            # A desktop launcher may open a separate read-only observer.
            # The persistent daemon never creates Qt windows or owns this GUI.
            reported_root = str(payload.get("resolved_active_root") or "")
            if reported_root and Path(reported_root).resolve() == Path(cfg.root).resolve():
                from tools.jazn_monitor.autostart import may_autostart_monitor
                payload["monitor_autostart"] = may_autostart_monitor(
                    Path(cfg.root),
                    daemon_host=ns.daemon_host,
                    daemon_port=ns.daemon_port,
                )
            else:
                payload["monitor_autostart"] = {
                    "state": "skipped", "reason": "unverified_active_root",
                }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if payload.get("ok") is True else 1

    if ns.daemon_refresh_time:
        cfg = config or JaznConfig()
        if trusted_time_env is not None:
            payload = inject_daemon_trusted_time(
                cfg,
                trusted_time_iso=ns.trusted_time_iso or os.environ.get("JAZN_TRUSTED_TIME_ISO", ""),
                source=ns.trusted_time_source or os.environ.get("JAZN_TRUSTED_TIME_SOURCE", "chatgpt_loader_time"),
                max_age_seconds=ns.trusted_time_max_age_seconds,
                host=ns.daemon_host,
                port=ns.daemon_port,
            )
            payload["trusted_time_env"] = trusted_time_env
        else:
            payload = refresh_daemon_time(cfg, host=ns.daemon_host, port=ns.daemon_port)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.runtime_write_status:
        cfg = config or JaznConfig()
        print(json.dumps(build_runtime_write_access_status(cfg, initialize=False).to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.runtime_write_init:
        cfg = config or JaznConfig()
        status = status_daemon(cfg, host=ns.daemon_host, port=ns.daemon_port, marker_output=ns.daemon_marker_output)
        if status.get("active_state") in {"active_trusted", "active_degraded"}:
            payload = init_runtime_write_v1_daemon(cfg, host=ns.daemon_host, port=ns.daemon_port)
        else:
            payload = {"ok": True, "runtime_write_access_status": build_runtime_write_access_status(cfg, initialize=True, writes_enabled=True).to_dict(), "daemon_status": status}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.daemon_status:
        cfg = config or JaznConfig()
        print(json.dumps(status_daemon(
            cfg,
            host=ns.daemon_host,
            port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
            probe_endpoint=not ns.daemon_snapshot,
        ), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.daemon_stop:
        cfg = config or JaznConfig()
        payload = stop_daemon(
            cfg,
            host=ns.daemon_host,
            port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if payload.get("ok") is True else 1


    if ns.daemon_autostart_policy:
        print(json.dumps(daemon_autostart_policy_status(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0


    if ns.daemon_result:
        cfg = config or JaznConfig()
        payload = chat_daemon_result(
            cfg,
            ns.daemon_result,
            host=ns.daemon_host,
            port=ns.daemon_port,
            timeout=min(DEFAULT_DAEMON_CHAT_CLI_WAIT_BUDGET_SECONDS, max(0.5, ns.daemon_wait_budget)),
        )
        reason = public_phase1_authorization_error(
            cfg, payload, request_id=ns.daemon_result, host=ns.daemon_host, port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
        )
        if reason:
            write_chat_bridge_payload(sys.stdout, public_phase1_diagnostic(ns.daemon_result, reason),
                output_mode="host_packet" if ns.chat_gpt else "final_visible_text" if ns.daemon_final_only else "jsonl")
            return 1
        payload.setdefault("daemon_completion", _daemon_cli_completion(payload))
        if ns.chat_gpt or ns.daemon_final_only:
            presented = _prepare_chatgpt_daemon_presentation(
                cfg=cfg,
                payload=payload,
                request_id=ns.daemon_result,
                public_transport=True,
                retrieval_transport_observability=_verified_daemon_poll_transport(
                    cfg=cfg, host=ns.daemon_host, port=ns.daemon_port,
                    payload=payload,
                ),
            )
            write_chat_bridge_payload(
                sys.stdout,
                presented,
                output_mode="host_packet" if ns.chat_gpt else "final_visible_text",
            )
            phase = str(_as_dict(presented.get("chatgpt_host_bridge")).get("phase") or "")
            return 0 if phase in _SUCCESSFUL_CHATGPT_PRESENTATION_PHASES else 1
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if payload.get("done") is False or payload.get("ok") else 1

    if ns.daemon_submit:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        daemon_ensure, daemon_exit = _ensure_daemon_or_error(ns, cfg, "--daemon-submit", explicit=True)
        if daemon_exit is not None:
            return daemon_exit
        channel_options, channel_error = _daemon_cli_channel_settings(ns, cfg)
        if channel_error is not None:
            print(json.dumps(channel_error, ensure_ascii=False, sort_keys=True))
            return 3
        payload = chat_daemon_submit(
            cfg,
            text,
            host=ns.daemon_host,
            port=ns.daemon_port,
            session_id=ns.session_id,
            no_carryover=ns.no_carryover,
            **channel_options,
            request_id=ns.daemon_request_id,
            timeout=min(DEFAULT_DAEMON_CHAT_CLI_WAIT_BUDGET_SECONDS, max(0.5, ns.daemon_wait_budget)),
        )
        reason = public_phase1_authorization_error(
            cfg, payload, request_id=ns.daemon_request_id, host=ns.daemon_host, port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
        )
        if reason:
            write_chat_bridge_payload(sys.stdout, public_phase1_diagnostic(
                ns.daemon_request_id or str(payload.get("request_id") or _as_dict(payload.get("daemon_job")).get("request_id") or "") or None, reason))
            return 1
        payload.setdefault("daemon_autostart", daemon_ensure.to_dict())
        payload.setdefault("selected_channel", getattr(ns, "daemon_channel", "chatgpt"))
        payload.setdefault("daemon_completion", _daemon_cli_completion(payload))
        if trusted_time_env is not None:
            payload.setdefault("trusted_time_env", trusted_time_env)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if payload.get("accepted") else 1

    if ns.daemon_send or ns.daemon_final_only:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        daemon_ensure, daemon_exit = _ensure_daemon_or_error(ns, cfg, "--daemon-send", explicit=True)
        if daemon_exit is not None:
            return daemon_exit
        channel_options, channel_error = _daemon_cli_channel_settings(ns, cfg)
        if channel_error is not None:
            print(json.dumps(channel_error, ensure_ascii=False, sort_keys=True))
            return 3
        wait_budget = min(max(0.0, ns.daemon_chat_timeout), max(0.0, ns.daemon_wait_budget))
        payload = chat_daemon(
            cfg,
            text,
            host=ns.daemon_host,
            port=ns.daemon_port,
            session_id=ns.session_id,
            no_carryover=ns.no_carryover,
            **channel_options,
            request_id=ns.daemon_request_id,
            timeout=wait_budget,
            poll_interval=ns.daemon_poll_interval,
        )
        reason = public_phase1_authorization_error(
            cfg, payload, request_id=ns.daemon_request_id, host=ns.daemon_host, port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
        )
        if reason:
            write_chat_bridge_payload(sys.stdout, public_phase1_diagnostic(
                ns.daemon_request_id or str(payload.get("request_id") or _as_dict(payload.get("daemon_job")).get("request_id") or "") or None, reason))
            return 1
        payload.setdefault("daemon_autostart", daemon_ensure.to_dict())
        payload.setdefault("selected_channel", getattr(ns, "daemon_channel", "chatgpt"))
        payload.setdefault("daemon_completion", _daemon_cli_completion(payload))
        if trusted_time_env is not None:
            payload.setdefault("trusted_time_env", trusted_time_env)
        if ns.daemon_final_only and isinstance(payload, dict):
            presented = _prepare_chatgpt_daemon_presentation(
                cfg=cfg,
                payload=payload,
                request_id=ns.daemon_request_id,
                user_text=text,
                public_transport=True,
            )
            write_chat_bridge_payload(sys.stdout, presented, output_mode="final_visible_text")
            phase = str(_as_dict(presented.get("chatgpt_host_bridge")).get("phase") or "")
            return 0 if phase in _SUCCESSFUL_CHATGPT_PRESENTATION_PHASES else 1
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if payload.get("ok") or payload.get("error_code") == "daemon_chat_pending" else 1


    if (ns.startup_status or ns.startup_status_fast or ns.startup_status_deep) and ns.ensure_daemon:
        cfg = config or JaznConfig()
        mode = "deep" if ns.startup_status_deep else "fast"
        runtime_command = _runtime_command_from_cli_args(ns) or "--startup-status"
        daemon_ensure = _ensure_daemon_for_cli_turn(ns, cfg, runtime_command, explicit=True)
        payload = build_startup_status(
            cfg,
            source_zip=ns.source_zip,
            mode=mode,
            runtime_command=runtime_command,
            infer_host_environment=True,
        ).to_dict()
        payload["daemon_autostart"] = daemon_ensure.to_dict()
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if daemon_ensure.ok else 1

    if ns.startup_status or ns.startup_status_fast or ns.startup_status_deep:
        cfg = config or JaznConfig()
        mode = "deep" if ns.startup_status_deep else "fast"
        runtime_command = _runtime_command_from_cli_args(ns)
        if runtime_command == "--chat-open-ai":
            cfg = apply_openai_cli_settings(
                cfg,
                model=ns.openai_model,
                api_base=ns.openai_api_base,
                timeout_seconds=ns.openai_timeout,
                max_output_tokens=ns.openai_max_output_tokens,
            )
        print(json.dumps(build_startup_status(
            cfg,
            source_zip=ns.source_zip,
            mode=mode,
            runtime_command=runtime_command,
            infer_host_environment=True,
        ).to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.status_json:
        cfg = config or JaznConfig()
        archive_store = ConversationArchiveStore(cfg.root)
        print(json.dumps({
            "runtime_version": cfg.version,
            "startup_summary": build_startup_summary(cfg, source_zip=ns.source_zip),
            "startup_status_mode": "fast",
            "sqlite_health_mode": "metadata",
            "raw_memory_status": RawMemoryInspector(cfg.root, cfg.memory_db_path).inspect().to_dict(),
            "conversation_archive_status": archive_store.status(health_mode="metadata").to_dict(),
        }, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.network_time_check:
        cfg = config or JaznConfig()
        print(json.dumps({"runtime_version": cfg.version, "network_time_check": WarsawClock(cfg.timezone).network_time_check()}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.sqlite_integrity_audit:
        cfg = config or JaznConfig()
        print(json.dumps({"runtime_version": cfg.version, "sqlite_integrity_audit": ConversationArchiveStore(cfg.root).status(health_mode="deep").to_dict()}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.turn_trace and not ns.runtime_preview:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        print(json.dumps({"runtime_version": cfg.version, "turn_route_trace": _build_light_turn_trace(cfg, text)}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.self_check:
        cfg = config or JaznConfig()
        print(json.dumps(build_self_check(cfg), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.self_knowledge_status:
        cfg = config or JaznConfig()
        print(json.dumps({"runtime_version": cfg.version, "self_knowledge_status": build_self_knowledge_packet(cfg, deep=ns.self_knowledge_deep).to_dict()}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.truth_boundary_check:
        cfg = config or JaznConfig()
        print(json.dumps(build_truth_boundary_check(cfg), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.fallback_audit:
        text = _message_from_remainder(ns.message)
        print(json.dumps(classify_fallback_text(text), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.memory_plan:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        print(json.dumps(_build_memory_plan_payload(cfg, text), ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.canon_extraction_preview or ns.canon_extraction_write_private:
        cfg = config or JaznConfig()
        mode = "write-private-extension" if ns.canon_extraction_write_private else "preview"
        payload = {
            "runtime_version": cfg.version,
            "canon_extraction": run_canon_extraction(
                cfg.root,
                mode=mode,
                progress_path=ns.canon_extraction_progress,
                verbose_progress=ns.canon_extraction_verbose_progress,
                extra_sources=ns.canon_extra_source or [],
            ),
            "truth_boundary": "Raport i progress są artefaktem patcha. Właściwy runtime canon jest w plikach .py; lokalny prywatny extension .py wymaga recenzji przed commitem.",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.conversation_archive_status:
        cfg = config or JaznConfig()
        payload = {
            "runtime_version": cfg.version,
            "conversation_archive_status": ConversationArchiveStore(cfg.root).status().to_dict(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.conversation_archive_search:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        payload = {
            "runtime_version": cfg.version,
            "conversation_archive_search": ConversationArchiveStore(cfg.root).search(
                text,
                limit=ns.conversation_archive_limit,
                include_snippets=ns.conversation_archive_show_snippets,
            ).to_dict(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.memory_normalization_status:
        cfg = config or JaznConfig()
        sidecar = MemoryNormalizationSidecar(
            cfg.root,
            source_db_path=cfg.normalization_source_db_path,
            sidecar_db_path=cfg.normalization_sidecar_db_path,
            runtime_version=cfg.version,
        )
        payload = {"runtime_version": cfg.version, "memory_normalization_status": sidecar.status().to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.normalize_memory_sidecar:
        cfg = config or JaznConfig()
        sidecar = MemoryNormalizationSidecar(
            cfg.root,
            source_db_path=cfg.normalization_source_db_path,
            sidecar_db_path=cfg.normalization_sidecar_db_path,
            runtime_version=cfg.version,
        )
        payload = {
            "runtime_version": cfg.version,
            "memory_normalization_report": sidecar.normalize(dry_run=ns.dry_run, limit=ns.normalization_limit).to_dict(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.wake_state_status:
        cfg = config or JaznConfig()
        sidecar = MemoryNormalizationSidecar(
            cfg.root,
            source_db_path=cfg.normalization_source_db_path,
            sidecar_db_path=cfg.normalization_sidecar_db_path,
            runtime_version=cfg.version,
        )
        payload = {"runtime_version": cfg.version, "wake_state_status": sidecar.wake_state_status().to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.build_wake_state:
        cfg = config or JaznConfig()
        sidecar = MemoryNormalizationSidecar(
            cfg.root,
            source_db_path=cfg.normalization_source_db_path,
            sidecar_db_path=cfg.normalization_sidecar_db_path,
            runtime_version=cfg.version,
        )
        payload = {"runtime_version": cfg.version, "wake_state_build_report": sidecar.build_wake_state(dry_run=ns.dry_run).to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.dedupe_memory_sidecar:
        cfg = config or JaznConfig()
        sidecar = MemoryNormalizationSidecar(
            cfg.root,
            source_db_path=cfg.normalization_source_db_path,
            sidecar_db_path=cfg.normalization_sidecar_db_path,
            runtime_version=cfg.version,
        )
        payload = {
            "runtime_version": cfg.version,
            "layered_dedupe_report": sidecar.build_layered_dedupe(
                dry_run=ns.dry_run,
                min_group_size=ns.dedupe_min_group_size,
            ).to_dict(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.project_startup_index:
        cfg = config or JaznConfig()
        payload = build_project_startup_index(cfg.root, write=True)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.topic_guard:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        payload = TopicMismatchGuard().analyse(text, runtime_version=cfg.version).to_dict()
        print(json.dumps({"runtime_version": cfg.version, "topic_mismatch_guard": payload}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.dialogue_intent:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        payload = DialogueIntentClassifier().classify(text).to_dict()
        print(json.dumps({"runtime_version": cfg.version, "dialogue_intent_classifier": payload}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.module_responsibility_map:
        cfg = config or JaznConfig()
        payload = ModuleResponsibilityMap(cfg.root).build(write=True)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.seed_requirements_ledger:
        cfg = config or JaznConfig()
        path = RequirementsLedger(cfg.root).seed_manifest_requirements()
        print(json.dumps({"runtime_version": cfg.version, "requirements_ledger": str(path), "seeded": True}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0


    if ns.last_turn:
        cfg = config or JaznConfig()
        payload = TurnTraceReader(cfg.root).latest() or {"schema_version": schema_version("turn_checkpoint"), "found": False, "reason": "no_checkpoint_found"}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.compare_runtime_visible:
        cfg = config or JaznConfig()
        payload = RuntimeVisibleAnswerComparator(cfg.root).compare(ns.trace_id)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.language_resources:
        cfg = config or JaznConfig()
        payload = {"runtime_version": cfg.version, "language_resource_registry": LanguageResourceRegistry().to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.polish_reasoning_sources:
        cfg = config or JaznConfig()
        payload = {"runtime_version": cfg.version, "polish_reasoning_sources": PolishReasoningSourceRegistry(cfg.root).to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.nlp_resource_status:
        cfg = config or JaznConfig()
        registry = LexicalResourceRegistry(
            cfg.root,
            verified_sources_path=cfg.root / cfg.lexical_resources_registry_path,
            project_lexicon_path=cfg.root / cfg.latka_project_lexicon_path,
            cache_path=cfg.lexical_resource_cache_path,
        )
        payload = {"runtime_version": cfg.version, "nlp_resource_status": registry.to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.polish_morphology or ns.morfeusz_status or ns.polimorf_status:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        payload = build_polish_morphology_diagnostics(cfg.root, text)
        if ns.morfeusz_status or ns.polimorf_status:
            wanted = "morfeusz2-sgjp" if ns.morfeusz_status else "polimorf"
            statuses = payload["polish_morphology"].get("provider_statuses", [])
            payload = {
                "runtime_version": cfg.version,
                "schema_version": "polish_provider_status/v1",
                "provider_status": next((item for item in statuses if item.get("provider") == wanted), None),
                "truth_boundary": "Status providera mówi tylko, czy lokalny adapter jest dostępny. Nie oznacza pobrania pełnego słownika ani pełnej dezambiguacji języka.",
            }
        else:
            payload = {"runtime_version": cfg.version, **payload}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.polish_reasoning_frame or ns.polish_reasoning_bootstrap_plan:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        payload = build_polish_reasoning_diagnostics(cfg.root, text)
        if ns.polish_reasoning_bootstrap_plan:
            payload = {
                "runtime_version": cfg.version,
                "schema_version": "polish_reasoning_bootstrap_plan/v1",
                "bootstrap_commands": payload["bootstrap_commands"],
                "source_registry": payload["source_registry"],
                "truth_boundary": "Bootstrap instaluje providery i modele z Internetu lokalnie; patch nie vendoruje dużych słowników ani modeli.",
            }
        else:
            payload = {"runtime_version": cfg.version, **payload}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.wsjp_lookup_plan or ns.nkjp_lookup_plan:
        cfg = config or JaznConfig()
        term = _message_from_remainder(ns.message)
        planner = PolishOnlineLookupPlanner()
        lookup = planner.nkjp(term).to_dict() if ns.nkjp_lookup_plan else planner.wsjp(term).to_dict()
        payload = {
            "runtime_version": cfg.version,
            "schema_version": "polish_reasoning_lookup_plan/v1",
            "lookup_plan": lookup,
            "truth_boundary": "To jest plan/link lookupu. Runtime nie twierdzi, że pobrał definicję lub przykłady bez realnego żądania HTTP i zapisu źródła.",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.voice_source_contract:
        cfg = config or JaznConfig()
        payload = {"runtime_version": cfg.version, "voice_source_contract": VoiceSourceContract.build(runtime_active=True, runtime_mode="one_shot").to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.rendering_mode:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        payload = {"runtime_version": cfg.version, "runtime_rendering_mode": RuntimeRenderingModeSelector().select(text).to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.raw_chat_status or getattr(ns, "raw_chat_status_json", False):
        cfg = config or JaznConfig()
        payload = {"runtime_version": cfg.version, "raw_chat_status": RawMemoryInspector(cfg.root, cfg.memory_db_path).inspect().to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0


    if ns.llm_route_status:
        cfg = config or JaznConfig()
        adapter_command = _runtime_command_from_cli_args(ns)
        payload = {
            "runtime_version": cfg.version,
            "llm_route_status": build_llm_route_status(
                cfg,
                command=adapter_command,
                infer_host_environment=True,
            ).to_dict(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0


    if ns.model_guided_speech_status:
        cfg = config or JaznConfig()
        adapter_command = _runtime_command_from_cli_args(ns)
        payload = {
            "runtime_version": cfg.version,
            "model_guided_speech_status": build_model_guided_speech_status(
                cfg,
                command=adapter_command,
                infer_host_environment=True,
            ).to_dict(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.model_adapter_status:
        cfg = config or JaznConfig()
        adapter_command = _runtime_command_from_cli_args(ns)
        if adapter_command == "--chat-open-ai":
            cfg = apply_openai_cli_settings(
                cfg,
                model=ns.openai_model,
                api_base=ns.openai_api_base,
                timeout_seconds=ns.openai_timeout,
                max_output_tokens=ns.openai_max_output_tokens,
            )
        elif adapter_command == "--chat-ollama":
            cfg = apply_ollama_cli_settings(
                cfg,
                model=ns.ollama_model,
                api_base=ns.ollama_api_base,
                timeout_seconds=ns.ollama_timeout,
                max_output_tokens=ns.ollama_max_output_tokens,
            )
        payload = {
            "runtime_version": cfg.version,
            "model_adapter_status": build_model_adapter_status(
                cfg,
                command=adapter_command,
                infer_host_environment=True,
            ),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.dictionary_lookup:
        cfg = config or JaznConfig()
        term = _message_from_remainder(ns.message)
        payload = {"runtime_version": cfg.version, "dictionary_lookup": ExternalDictionaryAdapter(cfg.root, allow_network=cfg.dictionary_allow_network, user_agent=cfg.network_user_agent, timeout_seconds=cfg.dictionary_online_lookup_timeout_seconds, max_retries=cfg.network_max_retries, cache_ttl_seconds=cfg.network_cache_ttl_seconds).lookup(term).to_dict()}
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.active_cache_status or ns.write_active_runtime_marker:
        cfg = config or JaznConfig()
        if ns.write_active_runtime_marker:
            payload = write_active_runtime_marker(cfg.root, source_zip=ns.source_zip, marker_output=ns.marker_output)
        else:
            payload = build_active_runtime_status(cfg.root, source_zip=ns.source_zip, marker_output=ns.marker_output)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.github_plan:
        cfg = config or JaznConfig()
        path = write_github_repository_plan(cfg.root)
        plan = build_github_repository_plan(cfg.root).to_dict()
        plan["written_to"] = str(path)
        print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.dedup_report:
        cfg = config or JaznConfig()
        path = write_dedup_report(cfg.root, cfg.root / "reports" / "DEDUP_REPORT_current_line.json")
        print(path.read_text(encoding="utf-8"))
        return 0

    if ns.lexical_frame:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        polish = PolishUnderstandingEngine(cfg.root).analyse(text)
        nlp = PolishLemmatizationEngine(cfg.root).analyse(text)
        lexical = LexicalSemanticUnderstanding(cfg.root).analyse(text, polish_report=polish.to_dict(), nlp_report=nlp.to_dict())
        print(json.dumps({"runtime_version": cfg.version, "polish_understanding": polish.to_dict(), "polish_nlp": nlp.to_dict(), "lexical_semantic_understanding": lexical.to_dict()}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if ns.nlp_frame:
        cfg = config or JaznConfig()
        text = _message_from_remainder(ns.message)
        nlp = PolishLemmatizationEngine(cfg.root).analyse(text)
        print(json.dumps({"runtime_version": cfg.version, "polish_nlp": nlp.to_dict()}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0


    if ns.record_final_reply:
        required_capture_fields = {
            "--turn-id": ns.turn_id, "--trace-id": ns.trace_id,
            "--host-request-contract-hash": ns.host_request_contract_hash,
            "--timestamp-header": ns.timestamp_header,
            "--timestamp-sample-iso": ns.timestamp_sample_iso, "--timestamp-source": ns.timestamp_source,
            "--timestamp-trusted/--no-timestamp-trusted": ns.timestamp_trusted,
            "--author-id": ns.author_id, "--author-label": ns.author_label,
            "--author-source": ns.author_source, "--state-emoticon": ns.state_emoticon,
        }
        missing_capture = [name for name, value in required_capture_fields.items() if value is None or value == ""]
        if missing_capture:
            parser.error("--record-final-reply wymaga: " + ", ".join(missing_capture))
        if ns.final_text_file:
            final_text = ns.final_text_file.read_text(encoding="utf-8")
        else:
            final_text = _message_from_remainder(ns.message)
        payload = {
            "type": "host_visible_reply",
            "turn_id": ns.turn_id,
            "trace_id": ns.trace_id,
            "host_request_contract_hash": ns.host_request_contract_hash,
            "timestamp_header": ns.timestamp_header,
            "timezone": (config or JaznConfig()).timezone,
            "timestamp_sample_iso": ns.timestamp_sample_iso,
            "timestamp_source": ns.timestamp_source,
            "timestamp_trusted": ns.timestamp_trusted,
            "author_id": ns.author_id,
            "author_label": ns.author_label,
            "author_source": ns.author_source,
            "state_emoticon": ns.state_emoticon,
            "final_text": final_text,
            "final_text_sha256": sha256_host_visible_text(final_text),
        }
        from latka_jazn.core.chat_command_contract import (
            authorize_public_host_finalization, persist_public_host_visible_reply,
        )

        finalize_cfg = config or JaznConfig()
        authority_error = authorize_public_host_finalization(
            finalize_cfg, payload, host=ns.daemon_host, port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
        )
        if authority_error:
            print(json.dumps({
                "ok": False, "accepted": False, "action": "host_diagnostic",
                "error_code": authority_error, "must_not_claim_runtime_voice": True,
                "must_not_replay": True,
            }, ensure_ascii=False))
            return 2
        result, missing = persist_public_host_visible_reply(
            config=finalize_cfg, host=ns.daemon_host, port=ns.daemon_port,
            marker_output=ns.daemon_marker_output,
            payload=payload,
            chat_bridge_meta={
                "client": "chatgpt_visible_layer_cli",
                "lifecycle": "host_visible_reply_compatibility_cli",
                "generation_executor": "chatgpt_host",
            },
            contract={"command": "--record-final-reply", "deprecated": True},
        )
        if missing:
            print(json.dumps({
                "ok": False,
                "error_code": "invalid_host_visible_reply",
                "missing": missing,
                "truth_boundary": "--record-final-reply nie omija już kontraktu phase-1 ani ochrony replay.",
            }, ensure_ascii=False, sort_keys=True))
            return 2
        write_chat_bridge_payload(sys.stdout, result or {}, output_mode="host_packet")
        return 0

    if ns.runtime_preview or ns.dev_preview:
        composition = RuntimeCompositionRoot(config)
        engine = composition.create_engine()
        try:
            text = _message_from_remainder(ns.message)
            envelope = engine.process_turn(
                text,
                client_context={
                    "client": (
                        "ollama_dev_preview" if ns.preview_local_ollama else
                        ("chatgpt_runtime_preview" if ns.runtime_preview else "chatgpt_dev_preview")
                    ),
                    # Explicit model test must not be mistaken for a ChatGPT host.
                    "command": "--chat-ollama" if ns.preview_local_ollama else "--chat-gpt",
                    "language_channel": "ollama" if ns.preview_local_ollama else "chatgpt",
                    "lifecycle": "one_shot_preview",
                    "preview_phase": "single_integrated_process_turn",
                    "session_id": ns.session_id,
                    "no_carryover": ns.no_carryover,
                    "terminal_mode": "compact" if ns.runtime_preview else "full_dev_payload",
                    "preview_persist": bool(ns.preview_persist),
                    "memory_persistence": "persist" if ns.preview_persist else "read_only_preview",
                },
            )
            envelope_dict, runtime_truth_gate = apply_runtime_truth_gate(envelope.to_dict())
            cognitive_frame = _as_dict(envelope_dict.get("cognitive_frame"))
            runtime_text = envelope_dict.get("final_visible_text") or ""
            final_contract = _as_dict(envelope_dict.get("final_response_contract"))
            integrity = _as_dict(final_contract.get("final_visible_integrity"))
            conversation_decision = _as_dict(envelope_dict.get("conversation_decision"))
            dialogue_classifier = _as_dict(
                cognitive_frame.get("dialogue_intent_classifier")
                or envelope_dict.get("dialogue_intent_classifier")
            )
            route_trace = _as_dict(
                cognitive_frame.get("turn_route_trace")
                or conversation_decision.get("turn_route_trace")
            )
            trace = _as_dict(envelope_dict.get("trace"))
            payload = {
                "schema_version": schema_version("runtime_preview_full_payload", version=PACKAGE_VERSION_FULL),
                "runtime_version": PACKAGE_VERSION_FULL,
                "mode": "diagnostic_dev_preview_full_payload_single_process_turn_not_background_daemon",
                "turn_trace": envelope_dict.get("trace"),
                "final_visible_text": runtime_text,
                "runtime_text": runtime_text,
                "fallback_detected": any(
                    signature in runtime_text
                    for signature in (
                        "Nie znalazłam osobnej trasy odpowiedzi",
                        "runtime odebrał wiadomość",
                        "debugowy fallback",
                        "pusty fallback",
                    )
                ) or final_contract.get("fallback_classification") not in {None, "not_fallback"},
                "runtime_answer_quality": final_contract.get("runtime_answer_quality"),
                "fallback_classification": final_contract.get("fallback_classification"),
                "startup_procedure_required": bool(final_contract.get("startup_procedure_required")),
                "source_origin": cognitive_frame.get("source_origin"),
                "self_state_runtime": cognitive_frame.get("self_state_runtime"),
                "affect_mix": envelope_dict.get("affect_mix"),
                "dialogue_state": envelope_dict.get("dialogue_state"),
                "turn_route_trace": route_trace,
                "final_response_contract": envelope_dict.get("final_response_contract"),
                "normal_response_blocked": envelope_dict.get("normal_response_blocked"),
                "runtime_response_status": envelope_dict.get("runtime_response_status"),
                "runtime_truth_gate": runtime_truth_gate,
                "preview_memory_persistence": "persist" if ns.preview_persist else "read_only_preview",
                "cognitive_turn_envelope": envelope_dict,
                "cognitive_frame": cognitive_frame,
                "visible_runtime_preview_contract": {
                    "schema_version": visible_preview_contract_version(engine.config.root),
                    "timestamp_header": trace.get("timestamp_header"),
                    "active_root": str(engine.config.root),
                    "start_file": "main.py",
                    "response_source": "runtime.process_turn + final_response_contract",
                    "required_visible_fields": ["timestamp_header", "active_root", "start_file", "runtime_answer_quality", "fallback_classification", "response_source", "one_shot_or_chat_loop_limit"],
                    "must_show_when_user_asks_about_runtime_files_timestamp_preview_or_fallback": True,
                    "one_shot_or_chat_loop_limit": "--runtime-preview i --dev-preview są jednorazowymi wywołaniami diagnostycznymi; stała rozmowa używa run.py chat albo jednego otwartego run.py chat-gpt z JSONL.",
                },
                "active_extraction_cache_status": build_active_runtime_status(engine.config.root),
                "startup_summary": build_startup_summary(engine.config),
                "free_dialogue_memory_nlp_bridge": build_startup_summary(engine.config),
                "truth_boundary": "--dev-preview wykonuje jedno zintegrowane wywołanie process_turn i pokazuje pełną kopertę techniczną. To nie jest widoczna odpowiedź Łatki dla użytkownika ani dowód procesu w tle.",
            }
            compact = {
                "schema_version": schema_version("runtime_preview_compact", version=PACKAGE_VERSION_FULL),
                "runtime_version": PACKAGE_VERSION_FULL,
                "mode": "runtime_preview_compact_not_user_visible_latka_reply",
                "final_visible_text": runtime_text,
                "runtime_route": final_contract.get("runtime_route") or conversation_decision.get("selected_route") or route_trace.get("selected_route"),
                "primary_intent": dialogue_classifier.get("primary_intent") or conversation_decision.get("detected_user_intent"),
                "diagnostic_request": dialogue_classifier.get("diagnostic_request"),
                "fallback_classification": final_contract.get("fallback_classification"),
                "runtime_answer_quality": final_contract.get("runtime_answer_quality"),
                "runtime_truth_gate": runtime_truth_gate,
                "preview_memory_persistence": "persist" if ns.preview_persist else "read_only_preview",
                "timestamp_trusted": integrity.get("timestamp_trusted") if integrity else final_contract.get("timestamp_trusted"),
                "final_visible_integrity_valid": integrity.get("valid") if integrity else None,
                "normal_response_blocked": envelope_dict.get("normal_response_blocked"),
                "runtime_response_status": envelope_dict.get("runtime_response_status"),
                "full_payload_written_to": str(ns.runtime_preview_output) if ns.runtime_preview_output else None,
                "dev_preview_command": "python main.py --dev-preview <tekst>",
                "truth_boundary": "To jest krótki podgląd diagnostyczny jednej tury runtime. Domyślnie preview nie zapisuje zwykłej pamięci rozmownej; zapis wymaga jawnego --preview-persist. Nie traktuj samego --runtime-preview jako rozmowy z Łatką; do stałej rozmowy służy run.py chat, a host ChatGPT utrzymuje jeden otwarty run.py chat-gpt z JSONL.",
            }
            payload_json = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
            if ns.runtime_preview_output:
                ns.runtime_preview_output.parent.mkdir(parents=True, exist_ok=True)
                ns.runtime_preview_output.write_text(payload_json + "\n", encoding="utf-8")
            if ns.dev_preview and not ns.runtime_preview_output:
                print(payload_json)
            else:
                print(json.dumps(compact, ensure_ascii=False, indent=2, sort_keys=True))
        finally:
            composition.close()
        return 0


    # Resolve a conversational language channel only after the runtime gate.
    # Keep this below observational/control commands. Reuse the same ensure
    # receipt if automatic routing selects the ChatGPT bridge.
    auto_daemon_ensure: DaemonEnsureResult | None = None
    if ns.chat_loop and not ns.chat_gpt:
        cfg = config or JaznConfig()
        auto_daemon_ensure, daemon_exit = _ensure_daemon_or_error(ns, cfg, "--chat")
        if daemon_exit is not None:
            return daemon_exit
        route_status = build_llm_route_status(
            cfg, command="--chat", infer_host_environment=True, probe_local=True,
        )
        apply_llm_route_to_config(cfg, route_status)
        config = cfg
        if route_status.selected_route == ROUTE_CHATGPT_BRIDGE:
            ns.chat_gpt = True
            ns.chat_loop = False

    if ns.chat_gpt:
        cfg = apply_chatgpt_cli_settings(config or JaznConfig())
        bridge_text = _message_from_remainder(ns.message)
        # --chat-gpt is the public ChatGPT bridge. The canonical host mode keeps this
        # process open and exchanges JSONL records over the same stdin/stdout
        # stream for every phase-1/phase-2 turn. A message supplied after ``--``
        # is retained only as a compatibility/recovery one-shot, never as the
        # normal ChatGPT conversation lifecycle.
        output_mode = _bridge_text_output_mode(ns, bridge_text)
        if auto_daemon_ensure is not None:
            daemon_ensure = auto_daemon_ensure
        else:
            daemon_ensure, daemon_exit = _ensure_daemon_or_error(ns, cfg, "--chat-gpt")
            if daemon_exit is not None:
                return daemon_exit
        transport_observability = daemon_ensure.transport_observability()
        runtime_cfg = _runtime_config_for_transport(cfg, transport_observability)
        if bridge_text:
            from uuid import uuid4

            request_id = ns.daemon_request_id or str(uuid4())
            delegated = _try_chat_gpt_one_shot_via_daemon(
                cfg=runtime_cfg,
                text=bridge_text,
                session_id=ns.session_id,
                no_carryover=ns.no_carryover,
                host=ns.daemon_host,
                port=ns.daemon_port,
                timeout=ns.daemon_chat_timeout,
                output_mode=output_mode,
                request_id=request_id,
                wait_budget=ns.daemon_wait_budget,
                poll_interval=ns.daemon_poll_interval,
                trusted_time_iso=(ns.trusted_time_iso or os.environ.get("JAZN_TRUSTED_TIME_ISO")) if trusted_time_env is not None else None,
                trusted_time_source=(ns.trusted_time_source or os.environ.get("JAZN_TRUSTED_TIME_SOURCE")) if trusted_time_env is not None else None,
                trusted_time_max_age_seconds=(
                    ns.trusted_time_max_age_seconds
                    if ns.trusted_time_max_age_seconds is not None
                    else _optional_positive_env_int("JAZN_TRUSTED_TIME_MAX_AGE_SECONDS")
                ),
                trusted_time_required=trusted_time_required_for_turn,
                transport_observability=transport_observability,
            )
            if delegated is not None:
                return delegated
            return _handle_failed_daemon_turn_transport(
                daemon_ensure,
                transport_observability,
                request_id=request_id,
            )
        bridge_stdin = io.StringIO(bridge_text + "\n") if bridge_text else None
        if bridge_stdin is None and ns.final_only and not ns.chat_gpt_final_only and sys.stdin.isatty():
            print(
                "--chat-gpt przy trybie final_visible_text wymaga wiadomości po -- albo danych na stdin, np. "
                "python -X utf8 main.py --chat-gpt -- \"Cześć Łatko\"",
                file=sys.stderr,
            )
            return 2
        return run_jsonl_chat_bridge(
            config=runtime_cfg,
            session_id=ns.session_id,
            no_carryover=ns.no_carryover,
            command="--chat-gpt",
            stdin=bridge_stdin,
            require_openai_api_key=False,
            output_mode=output_mode,
            one_shot_degraded=transport_observability.get("selected_transport") != "persistent_daemon",
            transport_observability=transport_observability,
            daemon_bound=transport_observability.get("selected_transport") == "persistent_daemon",
            daemon_host=ns.daemon_host,
            daemon_port=ns.daemon_port,
            daemon_marker_output=ns.daemon_marker_output,
        )

    if ns.local_llm:
        return _run_chat_ollama_command(ns, config or JaznConfig())

    if ns.chat_open_ai:
        cfg = config or JaznConfig()
        daemon_ensure, daemon_exit = _ensure_daemon_or_error(ns, cfg, "--chat-open-ai")
        if daemon_exit is not None:
            return daemon_exit
        route_status = build_llm_route_status(cfg, command="--chat-open-ai", infer_host_environment=False, probe_local=False)
        if route_status.openai_api.get("api_key_present") and not route_status.openai_api.get("allowed"):
            print(json.dumps({
                "ok": False,
                "error": "paid_openai_not_allowed",
                "llm_route_status": route_status.to_dict(),
                "required_env": "JAZN_ALLOW_PAID_OPENAI=1",
                "truth_boundary": "--chat-open-ai jest płatną trasą OpenAI API; sama obecność OPENAI_API_KEY nie wystarcza.",
            }, ensure_ascii=False, indent=2, sort_keys=True))
            return 2
        apply_openai_cli_settings(
            cfg,
            model=ns.openai_model,
            api_base=ns.openai_api_base,
            timeout_seconds=ns.openai_timeout,
            max_output_tokens=ns.openai_max_output_tokens,
        )
        bridge_text = _message_from_remainder(ns.message)
        daemon_bound = daemon_ensure.selected_transport == "persistent_daemon"
        output_mode = _bridge_text_output_mode(ns, bridge_text)
        bridge_stdin = io.StringIO(bridge_text + "\n") if bridge_text else None
        return run_jsonl_chat_bridge(
            config=cfg,
            session_id=ns.session_id,
            no_carryover=ns.no_carryover,
            command="--chat-open-ai",
            stdin=bridge_stdin,
            require_openai_api_key=True,
            output_mode=output_mode,
            daemon_bound=daemon_bound,
            daemon_host=ns.daemon_host,
            daemon_port=ns.daemon_port,
        )

    if ns.export_system or ns.export_memory or ns.export_full or ns.export_nlp or ns.export_github_source_safe:
        cfg = config or JaznConfig()
        mode = "system" if ns.export_system else "memory" if ns.export_memory else "nlp" if ns.export_nlp else "github_source_safe" if ns.export_github_source_safe else "full"
        profile = "source-safe" if mode == "github_source_safe" else mode
        payload = export_payload(
            root=Path(cfg.root).resolve(),
            profile=profile,
            output=ns.output,
            confirm_private_data=ns.confirm_private_data,
            preview_only=bool(ns.export_preview or (profile in {"memory", "full"} and not ns.confirm_private_data)),
            source_origin="main.py legacy export",
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str))
        if payload.get("preview", {}).get("requires_confirmation") and not payload.get("artifact_created"):
            return 2
        return 0 if payload.get("ok", True) else 2

    if ns.chat_loop:
        # The automatic route above has already established the runtime.
        cfg = config or JaznConfig()
        bridge_text = _message_from_remainder(ns.message)
        if bridge_text:
            return _run_chat_command_one_shot(
                cfg=cfg,
                text=bridge_text,
                session_id=ns.session_id,
                no_carryover=ns.no_carryover,
                source_client="terminal_chat_one_shot",
                lifecycle="terminal_chat_one_shot",
                command="--chat",
                output_mode="final_visible_text",
                host=ns.daemon_host,
                port=ns.daemon_port,
            )
        session = DaemonConversationSession(
            cfg,
            session_id=ns.session_id,
            no_carryover=ns.no_carryover,
            source_client="chat",
            command="--chat",
            host=ns.daemon_host,
            port=ns.daemon_port,
            model_channel_config=model_channel_config_from_config(cfg),
        )
        try:
            run_persistent_chat(
                session,
                session_id=session.state.session_id,
                no_carryover=ns.no_carryover,
            )
        finally:
            session.close()
        return 0

    text = _message_from_remainder(ns.message)
    if text and not ns.cognitive_frame and not ns.debug_direct:
        cfg = config or JaznConfig()
        _daemon_ensure, daemon_exit = _ensure_daemon_or_error(ns, cfg, "direct_message")
        if daemon_exit is not None:
            return daemon_exit
        if config is None:
            cfg = apply_chat_cli_settings(cfg, infer_host_environment=True, probe_local=True)
        return _run_chat_command_one_shot(
            cfg=cfg, text=text, session_id=ns.session_id, no_carryover=ns.no_carryover,
            source_client="cli_direct_conversation", lifecycle="one_shot",
            command="direct_message", output_mode="final_visible_text",
            host=ns.daemon_host, port=ns.daemon_port,
        )

    composition = RuntimeCompositionRoot(config)
    engine = composition.create_engine()
    try:
        text = _message_from_remainder(ns.message)
        if text and not ns.cognitive_frame:
            daemon_ensure, daemon_exit = _ensure_daemon_or_error(ns, engine.config, "direct_message")
            if daemon_exit is not None:
                return daemon_exit
        if ns.cognitive_frame:
            packet = engine.build_cognitive_frame(text, client_context={"client": "chatgpt_cli_bridge", "lifecycle": "one_shot"})
            print(json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True))
        elif text:
            # Normal direct messages returned through the shared runner above.
            print(engine.handle_user_message(text, client_context={"client": "cli_direct_debug", "debug_direct": True, "lifecycle": "one_shot"}))
        else:
            print(engine.bootstrap())
    finally:
        composition.close()
    return 0


def _normalize_operator_argv(argv: list[str]) -> list[str]:
    """Preserve stable user subcommands while keeping legacy flag aliases internal."""

    if argv and argv[0] == "chat-ollama":
        return ["--chat-ollama", *argv[1:]]
    return list(argv)


def main(argv: list[str] | None = None) -> int:
    """Central Jaźń control plane used by both ``run.py`` and direct execution.

    ``run.py`` never owns a runtime command. It forwards argv here. The central
    dispatcher keeps lifecycle/finalization fast paths that must run before the
    compatibility CLI and delegates ordinary command parsing only after those
    invariants are installed.
    """

    _configure_stdio_utf8()
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        args = ["chat"]
    command = _requested_command(args)

    if command == "host-preflight":
        from latka_jazn.bootstrap.chatgpt_host_preflight import run_host_preflight_cli

        return int(run_host_preflight_cli(args[1:]))

    if command in {"status", "doctor"}:
        from latka_jazn.cli_commands import diagnostics
        from latka_jazn.cli_commands.diagnostics_convergence import install as install_diagnostics_convergence
        from latka_jazn.cli_commands.cognitive_status_overlay import install_cognitive_status_overlay

        # Order matters: first converge SYSTEM-only/optional-MEMORY readiness,
        # then rebuild the required cognitive capability on top of that profile.
        install_diagnostics_convergence(diagnostics)
        install_cognitive_status_overlay()

    if command == "__daemon-run-hotfix":
        return int(legacy_main(args[1:]))

    if command in {"restart", "reload"}:
        from latka_jazn.config import JaznConfig
        from latka_jazn.core.runtime_lifecycle import reload_daemon, restart_daemon

        parser = argparse.ArgumentParser(prog=f"run.py {command}", allow_abbrev=False)
        parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
        if command == "reload":
            parser.add_argument("--target-root", type=Path, required=True)
        parser.add_argument("--daemon-host", default="127.0.0.1")
        from latka_jazn.core.system_config import local_ports
        parser.add_argument("--daemon-port", type=int, default=local_ports(Path(__file__).resolve().parent)[0])
        parser.add_argument("--startup-timeout", type=float, default=DEFAULT_START_TIMEOUT_SECONDS)
        parser.add_argument("--stop-timeout", type=float, default=5.0)
        parser.add_argument("--json", action="store_true")
        ns = parser.parse_args(args[1:])
        cfg = JaznConfig(root=ns.root.resolve())
        if command == "restart":
            payload = restart_daemon(
                cfg,
                host=ns.daemon_host,
                port=ns.daemon_port,
                startup_timeout=ns.startup_timeout,
                stop_timeout=ns.stop_timeout,
            )
        else:
            payload = reload_daemon(
                cfg,
                target_root=ns.target_root.resolve(),
                host=ns.daemon_host,
                port=ns.daemon_port,
                startup_timeout=ns.startup_timeout,
                stop_timeout=ns.stop_timeout,
            )
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if payload.get("ok") else 1

    if command == "runtime-bootstrap":
        from latka_jazn.bootstrap.runtime_bootstrap_v50 import bootstrap_and_reload
        from latka_jazn.cli import build_parser as build_operator_parser

        ns = build_operator_parser().parse_args(args)
        payload = bootstrap_and_reload(
            operator_root=Path(__file__).resolve().parent,
            parts_dir=ns.parts_dir,
            destination=ns.destination,
            zip_name=ns.zip_name,
            memory_zip_name=ns.memory_zip_name,
            no_auto_memory=bool(ns.no_auto_memory),
            work_dir=ns.work_dir,
            time_budget_seconds=float(ns.time_budget_seconds),
            no_crc=bool(ns.no_crc),
            force_reextract=bool(ns.force_reextract),
            no_start_daemon=bool(ns.no_start_daemon),
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return int(payload.get("exit_code", 0 if payload.get("ok") else 1))

    if command == "host-finalize":
        from latka_jazn.cli_commands.host import run_host_finalize_cli

        return int(
            run_host_finalize_cli(
                args[1:],
                default_root=Path(__file__).resolve().parent,
            )
        )

    # ``latka_jazn.cli`` remains a command-parser/service layer; it is no longer
    # the top-level owner. Compatibility flag execution returns explicitly to
    # ``legacy_main`` rather than recursively re-entering this dispatcher.
    from latka_jazn.cli import main as command_service_main

    return int(command_service_main(_normalize_operator_argv(args), legacy_handler=legacy_main))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        # Pozwala bezpiecznie ucinać długie podglądy JSON przez `head`/pipe
        # bez fałszywego wrażenia awarii runtime.
        try:
            sys.stdout.close()
        except Exception:
            pass
        raise SystemExit(0)
