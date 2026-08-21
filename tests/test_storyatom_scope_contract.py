"""Cross-repo contract: MW stage wave bundles must match Story Atom v1.5 scopes.

Story Atom v1.5 is wave-native. Each scope declares exclusive wave-4 / wave-5
agents (scene/beat, page/panel, cut/none). MW maps those into three stage
wave lists in ``pipeline/storyatom/adapter.py``.

These tests read the vendor's ``policy.py`` when the submodule is checked out.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

from pipeline.storyatom.adapter import WIRE_SCOPE_TO_STORYATOM, stage_phases
from pipeline.storyatom.translate import _atmosphere_text


VENDOR = Path(__file__).resolve().parents[1] / "vendors" / "story_atom"
POLICY = VENDOR / "storyatom" / "policy.py"

_SKIP = pytest.mark.skipif(
    not POLICY.is_file(),
    reason=(
        "vendors/story_atom is not checked out; run "
        "`git submodule update --init` to exercise this contract."
    ),
)


def _load_policy() -> Any:
    vendor_root = str(VENDOR.resolve())
    if vendor_root not in sys.path:
        sys.path.insert(0, vendor_root)
    from storyatom import policy as module  # type: ignore

    return module


@_SKIP
def test_every_wire_scope_maps_to_a_scope_the_vendor_declares() -> None:
    policy = _load_policy()
    for wire_scope, sa_scope in WIRE_SCOPE_TO_STORYATOM.items():
        assert sa_scope in policy.SCOPES, (
            f"wire scope {wire_scope!r} maps to {sa_scope!r}, which Story Atom "
            f"no longer declares; known scopes are {sorted(policy.SCOPES)}"
        )


@_SKIP
def test_stage_wave_bundles_match_scope_exclusive_lanes() -> None:
    """Stage split respects which medium owns wave 4 / 5."""
    policy = _load_policy()
    for sa_scope in sorted(set(WIRE_SCOPE_TO_STORYATOM.values())):
        scope = policy.SCOPES[sa_scope]
        stage1, stage3, stage4 = stage_phases(sa_scope)
        all_waves = list(stage1) + list(stage3) + list(stage4)
        assert all_waves, f"scope {sa_scope!r} has empty stage plan"
        # The wave 4 container agent lives in stage 3 for every scope now: the
        # outline reads the source and stops, and the cut runs once the reference
        # images are approved. What still differs by medium is the fill layer
        # above the containers (wave 5) and whether the scope renders film frames
        # at all (wave 6).
        assert "4" not in stage1, f"{sa_scope}: the outline must not cut containers"
        assert "4" in stage3, f"{sa_scope}: the cut belongs to stage 3"
        if scope.wave4_agent and scope.wave4_agent.startswith("scene"):
            assert "5" in stage3
            assert "6" in stage4
        elif scope.wave4_agent and "page" in scope.wave4_agent:
            assert "5" in stage3
            assert "6" not in stage4  # comic has no film frames
        elif scope.wave4_agent and "cut" in scope.wave4_agent:
            # A trailer's shots are its script: there is no beat layer to fill.
            assert "5" not in stage3
            assert "6" in stage4
        # Package ends stage 4; wave 9 is produce-only (not stage 4).
        if stage4:
            assert stage4[-1] == "8"
            assert "9" not in stage4


@_SKIP
def test_trailer_never_runs_film_scene_wave_in_stage1() -> None:
    from pipeline.storyatom.adapter import stage_video_waves

    stage1, stage3, stage4 = stage_phases("trailer")
    assert "4" not in stage1
    assert stage3 == ("4",)
    assert "6" in stage4
    assert "9" not in stage4
    # The clip lane is layered -- plan, then act, then move -- and the order is
    # the contract, not just the membership.
    assert stage_video_waves("trailer") == ("9", "10", "11")


@_SKIP
def test_comic_pages_in_stage3_and_no_film_frame_wave() -> None:
    from pipeline.storyatom.adapter import stage_video_waves

    stage1, stage3, stage4 = stage_phases("comic")
    assert "4" not in stage1
    assert "4" in stage3 and "5" in stage3
    assert "6" not in stage4
    assert "9" not in stage4
    assert stage_video_waves("comic") == ()


@_SKIP
def test_all_vendor_scopes_have_stage_plans() -> None:
    """Every SA CLI scope the vendor declares has a non-empty MW stage map."""
    from pipeline.storyatom.adapter import stage_video_waves

    policy = _load_policy()
    for sa_scope in sorted(policy.SCOPES):
        s1, s3, s4 = stage_phases(sa_scope)
        assert s1, f"{sa_scope}: empty stage 1"
        # Trailer stage 3 is cut-only; comic stage 3 is pages+panels; film has beats.
        assert s3 or sa_scope in set(), f"{sa_scope}: empty stage 3"
        assert s4, f"{sa_scope}: empty stage 4"
        assert s4[-1] == "8", f"{sa_scope}: stage 4 must end on package wave 8"
        if sa_scope == "comic":
            assert stage_video_waves(sa_scope) == ()
            assert "6" not in s4
        else:
            assert stage_video_waves(sa_scope) == ("9", "10", "11")
            assert "6" in s4


@_SKIP
def test_every_declared_atmosphere_channel_reaches_the_prompt() -> None:
    """`atmosphere` is an object now; no channel may be silently dropped."""
    rendered = _atmosphere_text(
        {
            "life": "dockhands haul nets",
            "mood": "tense",
            "light": "sodium yellow",
            "weather": "fine rain",
            "sound": "gulls",
            "palette": "slate and rust",
            "tone": "noir",
            "register": "gritty",
            "genre": "mystery",
            "season": "late autumn",
            "sensory_motifs": ["salt", "oil"],
            "tension": {"emotional": "held breath", "pace": "slow"},
            "time_of_day": "night",
            "inherited_from": "world",
        }
    )
    for fragment in (
        "life:",
        "mood:",
        "light:",
        "weather:",
        "sound:",
        "palette:",
        "tone:",
        "register:",
        "genre:",
        "season:",
        "sensory motifs:",
        "tension:",
    ):
        assert fragment in rendered
    assert "time_of_day" not in rendered
    assert "inherited_from" not in rendered
