from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import ipaddress
import json
from pathlib import Path
from typing import Any, Mapping
from urllib import error, parse, request

from latka_jazn.bridge.auth_policy import AuthPolicy, SlidingWindowRateLimiter
from latka_jazn.core.admission_owner_context import (
    ADMISSION_OWNER_HEADER, current_admission_owner, is_admission_owner_endpoint,
)
from latka_jazn.core.chatgpt_host_pending_store import issue_continuation_token
from latka_jazn.core.runtime_daemon import (
    DAEMON_AUTH_HEADER,
    _DenyDaemonRedirect,
    normalize_daemon_request_id,
    read_daemon_auth_token,
    validate_expected_daemon_instance,
)
from latka_jazn.core.runtime_root import find_runtime_root, workspace_runtime_path
from latka_jazn.runtime.capability_matrix import build_capability_matrix
from latka_jazn.runtime.operation_registry import (
    OperationConflictError,
    OperationRegistry,
)
from latka_jazn.runtime.resilience import (
    CircuitBreaker,
    CircuitOpenError,
    RetryBudget,
    RetryPolicy,
    TransportSupervisor,
)
from latka_jazn.version import PACKAGE_VERSION_FULL, schema_version

SCHEMA_VERSION = schema_version("secure_host_runtime_gateway")


class GatewayError(RuntimeError):
    pass


@dataclass(slots=True)
class GatewayConfig:
    daemon_url: str = "http://127.0.0.1:8787"
    timeout_seconds: float = 15.0
    max_request_bytes: int = 2 * 1024 * 1024
    runtime_root: Path | None = None
    daemon_token: str | None = None
    allowed_tools: tuple[str, ...] = (
        "jazn_generate_visible_reply",
        "jazn_resume_visible_reply",
        "jazn_status",
        "jazn_finalize_reply",
        "jazn_audit_lookup",
    )
    public_ingress_enabled: bool = False
    transport_retry_attempts: int = 2
    transport_retry_budget_per_minute: int = 30
    transport_circuit_failure_threshold: int = 3
    transport_circuit_recovery_seconds: float = 2.0
    schema_version: str = SCHEMA_VERSION

    def validate(self) -> None:
        if self.public_ingress_enabled:
            raise GatewayError("public_ingress_forbidden_by_default")
        host = self.daemon_url.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0]
        try:
            address = ipaddress.ip_address(host)
        except ValueError as exc:
            if host not in {"localhost"}:
                raise GatewayError("daemon_host_must_be_loopback") from exc
        else:
            if not address.is_loopback:
                raise GatewayError("daemon_host_must_be_loopback")
        if self.runtime_root is not None:
            self.runtime_root = Path(self.runtime_root).expanduser().resolve()
        if self.timeout_seconds <= 0:
            raise GatewayError("timeout_seconds_must_be_positive")
        if self.transport_retry_attempts < 1:
            raise GatewayError("transport_retry_attempts_must_be_positive")
        if self.transport_retry_budget_per_minute < 0:
            raise GatewayError("transport_retry_budget_must_be_non_negative")
        if self.transport_circuit_failure_threshold < 1:
            raise GatewayError("transport_circuit_failure_threshold_must_be_positive")
        if self.transport_circuit_recovery_seconds <= 0:
            raise GatewayError("transport_circuit_recovery_seconds_must_be_positive")


def _poll_runtime_presentation(
    request_id: str,
    *,
    transport_error: str | None = None,
    submit_outcome_authoritative: bool | None = None,
) -> dict[str, Any]:
    presentation: dict[str, Any] = {
        "type": "chatgpt_host_presentation",
        "action": "poll_runtime",
        "phase": "runtime_result_pending",
        "status": "runtime_result_pending",
        "daemon_request_id": request_id,
        "request_id": request_id,
        "poll_command": "jazn_resume_visible_reply",
        "resume_tool": "jazn_resume_visible_reply",
        "host_must_poll_runtime": True,
        "host_must_generate_visible_reply": False,
        "host_reply_finalization_required": False,
        "must_not_resubmit_user_message": True,
        "must_not_claim_runtime_voice": True,
        "must_not_claim_latka_voice": True,
        "submit_outcome_authoritative": submit_outcome_authoritative,
        "safe_recovery": "poll_same_request_id_never_replay_user_message",
        "truth_boundary": (
            "The daemon request id was allocated before the side-effect boundary. "
            "Transport ambiguity must resume/poll this exact request and must never create a second user turn."
        ),
    }
    if transport_error:
        presentation["transport_error"] = transport_error
    return presentation


def _normalize_chat_transport_response(
    value: dict[str, Any],
    *,
    request_id: str,
) -> dict[str, Any]:
    """Normalize daemon transport envelopes without inventing a runtime result."""

    result = dict(value)
    result.setdefault("request_id", request_id)
    nested = result.get("chatgpt_host_presentation")
    if isinstance(nested, dict) and nested.get("action"):
        return result
    if result.get("action"):
        return result

    nested_result = result.get("result")
    if isinstance(nested_result, dict):
        nested_presentation = nested_result.get("chatgpt_host_presentation")
        if (
            isinstance(nested_presentation, dict)
            and nested_presentation.get("action")
        ) or nested_result.get("action"):
            unwrapped = dict(nested_result)
            unwrapped.setdefault("request_id", request_id)
            unwrapped.setdefault("daemon_job", result)
            return unwrapped

    accepted = result.get("accepted")
    job_status = str(result.get("job_status") or result.get("status") or "").strip()
    pending = bool(
        accepted is not False
        and result.get("phase_result_ready") is not True
        and (
            result.get("done") is False
            or job_status in {
                "queued",
                "running",
                "awaiting_host_finalization",
                "waiting_for_host_finalization",
            }
        )
    )
    if pending:
        result["chatgpt_host_presentation"] = _poll_runtime_presentation(
            request_id,
            submit_outcome_authoritative=True if accepted is True else None,
        )
    return result


def _presentation_action(value: dict[str, Any]) -> str:
    presentation = value.get("chatgpt_host_presentation")
    if isinstance(presentation, dict):
        action = str(presentation.get("action") or "").strip()
        if action:
            return action
    action = str(value.get("action") or "").strip()
    if action:
        return action
    nested = value.get("result")
    if isinstance(nested, dict):
        return _presentation_action(nested)
    return ""


def _operation_state(value: dict[str, Any]) -> tuple[str, str]:
    action = _presentation_action(value)
    status = str(value.get("job_status") or value.get("status") or "").strip().lower()
    if action == "display_exact":
        return "completed", action
    if action == "generate_then_finalize" or status in {
        "awaiting_host_finalization",
        "waiting_for_host_finalization",
    }:
        return "awaiting_host_finalization", action or status
    if action == "poll_runtime" or status in {"queued", "running"}:
        return "working", action or status
    if action == "host_diagnostic" or value.get("accepted") is False or status in {"failed", "cancelled"}:
        return "failed", action or status or "host_diagnostic"
    if value.get("done") is True:
        return "completed", status or "done"
    return "working", action or status or "unknown_pending"


class SecureHostRuntimeGateway:
    def __init__(
        self,
        config: GatewayConfig | None = None,
        *,
        auth_policy: AuthPolicy | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self.config = config or GatewayConfig()
        self.config.validate()
        self.auth_policy = auth_policy or AuthPolicy()
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter()
        self.runtime_root = self.config.runtime_root or find_runtime_root(Path(__file__))
        workspace = workspace_runtime_path(self.runtime_root)
        breaker = CircuitBreaker(
            "daemon_loopback",
            failure_threshold=self.config.transport_circuit_failure_threshold,
            recovery_timeout_seconds=self.config.transport_circuit_recovery_seconds,
            state_path=workspace / "resilience" / "daemon_loopback_circuit.json",
        )
        self.transport_supervisor = TransportSupervisor(
            breaker=breaker,
            retry_budget=RetryBudget(
                allowed_retries=self.config.transport_retry_budget_per_minute,
                window_seconds=60.0,
            ),
            retry_policy=RetryPolicy(
                max_attempts=self.config.transport_retry_attempts,
                base_delay_seconds=0.05,
                max_delay_seconds=0.5,
                jitter_fraction=0.25,
            ),
            transient_error=lambda exc: (
                isinstance(exc, GatewayError)
                and str(exc).startswith("daemon_unavailable:")
            ),
        )
        self.operations = OperationRegistry(self.runtime_root)

    def authorize(self, *, tool_name: str, token: str | None, subject: str) -> None:
        if tool_name not in self.config.allowed_tools:
            raise GatewayError("tool_not_allowlisted")
        if not self.rate_limiter.allow(subject):
            raise GatewayError("rate_limit_exceeded")
        decision = self.auth_policy.authorize(token, subject=subject)
        if not decision.allowed:
            raise GatewayError(decision.reason)

    def _daemon_token(self) -> str:
        explicit = str(self.config.daemon_token or "").strip()
        if explicit:
            return explicit
        token = read_daemon_auth_token(self.runtime_root)
        if not token:
            raise GatewayError("daemon_auth_token_unavailable")
        return token

    def _http_json_once(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if body is not None and len(body) > self.config.max_request_bytes:
            raise GatewayError("request_too_large")
        headers = {
            "Content-Type": "application/json",
            DAEMON_AUTH_HEADER: self._daemon_token(),
        }
        url = self.config.daemon_url.rstrip("/") + path
        target = parse.urlsplit(url)
        owner = current_admission_owner()
        open_url = request.urlopen
        # Pinning is meaningful only on the exact loopback endpoint. Never
        # forward a chat POST or a result probe through a redirect/proxy.
        pinned_chat_transport = target.path in {"/chat", "/chat-result", "/ready"}
        if pinned_chat_transport:
            if (target.scheme != "http" or target.hostname not in {"127.0.0.1", "::1", "localhost"}
                    or target.username is not None or target.password is not None):
                raise GatewayError("daemon_chat_endpoint_invalid")
            open_url = request.build_opener(request.ProxyHandler({}), _DenyDaemonRedirect()).open
        if owner is not None and is_admission_owner_endpoint(target.path):
            if (target.scheme != "http" or target.hostname not in {"127.0.0.1", "::1", "localhost"}
                    or target.username is not None or target.password is not None):
                raise GatewayError("admission_owner_requires_trusted_loopback")
            headers[ADMISSION_OWNER_HEADER] = owner
            open_url = request.build_opener(request.ProxyHandler({}), _DenyDaemonRedirect()).open
        req = request.Request(url, data=body, method=method, headers=headers)
        try:
            with open_url(req, timeout=self.config.timeout_seconds) as response:
                data = response.read(self.config.max_request_bytes + 1)
        except error.HTTPError as exc:
            try:
                detail_bytes = exc.read(self.config.max_request_bytes + 1)
                detail = json.loads(detail_bytes.decode("utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                detail = {}
            code = str(detail.get("error_code") or detail.get("reason") or f"http_{exc.code}")
            raise GatewayError(f"daemon_rejected:{code}") from exc
        except (error.URLError, TimeoutError, OSError) as exc:
            raise GatewayError(f"daemon_unavailable:{type(exc).__name__}") from exc
        if len(data) > self.config.max_request_bytes:
            raise GatewayError("response_too_large")
        try:
            value = json.loads(data.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise GatewayError("daemon_response_invalid_json") from exc
        if not isinstance(value, dict):
            raise GatewayError("daemon_response_not_object")
        return value

    def _http_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        retry_safe: bool | None = None,
    ) -> dict[str, Any]:
        safe = method.upper() == "GET" if retry_safe is None else bool(retry_safe)
        try:
            return self.transport_supervisor.execute(
                lambda: self._http_json_once(method, path, payload),
                retry_safe=safe,
            )
        except CircuitOpenError as exc:
            raise GatewayError(f"daemon_unavailable:{type(exc).__name__}:{exc}") from exc

    def status(self) -> dict[str, Any]:
        try:
            daemon = self._http_json("GET", "/status", retry_safe=True)
            reachable = True
            error_text = None
        except GatewayError as exc:
            daemon = {}
            reachable = False
            error_text = str(exc)
        base = {
            "schema_version": SCHEMA_VERSION,
            "gateway_ok": reachable,
            "daemon_reachable": reachable,
            "daemon": daemon,
            "error": error_text,
            "daemon_auth_configured": bool(read_daemon_auth_token(self.runtime_root) or self.config.daemon_token),
            "public_ingress_enabled": False,
            "transport": "loopback_only_authenticated",
            "runtime_root": str(self.runtime_root),
            "transport_resilience": asdict(self.transport_supervisor.snapshot()),
        }
        try:
            base["capability_matrix"] = build_capability_matrix(
                self.runtime_root,
                gateway_status=base,
                mcp_tasks_supported=True,
            )
        except Exception as exc:
            base["capability_matrix"] = {
                "conversation_ready": False,
                "error": f"capability_matrix_probe_failed:{type(exc).__name__}:{exc}",
            }
        return base

    def _verified_submission_instance(self) -> str:
        """Obtain fresh canonical identity and readiness before a new POST."""
        from latka_jazn.config import JaznConfig
        from latka_jazn.core.daemon_autostart import status_allows_runtime_turn
        from latka_jazn.core.runtime_daemon import status_daemon

        try:
            endpoint = parse.urlsplit(self.config.daemon_url)
            host, port = endpoint.hostname, endpoint.port
            if (endpoint.scheme != "http" or host not in {"127.0.0.1", "localhost", "::1"}
                    or port is None or not 1 <= port <= 65535 or endpoint.username is not None
                    or endpoint.password is not None or endpoint.path not in {"", "/"}
                    or endpoint.query or endpoint.fragment):
                raise GatewayError("daemon_chat_endpoint_invalid")
            status = status_daemon(JaznConfig(root=self.runtime_root), host=host, port=port)
            instance = validate_expected_daemon_instance(status.get("daemon_instance_id"))
            root = status.get("active_root")
            ping = status.get("ping")
            if not (
                status_allows_runtime_turn(status)
                and status.get("endpoint_identity_matches") is True
                and status.get("endpoint_instance_matches") is True
                and status.get("heartbeat_fresh") is True
                and status.get("package_integrity_verified") is True
                and status.get("source_provenance_verified") is True
                and status.get("runtime_version") == PACKAGE_VERSION_FULL
                and isinstance(root, str) and root
                and Path(root).resolve() == self.runtime_root.resolve()
                and isinstance(ping, dict)
                and ping.get("runtime_version") == PACKAGE_VERSION_FULL
            ):
                raise GatewayError("daemon_submission_identity_unverified")
            ready = self._http_json("GET", "/ready", retry_safe=True)
            ready_root = ready.get("active_root")
            if not (
                ready.get("daemon_instance_id") == instance
                and ready.get("runtime_version") == PACKAGE_VERSION_FULL
                and ready.get("readiness_ok") is True
                and ready.get("liveness_ok") is True
                and ready.get("heartbeat_fresh") is True
                and ready.get("runtime_write_ready") is True
                and isinstance(ready_root, str) and ready_root
                and Path(ready_root).resolve() == self.runtime_root.resolve()
            ):
                raise GatewayError("daemon_submission_readiness_unverified")
            return instance
        except GatewayError:
            raise
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise GatewayError("daemon_submission_identity_unverified") from exc

    @staticmethod
    def _require_job_binding(
        value: dict[str, Any], *, request_id: str, instance: str, error_code: str,
    ) -> None:
        # /chat may return a completed result with a daemon_job envelope;
        # /chat-result returns the envelope directly. Never invent absent IDs.
        nested = value.get("daemon_job")
        job = nested if isinstance(nested, dict) else value
        if not (
            job.get("accepted") is True
            and job.get("request_id") == request_id
            and job.get("daemon_instance_id") == instance
            and ("request_id" not in value or value.get("request_id") == request_id)
            and ("daemon_instance_id" not in value or value.get("daemon_instance_id") == instance)
        ):
            raise GatewayError(error_code)

    def _resume_existing_operation(self, request_id: str) -> dict[str, Any]:
        try:
            value = self.result(request_id)
        except GatewayError as exc:
            reason = str(exc)
            if not reason.startswith("daemon_unavailable:"):
                raise
            return {
                "ok": False,
                "accepted": None,
                "done": False,
                "error_code": "daemon_chat_resume_outcome_unknown",
                "request_id": request_id,
                "submit_outcome_authoritative": False,
                "safe_recovery": "poll_same_request_id_before_any_retry",
                "transport_error": reason,
                "chatgpt_host_presentation": _poll_runtime_presentation(
                    request_id,
                    transport_error=reason,
                    submit_outcome_authoritative=False,
                ),
            }
        return _normalize_chat_transport_response(value, request_id=request_id)

    def chat(
        self,
        message: str,
        *,
        session_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Submit one turn with durable identity and ambiguity-safe recovery.

        The operation record is persisted before the POST boundary.  Any later
        process restart or transport timeout resumes the same request id instead
        of replaying the user message.
        """

        try:
            daemon_request_id = normalize_daemon_request_id(request_id)
        except ValueError as exc:
            raise GatewayError(str(exc)) from exc
        payload: dict[str, Any] = {
            "message": str(message),
            "client": "secure_mcp_gateway",
            "request_id": daemon_request_id,
        }
        if session_id:
            payload["session_id"] = session_id

        identity_payload = {
            **payload,
            **({"admission_owner_sha256": owner} if (owner := current_admission_owner()) is not None else {}),
        }
        try:
            if self.operations.get(daemon_request_id) is not None:
                # A known request is never rebound to a freshly observed daemon.
                # Preserve the .40 payload/owner conflict check before polling.
                self.operations.claim(operation_id=daemon_request_id, operation_kind="chat_turn",
                                      payload=identity_payload)
                return self._resume_existing_operation(daemon_request_id)
            instance = self._verified_submission_instance()
            may_submit = self.operations.reserve_submission(
                operation_id=daemon_request_id,
                operation_kind="chat_turn",
                payload=identity_payload,
                relation={"session_id": str(session_id or ""), "daemon_instance_id": instance},
            )
        except OperationConflictError as exc:
            raise GatewayError(str(exc)) from exc

        if not may_submit:
            return self._resume_existing_operation(daemon_request_id)
        payload["expected_daemon_instance_id"] = instance

        # The registry has already persisted the exclusive submission boundary.
        # Never acquire a second right to POST after an ambiguous outcome.
        try:
            value = self._http_json("POST", "/chat", payload, retry_safe=False)
            self._require_job_binding(value, request_id=daemon_request_id, instance=instance,
                                      error_code="daemon_submit_authority_unverified")
        except GatewayError as exc:
            reason = str(exc)
            if not reason.startswith("daemon_unavailable:") and reason != "daemon_submit_authority_unverified":
                self.operations.transition(
                    daemon_request_id,
                    "failed",
                    last_error=reason,
                    result_status="submit_rejected",
                )
                raise
            self.operations.transition(
                daemon_request_id,
                "outcome_unknown",
                last_error=reason,
                result_status="submit_transport_ambiguous",
            )
            return {
                "ok": False,
                "accepted": None,
                "done": False,
                "error_code": ("daemon_submit_authority_unverified"
                               if reason == "daemon_submit_authority_unverified"
                               else "daemon_chat_submit_outcome_unknown"),
                "request_id": daemon_request_id,
                "submit_outcome_authoritative": False,
                "safe_recovery": "poll_same_request_id_before_any_retry",
                "transport_error": reason,
                "chatgpt_host_presentation": _poll_runtime_presentation(
                    daemon_request_id,
                    transport_error=reason,
                    submit_outcome_authoritative=False,
                ),
            }

        normalized = _normalize_chat_transport_response(value, request_id=daemon_request_id)
        state, result_status = _operation_state(normalized)
        self.operations.transition(
            daemon_request_id,
            state,
            result=normalized,
            result_status=result_status,
        )
        return normalized

    def result(self, request_id: str) -> dict[str, Any]:
        """Poll one existing daemon job without replaying the user turn."""

        normalized = str(request_id or "").strip()
        if not normalized:
            raise GatewayError("daemon_request_id_missing")
        if len(normalized) > 256:
            raise GatewayError("daemon_request_id_too_large")
        query = parse.urlencode({"request_id": normalized})
        value = self._http_json("GET", f"/chat-result?{query}", retry_safe=True)
        record = self.operations.get(normalized)
        if record is not None:
            instance = (record.relation or {}).get("daemon_instance_id")
            if instance is not None:
                self._require_job_binding(value, request_id=normalized, instance=instance,
                                          error_code="daemon_poll_authority_unverified")
            state, result_status = _operation_state(value)
            try:
                self.operations.transition(
                    normalized,
                    state,
                    result=value,
                    result_status=result_status,
                )
            except OperationConflictError:
                pass
        return value

    def submit_task_input(
        self,
        *,
        daemon_request_id: str,
        task_id: str,
        input_responses: Mapping[str, Any],
        request_state: str | None,
        lineage: Mapping[str, str],
        input_sha256: str,
    ) -> dict[str, Any]:
        """Submit one existing task input to the authenticated daemon.

        Never resubmit original user text and never retry POST after a
        potentially ambiguous transport failure. The daemon must return its
        *own durable* receipt; this adapter cannot create one.
        """
        request_id = str(daemon_request_id or "").strip()
        task = str(task_id or "").strip()
        digest = str(input_sha256 or "").strip().lower()
        if not request_id or not task or len(task) > 256:
            raise GatewayError("task_input_identity_invalid")
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise GatewayError("task_input_digest_invalid")
        from latka_jazn.mcp.task_input_delivery import TaskInputDelivery

        delivery = TaskInputDelivery.from_responses(input_responses)
        if delivery.digest != digest:
            raise GatewayError("task_input_digest_mismatch")
        payload = {
            "daemon_request_id": request_id,
            "task_id": task,
            "input_responses": dict(input_responses),
            "request_state": request_state,
            "lineage": dict(lineage),
            "input_sha256": digest,
        }
        return self._http_json("POST", "/task-input", payload, retry_safe=False)

    def issue_continuation(self, response: dict[str, Any]) -> dict[str, Any]:
        presentation = response.get("chatgpt_host_presentation")
        if not isinstance(presentation, dict):
            presentation = response
        bridge = presentation.get("chatgpt_host_bridge")
        if not isinstance(bridge, dict):
            bridge = response.get("chatgpt_host_bridge")
        if not isinstance(bridge, dict):
            raise GatewayError("host_bridge_contract_missing")
        if str(presentation.get("action") or "") != "generate_then_finalize":
            raise GatewayError("continuation_not_required")
        turn_id = str(bridge.get("turn_id") or presentation.get("turn_id") or "").strip()
        contract_hash = str(bridge.get("host_request_contract_hash") or "").strip().lower()
        if not turn_id or len(contract_hash) != 64:
            raise GatewayError("host_bridge_binding_invalid")
        try:
            return issue_continuation_token(
                self.runtime_root,
                turn_id=turn_id,
                request_contract_hash=contract_hash,
            )
        except Exception as exc:
            if isinstance(exc, GatewayError):
                raise
            raise GatewayError(f"continuation_issue_failed:{type(exc).__name__}:{exc}") from exc

    def note_host_finalization(
        self,
        pending: dict[str, Any],
        *,
        outcome: str,
        reason: str,
        terminal: bool = False,
    ) -> dict[str, Any]:
        binding_value = pending.get("binding")
        binding = binding_value if isinstance(binding_value, dict) else {}
        generation_value = pending.get("generation_context")
        generation = generation_value if isinstance(generation_value, dict) else {}
        request_id = str(
            binding.get("daemon_request_id")
            or generation.get("daemon_request_id")
            or ""
        ).strip()
        if not request_id:
            return {"ok": True, "not_applicable": True, "reason": "one_shot_without_daemon_job"}
        payload = {
            "request_id": request_id,
            "turn_id": str(binding.get("turn_id") or ""),
            "trace_id": str(binding.get("trace_id") or ""),
            "request_contract_hash": str(pending.get("request_contract_hash") or ""),
            "outcome": str(outcome),
            "reason": str(reason),
            "terminal": bool(terminal),
        }
        # A daemon job can issue several *different* finalization decisions:
        # e.g. regeneration_requested, then accepted after regeneration.  Each
        # immutable notification must have its own operation identity, while
        # repeating the exact same notification must reuse that identity.
        # Keep the original request_id in the relation and HTTP payload; it is
        # the stable turn identity, not the finalization event identity.
        payload_bytes = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        event_digest = hashlib.sha256(payload_bytes).hexdigest()
        operation_id = f"host-finalization:{request_id}:{event_digest}"
        try:
            record = self.operations.claim(
                operation_id=operation_id,
                operation_kind="host_finalization",
                payload=payload,
                relation={"daemon_request_id": request_id},
            )
        except OperationConflictError as exc:
            raise GatewayError(str(exc)) from exc
        if record.state == "completed":
            return {"ok": True, "replayed_operation": True, "request_id": request_id}
        if record.state == "registered":
            self.operations.transition(operation_id, "submitted", increment_attempt=True)
        try:
            value = self._http_json(
                "POST",
                "/chat-finalization",
                payload,
                retry_safe=False,
            )
        except GatewayError as exc:
            reason_text = str(exc)
            if reason_text.startswith("daemon_unavailable:"):
                self.operations.transition(
                    operation_id,
                    "outcome_unknown",
                    last_error=reason_text,
                    result_status="finalization_transport_ambiguous",
                )
            else:
                self.operations.transition(
                    operation_id,
                    "failed",
                    last_error=reason_text,
                    result_status="finalization_rejected",
                )
            raise
        self.operations.transition(
            operation_id,
            "completed",
            result=value,
            result_status="finalization_reported",
        )
        return value
