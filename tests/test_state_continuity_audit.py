"""Regression tests for the state-carrier audit fixes.

These cover the same bug class as the cast-state fix (a value split across two
sentinel-defaulted fields, plus omission->default reversion), extended to the
other carriers the audit surfaced: cast `active_age`, prop state (validator +
continuity), the reference-collector state modifier, the onboarding style
prefix, and the dialogue speaker packet.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from pipeline.graph.frame_dialogue import (
    backfill_frame_dialogue_cast_ids,
    propagate_dialogue_environment_continuity,
)
from pipeline.graph.parser.core import _prompt_style_fields
from pipeline.graph.prompt_assembler import MEDIA_STYLE_PREFIX
from pipeline.graph.reference_collector import pose_state_from_cast_state
from pipeline.graph.runtime_state import (
    _prop_state_media_path,
    propagate_cast_state_continuity,
    propagate_prop_state_continuity,
)
from pipeline.graph.schema import (
    CastNode,
    FrameNode,
    NarrativeGraph,
    PropNode,
    ProjectNode,
    VisualDirection,
)
from pipeline.graph.schema_support import (
    FrameCastVisible,
    FrameDialogueEnvironment,
    FrameDialogueTurn,
    FramePropVisible,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _frame(frame_id: str, scene_id: str, index: int, **kwargs) -> FrameNode:
    return FrameNode(frame_id=frame_id, scene_id=scene_id, sequence_index=index, **kwargs)


# --- A2: active_age forward-fill --------------------------------------------


def _age_of(frame: FrameNode, cast_id: str) -> str:
    for cv in frame.cast_visible:
        if cv.cast_id == cast_id:
            return cv.active_age
    raise AssertionError(f"{cast_id} not visible in {frame.frame_id}")


def test_active_age_continuity_forward_fills_within_scene() -> None:
    graph = NarrativeGraph.model_construct()
    graph.frames = {
        "f1": _frame("f1", "s1", 1, cast_visible=[FrameCastVisible(cast_id="alice", active_age="teen")]),
        "f2": _frame("f2", "s1", 2, cast_visible=[FrameCastVisible(cast_id="alice")]),
        "f3": _frame("f3", "s2", 3, cast_visible=[FrameCastVisible(cast_id="alice")]),
    }
    graph.frame_order = ["f1", "f2", "f3"]

    propagate_cast_state_continuity(graph)

    assert _age_of(graph.frames["f1"], "alice") == "teen"
    # f2 omits the age but the flashback age persists within the scene.
    assert _age_of(graph.frames["f2"], "alice") == "teen"
    # New scene resets to the default (empty -> cast default age downstream).
    assert _age_of(graph.frames["f3"], "alice") == ""


def test_active_age_and_state_forward_fill_are_independent() -> None:
    graph = NarrativeGraph.model_construct()
    graph.frames = {
        "f1": _frame("f1", "s1", 1, cast_visible=[
            FrameCastVisible(cast_id="alice", active_state_tag="bloodied", active_age="teen"),
        ]),
        "f2": _frame("f2", "s1", 2, cast_visible=[FrameCastVisible(cast_id="alice")]),
    }
    graph.frame_order = ["f1", "f2"]

    propagate_cast_state_continuity(graph)

    cv = graph.frames["f2"].cast_visible[0]
    assert cv.active_state_tag == cv.state == "bloodied"
    assert cv.active_age == "teen"


# --- B2: prop validator reconciliation --------------------------------------


def test_frame_prop_visible_mirrors_single_field() -> None:
    only_active = FramePropVisible(prop_id="p1", active_state_tag="cracked_sparking")
    assert only_active.state == only_active.active_state_tag == "cracked_sparking"

    only_state = FramePropVisible(prop_id="p1", state="open_photo_visible")
    assert only_state.state == only_state.active_state_tag == "open_photo_visible"


def test_frame_prop_visible_reconciles_diverged_non_base_states() -> None:
    # The old inline mirroring left two different non-base values diverged.
    # resolve_cast_state_tag canonicalizes to active_state_tag.
    prop = FramePropVisible(prop_id="p1", active_state_tag="open_photo_visible", state="glowing_blue")
    assert prop.active_state_tag == prop.state == "open_photo_visible"


# --- B1: prop state forward-fill --------------------------------------------


def _prop_state_of(frame: FrameNode, prop_id: str) -> tuple[str, str]:
    for pv in frame.prop_visible:
        if pv.prop_id == prop_id:
            return pv.active_state_tag, pv.state
    raise AssertionError(f"{prop_id} not visible in {frame.frame_id}")


def test_propagate_prop_state_continuity_forward_fills_within_scene() -> None:
    graph = NarrativeGraph.model_construct()
    graph.props = {}
    graph.frames = {
        "f1": _frame("f1", "s1", 1, prop_visible=[FramePropVisible(prop_id="locket")]),
        "f2": _frame("f2", "s1", 2, prop_visible=[FramePropVisible(prop_id="locket", active_state_tag="open_photo_visible")]),
        "f3": _frame("f3", "s1", 3, prop_visible=[FramePropVisible(prop_id="locket")]),
        "f4": _frame("f4", "s2", 4, prop_visible=[FramePropVisible(prop_id="locket")]),
    }
    graph.frame_order = ["f1", "f2", "f3", "f4"]

    changed = propagate_prop_state_continuity(graph)

    assert changed == 1
    assert _prop_state_of(graph.frames["f1"], "locket") == ("base", "base")
    assert _prop_state_of(graph.frames["f2"], "locket") == ("open_photo_visible", "open_photo_visible")
    # f3 omits the tag but the prop stays open within the scene.
    assert _prop_state_of(graph.frames["f3"], "locket") == ("open_photo_visible", "open_photo_visible")
    # New scene resets to base.
    assert _prop_state_of(graph.frames["f4"], "locket") == ("base", "base")


# --- A1: reference-collector state modifier ---------------------------------


def test_pose_state_modifier_uses_resolved_state_for_state_only_authoring() -> None:
    # State authored via the `state` carrier only (manifest /:cast_visible path)
    # must still surface in the reference modifiers, not just when it lands in
    # active_state_tag.
    cast_state = FrameCastVisible.model_construct(
        cast_id="c1", active_state_tag="base", state="bloodied", clothing_state="base",
    )
    result = pose_state_from_cast_state(cast_state)
    assert "state_tag:bloodied" in result["modifiers"]


def test_pose_state_modifier_omits_base_state() -> None:
    cast_state = FrameCastVisible.model_construct(
        cast_id="c1", active_state_tag="base", state="base", clothing_state="base",
    )
    result = pose_state_from_cast_state(cast_state)
    assert not any(m.startswith("state_tag:") for m in result["modifiers"])


# --- E1: onboarding style prefix --------------------------------------------


def test_prompt_style_fields_ignores_distrusted_visual_style_prefix() -> None:
    graph = NarrativeGraph.model_construct()
    graph.project = ProjectNode.model_construct(media_style="live_clear", media_style_prefix="")
    graph.visual = VisualDirection.model_construct(media_style="live_clear", style_prefix="LLM_AUTHORED_WRONG")

    fields = _prompt_style_fields(graph)

    # Must not fall through to the LLM-authored visual.style_prefix.
    assert fields["style_prefix"] == ""
    assert fields["media_style"] == "live_clear"


def test_prompt_style_fields_uses_authoritative_project_prefix() -> None:
    graph = NarrativeGraph.model_construct()
    graph.project = ProjectNode.model_construct(media_style="live_clear", media_style_prefix="ONBOARDING_PREFIX ")
    graph.visual = VisualDirection.model_construct(media_style="live_clear", style_prefix="LLM_AUTHORED_WRONG")

    fields = _prompt_style_fields(graph)

    assert fields["style_prefix"] == "ONBOARDING_PREFIX"


# --- E2: single source of truth for the style-prefix table ------------------


def test_create_project_shares_canonical_style_prefix_table() -> None:
    spec = importlib.util.spec_from_file_location(
        "create_project_under_test", REPO_ROOT / "scripts" / "create_project.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # The CLI must reuse the canonical (scrubbed) table, not a stale local copy.
    assert module.MEDIA_STYLE_PREFIX is MEDIA_STYLE_PREFIX


# --- D1: dialogue speaker packet covers every turn --------------------------


def test_video_packet_names_all_speakers_for_multi_turn_frame(tmp_path: Path) -> None:
    from tests.test_pipeline_smoke_e2e import build_live_smoke_graph
    from pipeline.graph.prompt_assembler.core import assemble_video_prompt
    from pipeline.graph.schema import CastNode, CastIdentity, CastVoice, NarrativeRole
    from pipeline.graph.schema_support import FrameDialogueTurn

    graph = build_live_smoke_graph(tmp_path)
    graph.cast["cast_ed"] = CastNode(
        cast_id="cast_ed",
        name="Ed",
        identity=CastIdentity(physical_description="tall man", wardrobe_description="grey coat"),
        voice=CastVoice(voice_description="gravel baritone", tone="calm", delivery_style="slow", tempo="slow"),
        role=NarrativeRole.SUPPORTING,
    )
    frame = graph.frames["f_001"]
    frame.cast_visible.append(FrameCastVisible(cast_id="cast_ed"))
    frame.dialogue = [
        FrameDialogueTurn(cast_id="cast_nova", speaker_tag="Nova", text="They moved the drop.", tone_delivery="clipped"),
        FrameDialogueTurn(cast_id="cast_ed", speaker_tag="Ed", text="Then we move too.", tone_delivery="calm"),
    ]
    # The frame scalar mirrors only the first turn ("Nova"); the packet must
    # still name every speaker, not just turn 0.
    frame.speaker_tag = "Nova"

    result = assemble_video_prompt(graph, "f_001")

    assert "Nova" in result["speaker_tag"]
    assert "Ed" in result["speaker_tag"]


# --- B3: prop reference falls back to the base image ------------------------


def test_prop_state_media_path_falls_back_to_base_image_for_missing_variant() -> None:
    prop = PropNode.model_construct(
        prop_id="locket", image_path="props/generated/locket.png", state_variants={}
    )
    # A non-base state with no generated variant must not vanish; it falls back
    # to the prop's base image so the prop keeps an identity reference.
    assert _prop_state_media_path(prop, "glowing_blue") == "props/generated/locket.png"


def test_prop_state_media_path_prefers_variant_when_present() -> None:
    from pipeline.graph.schema_support import PropStateVariant

    prop = PropNode.model_construct(
        prop_id="locket",
        image_path="props/generated/locket.png",
        state_variants={
            "glowing_blue": PropStateVariant.model_construct(
                state_tag="glowing_blue", media_path="props/variants/locket_glowing_blue.png"
            )
        },
    )
    assert _prop_state_media_path(prop, "glowing_blue") == "props/variants/locket_glowing_blue.png"


# --- D2: speaker cast_id back-filled from speaker_tag -----------------------


def test_backfill_dialogue_cast_id_from_speaker_name() -> None:
    graph = NarrativeGraph.model_construct()
    graph.cast = {"cast_nova": CastNode.model_construct(cast_id="cast_nova", name="Nova")}
    graph.frames = {
        "f1": _frame("f1", "s1", 1, dialogue=[
            FrameDialogueTurn(speaker_tag="Nova", text="They moved the drop."),
        ]),
    }
    graph.frame_order = ["f1"]

    changed = backfill_frame_dialogue_cast_ids(graph)

    assert changed == 1
    assert graph.frames["f1"].dialogue[0].cast_id == "cast_nova"


def test_backfill_dialogue_cast_id_accepts_speaker_tag_that_is_an_id() -> None:
    graph = NarrativeGraph.model_construct()
    graph.cast = {"cast_nova": CastNode.model_construct(cast_id="cast_nova", name="Nova")}
    graph.frames = {
        "f1": _frame("f1", "s1", 1, dialogue=[FrameDialogueTurn(speaker_tag="cast_nova", text="Hi")]),
    }
    graph.frame_order = ["f1"]

    backfill_frame_dialogue_cast_ids(graph)

    assert graph.frames["f1"].dialogue[0].cast_id == "cast_nova"


def test_backfill_dialogue_cast_id_skips_ambiguous_names() -> None:
    graph = NarrativeGraph.model_construct()
    graph.cast = {
        "cast_a": CastNode.model_construct(cast_id="cast_a", name="Sam"),
        "cast_b": CastNode.model_construct(cast_id="cast_b", name="Sam"),
    }
    graph.frames = {
        "f1": _frame("f1", "s1", 1, dialogue=[FrameDialogueTurn(speaker_tag="Sam", text="Hi")]),
    }
    graph.frame_order = ["f1"]

    changed = backfill_frame_dialogue_cast_ids(graph)

    assert changed == 0
    assert graph.frames["f1"].dialogue[0].cast_id == ""


# --- D3: dialogue-environment continuity ------------------------------------


def _medium_of(frame: FrameNode) -> str:
    return frame.dialogue_environment.medium or ""


def test_dialogue_environment_medium_forward_fills_within_scene() -> None:
    graph = NarrativeGraph.model_construct()
    graph.frames = {
        "f1": _frame("f1", "s1", 1,
                     dialogue=[FrameDialogueTurn(speaker_tag="Nova", text="Pick up.")],
                     dialogue_environment=FrameDialogueEnvironment(medium="phone")),
        "f2": _frame("f2", "s1", 2,
                     dialogue=[FrameDialogueTurn(speaker_tag="Nova", text="Still there?")],
                     dialogue_environment=FrameDialogueEnvironment()),
        "f3": _frame("f3", "s2", 3,
                     dialogue=[FrameDialogueTurn(speaker_tag="Nova", text="New scene.")],
                     dialogue_environment=FrameDialogueEnvironment()),
    }
    graph.frame_order = ["f1", "f2", "f3"]

    changed = propagate_dialogue_environment_continuity(graph)

    assert changed == 1
    assert _medium_of(graph.frames["f1"]) == "phone"
    # f2 omits the medium but the phone call persists within the scene.
    assert _medium_of(graph.frames["f2"]) == "phone"
    # New scene resets to neutral (unspecified).
    assert _medium_of(graph.frames["f3"]) == ""
