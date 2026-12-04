from __future__ import annotations

import math
import threading
from types import SimpleNamespace

import pytest

from latka_jazn.core.turn_timeout import (
    runtime_turn_timeout_for_text,
    runtime_turn_timeout_seconds,
)


@pytest.fixture(autouse=True)
def clear_timeout_environment(monkeypatch):
    for key in (
        "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS",
        "JAZN_TURN_TIMEOUT",
        "JAZN_DEEP_RECALL_TURN_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)


def resolve_timeout(source, raw, monkeypatch):
    config = SimpleNamespace(
        runtime_turn_timeout_seconds=23.0,
        deep_recall_turn_timeout_seconds=120.0,
    )

    if source == "primary":
        monkeypatch.setenv(
            "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS", raw
        )
        return runtime_turn_timeout_seconds(config)

    if source == "legacy":
        monkeypatch.setenv("JAZN_TURN_TIMEOUT", raw)
        return runtime_turn_timeout_seconds(config)

    if source == "config":
        config.runtime_turn_timeout_seconds = float(raw)
        return runtime_turn_timeout_seconds(config)

    if source == "deep_environment":
        monkeypatch.setenv(
            "JAZN_DEEP_RECALL_TURN_TIMEOUT_SECONDS", raw
        )
        return runtime_turn_timeout_for_text(
            "Przeszuk archiwum", config=config
        )[0]

    if source == "deep_config":
        config.deep_recall_turn_timeout_seconds = float(raw)
        return runtime_turn_timeout_for_text(
            "Przeszuk archiwum", config=config
        )[0]

    if source == "explicit":
        return runtime_turn_timeout_for_text(
            "Zwykla rozmowa",
            config=config,
            base_timeout_seconds=float(raw),
        )[0]

    raise AssertionError(f"Unknown source: {source}")


SOURCES = [
    ("primary", 45.0),
    ("legacy", 45.0),
    ("config", 45.0),
    ("deep_environment", 600.0),
    ("deep_config", 600.0),
    ("explicit", 23.0),
]


@pytest.mark.parametrize("source, expected", SOURCES)
@pytest.mark.parametrize(
    "raw",
    ["inf", "-inf", "nan", "1e300"],
    ids=[
        "positive_infinity",
        "negative_infinity",
        "nan",
        "oversized",
    ],
)
def test_invalid_timeout_policy(
    source, expected, raw, monkeypatch
):
    actual = resolve_timeout(source, raw, monkeypatch)

    assert actual == expected
    assert math.isfinite(actual)
    assert 0 < actual <= threading.TIMEOUT_MAX


@pytest.mark.parametrize(
    "source", [source for source, _ in SOURCES]
)
def test_valid_timeout_policy_is_preserved(
    source, monkeypatch
):
    assert resolve_timeout(
        source, "75.5", monkeypatch
    ) == 75.5


@pytest.mark.parametrize(
    "base, expected",
    [(0.0, 23.0), (-1.0, 0.001)],
)
def test_existing_nonpositive_base_behavior(
    base, expected
):
    config = SimpleNamespace(
        runtime_turn_timeout_seconds=23.0,
    )

    actual, profile = runtime_turn_timeout_for_text(
        "Zwykla rozmowa",
        config=config,
        base_timeout_seconds=base,
    )

    assert actual == expected
    assert profile == "default"
