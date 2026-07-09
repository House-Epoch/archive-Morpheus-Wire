"""Stage 1 feature flags (O1b / G-C2 hermetic role + Q2 spine mandate).

Flag choice (documented):
  ``MORPHEUSWIRE_STAGE1_BEAT_ONLY`` defaults to **ON** (``1``).

  Product decision Q-H: Stage 1 must not invent a second story topology via the
  per-beat frame wave. Beats are the story atom; optional camera shells are
  synthesized in code (empty prompts), not LLM-authored shot lists.

  Set ``MORPHEUSWIRE_STAGE1_BEAT_ONLY=0`` (or false/no/off) to restore the
  legacy hermetic frame invent wave for rollback or comparative tests.

  ``MORPHEUSWIRE_STORY_SPINE`` defaults to **ON** after Q2 (``1``).

  When on, Phase 1 skeleton retry requires non-empty story_spine + per-beat
  entry/exit/intent (Q1 fields; hermetic JSON+DSL mandate). Set ``0``/off to
  soft-skip the skeleton narrative gate for rollback.
"""

from __future__ import annotations

import os


def stage1_beat_only_enabled() -> bool:
    """Return True when Stage 1 is beat-centric (no story-inventing frame wave)."""
    raw = (os.getenv("MORPHEUSWIRE_STAGE1_BEAT_ONLY") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def story_spine_enabled() -> bool:
    """Return True when hermetic Stage 1 must author spine + beat narrative fields."""
    raw = (os.getenv("MORPHEUSWIRE_STORY_SPINE") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def stage1_mode() -> str:
    """Stage 1 authoring mode: ``claim`` (S6 default) | ``manifest`` (rollback).

    ``MORPHEUSWIRE_STAGE1_MODE`` — claim path uses census + bible/story claims +
    claim_builder (S1–S5). **S6 default is claim.** Set ``manifest`` to roll back
    to hermetic skeleton Stage 1 for one release.
    """
    raw = (os.getenv("MORPHEUSWIRE_STAGE1_MODE") or "claim").strip().lower()
    if raw in {"manifest", "hermetic", "skeleton"}:
        return "manifest"
    if raw in {"claim", "claims", "graph_claim", ""}:
        return "claim"
    return "claim"


def stage1_claim_mode_enabled() -> bool:
    """True when Stage 1 should use claim-mode graph genesis (S6 default ON)."""
    return stage1_mode() == "claim"


__all__ = [
    "stage1_beat_only_enabled",
    "stage1_claim_mode_enabled",
    "stage1_mode",
    "story_spine_enabled",
]
