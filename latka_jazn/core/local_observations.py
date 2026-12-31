"""Process-local observations. Never persist prompts, facts, paths or model output."""
from __future__ import annotations

from pathlib import Path
from contextvars import ContextVar
from contextlib import contextmanager
from collections.abc import Iterator
from threading import Lock
from typing import Any, Callable, ParamSpec, TypeVar
from functools import wraps
from time import perf_counter
import math
import sys

_turn: ContextVar[dict[str, float] | None] = ContextVar("turn_measurements", default=None)


@contextmanager
def observe_turn(target: dict[str, float]) -> Iterator[None]:
    start = perf_counter()
    token = _turn.set(target)
    try:
        yield
    finally:
        _turn.reset(token)
        target["elapsed_ms"] = round((perf_counter() - start) * 1000, 2)


def merge_worker_metrics(data: object) -> None:
    target = _turn.get()
    if target is not None:
        target.update(safe_metrics(data))


# Fixed vocabulary only. Never copy free text from contracts into telemetry.
FALLBACK_CODES = ("other", "technical_fallback", "stale_route_mismatch",
                  "obligation_instead_of_answer", "contract_instead_of_answer",
                  "generic_no_source_instead_of_dialogue", "diagnostic_question_misread_as_correction",
                  "generic_status_instead_of_answer", "cannot_answer_directly", "rule_handler_response")


VALIDATION_CODES = (
    "other", "session_fact_source_mismatch", "compound_component_coverage_incomplete",
    "missing_required_components_for_intent", "generic_template_on_specific_request",
    "unverified_recall_claim", "ordinary_dialogue_meta_report_or_template",
    "self_state_question_missing_operational_state", "natural_self_state_exposes_diagnostic_axes",
    "generic_no_source_instead_of_dialogue", "identity_missing_components",
    "self_memory_recall_answered_as_update_summary", "self_state_answered_as_status",
)


def observe_candidate(reason: object, missing: int) -> None:
    target = _turn.get()
    if target is not None:
        target["candidate_reason"] = VALIDATION_CODES.index(reason) if isinstance(reason, str) and reason in VALIDATION_CODES else 0
        target["missing_components"] = missing


def observe_rejection(classification: str, validated: bool, requires_model: bool) -> None:
    target = _turn.get()
    if target is not None:
        target.update(fallback_code=FALLBACK_CODES.index(classification) if classification in FALLBACK_CODES else 0,
                      validation_passed=int(validated), requires_host_model=int(requires_model))


def safe_metrics(data: object) -> dict[str, float]:
    if not isinstance(data, dict):
        return {}
    allowed = ("elapsed_ms", "lookup_ms", "validation_ms", "model_attempts", "num_predict",
               "prompt_eval_count", "eval_count", "tokens_per_second", "thinking_disabled",
               "context_compile_duration_ms", "request_transport_duration_ms", "load_duration_ms",
               "prompt_eval_duration_ms", "eval_duration_ms", "model_total_ms", "committed", "read", "found",
               "fallback_code", "validation_passed", "requires_host_model", "candidate_reason", "missing_components")
    return {k: data[k] for k in allowed if type(data.get(k)) in (int, float)
            and 0 <= data[k] < 1e18}


_lock = Lock()
_counts: dict[Path, dict[str, int]] = {}
_latest: dict[str, float] = {}
_timings: dict[str, float] = {}
_P = ParamSpec("_P")
_R = TypeVar("_R")


def timed_step(key: str) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    def decorate(fn: Callable[_P, _R]) -> Callable[_P, _R]:
        @wraps(fn)
        def timed(*args: _P.args, **kwargs: _P.kwargs) -> _R:
            start = perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                with _lock:
                    _timings[key] = round((perf_counter() - start) * 1000, 3)
                    current = _turn.get()
                    if current is not None:
                        name = key + "_ms"
                        current[name] = current.get(name, 0) + _timings[key]
        return timed
    return decorate


def event(storage: Path, key: str) -> None:
    with _lock:
        current = _turn.get()
        if current is not None and key in ("committed", "read", "found"):
            current[key] = current.get(key, 0) + 1
        counters = _counts.setdefault(storage, {})
        counters[key] = counters.get(key, 0) + 1


def model_sample(metadata: dict[str, Any]) -> None:
    sample = {}
    for key in ("context_compile_duration_ms", "request_transport_duration_ms",
                "load_duration", "prompt_eval_duration", "eval_duration", "eval_count", "num_predict", "prompt_eval_count"):
        value = metadata.get(key)
        if isinstance(value, (float, int)) and not isinstance(value, bool) and 0 <= value < 1e18 and math.isfinite(value):
            if key.endswith("_duration"):
                sample[key + "_ms"] = round(value / 1e6, 2)
            else:
                sample[key] = round(value, 2)
    if sample.get("eval_duration_ms") and "eval_count" in sample:
        sample["tokens_per_second"] = round(sample["eval_count"] * 1000 / sample["eval_duration_ms"], 2)
    if isinstance(metadata.get("thinking_disabled"), bool):
        sample["thinking_disabled"] = int(metadata["thinking_disabled"])
    current = _turn.get()
    if current is not None:
        current["model_attempts"] = current.get("model_attempts", 0) + 1
        for key in ("eval_count", "eval_duration_ms", "load_duration_ms", "prompt_eval_count",
                    "prompt_eval_duration_ms", "tokens_per_second", "thinking_disabled", "num_predict",
                    "context_compile_duration_ms", "request_transport_duration_ms"):
            current.pop(key, None)
        current.update(sample)
        current["model_total_ms"] = current.get("model_total_ms", 0) + sample.get("request_transport_duration_ms", 0)
    with _lock:
        _latest.clear()
        _latest.update(sample)


def publish_process_metrics(root: Path, data: object) -> None:
    """Import one isolated worker result. Thread workers already share these counters."""
    metrics = safe_metrics(data)
    if not metrics:
        return
    storage = None
    if any(k in metrics for k in ("committed", "read", "found")):
        from latka_jazn.memory.local_profile import session_directory
        try:
            directory = session_directory(root)
            if directory is not None:
                storage = directory / "conversation_state"
        except (OSError, ValueError, RuntimeError):
            pass
    with _lock:
        if metrics.get("model_attempts"):
            _latest.clear()
            _latest.update({k: v for k, v in metrics.items() if k in (
                "load_duration_ms", "prompt_eval_duration_ms", "eval_duration_ms",
                "context_compile_duration_ms", "request_transport_duration_ms",
                "num_predict", "prompt_eval_count", "eval_count", "tokens_per_second", "thinking_disabled")})
        for key in ("lookup", "validation"):
            if key + "_ms" in metrics:
                _timings[key] = metrics[key + "_ms"]
        if storage is not None:
            counts = _counts.setdefault(storage, {})
            for key in ("committed", "read", "found"):
                value = metrics.get(key)
                if type(value) is int and value > 0:
                    counts[key] = counts.get(key, 0) + value


def snapshot(root: Path) -> dict[str, Any]:
    from latka_jazn.memory.availability import build_memory_availability_status
    from latka_jazn.memory.local_profile import SESSIONS, is_profile

    result: dict[str, Any] = {"python_version": sys.version.split()[0],
                              "venv": sys.prefix != sys.base_prefix}
    with _lock:
        result["last_model_ms"] = dict(_latest)
        result["last_steps_ms"] = dict(_timings)
    try:
        status = build_memory_availability_status(root)
        folder = Path(status.memory_root)
        result["enabled"] = status.persistent_memory_enabled
        if status.persistent_memory_enabled and is_profile(folder):
            result["profile"] = "local"
            with _lock:
                result["session_events"] = dict(_counts.get(folder / SESSIONS / "conversation_state", {}))
    except (OSError, ValueError, RuntimeError):
        result["profile"] = "unavailable"
    return result
