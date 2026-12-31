from __future__ import annotations

import json
import math
import os
from time import perf_counter
from latka_jazn.runtime.resilience import CircuitOpenError
from .model_transport_health import model_transport_breaker
from typing import Any
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.request import Request
from .model_http_transport import (
    OllamaInferenceRequest, OllamaModelAuthorizationError, open_local_model_request as urlopen,
)
from latka_jazn.core.ollama_inference_policy import ollama_cloud_model_name, ollama_model_identity, ollama_remote_model_entry

from .adapter_contract import AdapterContract, describe_with_contract
from .base import AdapterStatusSnapshot, ModelAdapterRequest, ModelAdapterResponse
from latka_jazn.core.local_model_context_compiler import (
    DEFAULT_CONTEXT_MAX_CHARS,
    compile_local_model_context,
)
from latka_jazn.nlp.response_language_guard import assess_response_language, user_explicitly_requested_non_polish


MODEL_CONTEXT_MAX_CHARS_DEFAULT = DEFAULT_CONTEXT_MAX_CHARS
LOCAL_MODEL_USER_PROMPT_MAX_CHARS_DEFAULT = 8_000
LOCAL_MODEL_REQUEST_MAX_BYTES_DEFAULT = 65_536
LOCAL_MODEL_TELEMETRY_MAX_SAMPLES = 256


class OllamaResponseContractError(ValueError):
    """An incomplete or malformed /api/chat response is not a generated turn."""



class OllamaOutputLimitError(ValueError):
    """The provider completed transport but exhausted its output budget."""


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _compact_model_context(
    value: Any,
    *,
    user_text: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        max_chars = max(8000, int(os.environ.get("JAZN_MODEL_CONTEXT_MAX_CHARS", MODEL_CONTEXT_MAX_CHARS_DEFAULT)))
    except (TypeError, ValueError):
        max_chars = MODEL_CONTEXT_MAX_CHARS_DEFAULT
    # For explicit project deposits prefer a smaller optional context. The
    # compiler protects required truth and evidence. Retry compilation only
    # (never the model request) if the smaller budget cannot hold them.
    from latka_jazn.core.session_fact import project_statements
    if max_chars > 10_000 and project_statements(user_text):
        concise = compile_local_model_context(value, user_text=user_text, max_chars=10_000)
        if concise.diagnostics.get("ok"):
            return concise.context, concise.diagnostics
    result = compile_local_model_context(
        value,
        user_text=user_text,
        max_chars=max_chars,
    )
    return result.context, result.diagnostics


def _percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    index = max(0, min(len(ordered) - 1, math.ceil(quantile * len(ordered)) - 1))
    return round(ordered[index], 3)


class LocalLlmAdapter:
    name = "local_llm_adapter"

    def __init__(
        self,
        *,
        model: str = "",
        api_base: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 45.0,
        max_output_tokens: int = 800,
        root: object | None = None,
    ) -> None:
        self.model = str(model or "").strip()
        self.api_base = str(api_base or "http://127.0.0.1:11434").rstrip("/")
        self.api_base = self.api_base.removesuffix("/api/chat").removesuffix("/api")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("ollama_timeout_must_be_positive_finite")
        self.timeout_seconds = timeout_seconds
        self.max_output_tokens = max_output_tokens
        self._transport_breaker = model_transport_breaker(
            root=root, provider="ollama", endpoint=self.api_base, model=self.model,
        )
        self._endpoint_reachable: bool | None = None
        self._probe_state = "not_probed" if self.model else "not_configured"
        self._last_probe_error: str | None = None
        self._last_generation_succeeded = False
        self._cloud_model_detected = False
        self._last_generation: dict[str, Any] = {}
        self._performance_samples: list[dict[str, float]] = []

    def _performance_summary(self) -> dict[str, Any]:
        request_bytes = [item["request_bytes"] for item in self._performance_samples]
        prompt_tokens = [item["prompt_tokens"] for item in self._performance_samples]
        latency_ms = [item["latency_ms"] for item in self._performance_samples]
        return {
            "sample_count": len(self._performance_samples),
            "window_max_samples": LOCAL_MODEL_TELEMETRY_MAX_SAMPLES,
            "request_bytes_p50": _percentile(request_bytes, 0.50),
            "request_bytes_p95": _percentile(request_bytes, 0.95),
            "prompt_tokens_p50": _percentile(prompt_tokens, 0.50),
            "prompt_tokens_p95": _percentile(prompt_tokens, 0.95),
            "latency_ms_p50": _percentile(latency_ms, 0.50),
            "latency_ms_p95": _percentile(latency_ms, 0.95),
            "raw_payload_recorded": False,
            "content_recorded": False,
        }

    def _record_performance_sample(self, metadata: dict[str, Any]) -> None:
        try:
            observed_tokens = float(
                metadata.get("prompt_eval_count")
                or metadata.get("estimated_prompt_tokens")
                or 0.0
            )
            sample = {
                "request_bytes": float(metadata.get("request_bytes") or 0.0),
                "prompt_tokens": observed_tokens,
                "latency_ms": float(metadata.get("wall_clock_duration_ms") or 0.0),
            }
        except (TypeError, ValueError):
            return
        self._performance_samples.append(sample)
        if len(self._performance_samples) > LOCAL_MODEL_TELEMETRY_MAX_SAMPLES:
            del self._performance_samples[:-LOCAL_MODEL_TELEMETRY_MAX_SAMPLES]
        metadata["rolling_performance"] = self._performance_summary()

    def describe(self) -> dict:
        configured = bool(self.model)
        contract = AdapterContract(
            adapter_id=self.name,
            provider="ollama",
            kind="local_generate_api",
            available=configured,
            model_name=self.model or None,
            endpoint=self.api_base,
            can_generate_model_guided_speech=bool(configured and self._last_generation_succeeded),
            configured=configured,
            endpoint_reachable=self._endpoint_reachable,
            probe_state=self._probe_state,
            last_probe_error=self._last_probe_error,
            can_attempt_model_guided_speech=configured,
            failure_reason=None if configured else "local_model_name_missing",
            truth_boundary=(
                "Ollama jest lokalnym backendem językowym. Dostępność oznacza kompletną konfigurację, "
                "nie wynik live probe; Jaźń zachowuje tożsamość, pamięć, routing i walidację."
            ),
        )
        return describe_with_contract(
            contract=contract,
            legacy={
                "name": self.name,
                "status": "configured" if configured else "not_configured",
                "model": self.model or "not_configured",
                "api_base": self.api_base,
                "last_generation": dict(self._last_generation),
                "local_request_performance": self._performance_summary(),
                "model_transport_circuit": self._transport_breaker.snapshot().to_dict(),
            },
        )

    def probe(self) -> dict:
        if ollama_cloud_model_name(self.model):
            self._cloud_model_detected = True
            self._probe_state = "probed_fail"
            self._last_probe_error = "ollama_cloud_model_not_authorized"
            payload = self.describe()
            payload["probe_ok"] = False
            return payload
        if not self.model:
            self._endpoint_reachable = None
            self._probe_state = "not_configured"
            self._last_probe_error = "local_model_name_missing"
            return self.describe()
        try:
            req = Request(f"{self.api_base}/api/tags", method="GET")
            with urlopen(req, timeout=min(self.timeout_seconds, 8.0)) as response:
                data = json.loads(response.read().decode("utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("models"), list):
                raise OllamaResponseContractError("ollama_tags_response_invalid")
            models = data["models"]
            blocked = {
                ollama_model_identity(str(item.get(field)))
                for item in models if isinstance(item, dict) and ollama_remote_model_entry(item)
                for field in ("name", "model") if item.get(field)
            }
            if ollama_model_identity(self.model) in blocked:
                self._cloud_model_detected = True
                self._endpoint_reachable = True
                self._probe_state = "probed_fail"
                self._last_probe_error = "ollama_cloud_model_not_authorized"
                payload = self.describe()
                payload["probe_ok"] = False
                payload["configured_model_installed"] = False
                return payload
            names = sorted({
                str(item.get("name") or item.get("model") or "").strip()
                for item in (models if isinstance(models, list) else [])
                if isinstance(item, dict) and not ollama_remote_model_entry(item)
            } - {""})
            installed = self.model in names or (":" not in self.model and f"{self.model}:latest" in names)
            self._endpoint_reachable = True
            self._probe_state = "probed_ok" if installed else "model_missing"
            self._last_probe_error = None if installed else "configured_model_not_installed"
            payload = self.describe()
            payload.update({
                "probe_ok": installed,
                "configured_model_installed": installed,
                "installed_models": names,
                "probe_endpoint": "/api/tags",
            })
            return payload
        except HTTPError as exc:
            # An HTTP response proves transport reachability, not Ollama readiness.
            self._endpoint_reachable = True
            self._probe_state = "probed_fail"
            self._last_probe_error = f"http_error_{exc.code}"
        except (URLError, TimeoutError, OSError, IncompleteRead, ValueError) as exc:
            invalid_response = isinstance(exc, (OllamaResponseContractError, json.JSONDecodeError, UnicodeError, IncompleteRead))
            self._endpoint_reachable = True if invalid_response else False
            self._probe_state = "probed_fail"
            self._last_probe_error = (
                str(exc) if isinstance(exc, OllamaResponseContractError)
                else "ollama_tags_response_invalid" if invalid_response
                else "local_provider_unavailable"
            )
        payload = self.describe()
        payload.update({
            "probe_ok": False,
            "configured_model_installed": False,
            "installed_models": [],
            "probe_endpoint": "/api/tags",
        })
        return payload

    def _system_text(self, request: ModelAdapterRequest, *, strict_retry: bool = False, model_context: dict[str, Any] | None = None) -> str:
        text = (
            "Jesteś wyłącznie językową warstwą wykonawczą Jaźni Łatki. "
            "Pisz naturalnie po polsku. Zacznij od konkretnej odpowiedzi, bez opisu procesu jej tworzenia. "
            "Nie wymyślaj pamięci ani faktów poza przekazanym kontekstem. "
            "Nie wspominaj o ChatGPT ani o zewnętrznym hoście, chyba że użytkownik pyta o nie wprost. "
            "Odpowiedz bezpośrednio na ostatnią wiadomość użytkownika i uwzględnij wcześniejsze role user/assistant. "
            "Jeśli pytanie dotyczy wcześniejszych słów użytkownika, bazuj wyłącznie na wcześniejszych wiadomościach role=user; "
            "operational_thought_frame.selected_goal i nlg_plan są wewnętrznymi instrukcjami, nie wypowiedziami użytkownika. "
            "Nie twierdź, że pamiętasz poprzednią wiadomość, jeżeli nie została przekazana jako zaakceptowany rekord bieżącej sesji. "
            "Przy braku zaakceptowanego rekordu powiedz jasno o braku źródła; nie wymyślaj jego treści. "
            "Nie zgaduj imienia użytkownika ani innych prywatnych faktów. "
            "Przy niepewnych faktach ogólnych zaznacz niepewność, nie wymyślaj źródeł. "
            "Gdy kontekst zawiera verified_self_state_draft, użyj zweryfikowanego body jako podstawy wypowiedzi, "
            "zachowaj operational_state i truth_boundary, nie dopowiadaj prywatnych faktów. "
            "Nie kończ generycznym pytaniem w rodzaju „W czym mogę pomóc?”, jeśli użytkownik już podał temat. "
            f"Bieżący backend językowy: provider=ollama, adapter={self.name}, model={self.model}, endpoint={self.api_base}. "
            "Gdy użytkownik pyta o dostępny model lub adapter, podaj dokładnie te fakty."
        )
        if strict_retry:
            text += " POPRZEDNI KANDYDAT MIAŁ ZŁY JĘZYK. Odpowiedz wyłącznie po polsku i bez metakomentarza."
        return text + "\n\nKONTEKST_JAZNI_JSON:\n" + json.dumps(model_context if model_context is not None else request.system_context or {}, ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def _timed_out(exc: BaseException) -> bool:
        reason = getattr(exc, "reason", None)
        return bool(
            isinstance(exc, TimeoutError)
            or isinstance(reason, TimeoutError)
            or "timed out" in str(exc).casefold()
            or "timeout" in str(exc).casefold()
        )

    def _chat_once(
        self,
        request: ModelAdapterRequest,
        *,
        strict_retry: bool,
    ) -> tuple[str, dict[str, Any], BaseException | None]:
        request_started = perf_counter()
        model_context, context_diagnostics = _compact_model_context(
            request.system_context or {},
            user_text=request.prompt,
        )
        context_compile_duration_ms = round(
            max(0.0, perf_counter() - request_started) * 1000.0,
            3,
        )
        dialogue_context = _as_dict(model_context.get("dialogue_context"))
        accepted_history = _as_dict(model_context.get("conversation_history"))
        history_turns = accepted_history.get("turns")
        system_context = dict(model_context)
        # Accepted conversation text must carry real chat roles, not be
        # serialized as higher-authority system instructions alongside goals.
        system_context.pop("dialogue_context", None)
        system_context.pop("conversation_history", None)
        system_text = self._system_text(
            request,
            strict_retry=strict_retry,
            model_context=system_context,
        )
        from latka_jazn.core.session_fact import project_statements
        simple_memory = bool(project_statements(request.prompt))
        if simple_memory:
            if system_context.get("detected_intent") in {"self_state_question", "reciprocal_self_state_question"}:
                system_text += ("\nNa powitanie odpowiedz krótko o gotowości do rozmowy zgodnie "
                                "z self_state_runtime. Nie przypisuj sobie biologicznych odczuć.")
            system_text += ("\nOdpowiedz po polsku, krótko i bez komentarzy o tworzeniu odpowiedzi. "
                            "Zachowaj nazwę projektu, identyfikator, podany termin i przypisania osób do zadań. "
                            "Jeśli użytkownik pyta o opinię, odpowiedz na to pytanie osobnym zdaniem. "
                            "Nie obiecuj zapisu. Pomiń techniczne zastrzeżenia o pamięci, chyba że o nie zapytano.")
        messages = [{"role": "system", "content": system_text}]
        history_turn_count = 0
        if isinstance(history_turns, list):
            for raw_turn in history_turns:
                if not isinstance(raw_turn, dict):
                    continue
                previous_user = str(raw_turn.get("user_text") or "").strip()
                previous_assistant = str(raw_turn.get("assistant_text") or "").strip()
                if not previous_user:
                    continue
                messages.append({"role": "user", "content": previous_user})
                if previous_assistant:
                    messages.append({"role": "assistant", "content": previous_assistant})
                history_turn_count += 1
        # A legacy dialogue_context pair may contain a rejected turn.
        # The only allowed history roles come from accepted durable records.
        messages.append({"role": "user", "content": request.prompt})
        try:
            num_ctx = max(4096, int(os.environ.get("JAZN_OLLAMA_NUM_CTX", "8192")))
        except (TypeError, ValueError):
            num_ctx = 8192
        try:
            user_prompt_max_chars = max(
                1_000,
                int(os.environ.get(
                    "JAZN_LOCAL_MODEL_USER_PROMPT_MAX_CHARS",
                    LOCAL_MODEL_USER_PROMPT_MAX_CHARS_DEFAULT,
                )),
            )
        except (TypeError, ValueError):
            user_prompt_max_chars = LOCAL_MODEL_USER_PROMPT_MAX_CHARS_DEFAULT
        try:
            request_max_bytes = max(
                16_384,
                int(os.environ.get(
                    "JAZN_LOCAL_MODEL_REQUEST_MAX_BYTES",
                    LOCAL_MODEL_REQUEST_MAX_BYTES_DEFAULT,
                )),
            )
        except (TypeError, ValueError):
            request_max_bytes = LOCAL_MODEL_REQUEST_MAX_BYTES_DEFAULT
        payload = {
            "model": self.model,
            "stream": False,
            "keep_alive": "5m",
            "messages": messages,
            "options": {"num_predict": self.max_output_tokens, "num_ctx": num_ctx},
        }
        from latka_jazn.ollama_policy import direct_options
        direct = direct_options(self.model)
        payload.update(direct)
        if direct:
            payload["keep_alive"] = "10m"
        if direct and (simple_memory or (request.system_context or {}).get("detected_intent") == "identity_boundary_question"):
            payload["options"]["num_predict"] = min(self.max_output_tokens, 384 if simple_memory and "?" in request.prompt else 192)
            payload["options"].update(repeat_penalty=1.12, repeat_last_n=128)
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        estimated_prompt_tokens = int(math.ceil(sum(
            len(str(message.get("content") or ""))
            for message in messages
        ) / 4.0))
        available_prompt_tokens = max(512, num_ctx - int(payload["options"]["num_predict"]) - 512)
        metadata: dict[str, Any] = {
            "requested_model": self.model,
            "strict_retry": strict_retry,
            "timeout_seconds": self.timeout_seconds,
            "system_prompt_chars": len(system_text),
            "user_prompt_chars": len(request.prompt),
            "message_count": len(messages),
            "accepted_history_turns_sent": history_turn_count,
            "history_source": "accepted_conversation_projection" if history_turn_count else "no_verified_history",
            "ollama_num_ctx": num_ctx,
            "num_predict": payload["options"]["num_predict"],
            "thinking_disabled": payload.get("think") is False,
            "request_bytes": len(encoded),
            "request_max_bytes": request_max_bytes,
            "estimated_prompt_tokens": estimated_prompt_tokens,
            "available_prompt_tokens": available_prompt_tokens,
            "user_prompt_max_chars": user_prompt_max_chars,
            "context_compile_duration_ms": context_compile_duration_ms,
            **context_diagnostics,
        }
        budget_error_code = None
        if context_diagnostics.get("ok") is not True:
            budget_error_code = str(
                context_diagnostics.get("error_code")
                or "local_context_compilation_rejected"
            )
        elif len(request.prompt) > user_prompt_max_chars:
            budget_error_code = "local_model_user_prompt_budget_exceeded"
        elif len(encoded) > request_max_bytes:
            budget_error_code = "local_model_request_byte_budget_exceeded"
        elif estimated_prompt_tokens > available_prompt_tokens:
            budget_error_code = "local_model_prompt_token_budget_exceeded"
        if budget_error_code is not None:
            error = ValueError(budget_error_code)
            metadata.update({
                "status": "context_rejected",
                "request_dispatched": False,
                "error_code": budget_error_code,
                "error_type": type(error).__name__,
                "error": budget_error_code,
                "timed_out": False,
                "fallback_required": True,
                "wall_clock_duration_ms": round(
                    max(0.0, perf_counter() - request_started) * 1000.0,
                    3,
                ),
            })
            self._record_performance_sample(metadata)
            return "", metadata, error
        req = OllamaInferenceRequest(
            f"{self.api_base}/api/chat",
            data=encoded,
            headers={"Content-Type": "application/json"},
            model=self.model, metadata_url=f"{self.api_base}/api/tags",
        )
        transport_started = perf_counter()
        try:
            self._transport_breaker.acquire()
        except CircuitOpenError as exc:
            metadata.update({
                "status": "model_circuit_open",
                "error_code": "model_circuit_open",
                "error_type": type(exc).__name__,
                "timed_out": False,
                "request_dispatched": False,
                "wall_clock_duration_ms": round(max(0.0, perf_counter() - request_started) * 1000.0, 3),
                "model_transport_circuit": self._transport_breaker.snapshot().to_dict(),
            })
            return "", metadata, exc
        try:
            metadata["request_dispatched"] = True
            with urlopen(req, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
            if not isinstance(data, dict):
                raise OllamaResponseContractError("ollama_chat_response_not_object")
            if "error" in data:
                raise OllamaResponseContractError("ollama_chat_provider_error")
            if data.get("done") is not True:
                raise OllamaResponseContractError("ollama_chat_response_not_complete")
            message = data.get("message")
            if not isinstance(message, dict):
                raise OllamaResponseContractError("ollama_chat_message_invalid")
            if message.get("role", "assistant") != "assistant":
                raise OllamaResponseContractError("ollama_chat_role_invalid")
            content = message.get("content")
            if not isinstance(content, str):
                raise OllamaResponseContractError("ollama_chat_content_invalid")
            text = content.strip()
            model_name = data.get("model")
            observed_model = model_name.strip() if isinstance(model_name, str) else ""
            metadata.update(
                {
                    "status": "completed",
                    "actual_model": observed_model or self.model,
                    # Do not claim a configured fallback was observed in /api/chat.
                    "actual_model_source": (
                        "provider_response"
                        if observed_model
                        else "configured_fallback"
                    ),
                    "done": data.get("done"),
                    "done_reason": data.get("done_reason"),
                    "total_duration": data.get("total_duration"),
                    "load_duration": data.get("load_duration"),
                    "prompt_eval_duration": data.get("prompt_eval_duration"),
                    "eval_duration": data.get("eval_duration"),
                    "prompt_eval_count": data.get("prompt_eval_count"),
                    "eval_count": data.get("eval_count"),
                    "timed_out": False,
                }
            )
            self._transport_breaker.record_success()
            if data.get("done_reason") == "length":
                # A complete HTTP frame is not proof of a complete answer.
                code = "model_output_limit_reached"
                metadata.update({
                    "status": "output_limit_reached",
                    "error_code": code,
                    "error_type": "OllamaOutputLimitError",
                })
                return "", metadata, OllamaOutputLimitError(code)
            return text, metadata, None
        except OllamaModelAuthorizationError as exc:
            code = str(exc)
            if code == "ollama_model_metadata_unavailable":
                self._transport_breaker.record_failure(code)
            else:
                self._transport_breaker.record_non_transient_response()
            metadata.update({
                "status": code, "error_code": code, "error_type": type(exc).__name__,
                "error": code, "timed_out": False, "request_dispatched": False,
            })
            return "", metadata, exc
        except HTTPError as exc:
            if exc.code in {408, 429} or 500 <= exc.code <= 599:
                self._transport_breaker.record_failure(f"http_error_{exc.code}")
            else:
                self._transport_breaker.record_non_transient_response()
            metadata.update(
                {
                    "status": f"http_error_{exc.code}",
                    "error_code": f"http_error_{exc.code}",
                    "error_type": type(exc).__name__,
                    "error": f"http_error_{exc.code}",
                    "timed_out": False,
                }
            )
            return "", metadata, exc
        except (URLError, TimeoutError, OSError, IncompleteRead, ValueError) as exc:
            timed_out = self._timed_out(exc)
            invalid_response = isinstance(exc, (OllamaResponseContractError, json.JSONDecodeError, UnicodeError, IncompleteRead))
            error_code = (
                str(exc) if isinstance(exc, OllamaResponseContractError) else
                "ollama_chat_response_truncated" if isinstance(exc, IncompleteRead) else
                "ollama_chat_json_invalid" if invalid_response else
                "model_request_timeout" if timed_out else
                "local_provider_unavailable"
            )
            # Persist no exception message, prompt or endpoint credentials.
            self._transport_breaker.record_failure(error_code)
            metadata.update(
                {
                    "status": (
                        "invalid_provider_response"
                        if invalid_response
                        else "timeout" if timed_out else "local_provider_unavailable"
                    ),
                    "error_code": error_code,
                    "error_type": type(exc).__name__,
                    "error": error_code,
                    "timed_out": timed_out,
                }
            )
            return "", metadata, exc
        finally:
            metadata["model_transport_circuit"] = self._transport_breaker.snapshot().to_dict()
            metadata["request_transport_duration_ms"] = round(
                max(0.0, perf_counter() - transport_started) * 1000.0,
                3,
            )
            metadata["wall_clock_duration_ms"] = round(
                max(0.0, perf_counter() - request_started) * 1000.0,
                3,
            )
            from latka_jazn.core.local_observations import model_sample
            model_sample(metadata)
            self._record_performance_sample(metadata)

    def _failure_response(
        self,
        *,
        error: BaseException,
        attempts: list[dict[str, Any]],
    ) -> ModelAdapterResponse:
        last = attempts[-1] if attempts else {}
        context_rejected = str(last.get("status") or "") == "context_rejected"
        if context_rejected:
            status = "context_rejected"
            self._last_probe_error = str(
                last.get("error_code") or "local_context_compilation_rejected"
            )
        elif isinstance(error, HTTPError):
            status = f"http_error_{error.code}"
            self._last_probe_error = status
        else:
            status = str(last.get("status") or "local_provider_unavailable")
            self._last_probe_error = str(
                last.get("error_code") or "local_provider_unavailable"
            )
        if isinstance(error, OllamaOutputLimitError):
            self._endpoint_reachable = True
            self._probe_state = "probed_ok"
        elif isinstance(error, OllamaModelAuthorizationError):
            self._endpoint_reachable = None if status == "ollama_model_metadata_unavailable" else True
            self._probe_state = "probed_fail"
        elif not context_rejected and not isinstance(error, CircuitOpenError):
            # The request received HTTP or response bytes; only connection/timeout
            # failures imply that the configured endpoint was unreachable.
            if isinstance(error, HTTPError) or status == "invalid_provider_response":
                self._endpoint_reachable = True
            else:
                self._endpoint_reachable = False
            self._probe_state = "probed_fail"
        self._last_generation_succeeded = False
        self._last_generation = {
            "status": status,
            "error_type": type(error).__name__,
            "done_reason": last.get("done_reason"),
            "attempt_count": len(attempts),
            "timed_out": bool(last.get("timed_out")),
            "wall_clock_duration_ms": last.get("wall_clock_duration_ms"),
        }
        return ModelAdapterResponse(
            text="",
            provider="ollama",
            model=self.model,
            status=status,
            adapter_id=self.name,
            endpoint_used=(
                None if context_rejected and not any(
                    attempt.get("request_dispatched") is True for attempt in attempts
                ) else "/api/chat"
            ),
            status_snapshot=self._status_snapshot(),
            transport={
                "attempts": attempts,
                "retry_count": max(0, len(attempts) - 1),
                "error_type": type(error).__name__,
                "error_code": last.get("error_code"),
            },
        )

    def generate(self, request: ModelAdapterRequest) -> ModelAdapterResponse:
        if self._cloud_model_detected or ollama_cloud_model_name(self.model):
            self._last_generation_succeeded = False
            self._last_probe_error = "ollama_cloud_model_not_authorized"
            return ModelAdapterResponse(text="", provider="ollama", model=self.model,
                                        status=self._last_probe_error, adapter_id=self.name)
        if not self.model:
            return ModelAdapterResponse(
                text="",
                provider="ollama",
                model="not_configured",
                status="not_configured",
                adapter_id=self.name,
            )
        allow_non_polish = bool(
            request.metadata.get("allow_non_polish")
        ) or user_explicitly_requested_non_polish(request.prompt)
        attempts: list[dict[str, Any]] = []

        text, metadata, error = self._chat_once(
            request,
            strict_retry=False,
        )
        attempts.append(metadata)
        if error is not None:
            return self._failure_response(error=error, attempts=attempts)

        assessment = assess_response_language(text)
        metadata["language_guard"] = assessment.to_dict()
        if text and not allow_non_polish and not assessment.accepted_for_polish:
            text, metadata, error = self._chat_once(
                request,
                strict_retry=True,
            )
            attempts.append(metadata)
            if error is not None:
                return self._failure_response(error=error, attempts=attempts)
            assessment = assess_response_language(text)
            metadata["language_guard"] = assessment.to_dict()

        actual_model = str(
            (attempts[-1] if attempts else {}).get("actual_model")
            or self.model
        )
        accepted = bool(text) and (
            allow_non_polish or assessment.accepted_for_polish
        )
        self._last_generation = {
            "status": (
                "completed"
                if accepted
                else ("language_mismatch" if text else "empty_output")
            ),
            "actual_model": actual_model,
            "attempt_count": len(attempts),
            "done_reason": (
                attempts[-1] if attempts else {}
            ).get("done_reason"),
            "language": assessment.language,
            "wall_clock_duration_ms": sum(
                float(item.get("wall_clock_duration_ms") or 0.0)
                for item in attempts
            ),
        }
        if accepted:
            self._endpoint_reachable = True
            self._probe_state = "probed_ok"
            self._last_generation_succeeded = True
            self._last_probe_error = None
        else:
            self._last_generation_succeeded = False
            self._last_probe_error = (
                "response_language_mismatch"
                if text
                else "empty_output"
            )
        return ModelAdapterResponse(
            text=text if accepted else "",
            provider="ollama",
            model=actual_model,
            status=(
                "completed"
                if accepted
                else ("language_mismatch" if text else "empty_output")
            ),
            adapter_id=self.name,
            endpoint_used="/api/chat",
            status_snapshot=self._status_snapshot(),
            transport={
                "attempts": attempts,
                "retry_count": max(0, len(attempts) - 1),
                "language_guard_enforced": not allow_non_polish,
            },
        )

    def _status_snapshot(self) -> AdapterStatusSnapshot:
        configured = bool(self.model)
        return AdapterStatusSnapshot(
            adapter_id=self.name,
            provider="ollama",
            configured=configured,
            endpoint_reachable=self._endpoint_reachable,
            probe_state=self._probe_state if configured else "not_configured",
            last_probe_error=self._last_probe_error,
            can_attempt_model_guided_speech=configured,
            can_generate_model_guided_speech=bool(configured and self._last_generation_succeeded),
            capabilities={
                "last_generation": dict(self._last_generation),
                "local_request_performance": self._performance_summary(),
            },
        )
