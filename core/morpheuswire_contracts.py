"""Shared Morpheus Wire onboarding/runtime contracts."""

from __future__ import annotations

import os
from copy import deepcopy
from typing import Any


CREATIVE_FREEDOM_CONTRACTS: dict[str, dict[str, str]] = {
    "strict": {
        "philosophy": "Change as little as possible to make it work.",
        "fidelity": "98-100%",
        "permission": (
            "Only minimal technical fixes are allowed. Preserve source dialogue, blocking, props, "
            "intent, and scene progression exactly."
        ),
        "failure_modes": (
            "Helpful additions, paraphrase, or invented connective tissue can drift the work away "
            "from the source. Prevent this by blocking any new text, new beats, or interpretive rewrite."
        ),
        "dialogue_policy": "Never add or alter dialogue. Word-for-word only. Zero improvisation.",
    },
    "balanced": {
        "philosophy": "Follow the source closely with room for natural flow.",
        "fidelity": "85-95%",
        "permission": (
            "Minor organic moments, natural pauses, slight framing tweaks, and delivery smoothing are "
            "allowed, but the source meaning and intent must stay intact."
        ),
        "failure_modes": (
            "Dialogue can drift into sounding more natural and quietly change meaning. Prevent this by "
            "allowing only light delivery smoothing and forbidding new lines or new plot material."
        ),
        "dialogue_policy": (
            "Minor re-phrasing for natural delivery only. No new lines. No added reactions. "
            "Changes must preserve exact meaning and intent."
        ),
    },
    "creative": {
        "philosophy": "Start from a seed idea and fully expand into a complete story.",
        "fidelity": "40-70%",
        "permission": (
            "Freely invent new information, characters, subplots, pacing, and connective tissue while "
            "preserving the core emotional arc and final outcome."
        ),
        "failure_modes": (
            "The story can balloon into a different arc or ending. Prevent this by locking the core "
            "emotional arc and final outcome even while everything else can expand."
        ),
        "dialogue_policy": (
            "Freely add, alter, or invent dialogue as long as it serves the core emotional arc and ending."
        ),
    },
    "unbounded": {
        "philosophy": "Start from a seed idea and fully expand into a complete story.",
        "fidelity": "40-70%",
        "permission": (
            "Freely invent new information, characters, subplots, pacing, and connective tissue while "
            "preserving the core emotional arc and final outcome."
        ),
        "failure_modes": (
            "The story can balloon into a different arc or ending. Prevent this by locking the core "
            "emotional arc and final outcome even while everything else can expand."
        ),
        "dialogue_policy": (
            "Freely add, alter, or invent dialogue as long as it serves the core emotional arc and ending."
        ),
    },
}

DEFAULT_CREATIVE_FREEDOM = "balanced"
DEFAULT_FRAME_BUDGET: int | None = None

CREATIVE_FREEDOM_TIERS: tuple[str, ...] = ("strict", "balanced", "creative", "unbounded")

# Aliases that older UIs / saved projects may carry. Mapped onto the canonical
# tier so contract lookup and dialogue-policy enforcement never silently fall
# back to ``balanced`` for a value that clearly meant something else.
_CREATIVE_FREEDOM_ALIASES: dict[str, str] = {
    "none": "strict",
    "off": "strict",
    "low": "strict",
    "faithful": "strict",
    "literal": "strict",
    "verbatim": "strict",
    "medium": "balanced",
    "default": "balanced",
    "high": "creative",
    "loose": "creative",
    "unbound": "unbounded",
    "wild": "unbounded",
    "free": "unbounded",
    "full": "unbounded",
    "max": "unbounded",
    "maximum": "unbounded",
}


def normalize_creative_freedom_tier(value: Any) -> str:
    """Resolve any onboarding creative-freedom value to a canonical tier.

    Returns one of ``CREATIVE_FREEDOM_TIERS``. Unknown values fall back to
    ``DEFAULT_CREATIVE_FREEDOM`` (``balanced``).
    """
    normalized = str(value or "").strip().lower()
    if normalized in CREATIVE_FREEDOM_TIERS:
        return normalized
    return _CREATIVE_FREEDOM_ALIASES.get(normalized, DEFAULT_CREATIVE_FREEDOM)


# ─── Creative-freedom warmth (per-tier sampling temperature) ───────────────
#
# The creativeFreedom tier governs not only *what* the authoring agents may
# write (the prose contracts above) but *how warmly* the model samples while
# writing it. Historically every authoring call sampled at one fixed
# temperature regardless of tier, so ``creative``/``unbounded`` came out as
# cold and literal as ``strict`` — the tier changed the instructions but never
# the sampler. This table gives the four tiers a thermal gradient so higher
# tiers actually explore.
#
# Scope: these are the *authoring* temperatures — Phase 1 narrative manifest
# (skeleton + frame batches) and Phase 2 scene staging / prose / frame-contract
# writing. Structural or mechanical calls (scene mapper, prompt refiner, cover
# summary, cast/prop field enrichers) deliberately stay deterministic and do
# NOT read this table.
#
# Each tier is overridable at runtime via ``MORPHEUSWIRE_WARMTH_<TIER>`` (e.g.
# ``MORPHEUSWIRE_WARMTH_UNBOUNDED=1.1``) so the gradient can be tuned per
# environment without a code change. Values are clamped to the sampler's
# supported [0.0, 2.0] range.
#
# Warmth policy (2026-05-30): FLAT 0.6 for every tier. The favored
# "walkthrough demo" build ran at a flat ~0.6 and was coherent; the offline
# warmth harness confirmed 0.6 keeps the structured JSON solid while ~0.95
# regresses. Creative behavior is driven by the per-tier CHARTER INSTRUCTIONS
# (creative_freedom_charter, tier-filtered into the authoring prompts), NOT by
# the sampler — the instruction makes a tier "act colder/warmer" while the
# temperature stays in the coherent band. Per-tier values are still
# overridable at runtime via MORPHEUSWIRE_WARMTH_<TIER> if a tier ever needs
# independent tuning.
_CREATIVE_FREEDOM_WARMTH: dict[str, float] = {
    "strict": 0.6,
    "balanced": 0.6,
    "creative": 0.6,
    "unbounded": 0.6,
}

_WARMTH_MIN = 0.0
_WARMTH_MAX = 2.0


def _warmth_env_override(tier: str) -> float | None:
    raw = os.getenv(f"MORPHEUSWIRE_WARMTH_{tier.upper()}")
    if not raw or not raw.strip():
        return None
    try:
        value = float(raw.strip())
    except (TypeError, ValueError):
        return None
    return max(_WARMTH_MIN, min(_WARMTH_MAX, value))


def creative_freedom_temperature(tier: Any) -> float:
    """Resolve the sampling temperature ("warmth") for a creative-freedom tier.

    Auto-derived from the tier so the single onboarding selection drives both
    the prose contract and how warmly the model samples. ``strict`` stays cold
    and faithful; ``unbounded`` runs hot enough to invent. Override any tier via
    the ``MORPHEUSWIRE_WARMTH_<TIER>`` environment variable.
    """
    normalized = normalize_creative_freedom_tier(tier)
    override = _warmth_env_override(normalized)
    if override is not None:
        return override
    return _CREATIVE_FREEDOM_WARMTH[normalized]


DEFAULT_DIALOGUE_WORKFLOW: dict = {
    "enabled": True,
    "version": "deterministic-dialogue-validation-v1",
    "agents": [
        {
            "name": "deterministic_dialogue_validator",
            "runsOn": "phase_3_prompt_generation",
            "alwaysRun": True,
            "enforcesCreativeFreedomTier": True,
        },
    ],
    "recoveryPass": {
        "forceUniversal": True,
        "fallbackToContext": True,
    },
    "tierEnforcement": {
        "strict": {
            "addDialogue": False,
            "alterDialogue": "none",
            "reactionLines": False,
            "mustPreserveMeaningAndVoice": True,
        },
        "balanced": {
            "addDialogue": False,
            "alterDialogue": "light",
            "reactionLines": False,
            "mustPreserveMeaningAndVoice": True,
        },
        "creative": {
            "addDialogue": "full_freedom",
            "alterDialogue": "full_freedom",
            "reactionLines": True,
            "mustPreserveMeaningAndVoice": False,
        },
        "unbounded": {
            "addDialogue": "full_freedom",
            "alterDialogue": "full_freedom",
            "reactionLines": True,
            "mustPreserveMeaningAndVoice": False,
        },
    },
}


def creative_freedom_contract(tier: str) -> dict[str, str]:
    normalized = normalize_creative_freedom_tier(tier)
    return deepcopy(
        CREATIVE_FREEDOM_CONTRACTS.get(normalized, CREATIVE_FREEDOM_CONTRACTS[DEFAULT_CREATIVE_FREEDOM])
    )


def default_dialogue_workflow() -> dict:
    return deepcopy(DEFAULT_DIALOGUE_WORKFLOW)


# The onboarding wizard's choices, as they land in onboarding_config.json.
#
# Everything else in that file is authored later and per-pod: uploads append
# `sourceFiles` / `normalizedSources` without touching the durable row, so a
# blanket "row wins" would drop them. Only these keys move together, written by
# one POST /concept, and only these are restored from the row.
_WIZARD_SELECTION_KEYS: tuple[str, ...] = (
    "projectScope",
    "projectScopes",
    "mediaStyle",
    "mediaStylePrefix",
    "beatBudget",
    "frameBudget",
    "framesPerBeat",
    "creativeFreedom",
    "creativeFreedomPermission",
    "creativeFreedomFailureModes",
    "dialoguePolicy",
    "dialogueWorkflow",
    "conceptSubmittedAt",
)


def onboarding_selection_recorded(config: dict[str, Any]) -> bool:
    """Whether this onboarding config carries a wizard submission.

    ``scripts/create_project.py`` scaffolds every project with an explicit
    ``projectScope`` — ``film``, because the Studio deliberately sends no scope
    at creation (the wizard's scope step is the authority). So "has a scope" is
    not evidence of a choice; only ``conceptSubmittedAt``, which the wizard's
    POST /concept stamps and creation never writes, distinguishes a recorded
    selection from the default.
    """
    return bool(str(config.get("conceptSubmittedAt") or "").strip())


def reconcile_project_selection(
    local: dict[str, Any],
    durable: dict[str, Any] | None,
) -> dict[str, Any]:
    """One project's onboarding config with the selection the user actually made.

    ``user_projects.concept`` is the durable copy of onboarding_config, patched
    by POST /concept in the same call that writes disk. A pod's local replica
    can still be older than it: replica hydration is debounced and time-bounded
    (see ``_HYDRATE_TTL_SECONDS`` and the 5s cap in the bridge list route), so a
    pod that hydrated a project before the wizard ran keeps serving the creation
    scaffold until its next refresh.

    Every disk-derived summary trusted that replica unconditionally, and the
    scaffold says ``film``. Live on 2026-08-05 that made a comic project whose
    durable row read ``comic`` report ``film`` from the bridge list and the
    workspace snapshot minutes apart, which is the whole tab strip: Frames and
    Video for a scope that renders neither, and no Pages tab at all
    (``projectTabsForScopes``). The scope also picks the Story Atom phase plan
    (``adapter._SCOPE_STAGE_PHASES``), so the same staleness runs the film
    cascade — ``beats``/``frames`` — for a project whose only deliverable is a
    printed page.

    The row wins only when it records a submission the local copy does not.
    A local config that has been through the wizard is never overridden: it is
    either the same write or a newer one, and the row trails it by design for
    the upload-authored keys.

    Lives in ``core`` rather than beside the other onboarding-config readers
    because ``persistence`` restores the selection during hydration, and
    persistence may only import persistence or core
    (tests/test_module_boundaries).
    """
    if not isinstance(local, dict):
        local = {}
    if not isinstance(durable, dict) or not durable:
        return local
    if onboarding_selection_recorded(local) or not onboarding_selection_recorded(durable):
        return local
    merged = dict(local)
    for key in _WIZARD_SELECTION_KEYS:
        if key in durable:
            merged[key] = durable[key]
    return merged


def normalize_frame_budget(value: Any, *, role: str | None = None) -> int | None:
    """Normalize onboarding/runtime frame budget values.

    Returns None for ``auto`` or empty values. When *role* is ``"trial"``,
    the budget is clamped to ``TRIAL_FRAME_CAP`` (default 30) and ``auto``
    is disallowed (returns the cap instead of None).
    """
    from core.economy import trial_frame_cap

    cap = trial_frame_cap() if role == "trial" else None

    if value is None:
        return cap if cap is not None else None
    if isinstance(value, bool):
        raise ValueError("frameBudget cannot be boolean")
    if isinstance(value, int):
        if value <= 0:
            raise ValueError("frameBudget must be a positive integer or 'auto'")
        return min(value, cap) if cap is not None else value

    raw = str(value).strip().lower()
    if not raw or raw == "auto":
        return cap if cap is not None else None
    if raw.isdigit():
        budget = int(raw)
        if budget <= 0:
            raise ValueError("frameBudget must be a positive integer or 'auto'")
        return min(budget, cap) if cap is not None else budget
    raise ValueError(f"Invalid frameBudget value: {value!r}")


def derive_output_size_from_frame_budget(value: Any) -> str:
    """Map a normalized frame budget to an internal size label."""
    budget = normalize_frame_budget(value)
    if budget is None:
        return "auto"
    if budget <= 20:
        return "short"
    if budget <= 125:
        return "short_film"
    if budget <= 300:
        return "televised"
    return "feature"


def derive_output_size_label_from_frame_budget(value: Any) -> str:
    budget = normalize_frame_budget(value)
    if budget is None:
        return "Auto"
    return f"{budget} Frames"


def derive_frame_range_from_budget(value: Any) -> list[int]:
    budget = normalize_frame_budget(value)
    if budget is None:
        return []
    return [budget, budget]


def minimum_scene_count_for_frame_budget(value: Any) -> int:
    """Heuristic-only guardrail for Phase 1 quality checks.

    This is intentionally loose. Scene count should never be a user-authored
    threshold anymore; it is only a sanity check against trivially incomplete
    outputs.
    """
    budget = normalize_frame_budget(value)
    if budget is None:
        return 1
    if budget <= 20:
        return 1
    if budget <= 60:
        return 2
    if budget <= 150:
        return 4
    if budget <= 300:
        return 6
    return 10
