"""Part B revival: the constrained, happenings-only ``background_visual`` field.

Covers the contract from docs/archive/location_integration_plan.md Part B:
  * the field exists on FrameNode / VideoPromptNode and round-trips;
  * the legacy ``/:background_visual_description`` manifest marker populates it
    end-to-end through the parser (the "re-point the existing plumbing" claim);
  * it is composed as an overlay AFTER the locked location view, never before;
  * it is NOT treated as a location invariant (transient, not static);
  * the validator guardrail flags location-geometry vocabulary leaking in.
"""

from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import ModuleType

import pytest

from pipeline.graph.parser import parse_cc_output
from pipeline.graph.prompt_assembler import assemble_image_prompt
from pipeline.graph.schema import FrameNode, ProjectNode, VideoPromptNode
from pipeline.graph.api import _build_background_lines, _build_location_invariants


_SKILL_PATH = (
    Path(__file__).resolve().parent.parent
    / "pipeline" / "agent" / "skills" / "graph_validate_video_direction"
)


def _load_skill() -> ModuleType:
    loader = SourceFileLoader("graph_validate_video_direction", str(_SKILL_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #

def test_framenode_has_background_visual_and_roundtrips() -> None:
    frame = FrameNode(
        frame_id="f_001", scene_id="s1", sequence_index=0,
        background_visual="dense festival crowd, drifting smoke at dusk",
    )
    assert frame.background_visual == "dense festival crowd, drifting smoke at dusk"
    again = FrameNode.model_validate(frame.model_dump())
    assert again.background_visual == frame.background_visual


def test_videopromptnode_carries_background_visual_in_source_order() -> None:
    node = VideoPromptNode(video_prompt_id="v1")
    assert hasattr(node, "background_visual")
    assert "background_visual" in node.source_order


# --------------------------------------------------------------------------- #
# api atmosphere composition / one-owner separation
# --------------------------------------------------------------------------- #

def test_background_visual_joins_atmosphere_lines() -> None:
    frame = FrameNode(
        frame_id="f_001", scene_id="s1", sequence_index=0,
        background_visual="market crowd thins as rain begins",
    )
    lines = _build_background_lines(frame, {})
    assert any("market crowd thins as rain begins" in ln for ln in lines)


def test_background_visual_is_not_a_location_invariant(tmp_path: Path) -> None:
    # The static room owns geometry; background_visual is transient and must
    # never be promoted into the location invariants.
    graph = _parse(tmp_path)
    fid = graph.frame_order[0]
    frame = graph.frames[fid]
    frame.background_visual = "a passing parade with confetti"
    invariants = _build_location_invariants(graph, frame, {}, None)
    assert not any("parade" in str(item) for item in invariants)


# --------------------------------------------------------------------------- #
# Validator guardrail
# --------------------------------------------------------------------------- #

def test_guardrail_flags_location_geometry_and_passes_happenings() -> None:
    skill = _load_skill()
    leaks = skill._background_visual_location_leaks(
        "a brick wall with tall windows behind the cheering crowd"
    )
    assert "wall" in leaks and "windows" in leaks
    assert skill._background_visual_location_leaks(
        "dense festival crowd, drifting smoke, warm dusk light"
    ) == []


def test_guardrail_field_is_not_required_so_fix_never_crashes() -> None:
    # Re-adding it to REQUIRED_FRAME_DIRECTION_FIELDS is what crashed phase_3
    # historically (commit 2118aece). It must stay OUT of the required set.
    skill = _load_skill()
    assert "background_visual" not in skill.REQUIRED_FRAME_DIRECTION_FIELDS


# --------------------------------------------------------------------------- #
# End-to-end: marker -> field -> overlay AFTER the locked view
# --------------------------------------------------------------------------- #

_MANIFEST = "\n".join([
    "///Project",
    "/:project_id=project_bv_test",
    "/:title=BV Revival Test",
    "",
    "///World",
    "/:era=present day",
    "/:description=realistic city mall romance with casual public movement",
    "/:visuals=bright storefronts, reflective tile, fountain spray, afternoon skylight",
    "/:culture=American suburban mall culture",
    "",
    "///VisualDirection",
    "/:media_style=live_clear",
    "/:style_prefix=clean live-action mall cinematography",
    "",
    "///Cast",
    "/:id=cast_sarah",
    "/:name=Sarah",
    "/:age=early 20s",
    "/:gender=woman",
    "/:description=Sarah is leaving work and trying to get home.",
    "/:head::eyes=brown eyes ::hair=black shoulder-length hair ::face=focused, tired face",
    "/:build::stature=average height ::upperbody=slim upper body ::lowerbody=active stance",
    "//:State",
    "/:id=footlocker_uniform",
    "/:name=Footlocker Uniform",
    "/:description=Sarah's red work shirt state after a retail shift.",
    "/:clothing::top=red Footlocker polo ::bottom=black pants ::accessory=name tag ::condition=clean after work",
    "",
    "///Locations",
    "/:id=loc_mall",
    "/:name=Mall",
    "/:size=large two-story indoor mall",
    "/:structures=fountain, escalators, kiosks, glass railings, open quad seating",
    "/:appearance=polished bright commercial interior with moving crowds",
    "/:views::north_facing=escalators and upper-level railings ::south_facing=fountain and seating ::east_facing=storefront corridor ::west_facing=kiosk lane",
    "//:Sub_Locations",
    "/:id=loc_mall_lower_floor",
    "/:name=Lower Floor",
    "/:size=open central lower floor",
    "/:structure=fountain court below the escalators",
    "/:appearance=busy tiled floor with benches and mall kiosks",
    "/:views::north_facing=escalator landing ::south_facing=fountain seating ::east_facing=shoe stores ::west_facing=food court signs",
    "",
    "///Beats",
    "/:id=scene_01",
    "/:title=Mall Eye Contact",
    "/:time_of_day=Evening",
    "/:cast_present::cast_sarah",
    "/:primary_location::loc_mall_lower_floor",
    "",
    "//:Frames",
    "/:id=frame_001",
    "/:cast_visible::cast_sarah::left of frame::distant::head facing right::body facing toward camera::footlocker_uniform=walking through the mall and noticing someone",
    "/:location::loc_mall::loc_mall_lower_floor",
    "/:background_visual_description::busy chatter::crowd atmosphere=a dense evening crowd drifts past with shopping bags as warm light fades",
    "/:sfx_description=register beeps and overlapping mall footsteps",
    "/:atmospheric_sound_description=warm public mall ambience",
    "/:shot_description=distant wide angle shot of Sarah walking away from the escalator",
    "/:emotion=hurried recognition",
]) + "\n"


def _parse(tmp_path: Path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "manifest.md").write_text(_MANIFEST, encoding="utf-8")
    return parse_cc_output(tmp_path, ProjectNode(project_id="bv-test", title="BV Test"))


def test_marker_populates_background_visual_end_to_end(tmp_path: Path) -> None:
    graph = _parse(tmp_path)
    assert graph.frame_order, "manifest produced no frames"
    fid = graph.frame_order[0]
    frame = graph.frames[fid]
    assert frame.background_visual, "background_visual was not populated from the marker"
    assert "crowd" in frame.background_visual.lower()


def test_overlay_is_composed_after_the_locked_location_view(tmp_path: Path) -> None:
    graph = _parse(tmp_path)
    fid = graph.frame_order[0]
    # Force a known happenings value so the overlay section is non-empty.
    graph.frames[fid].background_visual = "a dense evening crowd drifts past at dusk"
    result = assemble_image_prompt(graph, fid, tmp_path)
    prompt = result["prompt"]
    locked_idx = prompt.find("CAMERA FACING + LOCATION VIEW (locked)")
    overlay_idx = prompt.find("ATMOSPHERE / HAPPENINGS OVERLAY")
    assert locked_idx != -1, "locked location view section missing"
    assert overlay_idx != -1, "happenings overlay section missing"
    assert overlay_idx > locked_idx, "overlay must come AFTER the locked location view"
    assert "a dense evening crowd drifts past at dusk" in prompt
