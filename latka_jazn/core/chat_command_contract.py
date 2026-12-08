from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from dataclasses import asdict, dataclass
from typing import Any, Literal, TextIO

from latka_jazn.core.host_stdout_delivery import write_complete_stdout
from latka_jazn.config import JaznConfig
from latka_jazn.core.json_types import json_object
from latka_jazn.core.model_executor_preflight import host_generation_requested
from latka_jazn.core.model_transport_failure import model_failure_projection, terminal_model_failure
from latka_jazn.core.runtime_session_state import RuntimeSessionStateStore
from latka_jazn.core.conversation_state_store import ConversationStateStore
from latka_jazn.core.conversation_channel import (
    model_channel_config_from_config,
    resolve_canonical_chat_session_id,
)
from latka_jazn.core.daemon_conversation_session import DaemonConversationSession
from latka_jazn.core.host_visible_finalization import (
    HostVisibleFinalizationContract,
    finalize_host_visible_text,
    sha256_host_visible_text,
)
from latka_jazn.core.chatgpt_host_pending_store import (
    HostRequestStoreError,
    calculate_host_request_contract_hash,
    claim_pending_host_request,
    consume_claimed_host_request,
    continuation_ttl_for_bridge,
    host_request_lifecycle_state,
    mark_claimed_host_request_indeterminate,
    persist_pending_host_request,
    release_claimed_host_request,
    request_host_regeneration,
)
from latka_jazn.core.runtime_ownership_contract import build_runtime_ownership_contract
from latka_jazn.core.host_regeneration_policy import decide_host_regeneration
from latka_jazn.core.epistemic_evidence import host_tool_attestations_to_external_evidence
from latka_jazn.core.host_response_candidate_guard import (
    build_host_generation_context_from_runtime,
    evaluate_host_response_candidate,
    validate_host_generation_context,
)
from latka_jazn.core.chatgpt_host_pre_response_gate import (
    build_host_pre_response_gate_telemetry,
)
from latka_jazn.core.memory_recall_observability import (
    correlate_memory_recall_transport,
    memory_recall_truth_boundary_violation,
)
from latka_jazn.core.turn_timeout import RuntimeTurnTimeoutError
from latka_jazn.version import PACKAGE_VERSION, PACKAGE_VERSION_FULL, schema_version

ACCEPTED_CHATGPT_INPUT_FIELDS = ("message", "text", "user_text", "content", "prompt")
CHATGPT_BRIDGE_PROTOCOL = schema_version("chatgpt_bridge_jsonl")
CHAT_OPENAI_PROTOCOL = schema_version("chat_open_ai_jsonl")
OLLAMA_PROTOCOL = schema_version("chat_ollama_jsonl")
CHAT_BRIDGE_OUTPUT_MODES = ("jsonl", "host_packet", "final_visible_text")
KNOWN_CLI_FLAG_VALUE_POLICY = {
    "--session-id": True,
    "--no-carryover": False,
    "--trusted-time-iso": True,
    "--final-only": False,
}


def guard_cli_flags_in_user_text(user_text: str) -> tuple[str, dict[str, Any] | None]:
    """Remove leaked CLI arguments only from runtime classification input.

    The original message remains available in the warning and is copied into
    the turn trace by ``attach_cli_flag_warning``.
    """
    original = str(user_text or "")
    classification_text = original
    detected: list[str] = []
    for flag, consumes_value in KNOWN_CLI_FLAG_VALUE_POLICY.items():
        pattern = rf"(?<!\S){re.escape(flag)}(?:\s+[^\s]+)?" if consumes_value else rf"(?<!\S){re.escape(flag)}(?!\S)"
        classification_text, count = re.subn(pattern, " ", classification_text, flags=re.IGNORECASE)
        if count:
            detected.append(flag)
    classification_text = re.sub(r"\s+", " ", classification_text).strip()
    if not detected:
        return original, None
    warning = {
        "schema_version": schema_version("chat_bridge_input_warning"),
        "code": "cli_flag_after_separator",
        "message": "Flagi po -- są częścią wiadomości. Przenieś je przed --.",
        "detected_flags": detected,
        "classification_text": classification_text,
        "original_user_text": original,
        "truth_boundary": "Oryginał pozostaje w trace; tylko routing i wykonanie tej tury używają tekstu bez znanych flag CLI.",
    }
    return classification_text, warning


def attach_cli_flag_warning(result: dict[str, Any], warning: dict[str, Any] | None) -> None:
    if warning is None:
        return
    result["chat_bridge_input_warning"] = warning
    trace = json_object(result.get("trace"))
    trace["chat_bridge_original_user_text"] = warning["original_user_text"]
    trace["chat_bridge_classification_text"] = warning["classification_text"]
    trace["chat_bridge_input_warning_code"] = warning["code"]
    result["trace"] = trace
BridgeOutputMode = Literal["jsonl", "host_packet", "final_visible_text"]

CHATGPT_HOST_VISIBLE_REPLY_TYPES = (
    "host_visible_reply",
    "chatgpt_host_visible_reply",
    "chatgpt_visible_layer_reply",
)
CHATGPT_HOST_VISIBLE_REPLY_TEXT_FIELDS = (
    "final_text",
    "host_visible_text",
    "visible_text",
    "assistant_text",
    "final_visible_text",
)


@dataclass(slots=True)
class ChatCommandContract:
    command: str
    mode: str
    requires_api_key: bool
    uses_openai_api: bool
    keeps_process_alive: bool
    engine_reused_between_turns: bool
    accepted_input_fields: tuple[str, ...] = ACCEPTED_CHATGPT_INPUT_FIELDS
    accepted_input_shapes: tuple[str, ...] = (
        "plain_text_line",
        "json_object.message",
        "json_object.text",
        "json_object.user_text",
        "json_object.content",
        "json_object.prompt",
        "json_object.messages[].content",
    )
    output_modes: tuple[str, ...] = CHAT_BRIDGE_OUTPUT_MODES
    truth_boundary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def chat_gpt_contract(*, process_lifecycle: str = "one_shot") -> ChatCommandContract:
    process_persistent = process_lifecycle == "jsonl_bridge"
    return ChatCommandContract(
        command="--chat-gpt",
        mode="chatgpt_bridge_without_api_key",
        requires_api_key=False,
        uses_openai_api=False,
        keeps_process_alive=process_persistent,
        engine_reused_between_turns=process_persistent,
        truth_boundary=(
            "--chat-gpt jest jedyną kanoniczną flagą mostu dla aplikacji ChatGPT/copy-paste/JSONL. "
            "Nie wymaga OPENAI_API_KEY i nie wykonuje żądań do OpenAI API. "
            "Użycie z wiadomością po `--` zwraca zwarty pakiet hosta z jednoznaczną akcją: display_exact, generate_then_finalize albo host_diagnostic. "
            "Pełny stdin JSONL zachowuje audyt techniczny. Tylko jawne `--final-only` prosi o tekst, a brama nadal odmawia jego pokazania, gdy integralność nie jest potwierdzona."
        ),
    )


def chat_open_ai_contract() -> ChatCommandContract:
    return ChatCommandContract(
        command="--chat-open-ai",
        mode="openai_api_model_adapter_bridge",
        requires_api_key=True,
        uses_openai_api=True,
        keeps_process_alive=True,
        engine_reused_between_turns=True,
        truth_boundary=(
            "--chat-open-ai uruchamia ten sam runtime Jaźni, ale językową warstwę model_adapter kieruje przez OpenAI Responses API. "
            "OPENAI_API_KEY jest wymagany. Model jest kanałem języka, nie źródłem tożsamości ani pamięci Jaźni."
        ),
    )


def local_llm_contract() -> ChatCommandContract:
    return ChatCommandContract(
        command="--chat-ollama",
        mode="ollama_native_local_backend",
        requires_api_key=False,
        uses_openai_api=False,
        keeps_process_alive=True,
        engine_reused_between_turns=True,
        truth_boundary=(
            "--chat-ollama używa natywnego lokalnego API Ollamy jako generatora kandydata. "
            "Ollama nie jest tożsamością ani pamięcią; runtime zachowuje routing, walidację, provenance, ledger i final_visible_text."
        ),
    )


def command_contract(command: str, *, process_lifecycle: str | None = None) -> dict[str, Any]:
    if command == "--chat-open-ai":
        return chat_open_ai_contract().to_dict()
    if command in {"--chat-ollama", "--local-llm", "--ollama"}:
        return local_llm_contract().to_dict()
    if command == "--chat-gpt":
        return chat_gpt_contract(process_lifecycle=process_lifecycle or "one_shot").to_dict()
    raise ValueError(f"unknown chat command contract: {command}")


def extract_user_text_from_payload(payload: dict[str, Any]) -> tuple[str, str, str]:
    for candidate in ACCEPTED_CHATGPT_INPUT_FIELDS:
        value = payload.get(candidate)
        if value is not None and str(value).strip():
            return str(value).strip(), "json", candidate

    messages = payload.get("messages")
    if isinstance(messages, list):
        fallback_content = ""
        fallback_field = "messages[].content"
        for item in messages:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if content is None:
                continue
            if isinstance(content, list):
                parts: list[str] = []
                for part in content:
                    if isinstance(part, dict):
                        text_part = part.get("text")
                        if text_part is not None:
                            parts.append(str(text_part))
                    elif part is not None:
                        parts.append(str(part))
                content_text = "".join(parts).strip()
            else:
                content_text = str(content).strip()
            if not content_text:
                continue
            fallback_content = content_text
            if str(item.get("role") or "").lower() == "user":
                return content_text, "json_chat_messages", "messages[user].content"
        if fallback_content:
            return fallback_content, "json_chat_messages", fallback_field

    return "", "json", "<missing>"



def apply_chatgpt_cli_settings(config: JaznConfig) -> JaznConfig:
    """Select the truthful ChatGPT host adapter for the --chat-gpt bridge."""
    config.model_adapter = "chatgpt_runtime_adapter"
    if not os.environ.get("JAZN_MODEL_NAME"):
        config.model_name = os.environ.get("JAZN_CHATGPT_MODEL_NAME", "chatgpt_host_model").strip() or "chatgpt_host_model"
    return config


def apply_chat_cli_settings(
    config: JaznConfig,
    *,
    infer_host_environment: bool = True,
    probe_local: bool = True,
) -> JaznConfig:
    """Resolve the universal ``--chat`` language route for this environment."""
    from latka_jazn.core.llm_route_resolver import apply_llm_route_to_config, build_llm_route_status

    route_status = build_llm_route_status(
        config,
        command="--chat",
        infer_host_environment=infer_host_environment,
        probe_local=probe_local,
    )
    apply_llm_route_to_config(config, route_status)
    if not os.environ.get("JAZN_TERMINAL_MODEL_NAME"):
        config.terminal_model_name = "terminal_visible_layer"
    return config


def apply_openai_cli_settings(
    config: JaznConfig,
    *,
    model: str | None = None,
    api_base: str | None = None,
    timeout_seconds: float | None = None,
    max_output_tokens: int | None = None,
) -> JaznConfig:
    config.model_adapter = "openai_responses_adapter"
    if model:
        config.model_name = model
    if api_base:
        config.model_api_base = api_base.rstrip("/")
    if timeout_seconds is not None:
        config.model_timeout_seconds = float(timeout_seconds)
    if max_output_tokens is not None:
        config.model_max_output_tokens = int(max_output_tokens)
    return config


def apply_ollama_cli_settings(
    config: JaznConfig,
    *,
    model: str | None = None,
    api_base: str | None = None,
    timeout_seconds: float | None = None,
    max_output_tokens: int | None = None,
    provider: str | None = None,
) -> JaznConfig:
    """Apply explicit Ollama CLI values without performing network I/O.

    Model discovery is intentionally separate in ``resolve_ollama_cli_settings``
    so status builders and unit tests do not unexpectedly contact localhost.
    """
    config.model_adapter = "ollama"
    normalized_model = str(model or "").strip()
    if normalized_model:
        config.local_model_name = normalized_model
    if api_base:
        normalized_api_base = str(api_base).strip().rstrip("/")
        config.local_model_api_base = normalized_api_base
    if timeout_seconds is not None:
        config.model_timeout_seconds = float(timeout_seconds)
    if max_output_tokens is not None:
        config.model_max_output_tokens = int(max_output_tokens)
    return config


def resolve_ollama_cli_settings(
    config: JaznConfig,
    *,
    model: str | None = None,
    api_base: str | None = None,
    timeout_seconds: float | None = None,
    max_output_tokens: int | None = None,
) -> tuple[JaznConfig, dict[str, Any]]:
    """Apply CLI settings and verify/select a usable Ollama model.

    An explicitly configured model is verified against ``GET /api/tags``.  When
    no model was configured, exactly one running or installed model may be
    selected by the existing canonical ``probe_ollama`` policy.  Multiple
    models remain ambiguous and require ``--ollama-model`` instead of an
    arbitrary choice.
    """
    apply_ollama_cli_settings(
        config,
        model=model,
        api_base=api_base,
        timeout_seconds=timeout_seconds,
        max_output_tokens=max_output_tokens,
    )

    from latka_jazn.core.llm_route_resolver import probe_ollama

    probe_timeout = min(max(float(getattr(config, "model_timeout_seconds", 45.0)), 0.1), 2.0)
    probe_env = dict(os.environ)
    if str(getattr(config, "local_model_name", "") or "").strip():
        probe_env["JAZN_OLLAMA_MODEL"] = str(config.local_model_name).strip()
        probe_env["JAZN_LOCAL_LLM_MODEL"] = str(config.local_model_name).strip()
    if str(getattr(config, "local_model_api_base", "") or "").strip():
        probe_env["JAZN_OLLAMA_BASE_URL"] = str(config.local_model_api_base).strip().rstrip("/")
        probe_env["JAZN_LOCAL_LLM_BASE_URL"] = str(config.local_model_api_base).strip().rstrip("/")
    probe = probe_ollama(config, probe_env, timeout_seconds=probe_timeout)
    selected_model = str(probe.get("model") or "").strip()
    if selected_model:
        config.local_model_name = selected_model
    return config, probe


def _nonempty_text_from_fields(payload: dict[str, Any], fields: tuple[str, ...]) -> tuple[str, str]:
    for field in fields:
        value = payload.get(field)
        if value is None:
            continue
        text = str(value)
        if text.strip():
            return text, field
    return "", "<missing>"


def is_chatgpt_host_visible_reply_payload(payload: dict[str, Any]) -> bool:
    """Return True when a JSONL line is the host->runtime reply phase.

    This keeps --chat-gpt a single public bridge while making the truth boundary
    explicit: local Python emits the runtime packet; the surrounding ChatGPT host
    may send back the visible wording in a second JSONL line for persistence.
    """
    payload_type = str(payload.get("type") or payload.get("kind") or "").strip().lower()
    phase = str(payload.get("phase") or payload.get("chatgpt_bridge_phase") or "").strip().lower()
    if payload_type in CHATGPT_HOST_VISIBLE_REPLY_TYPES:
        return True
    return phase in {"host_visible_reply", "chatgpt_host_visible_reply", "host_visible_reply_record"}


def extract_chatgpt_host_visible_reply_payload(payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Extract a fail-closed ChatGPT-host visible reply JSONL payload."""
    trace = json_object(payload.get("trace"))
    final_text, final_text_field = _nonempty_text_from_fields(payload, CHATGPT_HOST_VISIBLE_REPLY_TEXT_FIELDS)
    used_memory_value = payload.get("used_memory_item_ids")
    external_tool_evidence_value = payload.get("external_tool_evidence")
    values: dict[str, Any] = {
        "final_text": final_text,
        "final_text_field": final_text_field,
        "turn_id": str(payload.get("turn_id") or trace.get("turn_id") or "").strip(),
        "trace_id": str(payload.get("trace_id") or trace.get("trace_id") or "").strip(),
        "timestamp_header": str(payload.get("timestamp_header") or trace.get("timestamp_header") or "").strip(),
        "timezone": str(payload.get("timezone") or trace.get("timezone") or "").strip(),
        "timestamp_sample_iso": str(payload.get("timestamp_sample_iso") or "").strip(),
        "timestamp_source": str(payload.get("timestamp_source") or "").strip(),
        "timestamp_trusted": payload.get("timestamp_trusted"),
        "author_id": str(payload.get("author_id") or "").strip(),
        "author_label": str(payload.get("author_label") or "").strip(),
        "author_source": str(payload.get("author_source") or "").strip(),
        "state_emoticon": str(payload.get("state_emoticon") or payload.get("emoticon") or "").strip(),
        "final_text_sha256": str(payload.get("final_text_sha256") or "").strip().lower(),
        "host_request_contract_hash": str(payload.get("host_request_contract_hash") or "").strip().lower(),
        "used_memory_item_ids": (
            [str(item) for item in used_memory_value[:8]]
            if isinstance(used_memory_value, list)
            else []
        ),
        "external_tool_evidence": (
            list(external_tool_evidence_value[:8])
            if isinstance(external_tool_evidence_value, list)
            else []
        ),
    }
    missing: list[str] = []
    if not final_text:
        missing.append("final_text|host_visible_text|visible_text|assistant_text")
    for field in (
        "turn_id", "trace_id", "timestamp_header", "timezone", "timestamp_sample_iso",
        "timestamp_source", "author_id", "author_label", "author_source", "state_emoticon",
    ):
        if not values[field]:
            missing.append(field)
    if not isinstance(values["timestamp_trusted"], bool):
        missing.append("timestamp_trusted")
    if not re.fullmatch(r"[0-9a-f]{64}", str(values["final_text_sha256"])):
        missing.append("final_text_sha256")
    if not re.fullmatch(r"[0-9a-f]{64}", str(values["host_request_contract_hash"])):
        missing.append("host_request_contract_hash")
    return values, missing

def _runtime_validation(result: dict[str, Any]) -> dict[str, Any]:
    runtime_turn = json_object(result.get("runtime_turn_contract"))
    return json_object(runtime_turn.get("validation") or result.get("runtime_answer_validation"))


def _runtime_integrity(result: dict[str, Any]) -> dict[str, Any]:
    final_contract = json_object(result.get("final_response_contract"))
    return json_object(result.get("final_visible_integrity") or final_contract.get("final_visible_integrity"))


def _runtime_integrity_consensus(result: dict[str, Any]) -> dict[str, Any]:
    return json_object(result.get("final_visible_integrity_consensus"))


def _runtime_truth_gate(result: dict[str, Any]) -> dict[str, Any]:
    return json_object(result.get("runtime_truth_gate"))


def chatgpt_result_has_accepted_runtime_final(result: dict[str, Any]) -> bool:
    """Return true only for an accepted handler final that needs no host speech."""
    decision = json_object(result.get("conversation_decision"))
    runtime_turn = json_object(result.get("runtime_turn_contract"))
    final_contract = json_object(result.get("final_response_contract"))
    validation = _runtime_validation(result)
    handler_name = str(decision.get("handler_name") or runtime_turn.get("handler_name") or "")
    return bool(
        validation.get("accepted") is True
        and runtime_turn.get("requires_host_model") is False
        and final_contract.get("requires_host_model") is False
        and handler_name
        and handler_name != "RuntimeTurnTruthGate"
        and extract_final_visible_text_from_result(result)
    )


def chatgpt_result_has_displayable_runtime_final(result: dict[str, Any]) -> bool:
    """Fail closed unless every runtime-owned presentation gate accepts one exact envelope."""
    if not chatgpt_result_has_accepted_runtime_final(result):
        return False
    final_text = extract_final_visible_text_from_result(result)
    trace = json_object(result.get("trace"))
    final_contract = json_object(result.get("final_response_contract"))
    contract_text = final_contract.get("final_visible_text")
    integrity = _runtime_integrity(result)
    consensus = _runtime_integrity_consensus(result)
    truth_gate = _runtime_truth_gate(result)
    if not final_text or integrity.get("valid") is not True:
        return False
    # Brak konsensusu nie jest sukcesem. Host nie może sam uznać, że jedna z
    # kilku kopii kontraktu jest wystarczająca.
    if consensus.get("valid") is not True or consensus.get("mismatch") is not False:
        return False
    if truth_gate.get("ok") is not True or truth_gate.get("normal_response_allowed") is not True:
        return False
    if contract_text is None or str(contract_text) != final_text:
        return False
    expected_hash = str(integrity.get("text_sha256") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
        return False
    if expected_hash != sha256_host_visible_text(final_text):
        return False
    timestamp_header = str(
        integrity.get("timestamp_header")
        or trace.get("timestamp_header")
        or final_contract.get("timestamp_header")
        or ""
    ).strip()
    author_line = str(integrity.get("author_line") or "").strip()
    if not author_line:
        emoticon = str(final_contract.get("state_emoticon") or "").strip()
        author_label = str(final_contract.get("author_label") or "").strip()
        author_line = f"{emoticon} {author_label}".strip()
    if not timestamp_header or not author_line:
        return False
    if not final_text.startswith(f"{timestamp_header}\n{author_line}\n\n"):
        return False
    return True


def chatgpt_result_has_displayable_host_final(result: dict[str, Any]) -> bool:
    """Validate a phase-2 final without trusting the phase label by itself."""
    bridge = json_object(result.get("chatgpt_host_bridge"))
    finalization = json_object(result.get("host_visible_finalization"))
    final_text = extract_final_visible_text_from_result(result)
    if finalization.get("accepted") is not True or not final_text:
        return False
    if str(finalization.get("final_visible_text") or "") != final_text:
        return False
    expected_hash = str(finalization.get("final_text_sha256") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
        return False
    if expected_hash != sha256_host_visible_text(final_text):
        return False
    if str(finalization.get("turn_id") or "") != str(bridge.get("turn_id") or ""):
        return False
    if str(finalization.get("trace_id") or "") != str(bridge.get("trace_id") or ""):
        return False

    # ``accepted`` is necessary but not sufficient. A visible host final must
    # also be the exact runtime-persisted MessageEnvelope for the same turn.
    # Speech readiness is bound to persistence evidence, not to a phase label
    # or a live daemon/PID.
    capture = json_object(result.get("host_visible_reply_capture"))
    if not capture:
        return False
    # Missing evidence is not success.  Production capture always records the
    # MessageEnvelope verdict and the final hash; a host must not infer either.
    if capture.get("envelope_present_in_final") is not True:
        return False
    if str(capture.get("final_visible_text") or "") != final_text:
        return False
    capture_hash = str(capture.get("final_text_sha256") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", capture_hash):
        return False
    if capture_hash != expected_hash:
        return False
    if str(capture.get("turn_id") or "") != str(bridge.get("turn_id") or ""):
        return False
    if str(capture.get("trace_id") or "") != str(bridge.get("trace_id") or ""):
        return False

    authority_receipt = json_object(bridge.get("turn_authority_receipt"))
    authority_validation = json_object(bridge.get("turn_authority_validation"))
    if bridge.get("turn_authority_required") is True and authority_validation.get("ok") is not True:
        return False
    receipt_final_hash = str(authority_receipt.get("final_visible_text_sha256") or "").strip().lower()
    if receipt_final_hash and receipt_final_hash != expected_hash:
        return False

    timestamp_header = str(
        capture.get("timestamp_header") or bridge.get("timestamp_header") or ""
    ).strip()
    state_emoticon = str(
        capture.get("state_emoticon") or bridge.get("state_emoticon") or ""
    ).strip()
    author_label = str(
        capture.get("author_label")
        or bridge.get("author_label")
        or authority_receipt.get("author_label")
        or ""
    ).strip()
    if not timestamp_header or not author_label:
        return False
    lines = final_text.splitlines()
    if len(lines) < 4 or lines[0] != timestamp_header or lines[2] != "":
        return False
    if state_emoticon:
        if lines[1] != f"{state_emoticon} {author_label}":
            return False
    else:
        # Compatibility for old deterministic test doubles that persisted the
        # full envelope but returned only text/turn/trace in their capture.
        # Production captures include state_emoticon and are checked exactly.
        suffix = f" {author_label}"
        if not lines[1].endswith(suffix) or not lines[1][:-len(suffix)].strip():
            return False

    for field in ("timestamp_header", "state_emoticon", "author_label", "author_source"):
        bridge_value = str(bridge.get(field) or "").strip()
        capture_value = str(capture.get(field) or "").strip()
        if bridge_value and capture_value and capture_value != bridge_value:
            return False

    # Accepted phase-2 is terminal only after the durable host request has been
    # consumed.  An absent settlement record is indeterminate and therefore
    # cannot authorize visible speech.
    consumption = json_object(result.get("host_request_consumption"))
    if str(consumption.get("state") or "") != "consumed":
        return False
    consumption_turn_id = str(consumption.get("turn_id") or "").strip()
    consumption_trace_id = str(consumption.get("trace_id") or "").strip()
    if consumption_turn_id and consumption_turn_id != str(bridge.get("turn_id") or ""):
        return False
    if consumption_trace_id and consumption_trace_id != str(bridge.get("trace_id") or ""):
        return False
    return True


def chatgpt_result_requires_host_visible_reply(result: dict[str, Any]) -> bool:
    """Detect when runtime explicitly delegates model-guided wording to the host."""
    decision = json_object(result.get("conversation_decision"))
    if chatgpt_result_has_displayable_runtime_final(result):
        decision["requires_host_model"] = False
        result["requires_host_model"] = False
        return False
    if terminal_model_failure(decision) is not None:
        return False
    return host_generation_requested(result)


def chatgpt_result_requires_host_diagnostic(result: dict[str, Any]) -> bool:
    return not (
        chatgpt_result_has_displayable_runtime_final(result)
        or chatgpt_result_requires_host_visible_reply(result)
    )


def _canonical_mapping_sha256(value: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def _build_session_continuity_commit(
    result: dict[str, Any],
    *,
    user_text: str,
    detected_intent: str,
    runtime_route: str,
    config: JaznConfig | None = None,
) -> dict[str, Any]:
    """Bind the accepted phase-2 reply back to the phase-1 conversation state.

    The payload is local runtime bookkeeping, not autobiographical memory.  It
    lets host-finalized turns advance the durable dialogue/task checkpoint only
    when the pre-finalization session state still matches exactly.
    """
    session_snapshot = json_object(result.get("session"))
    session_id = str(session_snapshot.get("session_id") or "").strip()
    if not session_id:
        return {}
    decision = json_object(result.get("conversation_decision"))
    task_state = json_object(decision.get("dialogue_task_state"))
    provenance = json_object(result.get("session_provenance"))
    # A persistent daemon can keep a stale in-memory session projection after
    # the ChatGPT host independently finalized an earlier accepted turn. Bind
    # this phase-1 CAS to the verified durable checkpoint, never to that stale
    # daemon projection, without changing the daemon's memory ownership.
    if config is not None:
        store = RuntimeSessionStateStore(config.root)
        persisted = store.load_or_create(
            session_id=session_id,
            source_client=str(session_snapshot.get("source_client") or "chatgpt_host"),
            no_carryover=False,
        )
        # On the first host-finalized turn, load_or_create() only constructs
        # an ephemeral state. Phase-2 would independently construct a different
        # created_at/expires_at pair, so its compare-and-swap hash would fail.
        # Seal the baseline before binding phase-1 to it. Existing checkpoints
        # are never overwritten by this initialization path.
        if store.last_load_metadata.get("session_resurrected_from_disk") is not True:
            baseline_status = store.save(persisted, turn_count=0)
            if baseline_status.get("continuity_checkpoint_written") is not True:
                # Never bind a successful continuity claim to an unpersisted
                # snapshot. Conversation finalization remains separately gated.
                return {}
        session_snapshot = persisted.to_dict()
        provenance["continuity_turn_count"] = store.last_load_metadata.get(
            "continuity_turn_count", 0
        )
    try:
        turn_count_before = max(0, int(provenance.get("continuity_turn_count") or 0))
    except (TypeError, ValueError):
        turn_count_before = 0
    trace = json_object(result.get("trace"))
    runtime_turn = json_object(result.get("runtime_turn_contract"))
    final_contract = json_object(result.get("final_response_contract"))
    turn_id = str(
        trace.get("turn_id")
        or runtime_turn.get("turn_id")
        or final_contract.get("turn_id")
        or ""
    ).strip()
    trace_id = str(
        trace.get("trace_id")
        or runtime_turn.get("trace_id")
        or final_contract.get("trace_id")
        or ""
    ).strip()
    return {
        "schema_version": schema_version("host_finalized_session_continuity_commit"),
        "session_id": session_id,
        "turn_id": turn_id,
        "trace_id": trace_id,
        "source_client": str(session_snapshot.get("source_client") or "chatgpt_host"),
        "user_text": str(user_text or ""),
        "detected_intent": str(detected_intent or "unknown"),
        "runtime_route": str(runtime_route or "unknown"),
        "dialogue_task_state": task_state,
        "session_state_before_sha256": _canonical_mapping_sha256(session_snapshot),
        "turn_count_before": turn_count_before,
        "wake_state_runtime": json_object(result.get("wake_state_runtime")),
        "truth_boundary": (
            "This record advances only durable dialogue/task continuity after an accepted host-visible reply; "
            "it is not an autobiographical memory and cannot create L3 memory."
        ),
    }


def _commit_host_finalized_session_continuity(
    *,
    config: JaznConfig,
    pending: dict[str, Any],
    binding: dict[str, Any],
    final_visible_text: str,
) -> dict[str, Any]:
    generation_context = json_object(pending.get("generation_context"))
    commit = json_object(generation_context.get("session_continuity_commit"))
    expected_commit_hash = str(binding.get("session_continuity_commit_sha256") or "").strip().lower()
    if not commit or not expected_commit_hash:
        return {
            "saved": False,
            "status": "not_bound_by_phase_one",
            "backward_compatible": True,
        }
    calculated_commit_hash = _canonical_mapping_sha256(commit)
    if calculated_commit_hash != expected_commit_hash:
        return {
            "saved": False,
            "status": "continuity_commit_hash_mismatch",
            "expected_sha256": expected_commit_hash,
            "calculated_sha256": calculated_commit_hash,
        }
    session_id = str(commit.get("session_id") or "").strip()
    if not session_id:
        return {"saved": False, "status": "continuity_session_id_missing"}
    store = RuntimeSessionStateStore(config.root)
    from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard

    # The before-state comparison and checkpoint write must share the same
    # cross-process writer guard as ordinary session persistence.
    with runtime_sqlite_write_guard(store.latest_path, timeout_ms=2000):
        state = store.load_or_create(
            session_id=session_id,
            source_client=str(commit.get("source_client") or "chatgpt_host"),
            no_carryover=False,
        )
        projection_binding = {
            "turn_id": binding.get("turn_id"), "trace_id": binding.get("trace_id"),
            "continuity_commit_sha256": expected_commit_hash,
            "final_text_sha256": hashlib.sha256(final_visible_text.encode("utf-8")).hexdigest(),
        }
        checkpoint = store.loaded_continuity
        if checkpoint is not None and checkpoint.get("host_finalization_projection") == projection_binding:
            repaired = store.repair_committed_projection_pointer(state, checkpoint)
            return {"saved": repaired.get("session_state_saved") is True,
                    "status": repaired.get("status"), "session_id": session_id,
                    "save_status": repaired, "recovery_only": True}
        current_hash = _canonical_mapping_sha256(state.to_dict())
        expected_before = str(commit.get("session_state_before_sha256") or "").strip().lower()
        if not expected_before or current_hash != expected_before:
            return {
                "saved": False,
                "status": "session_advanced_or_phase_one_checkpoint_missing",
                "continuity_readiness": "degraded_continuity",
                "replay_allowed": False,
                "current_state_sha256": current_hash,
                "expected_state_sha256": expected_before or None,
                "truth_boundary": (
                    "A newer or non-matching durable session state was preserved instead of being overwritten by a delayed finalizer."
                ),
            }
        task_state = json_object(commit.get("dialogue_task_state"))
        state.update(
            user_text=str(commit.get("user_text") or ""),
            visible_text=final_visible_text,
            intent=str(commit.get("detected_intent") or "unknown"),
            route=str(commit.get("runtime_route") or "unknown"),
            task_state=task_state,
        )
        # Use acceptance time, not recovery wall clock, so a historical repair
        # cannot steal the latest-session pointer from a later accepted turn.
        accepted_at = pending.get("consumed_at_utc")
        if isinstance(accepted_at, str) and accepted_at:
            state.last_turn_at = accepted_at
        try:
            before_count = max(0, int(commit.get("turn_count_before") or 0))
        except (TypeError, ValueError):
            before_count = 0
        save_status = store.save(
            state,
            continuity_context=json_object(commit.get("wake_state_runtime")),
            turn_count=before_count + 1,
            projection_binding=projection_binding,
        )
        return {
            "saved": bool(save_status.get("session_state_saved")),
            "status": "saved" if save_status.get("session_state_saved") else "save_degraded",
            "session_id": session_id,
            "task_state_persisted": bool(task_state),
            "save_status": save_status,
        }


def _commit_host_finalized_conversation_state(
    *,
    config: JaznConfig,
    pending: dict[str, Any],
    binding: dict[str, Any],
    final_visible_text: str,
) -> dict[str, Any]:
    """Persist one accepted host-finalized turn into durable session history.

    The phase-1 continuity payload is hash-bound into the pending host request,
    so phase-2 cannot substitute another user message or session.  The
    conversation store is per-turn and idempotent, which makes retry/recovery
    safe after an indeterminate transport outcome.
    """
    generation_context = json_object(pending.get("generation_context"))
    commit = json_object(generation_context.get("session_continuity_commit"))
    expected_commit_hash = str(binding.get("session_continuity_commit_sha256") or "").strip().lower()
    if not commit or not expected_commit_hash:
        return {
            "ok": False,
            "status": "not_bound_by_phase_one",
            "backward_compatible": True,
        }
    calculated_commit_hash = _canonical_mapping_sha256(commit)
    if calculated_commit_hash != expected_commit_hash:
        return {
            "ok": False,
            "status": "conversation_commit_hash_mismatch",
            "expected_sha256": expected_commit_hash,
            "calculated_sha256": calculated_commit_hash,
        }
    session_id = str(commit.get("session_id") or "").strip()
    turn_id = str(binding.get("turn_id") or commit.get("turn_id") or "").strip()
    trace_id = str(binding.get("trace_id") or commit.get("trace_id") or "").strip()
    if not session_id:
        return {"ok": False, "status": "conversation_session_id_missing"}
    if not turn_id:
        return {"ok": False, "status": "conversation_turn_id_missing"}
    if not trace_id:
        return {"ok": False, "status": "conversation_trace_id_missing"}
    commit_turn_id = str(commit.get("turn_id") or "").strip()
    commit_trace_id = str(commit.get("trace_id") or "").strip()
    if commit_turn_id and commit_turn_id != turn_id:
        return {"ok": False, "status": "conversation_turn_binding_mismatch"}
    if commit_trace_id and commit_trace_id != trace_id:
        return {"ok": False, "status": "conversation_trace_binding_mismatch"}
    return ConversationStateStore(config.root).append_finalized_turn(
        session_id=session_id,
        turn_id=turn_id,
        trace_id=trace_id,
        user_text=str(commit.get("user_text") or ""),
        assistant_text=final_visible_text,
        source="chatgpt_host_visible_reply",
        accepted_at_utc=(str(pending["consumed_at_utc"])
                         if pending.get("consumed_at_utc") else None),
    )


def build_chatgpt_host_bridge_turn_contract(
    result: dict[str, Any],
    *,
    user_text: str,
    chat_bridge_meta: dict[str, Any],
    config: JaznConfig | None = None,
) -> dict[str, Any]:
    """Attach one authoritative presentation action to --chat-gpt output."""
    trace = json_object(result.get("trace"))
    decision = json_object(result.get("conversation_decision"))
    runtime_turn = json_object(result.get("runtime_turn_contract"))
    final_contract = json_object(result.get("final_response_contract"))
    displayable_runtime_final = chatgpt_result_has_displayable_runtime_final(result)
    model_failure = terminal_model_failure(decision)
    if not displayable_runtime_final and model_failure is not None:
        daemon = json_object(result.get("daemon"))
        daemon_job = json_object(result.get("daemon_job"))
        # No generation context, host request hash or settlement is issued for
        # a failed or unavailable executor. Retain the diagnostic and lineage only.
        failure_key, failure_status = model_failure_projection(model_failure)
        return {
            "schema_version": schema_version("chatgpt_host_bridge_turn_contract"),
            "runtime_version": result.get("runtime_version") or PACKAGE_VERSION_FULL,
            "phase": "host_diagnostic_required",
            "status": failure_status,
            "diagnostic_reason": model_failure["error_code"],
            "user_text_sha256": hashlib.sha256((user_text or "").encode("utf-8")).hexdigest(),
            "turn_id": trace.get("turn_id") or runtime_turn.get("turn_id") or final_contract.get("turn_id"),
            "trace_id": trace.get("trace_id") or runtime_turn.get("trace_id") or final_contract.get("trace_id"),
            "daemon_request_id": daemon.get("request_id") or daemon_job.get("request_id"),
            "daemon_instance_id": daemon.get("daemon_instance_id") or daemon_job.get("daemon_instance_id"),
            "host_must_generate_visible_reply": False,
            "host_reply_finalization_required": False,
            "display_exact_runtime_final": False,
            failure_key: model_failure,
            "must_not_replay": True,
        }
    requires_host = bool(not displayable_runtime_final and chatgpt_result_requires_host_visible_reply(result))
    detected_intent = str(
        decision.get("detected_user_intent")
        or decision.get("intent")
        or runtime_turn.get("detected_user_intent")
        or runtime_turn.get("intent")
        or ""
    )
    runtime_route = str(decision.get("route") or runtime_turn.get("runtime_route") or runtime_turn.get("route") or "")
    model_synthesis = json_object(decision.get("model_guided_synthesis"))
    host_generation_context = json_object(model_synthesis.get("host_generation_context"))
    if not validate_host_generation_context(host_generation_context):
        host_generation_context = build_host_generation_context_from_runtime(
            result,
            user_text=user_text,
            detected_intent=detected_intent,
            route=runtime_route,
        )
    host_generation_context_valid = validate_host_generation_context(host_generation_context)
    ownership = build_runtime_ownership_contract(detected_intent=detected_intent, route=runtime_route)
    host_policy = json_object(ownership.get("host_visible_generation_contract"))
    host_policy_rules = [str(item) for item in host_policy.get("rules", []) if str(item).strip()]
    turn_id = str(trace.get("turn_id") or runtime_turn.get("turn_id") or final_contract.get("turn_id") or "")
    trace_id = str(trace.get("trace_id") or runtime_turn.get("trace_id") or final_contract.get("trace_id") or "")
    timestamp_header = str(trace.get("timestamp_header") or runtime_turn.get("timestamp_header") or final_contract.get("timestamp_header") or "")
    timestamp_contract = json_object(decision.get("timestamp_contract"))
    timezone = str(final_contract.get("timezone") or trace.get("timezone") or timestamp_contract.get("timezone") or timestamp_contract.get("timezone_key") or "")
    timestamp_sample_iso = str(final_contract.get("timestamp_sample_iso") or timestamp_contract.get("sample_iso") or "")
    timestamp_source = str(final_contract.get("timestamp_source") or timestamp_contract.get("source") or "")
    timestamp_trusted = final_contract.get("timestamp_trusted") if isinstance(final_contract.get("timestamp_trusted"), bool) else timestamp_contract.get("trusted")
    author_id = str(final_contract.get("author_id") or "")
    author_label = str(final_contract.get("author_label") or "")
    author_source = str(final_contract.get("author_source") or "")
    state_emoticon = str(final_contract.get("state_emoticon") or decision.get("state_emoticon") or "")
    runtime_version = str(final_contract.get("runtime_version") or result.get("runtime_version") or PACKAGE_VERSION_FULL)
    daemon = json_object(result.get("daemon"))
    daemon_job = json_object(result.get("daemon_job"))
    daemon_request_id = str(daemon.get("request_id") or daemon_job.get("request_id") or "").strip()
    daemon_instance_id = str(daemon.get("daemon_instance_id") or daemon_job.get("daemon_instance_id") or "").strip()
    # The engine reports its numeric configuration version. Bind this daemon
    # turn to the producer's exact release before hashing and persisting it.
    if (requires_host and daemon_request_id and daemon_instance_id
            and runtime_version == PACKAGE_VERSION
            and result.get("runtime_version") in (None, "", PACKAGE_VERSION, PACKAGE_VERSION_FULL)):
        runtime_version = PACKAGE_VERSION_FULL
    runtime_summary = {
        "route": runtime_route,
        "detected_intent": detected_intent,
        "handler_name": decision.get("handler_name") or runtime_turn.get("handler_name"),
        "fallback_classification": runtime_turn.get("fallback_classification") or final_contract.get("fallback_classification"),
        "runtime_answer_quality": runtime_turn.get("runtime_answer_quality") or final_contract.get("runtime_answer_quality"),
        "response_generation_mode": runtime_turn.get("response_generation_mode") or decision.get("response_generation_mode"),
        "source_origin_detail": runtime_turn.get("source_origin_detail") or decision.get("source_origin_detail"),
        "can_generate_model_guided_speech": True if requires_host else runtime_turn.get("can_generate_model_guided_speech"),
        "can_generate_model_guided_speech_locally": False if requires_host else runtime_turn.get("can_generate_model_guided_speech"),
        "can_complete_model_guided_speech_via_host": bool(requires_host),
        "generation_executor": "chatgpt_host" if requires_host else "runtime",
        "requires_host_model": requires_host,
    }
    session_continuity_commit = _build_session_continuity_commit(
        result,
        user_text=user_text,
        detected_intent=detected_intent,
        runtime_route=runtime_route,
        config=config,
    )
    session_continuity_commit_sha256 = (
        _canonical_mapping_sha256(session_continuity_commit) if session_continuity_commit else ""
    )
    context_for_hash = {
        "runtime_summary": runtime_summary,
        "runtime_ownership_contract": ownership,
        "host_generation_policy": host_policy,
        "host_generation_context": host_generation_context,
    }
    runtime_context_sha256 = hashlib.sha256(
        json.dumps(context_for_hash, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    phase = "host_visible_generation_requested" if requires_host else (
        "runtime_final_available" if displayable_runtime_final else "host_diagnostic_required"
    )
    status = {
        "host_visible_generation_requested": "requires_host_chatgpt_visible_response",
        "runtime_final_available": "runtime_final_visible_text_available",
        "host_diagnostic_required": "runtime_final_not_displayable",
    }[phase]
    bridge: dict[str, Any] = {
        "schema_version": schema_version("chatgpt_host_bridge_turn_contract"),
        "runtime_version": runtime_version,
        "phase": phase,
        "host_must_generate_visible_reply": requires_host,
        "status": status,
        "command": "--chat-gpt",
        "turn_id": turn_id,
        "trace_id": trace_id,
        "timestamp_header": timestamp_header,
        "timezone": timezone,
        "timestamp_sample_iso": timestamp_sample_iso,
        "timestamp_source": timestamp_source,
        "timestamp_trusted": timestamp_trusted,
        "author_id": author_id,
        "author_label": author_label,
        "author_source": author_source,
        "state_emoticon": state_emoticon,
        "timestamp_required": bool(timestamp_header),
        "required_visible_prefix": timestamp_header,
        "host_reply_finalization_required": requires_host,
        "user_text_sha256": hashlib.sha256((user_text or "").encode("utf-8")).hexdigest(),
        "runtime_context_sha256": runtime_context_sha256,
        "session_continuity_commit": session_continuity_commit,
        "session_continuity_commit_sha256": session_continuity_commit_sha256,
        "daemon_request_id": daemon_request_id,
        "daemon_instance_id": daemon_instance_id,
        "runtime_summary": runtime_summary,
        "runtime_ownership_contract": ownership,
        "host_generation_policy": host_policy,
        "host_generation_context": host_generation_context,
        "host_generation_context_sha256": str(host_generation_context.get("context_sha256") or ""),
        "accepted_host_reply_text_fields": list(CHATGPT_HOST_VISIBLE_REPLY_TEXT_FIELDS),
        "chat_bridge": chat_bridge_meta,
        "display_exact_runtime_final": displayable_runtime_final,
        "truth_boundary": (
            "Host wykonuje wyłącznie akcję wskazaną w phase. runtime_final_available oznacza dosłowne wyświetlenie tekstu; "
            "host_visible_generation_requested wymaga związanej z turą drugiej fazy; host_diagnostic_required zabrania imitowania Łatki."
        ),
    }
    if requires_host:
        try:
            finalization_contract = HostVisibleFinalizationContract(
                required_timestamp_header=timestamp_header,
                timezone=timezone,
                timestamp_sample_iso=timestamp_sample_iso,
                timestamp_source=timestamp_source,
                timestamp_trusted=bool(timestamp_trusted),
                author_id=author_id,
                author_label=author_label,
                author_source=author_source,
                state_emoticon=state_emoticon,
                turn_id=turn_id,
                trace_id=trace_id,
            )
            bridge["finalization_contract_hash"] = finalization_contract.contract_hash
            bridge["host_request_contract_hash"] = calculate_host_request_contract_hash(bridge)
            bridge["host_reply_jsonl_shape"] = {
                "type": "host_visible_reply",
                "turn_id": turn_id,
                "trace_id": trace_id,
                "host_request_contract_hash": bridge["host_request_contract_hash"],
                "timestamp_header": timestamp_header,
                "timezone": timezone,
                "timestamp_sample_iso": timestamp_sample_iso,
                "timestamp_source": timestamp_source,
                "timestamp_trusted": timestamp_trusted,
                "author_id": author_id,
                "author_label": author_label,
                "author_source": author_source,
                "state_emoticon": state_emoticon,
                "final_text": "<body albo kompletna widoczna koperta zgodna z runtime_ownership_contract>",
                "final_text_sha256": "<sha256 kanonicznego UTF-8/LF pola final_text>",
                "used_memory_item_ids": "<identyfikatory faktycznie użytych allowed_memory_items>",
                "external_tool_evidence": "<bounded host-attested evidence only for tools actually executed outside runtime>",
            }
        except (TypeError, ValueError) as exc:
            bridge.update({
                "phase": "host_diagnostic_required",
                "host_must_generate_visible_reply": False,
                "status": "host_finalization_contract_invalid",
                "host_reply_finalization_required": False,
                "diagnostic_reason": f"host_finalization_contract_invalid:{type(exc).__name__}",
            })
            requires_host = False
    bridge["host_generation_rules"] = [
        *host_policy_rules,
        "Nie twierdź, że lokalny Python wywołał ChatGPT jako funkcję.",
        "Nie zmieniaj turn_id, trace_id, timestampu, autora ani host_request_contract_hash.",
        "Hash tekstu licz po kanonizacji UTF-8 z końcami linii LF i bez BOM.",
        "Zadeklaruj każdy użyty identyfikator pamięci i nie używaj identyfikatorów spoza host_generation_context.allowed_memory_item_ids.",
        "Jeżeli host rzeczywiście wykonał web.run lub GitHub, przekaż ograniczone external_tool_evidence; nigdy nie wymyślaj dowodu wykonania narzędzia.",
        "Jeżeli phase=host_diagnostic_required, pokaż diagnozę hosta zamiast imitować wypowiedź Łatki.",
    ]
    if requires_host and not host_generation_context_valid:
        bridge.update({
            "phase": "host_diagnostic_required",
            "status": "host_generation_context_missing_or_invalid",
            "host_must_generate_visible_reply": False,
            "host_reply_finalization_required": False,
            "diagnostic_reason": "host_generation_context_missing_or_invalid",
        })
    return bridge


def build_chatgpt_host_presentation_packet(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a compact action packet after re-validating the requested phase."""
    bridge = json_object(payload.get("chatgpt_host_bridge"))
    phase = str(bridge.get("phase") or "host_diagnostic_required")
    if phase == "runtime_final_available" and chatgpt_result_has_displayable_runtime_final(payload):
        action = "display_exact"
    elif phase == "host_visible_reply_recorded" and chatgpt_result_has_displayable_host_final(payload):
        action = "display_exact"
    elif (
        phase == "host_visible_generation_requested"
        and bridge.get("host_must_generate_visible_reply") is True
        and bridge.get("pending_request_persisted") is True
        and re.fullmatch(r"[0-9a-f]{64}", str(bridge.get("host_request_contract_hash") or ""))
    ):
        action = "generate_then_finalize"
    elif (
        phase == "runtime_result_pending"
        and str(bridge.get("daemon_request_id") or "").strip()
        and str(bridge.get("poll_command") or "").strip()
    ):
        action = "poll_runtime"
    else:
        action = "host_diagnostic"
    transport_observability = json_object(payload.get("transport_observability"))
    if not transport_observability:
        transport_observability = json_object(
            json_object(payload.get("chat_bridge")).get("transport_observability")
        )
    memory_recall_observability = correlate_memory_recall_transport(
        json_object(payload.get("memory_recall_observability")),
        transport_observability,
    )
    memory_violation = memory_recall_truth_boundary_violation(
        memory_recall_observability,
        recall_required=memory_recall_observability.get("memory_recall_requested") is True,
        expected_turn_id=str(bridge.get("turn_id") or "") or None,
        expected_trace_id=str(bridge.get("trace_id") or "") or None,
    )
    if memory_violation is not None:
        action = "host_diagnostic"
        phase = "host_diagnostic_required"
    final_text = extract_final_visible_text_from_result(payload) if action == "display_exact" else ""
    validation = _runtime_validation(payload)
    integrity = _runtime_integrity(payload)
    consensus = _runtime_integrity_consensus(payload)
    truth_gate = _runtime_truth_gate(payload)
    final_contract = json_object(payload.get("final_response_contract"))
    host_policy = json_object(bridge.get("host_generation_policy"))
    voice_policy = json_object(host_policy.get("voice_continuity_policy"))
    packet: dict[str, Any] = {
        "schema_version": schema_version("chatgpt_host_presentation_packet"),
        "type": "chatgpt_host_presentation",
        "action": action,
        "phase": phase,
        "accepted_visible_turn_ready": action == "display_exact",
        "visible_turn_readiness": (
            "accepted_final_visible_text" if action == "display_exact"
            else "not_ready"
        ),
        "turn_id": bridge.get("turn_id"),
        "trace_id": bridge.get("trace_id"),
        "author_source": (
            final_contract.get("author_source")
            or bridge.get("author_source")
        ),
        "must_display_exactly": action == "display_exact",
        "must_not_paraphrase": action == "display_exact",
        "must_not_claim_latka_voice": action in {"host_diagnostic", "poll_runtime"},
        "must_preserve_latka_voice": bool(action == "generate_then_finalize" and voice_policy.get("active_runtime_first_person_voice_required")),
        "external_tools_do_not_transfer_voice": bool(voice_policy.get("external_tools_do_not_transfer_voice")),
        "forbidden_visible_prefixes": list(voice_policy.get("forbidden_visible_prefixes") or []),
        "required_visible_prefix": bridge.get("required_visible_prefix"),
        "final_visible_text": final_text,
        "final_text_sha256": sha256_host_visible_text(final_text) if final_text else None,
        # Preserve the accepted visible reply while independently reporting
        # whether its durable dialogue checkpoint was persisted.
        "continuity_readiness": (
            str(payload.get("continuity_readiness"))
            if action == "display_exact" and bridge.get("phase") == "host_visible_reply_recorded"
            and payload.get("continuity_readiness") in ("ready", "degraded_continuity")
            else "not_verified"
        ),
        "chatgpt_host_bridge": bridge,
        "daemon_request_id": bridge.get("daemon_request_id"),
        "poll_command": bridge.get("poll_command"),
        "diagnostic_reason": memory_violation or (
            bridge.get("diagnostic_reason")
            if action == "host_diagnostic" and bridge.get("status") in (
                "local_model_transport_failed", "local_model_output_limit_reached",
                "model_executor_unavailable", "local_model_context_rejected", "local_model_candidate_rejected",
            )
            else None
        ),
        "runtime_checks": {
            "validation_accepted": validation.get("accepted"),
            "final_visible_integrity_valid": integrity.get("valid"),
            "integrity_consensus_valid": consensus.get("valid") if consensus else None,
            "integrity_consensus_mismatch": consensus.get("mismatch") if consensus else None,
            "runtime_truth_gate_ok": truth_gate.get("ok"),
            "normal_response_allowed": truth_gate.get("normal_response_allowed"),
            "runtime_truth_gate_errors": list(truth_gate.get("errors") or []),
            "runtime_truth_gate_degradations": list(truth_gate.get("degradations") or []),
            "timestamp_degraded": bool(truth_gate.get("timestamp_degraded")),
        },
        "host_instruction": {
            "display_exact": "Pokaż wyłącznie final_visible_text znak w znak.",
            "generate_then_finalize": "Wygeneruj tekst wyłącznie z host_generation_policy, odeślij host_visible_reply i pokaż dopiero final zaakceptowany przez runtime. Degradacja do świeżego czasu OS jest informacją, nie powodem zmiany action na host_diagnostic.",
            "poll_runtime": "Nie uruchamiaj ponownie wiadomości. Pobierz wynik istniejącej tury przez poll_command/request_id.",
            "host_diagnostic": "Nie imituj Łatki; pokaż krótką diagnozę jako Host ChatGPT.",
        }[action],
    }
    if transport_observability:
        packet["transport_observability"] = transport_observability
    if memory_recall_observability:
        packet["memory_recall_observability"] = memory_recall_observability
    gate_context = json_object(payload.get("host_pre_response_gate_context"))
    runtime_turn_invoked = bool(
        gate_context.get("runtime_turn_invoked") is True
        or bridge
    )
    gate_telemetry = build_host_pre_response_gate_telemetry(
        presentation=packet,
        response=payload,
        user_text_sha256=str(bridge.get("user_text_sha256") or ""),
        requested_runtime_root=(
            gate_context.get("requested_runtime_root")
            or transport_observability.get("requested_runtime_root")
        ),
        runtime_turn_invoked=runtime_turn_invoked,
    )
    packet["host_pre_response_gate"] = gate_telemetry
    packet["visible_output_source"] = gate_telemetry.get("visible_output_source")
    return packet


def attach_chatgpt_host_contract(
    result: dict[str, Any],
    *,
    config: JaznConfig,
    user_text: str,
    chat_bridge_meta: dict[str, Any],
) -> dict[str, Any]:
    """Attach and persist one idempotent ChatGPT host presentation contract."""

    result["chat_bridge"] = dict(chat_bridge_meta)
    result["chatgpt_bridge"] = dict(chat_bridge_meta)
    bridge_value = result.get("chatgpt_host_bridge")
    bridge = bridge_value if isinstance(bridge_value, dict) else {}
    if not bridge or (
        bridge.get("phase") == "host_visible_generation_requested"
        and not host_generation_requested(result)
    ) or (
        terminal_model_failure(result.get("conversation_decision")) is not None
        and not chatgpt_result_has_displayable_runtime_final(result)
    ):
        bridge = build_chatgpt_host_bridge_turn_contract(
            result,
            user_text=user_text,
            chat_bridge_meta=chat_bridge_meta,
            config=config,
        )
        result["chatgpt_host_bridge"] = bridge
    if (
        bridge.get("phase") == "host_visible_generation_requested"
        and bridge.get("pending_request_persisted") is not True
    ):
        try:
            ttl_seconds = continuation_ttl_for_bridge(bridge)
            pending = persist_pending_host_request(config.root, bridge, ttl_seconds=ttl_seconds)
            bridge["pending_request_persisted"] = True
            bridge["pending_request_state"] = pending.get("state")
            bridge["pending_request_ttl_seconds"] = ttl_seconds
            bridge["pending_request_expires_at_utc"] = pending.get("expires_at_utc")
        except HostRequestStoreError as exc:
            bridge.update({
                "phase": "host_diagnostic_required",
                "status": "pending_host_request_persistence_failed",
                "host_must_generate_visible_reply": False,
                "host_reply_finalization_required": False,
                "diagnostic_reason": f"pending_host_request:{exc}",
            })
    if bridge.get("phase") == "host_visible_generation_requested":
        from latka_jazn.core.turn_execution import turn_pending_publication_guard

        # A supplied persisted flag is not an execution grant. Reuse must
        # obey exactly the same lineage/authority check as new publication.
        with turn_pending_publication_guard(
            turn_id=str(bridge.get("turn_id") or ""),
            trace_id=str(bridge.get("trace_id") or ""),
            request_id=str(bridge.get("daemon_request_id") or "") or None,
            daemon_instance_id=str(bridge.get("daemon_instance_id") or "") or None,
        ):
            pass
    result["chatgpt_host_presentation"] = build_chatgpt_host_presentation_packet(result)
    return result


def persist_chatgpt_host_visible_reply(
    *, config: JaznConfig, payload: dict[str, Any],
    chat_bridge_meta: dict[str, Any], contract: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """Route phase-2 to the single finalization authority."""
    from latka_jazn.core.conversation_runner import ConversationRunner
    from latka_jazn.core.host_finalization_transaction import HostFinalizationPorts

    return ConversationRunner.finalize_candidate(config=config,
        payload=payload, chat_bridge_meta=chat_bridge_meta, contract=contract,
        ports=HostFinalizationPorts(
            extract_payload=extract_chatgpt_host_visible_reply_payload,
            presentation=build_chatgpt_host_presentation_packet,
            commit_conversation=_commit_host_finalized_conversation_state,
            commit_session=_commit_host_finalized_session_continuity,
        ),
    )


def extract_final_visible_text_from_result(payload: dict[str, Any]) -> str:
    """Return the visible Łatka reply from a chat bridge payload.

    The JSONL protocol remains the default source of truth. This helper is only
    for the human-readable --chat-gpt rendering mode.
    """
    final: Any = payload.get("final_visible_text")
    final_contract = payload.get("final_response_contract")
    if final is None and isinstance(final_contract, dict):
        final = final_contract.get("final_visible_text")
    provenance = payload.get("runtime_provenance")
    if final is None and isinstance(provenance, dict):
        final = provenance.get("visible_answer_text")
    if final is None:
        final = payload.get("exact_runtime_text")
    if final is None and payload.get("error"):
        error_code = str(payload.get("error_code") or "chat_bridge_error")
        final = f"[{error_code}] {payload.get('error')}"
    return str(final or "")



def runtime_owned_visible_reply_verified(payload: dict[str, Any]) -> bool:
    """Read existing runtime final evidence without rendering or finalizing."""
    text = str(payload.get("final_visible_text") or "")
    integrity = json_object(payload.get("final_visible_integrity"))
    truth_gate = json_object(payload.get("runtime_truth_gate"))
    contract = json_object(payload.get("final_response_contract"))
    expected_sha256 = str(integrity.get("text_sha256") or "").strip()
    return bool(
        payload.get("ok") is True
        and payload.get("answer_ok") is True
        and payload.get("execution_state") == "final_visible_answer"
        and payload.get("host_finalization_pending") is False
        and integrity.get("valid") is True
        and integrity.get("consensus") is True
        and truth_gate.get("ok") is True
        and truth_gate.get("normal_response_allowed") is True
        and contract.get("author_source") == "jazn_runtime"
        and text
        and expected_sha256
        and expected_sha256 == sha256_host_visible_text(text)
    )


def write_local_ollama_visible_reply(stdout: TextIO, payload: dict[str, Any]) -> bool:
    """Render a validated local daemon final without assuming ChatGPT ingress.

    This is deliberately separate from write_chat_bridge_payload(): a
    --chat-gpt reply still requires the remote host's turn/trace binding,
    presentation action and phase-2 finalization when applicable.
    """
    if runtime_owned_visible_reply_verified(payload):
        write_complete_stdout(stdout, str(payload.get("final_visible_text") or ""))
        return True
    # Never expose an unaccepted candidate (or its user content) as Łatka.
    diagnostic = {
        "ok": False,
        "error_code": "local_runtime_final_not_accepted",
        "job_error_code": str(payload.get("error_code") or "") or None,
        "execution_state": payload.get("execution_state"),
        "host_finalization_pending": payload.get("host_finalization_pending"),
        "request_id": payload.get("request_id"),
        "truth_boundary": "Local display requires a validated runtime-owned final; ChatGPT host gating is separate.",
    }
    write_complete_stdout(stdout, json.dumps(diagnostic, ensure_ascii=False, sort_keys=True) + "\n")
    return False


def write_chat_bridge_payload(stdout: TextIO, payload: dict[str, Any], *, output_mode: BridgeOutputMode = "jsonl") -> None:
    presentation = build_chatgpt_host_presentation_packet(payload)
    action = str(presentation.get("action") or "host_diagnostic")
    if output_mode == "final_visible_text" and action == "display_exact":
        # An accepted visible message must not gain even a trailing LF.
        frame = str(presentation.get("final_visible_text") or "")
    elif output_mode in ("host_packet", "final_visible_text"):
        if output_mode == "final_visible_text" and action != "display_exact":
            presentation["requested_mode"] = "final_visible_text"
            presentation["effective_mode"] = "host_packet"
            presentation["reason"] = "plain_text_blocked_by_host_presentation_gate"
        frame = json.dumps(presentation, ensure_ascii=False, sort_keys=True) + "\n"
    else:
        frame = json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n"
    write_complete_stdout(stdout, frame)


def _mark_verified_one_shot_transport(turn_transport: dict[str, Any]) -> None:
    previous_transport = str(turn_transport.get("selected_transport") or "")
    previous_reason = str(turn_transport.get("fallback_reason") or "")
    turn_transport.update({
        "selected_transport": "verified_one_shot_fallback",
        "one_shot_allowed": True,
        "one_shot_verified": True,
    })
    if (
        previous_transport == "persistent_daemon"
        and previous_reason in {"daemon_reused", "daemon_started"}
    ):
        turn_transport["fallback_reason"] = "jsonl_bridge_uses_verified_one_shot"
    elif not previous_reason or previous_reason == "transport_not_classified":
        turn_transport["fallback_reason"] = "verified_one_shot_fallback_allowed"


def authorize_public_host_finalization(
    config: JaznConfig,
    payload: dict[str, Any],
    *,
    host: str = "127.0.0.1",
    port: int = 8787,
    marker_output: Path | None = None,
    authority: dict[str, Any] | None = None,
) -> str | None:
    """Require the durable binding and a live authenticated daemon job.

    This is only an ingress gate. The canonical transaction still validates
    and claims the candidate and owns all finalization writes.
    """
    from latka_jazn.core.daemon_autostart import status_allows_runtime_turn
    from latka_jazn.core.runtime_daemon import chat_daemon_result, status_daemon

    # The ingress policy binds the existing turn, not the candidate's prose.
    # Full envelope, semantic and persistence validation remains in the
    # existing finalization transaction.
    trace = json_object(payload.get("trace"))
    values = {
        "turn_id": str(payload.get("turn_id") or trace.get("turn_id") or "").strip(),
        "trace_id": str(payload.get("trace_id") or trace.get("trace_id") or "").strip(),
        "host_request_contract_hash": str(payload.get("host_request_contract_hash") or "").strip().lower(),
    }
    if not values["turn_id"] or not values["trace_id"] or not re.fullmatch(
        r"[0-9a-f]{64}", values["host_request_contract_hash"]
    ):
        return "invalid_host_visible_reply"
    try:
        state = host_request_lifecycle_state(config.root, turn_id=values["turn_id"])
        binding = json_object(state.get("binding"))
        request_id = str(binding.get("daemon_request_id") or "")
        if not (
            state.get("found") is True
            and state.get("state") == "pending"
            and request_id
            and state.get("request_contract_hash") == values["host_request_contract_hash"]
            and binding.get("turn_id") == values["turn_id"]
            and binding.get("trace_id") == values["trace_id"]
        ):
            return "phase2_durable_binding_not_verified"
        status = status_daemon(config, host=host, port=port, marker_output=marker_output)
        instance = str(status.get("daemon_instance_id") or "")
        if not (
            status_allows_runtime_turn(status)
            and status.get("endpoint_identity_matches") is True
            and status.get("endpoint_instance_matches") is True
            and status.get("heartbeat_fresh") is True
            and status.get("package_integrity_verified") is True
            and status.get("source_provenance_verified") is True
            and instance
            and binding.get("daemon_instance_id") == instance
            and str(status.get("runtime_version") or "") == binding.get("runtime_version")
            and Path(str(status.get("active_root") or "")).resolve() == Path(config.root).resolve()
        ):
            return "phase2_daemon_not_verified"
        job = chat_daemon_result(config, request_id, host=host, port=port)
        if not (
            job.get("accepted") is True
            and job.get("request_id") == request_id
            and job.get("daemon_instance_id") == instance
            and job.get("awaiting_host_finalization") is True
            and job.get("phase_result_ready") is True
            and job.get("host_turn_id") == values["turn_id"]
            and job.get("host_trace_id") == values["trace_id"]
            and job.get("host_request_contract_hash") == values["host_request_contract_hash"]
        ):
            return "phase2_daemon_job_not_verified"
    except (HostRequestStoreError, OSError, TypeError, ValueError, RuntimeError):
        return "phase2_authority_unavailable"
    if authority is not None:
        authority.update(request_id=request_id, daemon_instance_id=instance, **values)
    return None


def public_phase1_authorization_error(
    config: JaznConfig, payload: dict[str, Any], *, request_id: str | None,
    host: str, port: int, marker_output: Path | None = None,
) -> str | None:
    """Do not expose a generation contract from an unverified public job."""
    nested = json_object(payload.get("result"))
    candidate = nested or payload
    job = json_object(payload.get("daemon_job")) or json_object(candidate.get("daemon_job")) or payload
    bridge = json_object(candidate.get("chatgpt_host_bridge"))
    presentation = json_object(candidate.get("chatgpt_host_presentation"))
    requires = (
        job.get("phase_result_ready") is True
        or job.get("awaiting_host_finalization") is True
        or bridge.get("phase") == "host_visible_generation_requested"
        or presentation.get("action") == "generate_then_finalize"
        or chatgpt_result_requires_host_visible_reply(dict(candidate))
    )
    if not requires:
        return None
    bound_request = str(job.get("request_id") or "")
    instance = str(job.get("daemon_instance_id") or "")
    if not (
        bound_request and (request_id is None or bound_request == request_id)
        and job.get("accepted") is True and job.get("phase_result_ready") is True
        and job.get("awaiting_host_finalization") is True
        and instance and bridge.get("phase") == "host_visible_generation_requested"
        and bridge.get("pending_request_persisted") is True
        and bridge.get("daemon_request_id") == bound_request
        and bridge.get("daemon_instance_id") == instance
        and bridge.get("turn_id") == job.get("host_turn_id")
        and bridge.get("trace_id") == job.get("host_trace_id")
        and bridge.get("host_request_contract_hash") == job.get("host_request_contract_hash")
    ):
        return "phase1_public_job_binding_unverified"
    authority: dict[str, Any] = {}
    reason = authorize_public_host_finalization(
        config, bridge, host=host, port=port, marker_output=marker_output, authority=authority,
    )
    if (reason or authority.get("request_id") != bound_request
            or authority.get("daemon_instance_id") != instance):
        return "phase1_public_authority_unverified"
    return None


def public_phase1_diagnostic(request_id: str | None, reason: str) -> dict[str, Any]:
    """No generation context, text or continuation can escape a failed gate."""
    return {"ok": False, "accepted": False, "action": "host_diagnostic",
            "error_code": reason, "request_id": request_id, "must_not_replay": True,
            "must_not_claim_runtime_voice": True,
            "chatgpt_host_bridge": {"phase": "host_diagnostic_required", "status": reason,
                                    "diagnostic_reason": reason, "daemon_request_id": request_id,
                                    "host_must_generate_visible_reply": False,
                                    "host_reply_finalization_required": False}}


def persist_public_host_visible_reply(
    *, config: JaznConfig, payload: dict[str, Any],
    chat_bridge_meta: dict[str, Any], contract: dict[str, Any],
    host: str = "127.0.0.1", port: int = 8787,
    marker_output: Path | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Public phase-2 is a single authenticated submission to the owning daemon.

    Never fall back to the internal local transaction or replay a lost POST.
    """
    from latka_jazn.core.host_action_evidence import current_host_action_evidence_context
    from latka_jazn.core.runtime_daemon import submit_daemon_host_finalization

    authority: dict[str, Any] = {}

    def diagnostic(code: str, *, uncertain: bool = False) -> tuple[dict[str, Any], list[str]]:
        return ({
            "ok": False, "accepted": False, "action": "host_diagnostic",
            "error_code": code, "must_not_claim_runtime_voice": True,
            "must_not_replay": True, "recovery_required": uncertain,
            "request_id": authority.get("request_id"),
            "turn_id": payload.get("turn_id"), "trace_id": payload.get("trace_id"),
            "host_request_contract_hash": payload.get("host_request_contract_hash"),
            "chatgpt_host_bridge": {
                "phase": "host_diagnostic_required",
                "diagnostic_reason": code,
                "daemon_request_id": authority.get("request_id"),
            },
        }, [])

    reason = authorize_public_host_finalization(
        config, payload, host=host, port=port, marker_output=marker_output, authority=authority,
    )
    if reason or not authority:
        return diagnostic(reason or "phase2_authority_unavailable")
    try:
        response = submit_daemon_host_finalization(
            config, authority=authority, candidate=payload,
            chat_bridge_meta=chat_bridge_meta, contract=contract,
            host_action_evidence=current_host_action_evidence_context().get("evidence") or [],
            host=host, port=port,
        )
    except (OSError, ValueError, TypeError, RuntimeError):
        return diagnostic("phase2_submission_outcome_unknown", uncertain=True)
    if (response.get("request_id") != authority["request_id"]
            or response.get("daemon_instance_id") != authority["daemon_instance_id"]):
        return diagnostic("phase2_response_binding_unverified", uncertain=True)
    result = response.get("result")
    if not isinstance(result, dict):
        return diagnostic("phase2_response_missing", uncertain=True)
    if result.get("action") == "host_diagnostic":
        return diagnostic(str(result.get("error_code") or "phase2_rejected"),
                          uncertain=result.get("recovery_required") is True)
    presentation = build_chatgpt_host_presentation_packet(result)
    if presentation.get("action") == "display_exact":
        if (result.get("host_finalization_lifecycle_complete") is not True
                or json_object(result.get("daemon_job_lifecycle")).get("ok") is not True):
            return diagnostic("host_finalization_lifecycle_incomplete", uncertain=True)
    elif presentation.get("action") != "generate_then_finalize":
        return diagnostic("phase2_response_not_authorized", uncertain=True)
    return result, []


def _jsonl_phase2_authorization_error(
    config: JaznConfig,
    payload: dict[str, Any],
    *,
    host: str,
    port: int,
    marker_output: Path | None,
) -> str | None:
    # Compatibility seam for JSONL callers; all live authority checks are shared.
    _values, missing = extract_chatgpt_host_visible_reply_payload(payload)
    if missing:
        return "invalid_host_visible_reply"
    return authorize_public_host_finalization(
        config, payload, host=host, port=port, marker_output=marker_output,
    )


def run_jsonl_chat_bridge(
    *,
    config: JaznConfig,
    session_id: str | None,
    no_carryover: bool,
    command: str,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    require_openai_api_key: bool = False,
    output_mode: BridgeOutputMode = "jsonl",
    one_shot_degraded: bool = False,
    transport_observability: dict[str, Any] | None = None,
    daemon_bound: bool = False,
    daemon_host: str = "127.0.0.1",
    daemon_port: int = 8787,
    daemon_marker_output: Path | None = None,
) -> int:
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    if stdin is None:
        raise RuntimeError("chat_bridge_stdin_unavailable")
    if stdout is None:
        raise RuntimeError("chat_bridge_stdout_unavailable")
    if output_mode not in CHAT_BRIDGE_OUTPUT_MODES:
        raise ValueError(f"unsupported chat bridge output_mode: {output_mode}")
    if not daemon_bound or one_shot_degraded:
        write_chat_bridge_payload(stdout, {
            "schema_version": schema_version("chat_bridge_error"),
            "ok": False,
            "accepted": False,
            "action": "host_diagnostic",
            "error_code": "jsonl_verified_daemon_required",
            "must_not_claim_runtime_voice": True,
            "runtime_turn_invoked": False,
            "error": "Publiczny JSONL wymaga istniejącego, zweryfikowanego daemona.",
        }, output_mode=output_mode)
        return 1

    from latka_jazn.core.runtime_daemon import normalize_daemon_request_id, validate_expected_daemon_instance

    if command == "--chat-gpt":
        apply_chatgpt_cli_settings(config)
    elif command == "--chat-open-ai":
        apply_openai_cli_settings(config)
    elif command in {"--chat-ollama", "--local-llm", "--ollama"}:
        apply_ollama_cli_settings(config)
    contract = command_contract(
        command,
        process_lifecycle="one_shot" if output_mode == "final_visible_text" else "jsonl_bridge",
    )
    protocol_version = CHATGPT_BRIDGE_PROTOCOL
    default_client = "chatgpt_bridge"
    default_lifecycle = "chatgpt_bridge_jsonl"
    turn_transport = dict(transport_observability or {})
    if command == "--chat-open-ai":
        protocol_version = CHAT_OPENAI_PROTOCOL
        default_client = "openai_api_bridge"
        default_lifecycle = "openai_api_jsonl"
    elif command in {"--chat-ollama", "--local-llm", "--ollama"}:
        protocol_version = OLLAMA_PROTOCOL
        default_client = "ollama_local_bridge"
        default_lifecycle = "ollama_jsonl_contract"

    if require_openai_api_key and not os.environ.get("OPENAI_API_KEY"):
        payload = {
            "schema_version": schema_version("chat_command_startup_error"),
            "ok": False,
            "error_code": "missing_openai_api_key",
            "error": "--chat-open-ai wymaga zmiennej środowiskowej OPENAI_API_KEY. Nie uruchamiam modelu i nie udaję połączenia z OpenAI API.",
            "chat_command_contract": contract,
        }
        write_chat_bridge_payload(stdout, payload, output_mode=output_mode)
        return 3

    sessions: dict[str, Any] = {}
    turn_model_channel_config = model_channel_config_from_config(config)

    def bridge_meta(
        *,
        client: str = default_client,
        input_kind: str | None = None,
        input_field: str | None = None,
        line_index: int | None = None,
    ) -> dict[str, Any]:
        meta: dict[str, Any] = {
            "protocol_version": protocol_version,
            "accepted_input_fields": list(ACCEPTED_CHATGPT_INPUT_FIELDS),
            "accepted_input_shapes": list(contract["accepted_input_shapes"]),
            "preferred_input_field": "message",
            "client": client,
            "lifecycle": default_lifecycle,
            "mode": contract["mode"],
            "command": command,
            "requires_api_key": contract["requires_api_key"],
            "uses_openai_api": contract["uses_openai_api"],
            "canonical_command": "--chat-gpt" if command == "--chat-gpt" else command,
            "legacy_aliases": ["--chat-gpt-final-only", "--chat-gpt --final-only"] if command == "--chat-gpt" else [],
            "canonicalization_policy": (
                "Use --chat-gpt as the single public ChatGPT bridge; aliases are backwards-compatible only."
                if command == "--chat-gpt" else "canonical command"
            ),
            "deprecated_flag_removed": "--chat-jsonl",
        }
        if input_kind is not None:
            meta["input_kind"] = input_kind
        if input_field is not None:
            meta["input_field"] = input_field
        if line_index is not None:
            meta["line_index"] = line_index
        if turn_transport:
            meta["transport_observability"] = dict(turn_transport)
        return meta

    def error_payload(
        *,
        error_code: str,
        error: str,
        client: str = default_client,
        input_kind: str | None = None,
        input_field: str | None = None,
        line_index: int | None = None,
        runtime_turn_invoked: bool = False,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return {
            "action": "host_diagnostic",
            "must_not_claim_runtime_voice": True,
            **({
                "request_id": request_id,
                "request_acceptance": "unknown",
                "must_not_replay": True,
                "safe_recovery": "poll_same_request_id_before_any_retry",
                "chatgpt_host_bridge": {
                    "phase": "host_diagnostic_required",
                    "daemon_request_id": request_id,
                    "diagnostic_reason": error_code,
                },
            } if request_id else {}),
            "schema_version": schema_version("chat_bridge_error"),
            "chat_bridge": bridge_meta(client=client, input_kind=input_kind, input_field=input_field, line_index=line_index),
            "chat_command_contract": contract,
            "host_pre_response_gate_context": {
                "runtime_turn_invoked": runtime_turn_invoked,
                "requested_runtime_root": str(
                    turn_transport.get("requested_runtime_root")
                    or config.root
                ),
            },
            "ok": False,
            "error_code": error_code,
            "error": error,
        }

    def get_session(payload_session_id: str | None, *, client: str) -> tuple[Any, str]:
        selected = resolve_canonical_chat_session_id(payload_session_id or session_id)
        source = "payload" if payload_session_id else "cli_arg" if session_id else "canonical_default"
        if selected not in sessions:
            sessions[selected] = DaemonConversationSession(
                config,
                session_id=selected,
                no_carryover=no_carryover,
                source_client=client,
                command=command,
                host=daemon_host,
                port=daemon_port,
                model_channel_config=turn_model_channel_config,
            )
        return sessions[selected], source

    try:
        for line_index, line in enumerate(stdin, 1):
            line = line.strip()
            if not line:
                continue
            if line in {"/exit", "exit"}:
                break

            input_kind = "plain_text"
            input_field = "plain_text"
            payload_session_id = None
            payload_request_id = None
            expected_instance: str | None = None
            client = default_client

            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                if line[:1] in {"{", "["}:
                    write_chat_bridge_payload(stdout, error_payload(
                        error_code="malformed_json",
                        error=f"Niepoprawna linia JSONL: {exc.msg}",
                        input_kind="malformed_json",
                        input_field="<parse_error>",
                        line_index=line_index,
                    ), output_mode=output_mode)
                    continue
                user_text = line
            else:
                input_kind = "json"
                if not isinstance(payload, dict):
                    write_chat_bridge_payload(stdout, error_payload(
                        error_code="invalid_jsonl_payload",
                        error="Każda linia mostu chat musi być obiektem JSON albo zwykłym tekstem.",
                        input_kind="json_non_object",
                        input_field="<non_object>",
                        line_index=line_index,
                    ), output_mode=output_mode)
                    continue
                client = str(payload.get("client") or default_client)
                if command == "--chat-gpt" and is_chatgpt_host_visible_reply_payload(payload):
                    meta = bridge_meta(client=client, input_kind="json_host_visible_reply", input_field="type", line_index=line_index)
                    authority_error = _jsonl_phase2_authorization_error(
                        config, payload, host=daemon_host, port=daemon_port,
                        marker_output=daemon_marker_output,
                    )
                    if authority_error:
                        write_chat_bridge_payload(stdout, error_payload(
                            error_code=authority_error,
                            error="Brak potwierdzonej autoryzacji phase-2 przez aktualny daemon.",
                            client=client,
                            input_kind="json_host_visible_reply",
                            input_field="type",
                            line_index=line_index,
                        ), output_mode=output_mode)
                        continue
                    persisted, missing = persist_public_host_visible_reply(
                        config=config,
                        payload=payload,
                        chat_bridge_meta=meta,
                        contract=contract,
                        host=daemon_host, port=daemon_port, marker_output=daemon_marker_output,
                    )
                    if missing:
                        write_chat_bridge_payload(stdout, error_payload(
                            error_code="invalid_host_visible_reply",
                            error="Brakuje pól dla host_visible_reply: " + ", ".join(missing),
                            client=client,
                            input_kind="json_host_visible_reply",
                            input_field="type",
                            line_index=line_index,
                        ), output_mode=output_mode)
                    else:
                        write_chat_bridge_payload(stdout, persisted or {}, output_mode=output_mode)
                    continue
                payload_session_id = str(payload.get("session_id") or "").strip() or None
                payload_request_id = str(payload.get("request_id") or "").strip() or None
                if "expected_daemon_instance_id" in payload:
                    try:
                        expected_instance = validate_expected_daemon_instance(payload["expected_daemon_instance_id"])
                    except ValueError:
                        write_chat_bridge_payload(stdout, error_payload(
                            error_code="invalid_expected_daemon_instance",
                            error="Nieprawidłowy identyfikator oczekiwanej instancji daemona.",
                            client=client, input_kind=input_kind, input_field="expected_daemon_instance_id",
                            line_index=line_index, request_id=payload_request_id,
                        ), output_mode=output_mode)
                        continue
                user_text, input_kind, input_field = extract_user_text_from_payload(payload)

            if not user_text.strip():
                write_chat_bridge_payload(stdout, error_payload(
                    error_code="empty_message",
                    error="Pusta wiadomość nie została przekazana do runtime Jaźni.",
                    client=client,
                    input_kind=input_kind,
                    input_field=input_field,
                    line_index=line_index,
                ), output_mode=output_mode)
                continue

            classification_text, input_warning = guard_cli_flags_in_user_text(user_text)
            if not classification_text:
                classification_text = user_text

            try:
                payload_request_id = normalize_daemon_request_id(payload_request_id)
                session, session_id_source = get_session(payload_session_id, client=client)
            except (TypeError, ValueError) as exc:
                write_chat_bridge_payload(stdout, error_payload(
                    error_code="invalid_jsonl_turn_binding",
                    error=str(exc),
                    client=client, input_kind=input_kind, input_field=input_field,
                    line_index=line_index,
                ), output_mode=output_mode)
                continue
            try:
                result = session.process_user_text(
                    classification_text,
                    client=client,
                    lifecycle=default_lifecycle,
                    session_id_source=session_id_source,
                    process_reused=True,
                    command=command,
                    model_channel_config=turn_model_channel_config,
                    request_id=payload_request_id,
                    **({"expected_daemon_instance_id": expected_instance}
                       if expected_instance is not None else {}),
                )
            except RuntimeTurnTimeoutError as exc:
                write_chat_bridge_payload(stdout, error_payload(
                    error_code="runtime_turn_timeout",
                    error=(
                        f"Runtime Jaźni nie zakończył etapu {getattr(exc, 'phase', 'runtime_turn')} w limicie {exc.timeout_seconds:.3g}s. "
                        "Zwracam kontrolowany błąd zamiast wiszącego mostu; sprawdź start sesji, timestamp/memory/engine.process_turn."
                    ),
                    client=client,
                    input_kind=input_kind,
                    input_field=input_field,
                    line_index=line_index,
                    runtime_turn_invoked=True,
                    request_id=payload_request_id,
                ), output_mode=output_mode)
                continue
            except Exception as exc:
                write_chat_bridge_payload(stdout, error_payload(
                    error_code="runtime_turn_failed",
                    error=f"Nie potwierdzono wyniku tury: {type(exc).__name__}. Sprawdź ten sam request_id.",
                    client=client,
                    input_kind=input_kind,
                    input_field=input_field,
                    line_index=line_index,
                    runtime_turn_invoked=True,
                    request_id=payload_request_id,
                ), output_mode=output_mode)
                continue
            attach_cli_flag_warning(result, input_warning)
            if turn_transport:
                result["transport_observability"] = dict(turn_transport)
            result["chat_bridge"] = bridge_meta(client=client, input_kind=input_kind, input_field=input_field, line_index=line_index)
            result["host_pre_response_gate_context"] = {
                "runtime_turn_invoked": True,
                "requested_runtime_root": str(
                    turn_transport.get("requested_runtime_root")
                    or config.root
                ),
            }
            # Zachowujemy stary klucz dla zgodności z narzędziami, które już czytają --chat-gpt.
            if command == "--chat-gpt":
                # The daemon creates phase-1. A client must not reconstruct
                # a missing contract or persist a new pending request.
                daemon_job = json_object(result.get("daemon_job"))
                bridge = json_object(result.get("chatgpt_host_bridge"))
                if not (
                    daemon_job.get("accepted") is True
                    and daemon_job.get("request_id") == payload_request_id
                    and bridge
                    and bridge.get("daemon_request_id") == payload_request_id
                    and (bridge.get("phase") != "host_visible_generation_requested"
                         or bridge.get("pending_request_persisted") is True)
                ):
                    write_chat_bridge_payload(stdout, error_payload(
                        error_code="jsonl_daemon_turn_contract_unverified",
                        error="Brak zgodnego kontraktu tury z daemona. Nie ponawiaj wiadomości.",
                        client=client, input_kind=input_kind, input_field=input_field,
                        line_index=line_index, runtime_turn_invoked=True,
                        request_id=payload_request_id,
                    ), output_mode=output_mode)
                    continue
                reason = public_phase1_authorization_error(
                    config, result, request_id=payload_request_id, host=daemon_host,
                    port=daemon_port, marker_output=daemon_marker_output,
                )
                if reason:
                    write_chat_bridge_payload(stdout, public_phase1_diagnostic(payload_request_id, reason),
                                              output_mode=output_mode)
                    continue
                result["chatgpt_host_presentation"] = build_chatgpt_host_presentation_packet(result)
            result["chat_command_contract"] = contract
            # The bridge cannot promote a missing success flag to acceptance.
            result["ok"] = result.get("ok") is True
            write_chat_bridge_payload(stdout, result, output_mode=output_mode)
    finally:
        for session in sessions.values():
            session.close()
    return 0
