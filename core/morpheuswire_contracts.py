"""Shared Morpheus Wire onboarding/runtime contracts."""

from __future__ import annotations

import os
from copy import deepcopy
from typing import Any


# Product promises (operator-facing one-liners; keep UI + agents aligned):
#   strict    — "My script, unchanged — only make it shootable."
#   balanced  — "My story and dialogue, your craft and visuals."  (default)
#   creative  — "My core story; you may thicken and support it."
#   unbounded — "My seed; you write the film."
CREATIVE_FREEDOM_CONTRACTS: dict[str, dict[str, str]] = {
    "strict": {
        "promise": "My script, unchanged — only make it shootable.",
        "philosophy": "Change as little as possible to make it work.",
        "fidelity": "98-100%",
        "permission": (
            "Only minimal technical fixes are allowed to make the source shootable. Preserve source "
            "dialogue, blocking, props, intent, and scene progression exactly. Do not invent beats, "
            "cast, locations, or connective story."
        ),
        "failure_modes": (
            "Helpful additions, paraphrase, or invented connective tissue drift the work away from the "
            "source. Prevent this by blocking any new text, new beats, new entities, or interpretive rewrite."
        ),
        "dialogue_policy": "Never add or alter dialogue. Word-for-word only. Zero improvisation.",
    },
    "balanced": {
        "promise": "My story and dialogue, your craft and visuals.",
        "philosophy": (
            "Follow the source story and dialogue exactly; own craft, visuals, and atmospheric texture."
        ),
        "fidelity": "85-95%",
        "permission": (
            "Story events, plot outcomes, and dialogue stay locked to the source. You may enrich craft "
            "and visuals: atmosphere, body language, micro-reactions, framing, lighting, and performance "
            "texture. Connective transitions only between two real source anchors. No new cast or "
            "locations invented to fill a scene."
        ),
        "failure_modes": (
            "Dialogue or plot quietly rewrites under the excuse of natural flow; new cast or places "
            "appear to pad scenes. Prevent this by forbidding dialogue changes, new plot material, and "
            "entity invention; preserve exact supplied dialogue lines only."
        ),
        "dialogue_policy": (
            "Never add or alter dialogue. Use exact supplied/source dialogue only. No rephrasing and "
            "no added reaction lines."
        ),
    },
    "creative": {
        "promise": "My core story; you may thicken and support it.",
        "philosophy": (
            "Keep the core story while expanding aggressively with supporting detail that reinforces "
            "the source."
        ),
        "fidelity": "70-85%",
        "permission": (
            "Preserve the core plot arc, motivations, and ending. You may thicken coverage: supporting "
            "cast/locations when source-named cast cannot fill a need, up to about +30% beats/scenes "
            "(mark connective/expansion), visual metaphor, alternative angles, and short reaction "
            "dialogue that reinforces existing subtext — not new plot."
        ),
        "failure_modes": (
            "Expansion invents a new plot, tone, or ending; new entities or dialogue hijack voice. "
            "Prevent this by limiting additions to support of existing subtext, marking expansions, and "
            "forbidding plot-advancing dialogue or arc changes."
        ),
        "dialogue_policy": (
            "Short reaction lines and moderate re-phrasing are allowed only when they preserve meaning, "
            "voice, and motivation. No new plot-advancing lines."
        ),
    },
    "unbounded": {
        "promise": "My seed; you write the film.",
        "philosophy": (
            "Start from a seed idea and fully expand into a complete story of your own design. "
            "The operator gave a premise; you are the author."
        ),
        "fidelity": "40-70%",
        "permission": (
            "Freely invent characters, locations, subplots, pacing, dialogue, and connective tissue "
            "while locking the core emotional arc and final outcome implied by the seed (and named "
            "protagonist/antagonist roles when present)."
        ),
        "failure_modes": (
            "The piece balloons into a different arc or ending than the seed implies. Prevent this by "
            "locking the core emotional arc and final outcome even while everything else expands."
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


# ─── G-H2 step_type catalog (end-state §4 + phase substeps) ─────────────────
#
# Coarse phases remain 0–7. Fine-grained ``step_type`` labels ride on job
# payloads and workspace status ``substeps`` so Studio/debug can pin failures
# without replacing the phase ladder. Unknown values are allowed (forward
# compatible); clients MUST ignore step_types they do not recognize.

STEP_TYPE_CATALOG: tuple[dict[str, Any], ...] = (
    # Phase 0
    {"step_type": "stage0.onboard", "phase": 0, "label": "Onboarding"},
    # Phase 1 — outline / gates / acts (R3 substeps)
    {"step_type": "stage1.outline", "phase": 1, "label": "Hermetic skeleton / outline"},
    {"step_type": "stage1.census", "phase": 1, "label": "Deterministic census (claim mode)"},
    {"step_type": "stage1.bible_claim", "phase": 1, "label": "Bible claim"},
    {"step_type": "stage1.story_claim", "phase": 1, "label": "Story claim"},
    {"step_type": "stage1.claim_build", "phase": 1, "label": "Claim → graph build"},
    {"step_type": "stage1.enrich_batch", "phase": 1, "label": "Field enrichment"},
    {"step_type": "stage1.gate_a", "phase": 1, "label": "Gate A scene scope"},
    {"step_type": "stage1.gate_b", "phase": 1, "label": "Gate B world pin"},
    {"step_type": "stage1.world", "phase": 1, "label": "World / location structure"},
    {"step_type": "stage1.acts", "phase": 1, "label": "Spatial acts prep"},
    # Spatial (MapCog)
    {"step_type": "spatial.scope_beat", "phase": 1, "label": "MapCog scene/beat scope"},
    {"step_type": "spatial.world_build", "phase": 1, "label": "MapCog world build"},
    {"step_type": "spatial.place_frames", "phase": 2, "label": "MapCog place per beat"},
    {"step_type": "spatial.camera_frames", "phase": 2, "label": "MapCog camera per frame"},
    # Phase 2 Stage 2
    {"step_type": "stage2.scene_construction", "phase": 2, "label": "Tier-0 set design / spatial"},
    {"step_type": "stage2.scene_stager", "phase": 2, "label": "Scene stager markers"},
    {"step_type": "stage2.prose_writer", "phase": 2, "label": "Prose writer"},
    {"step_type": "stage2.frame_contract", "phase": 2, "label": "Frame contract writer"},
    # Phase 3–7
    {"step_type": "stage3.graph_build", "phase": 3, "label": "Graph materialize"},
    {"step_type": "stage3.prompt_nodes", "phase": 3, "label": "Prompt node assembly"},
    {"step_type": "stage4.reference_images", "phase": 4, "label": "Reference image populate"},
    {"step_type": "media.frame_compose", "phase": 5, "label": "Photoreal frame compose"},
    {"step_type": "media.regen_frame", "phase": 5, "label": "Single-frame regenerate"},
    {"step_type": "media.video_clip", "phase": 6, "label": "Video clip generate"},
    {"step_type": "media.export", "phase": 7, "label": "Final export"},
)

STEP_TYPES: tuple[str, ...] = tuple(
    str(item["step_type"]) for item in STEP_TYPE_CATALOG if item.get("step_type")
)

# Default substeps shown on workspace status for the live (hermetic) path.
# Claim-mode and MapCog steps appear when their artifacts / flags indicate activity.
# R3 preferred order: Gate A scope → Gate B world BUILD → place → camera,
# then Stage 2 prose/FCW (stamps available when present). Spatial steps stay
# soft-fail optional; listed so status API / Studio can show them.
DEFAULT_STATUS_SUBSTEPS_BY_PHASE: dict[int, tuple[str, ...]] = {
    0: ("stage0.onboard",),
    1: (
        "stage1.outline",
        "stage1.gate_a",
        "spatial.scope_beat",
        "stage1.gate_b",
        "spatial.world_build",
        "stage1.world",
        "stage1.acts",
        "spatial.place_frames",
        "spatial.camera_frames",
    ),
    2: (
        "spatial.place_frames",
        "spatial.camera_frames",
        "stage2.scene_construction",
        "stage2.scene_stager",
        "stage2.prose_writer",
        "stage2.frame_contract",
    ),
    3: ("stage3.graph_build", "stage3.prompt_nodes"),
    4: ("stage4.reference_images",),
    5: ("media.frame_compose", "media.regen_frame"),
    6: ("media.video_clip",),
    7: ("media.export",),
}

_STEP_TYPE_SET = frozenset(STEP_TYPES)


def is_known_step_type(value: Any) -> bool:
    """True when *value* is in the frozen catalog (unknowns are still allowed on wire)."""
    return str(value or "").strip() in _STEP_TYPE_SET


def normalize_step_type(value: Any, *, default: str = "") -> str:
    """Return stripped step_type string; empty → *default*. Does not reject unknowns."""
    text = str(value or "").strip()
    return text or str(default or "").strip()


def step_type_meta(step_type: Any) -> dict[str, Any] | None:
    """Catalog row for a known step_type, else None."""
    key = str(step_type or "").strip()
    for row in STEP_TYPE_CATALOG:
        if row.get("step_type") == key:
            return dict(row)
    return None


def step_types_for_phase(phase: int) -> list[str]:
    """Default status substep types for a coarse phase 0–7."""
    return list(DEFAULT_STATUS_SUBSTEPS_BY_PHASE.get(int(phase), ()))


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
            "alterDialogue": "none",
            "reactionLines": False,
            "mustPreserveMeaningAndVoice": True,
        },
        "creative": {
            "addDialogue": "short_reactions_only",
            "alterDialogue": "moderate",
            "reactionLines": True,
            "mustPreserveMeaningAndVoice": True,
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
