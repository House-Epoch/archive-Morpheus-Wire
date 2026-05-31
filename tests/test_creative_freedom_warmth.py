"""Per-tier creative-freedom *warmth* (sampling temperature) wiring.

The creativeFreedom tier sets not only what the authoring agents may write but
how warmly the model samples while writing it. These tests pin the gradient,
the env overrides, and the Phase 1 / Phase 2 resolution helpers (including the
fallbacks that keep non-authoring callers on the legacy fixed temperature).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.morpheuswire_contracts import (
    _CREATIVE_FREEDOM_WARMTH,
    CREATIVE_FREEDOM_TIERS,
    creative_freedom_temperature,
)


def test_default_warmth_is_flat() -> None:
    # Flat 0.6 for every tier: creativity is driven by the charter INSTRUCTIONS,
    # not the sampler; 0.6 keeps the structured JSON solid across all tiers.
    for tier in CREATIVE_FREEDOM_TIERS:
        assert creative_freedom_temperature(tier) == 0.6


def test_warmth_is_uniform_across_tiers() -> None:
    temps = {creative_freedom_temperature(t) for t in CREATIVE_FREEDOM_TIERS}
    assert temps == {0.6}, "all tiers sample at the same flat warmth"


def test_every_canonical_tier_has_a_warmth() -> None:
    assert set(_CREATIVE_FREEDOM_WARMTH) == set(CREATIVE_FREEDOM_TIERS)


@pytest.mark.parametrize(
    "alias,canonical",
    [("unbound", "unbounded"), ("wild", "unbounded"), ("high", "creative"), ("low", "strict")],
)
def test_aliases_resolve_to_canonical_warmth(alias: str, canonical: str) -> None:
    assert creative_freedom_temperature(alias) == creative_freedom_temperature(canonical)


def test_unknown_tier_falls_back_to_balanced_warmth() -> None:
    assert creative_freedom_temperature("nonsense") == creative_freedom_temperature("balanced")
    assert creative_freedom_temperature(None) == creative_freedom_temperature("balanced")


def test_env_override_replaces_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_WARMTH_UNBOUNDED", "1.2")
    assert creative_freedom_temperature("unbounded") == 1.2
    # Override follows the canonical tier, so aliases see it too.
    assert creative_freedom_temperature("unbound") == 1.2


def test_env_override_is_clamped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_WARMTH_CREATIVE", "9.9")
    assert creative_freedom_temperature("creative") == 2.0
    monkeypatch.setenv("MORPHEUSWIRE_WARMTH_CREATIVE", "-3")
    assert creative_freedom_temperature("creative") == 0.0


def test_env_override_ignores_garbage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_WARMTH_STRICT", "not-a-number")
    assert creative_freedom_temperature("strict") == 0.6


def test_phase2_helper_uses_tier_and_falls_back() -> None:
    from pipeline.graph.phase2_node_rep import _phase2_temperature, PHASE2_NODE_TEMPERATURE

    assert _phase2_temperature(None) == PHASE2_NODE_TEMPERATURE
    assert _phase2_temperature({}) == PHASE2_NODE_TEMPERATURE
    assert _phase2_temperature({"creative_freedom": None}) == PHASE2_NODE_TEMPERATURE
    assert _phase2_temperature({"creative_freedom": "unbounded"}) == 0.6
    assert _phase2_temperature({"creative_freedom": "strict"}) == 0.6
    # Flat 0.6 sits under the structured-contract ceiling, so it is unchanged.
    assert _phase2_temperature({"creative_freedom": "unbounded"}, ceiling=0.7) == 0.6
    assert _phase2_temperature({"creative_freedom": "balanced"}, ceiling=0.7) == 0.6


def test_phase1_helper_reads_onboarding_tier(tmp_path: Path) -> None:
    from pipeline.manifest_language import (
        _phase1_manifest_temperature,
        PHASE_1_MANIFEST_TEMPERATURE,
    )

    assert _phase1_manifest_temperature(None) == PHASE_1_MANIFEST_TEMPERATURE
    # Missing onboarding config -> fall back to the env/default temperature.
    assert _phase1_manifest_temperature(tmp_path) == PHASE_1_MANIFEST_TEMPERATURE

    for tier, expected in [("strict", 0.6), ("creative", 0.6), ("unbounded", 0.6)]:
        proj = tmp_path / tier
        (proj / "source_files").mkdir(parents=True)
        (proj / "source_files" / "onboarding_config.json").write_text(
            json.dumps({"creativeFreedom": tier})
        )
        assert _phase1_manifest_temperature(proj) == expected
