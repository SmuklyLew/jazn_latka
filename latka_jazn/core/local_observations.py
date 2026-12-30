"""Process-local observations. Never persist prompts, facts, paths or model output."""
from __future__ import annotations

from pathlib import Path
from threading import Lock
from typing import Any, Callable, ParamSpec, TypeVar
from functools import wraps
from time import perf_counter
import math
import sys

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
        return timed
    return decorate


def event(storage: Path, key: str) -> None:
    with _lock:
        counters = _counts.setdefault(storage, {})
        counters[key] = counters.get(key, 0) + 1


def model_sample(metadata: dict[str, Any]) -> None:
    sample = {}
    for key in ("context_compile_duration_ms", "request_transport_duration_ms",
                "load_duration", "prompt_eval_duration", "eval_duration", "eval_count"):
        value = metadata.get(key)
        if isinstance(value, (float, int)) and not isinstance(value, bool) and 0 <= value < 1e18 and math.isfinite(value):
            if key.endswith("_duration"):
                sample[key + "_ms"] = round(value / 1e6, 2)
            else:
                sample[key] = round(value, 2)
    with _lock:
        _latest.clear()
        _latest.update(sample)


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
