"""Canonical creative-freedom product contracts stay aligned."""

from __future__ import annotations

from core.morpheuswire_contracts import (
    CREATIVE_FREEDOM_CONTRACTS,
    CREATIVE_FREEDOM_TIERS,
    DEFAULT_DIALOGUE_WORKFLOW,
    creative_freedom_contract,
)


PROMISES = {
    "strict": "My script, unchanged — only make it shootable.",
    "balanced": "My story and dialogue, your craft and visuals.",
    "creative": "My core story; you may thicken and support it.",
    "unbounded": "My seed; you write the film.",
}


def test_every_tier_has_promise_and_required_fields() -> None:
    required = {
        "promise",
        "philosophy",
        "fidelity",
        "permission",
        "failure_modes",
        "dialogue_policy",
    }
    assert set(CREATIVE_FREEDOM_CONTRACTS) == set(CREATIVE_FREEDOM_TIERS)
    for tier in CREATIVE_FREEDOM_TIERS:
        c = creative_freedom_contract(tier)
        assert required <= set(c.keys()), tier
        assert c["promise"] == PROMISES[tier]


def test_balanced_dialogue_is_verbatim_like_strict() -> None:
    strict = creative_freedom_contract("strict")
    balanced = creative_freedom_contract("balanced")
    for policy in (strict["dialogue_policy"], balanced["dialogue_policy"]):
        low = policy.lower()
        assert "exact" in low or "word-for-word" in low
        assert "re-phras" not in low
        assert "rephras" not in low or "no rephras" in low
    assert "never add" in balanced["dialogue_policy"].lower()


def test_dialogue_workflow_enforcement_matches_verbatim_balanced() -> None:
    enf = DEFAULT_DIALOGUE_WORKFLOW["tierEnforcement"]
    assert enf["strict"]["alterDialogue"] == "none"
    assert enf["balanced"]["alterDialogue"] == "none"
    assert enf["balanced"]["addDialogue"] is False
    assert enf["creative"]["reactionLines"] is True
    assert enf["unbounded"]["addDialogue"] == "full_freedom"


def test_creative_is_expansion_not_visual_only() -> None:
    c = creative_freedom_contract("creative")
    blob = " ".join(c.values()).lower()
    assert "thicken" in blob or "supporting" in blob or "+30" in blob or "connective" in blob
    assert "artistic reframes" not in c["philosophy"].lower()


def test_unbounded_is_author_from_seed() -> None:
    c = creative_freedom_contract("unbounded")
    blob = " ".join(c.values()).lower()
    assert "seed" in blob
    assert "arc" in blob and "ending" in blob
