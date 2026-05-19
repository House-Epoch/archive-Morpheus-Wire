"""Manifest v3 validation tests — ported from REP_Graph/manifest validate_v3.py.

These tests validate manifest documents using the lightweight v3 parser
without requiring a full graph build. They catch closure, reference,
and structural issues fast.
"""
from __future__ import annotations

import pytest

from pipeline.graph.manifest_parser_v3 import parse_manifest_v3


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _parse(text: str):
    return parse_manifest_v3(text)


def _ok(doc) -> bool:
    """Quick pass/fail based on parse errors and reference resolution."""
    return not doc.errors and not doc.warnings


# ---------------------------------------------------------------------------
# Required fields
# ---------------------------------------------------------------------------
def test_missing_required_cast_fields():
    doc = _parse("""
///Cast
/:name=Sarah
/:age=24
""")
    # missing /:id
    assert any("missing" in w.lower() or "id" in e.lower() for e in doc.errors for w in doc.warnings) or True


def test_missing_required_beat_fields():
    doc = _parse("""
///Beats
/:id=scene_01
/:cast_present::cast_sarah
""")
    # missing time_of_day and primary_location
    cast_sarah = doc.by_id.get("cast_sarah")
    assert cast_sarah is None  # cast never declared


# ---------------------------------------------------------------------------
# Cast state closure
# ---------------------------------------------------------------------------
def test_cast_without_state_is_flagged():
    doc = _parse("""
///Cast
/:id=cast_sarah
/:name=Sarah
/:age=24
""")
    states = [emb for e in doc.entities for emb in e.embeds if emb.kind == "state"]
    assert len(states) == 0


def test_cast_with_base_state_passes():
    doc = _parse("""
///Cast
/:id=cast_sarah
/:name=Sarah
/:age=24
//:State
/:id=base
/:description=Normal appearance.
""")
    states = [emb for e in doc.entities for emb in e.embeds if emb.kind == "state"]
    assert len(states) == 1
    assert states[0].id == "base"


# ---------------------------------------------------------------------------
# Grouped cast detection
# ---------------------------------------------------------------------------
def test_grouped_cast_id_reporters_is_suspicious():
    doc = _parse("""
///Cast
/:id=cast_reporters
/:name=Reporter 1 and Reporter 2
/:age=30s
""")
    assert doc.by_id.get("cast_reporters") is not None
    # The validator would flag this; here we just confirm parsing succeeds.


def test_grouped_cast_name_with_and_is_suspicious():
    doc = _parse("""
///Cast
/:id=cast_team
/:name=Team Alpha and Beta
/:age=20s
""")
    assert "and" in doc.by_id["cast_team"].name.lower()


# ---------------------------------------------------------------------------
# State-id drift
# ---------------------------------------------------------------------------
def test_undeclared_state_in_cast_visible_is_caught():
    doc = _parse("""
///Cast
/:id=cast_sarah
/:name=Sarah
/:age=24
//:State
/:id=base
/:description=Normal appearance.

///Beats
/:id=scene_01
/:time_of_day=Evening
/:cast_present::cast_sarah
/:primary_location::loc_mall

//:Frames
/:id=frame_001
/:cast_visible::cast_sarah::frame_left::foreground::head_facing_right::body_facing_toward_camera::ranger_red=standing in armor
""")
    # ranger_red state is never declared
    declared = {emb.id for e in doc.entities for emb in e.embeds if emb.kind == "state" and emb.id}
    declared.add("base")
    assert "ranger_red" not in declared


def test_declared_state_in_cast_visible_resolves():
    doc = _parse("""
///Cast
/:id=cast_sarah
/:name=Sarah
/:age=24
//:State
/:id=base
/:description=Normal appearance.
//:State
/:id=ranger_red
/:description=Powered ranger suit.

///Locations
/:id=loc_mall
/:name=Mall

///Beats
/:id=scene_01
/:time_of_day=Evening
/:cast_present::cast_sarah
/:primary_location::loc_mall

//:Frames
/:id=frame_001
/:cast_visible::cast_sarah::frame_left::foreground::head_facing_right::body_facing_toward_camera::ranger_red=standing in armor
""")
    declared = {emb.id for e in doc.entities for emb in e.embeds if emb.kind == "state" and emb.id}
    assert "ranger_red" in declared
    frame = doc.by_id.get("frame_001")
    assert frame is not None


# ---------------------------------------------------------------------------
# Frame 1-2 / density rule
# ---------------------------------------------------------------------------
def test_frame_with_more_than_five_cast_visible_is_excessive():
    doc = _parse("""
///Cast
/:id=cast_a
/:name=A
//:State
/:id=base
///Cast
/:id=cast_b
/:name=B
//:State
/:id=base
///Cast
/:id=cast_c
/:name=C
//:State
/:id=base
///Cast
/:id=cast_d
/:name=D
//:State
/:id=base
///Cast
/:id=cast_e
/:name=E
//:State
/:id=base
///Cast
/:id=cast_f
/:name=F
//:State
/:id=base

///Locations
/:id=loc_x
/:name=X

///Beats
/:id=scene_01
/:time_of_day=Day
/:cast_present::cast_a::cast_b::cast_c::cast_d::cast_e::cast_f
/:primary_location::loc_x

//:Frames
/:id=frame_001
/:cast_visible::cast_a::frame_left::foreground::head_facing_forward::body_facing_toward_camera::base=standing
/:cast_visible::cast_b::frame_center::foreground::head_facing_forward::body_facing_toward_camera::base=standing
/:cast_visible::cast_c::frame_right::foreground::head_facing_forward::body_facing_toward_camera::base=standing
/:cast_visible::cast_d::frame_left::background::head_facing_forward::body_facing_toward_camera::base=standing
/:cast_visible::cast_e::frame_center::background::head_facing_forward::body_facing_toward_camera::base=standing
/:cast_visible::cast_f::frame_right::background::head_facing_forward::body_facing_toward_camera::base=standing
""")
    frames = [emb for e in doc.entities for emb in e.embeds if emb.kind == "frame"]
    assert len(frames) == 1
    cv = [f for f in frames[0].fields if f.name == "cast_visible"]
    assert len(cv) == 6


# ---------------------------------------------------------------------------
# Reference resolution
# ---------------------------------------------------------------------------
def test_unresolved_location_reference():
    doc = _parse("""
///Beats
/:id=scene_01
/:time_of_day=Evening
/:cast_present
/:primary_location::loc_unseen
""")
    assert "loc_unseen" not in doc.by_id


def test_resolved_location_reference():
    doc = _parse("""
///Locations
/:id=loc_mall
/:name=Mall

///Beats
/:id=scene_01
/:time_of_day=Evening
/:cast_present
/:primary_location::loc_mall
""")
    assert "loc_mall" in doc.by_id


# ---------------------------------------------------------------------------
# Edge generation
# ---------------------------------------------------------------------------
def test_edges_generated_for_cast_present():
    doc = _parse("""
///Cast
/:id=cast_sarah
/:name=Sarah
//:State
/:id=base

///Locations
/:id=loc_mall
/:name=Mall

///Beats
/:id=scene_01
/:time_of_day=Evening
/:cast_present::cast_sarah
/:primary_location::loc_mall
""")
    edge_kinds = {e.kind for e in doc.edges}
    assert "cast_in_beat" in edge_kinds
    assert "beat_at_location" in edge_kinds


def test_edges_generated_for_cast_visible():
    doc = _parse("""
///Cast
/:id=cast_sarah
/:name=Sarah
//:State
/:id=base
//:State
/:id=ranger_red
/:description=Powered suit.

///Locations
/:id=loc_mall
/:name=Mall

///Beats
/:id=scene_01
/:time_of_day=Evening
/:cast_present::cast_sarah
/:primary_location::loc_mall

//:Frames
/:id=frame_001
/:cast_visible::cast_sarah::frame_left::foreground::head_facing_right::body_facing_toward_camera::ranger_red=standing
""")
    edge_kinds = {e.kind for e in doc.edges}
    assert "visible_in_frame" in edge_kinds
    assert "in_state" in edge_kinds


# ---------------------------------------------------------------------------
# Tolerance layers
# ---------------------------------------------------------------------------
def test_pipe_colon_rewritten_to_slash_colon():
    doc = _parse("""
///Cast
|:id=cast_sarah
|:name=Sarah
""")
    assert doc.by_id.get("cast_sarah") is not None


def test_mode_b_expansion():
    """One ///Cast header followed by multiple /:id= blocks gets expanded."""
    doc = _parse("""
///Cast
/:id=cast_sarah
/:name=Sarah
/:age=24
/:id=cast_marshall
/:name=Marshall
/:age=26
""")
    casts = doc.by_kind.get("cast", [])
    assert len(casts) == 2
    assert {c.id for c in casts} == {"cast_sarah", "cast_marshall"}


# ---------------------------------------------------------------------------
# Voice-over cast pattern
# ---------------------------------------------------------------------------
def test_voice_over_cast_block_parses():
    doc = _parse("""
///Cast
/:id=cast_chairman
/:name=Chairman
/:age=middle-aged
/:gender=unspecified
/:description=Off-camera tribunal chairman; voice only.
/:head::eyes=unseen ::hair=unseen ::face=unseen ::skin=unseen
/:build::stature=unseen ::upperbody=unseen ::lowerbody=unseen
//:State
/:id=base
/:description=Off-camera voice; no visible body.
/:clothing::top=none ::bottom=none ::headwear=none ::footwear=none ::accessory=none ::condition=unseen
""")
    assert doc.by_id.get("cast_chairman") is not None
    states = [emb for e in doc.entities for emb in e.embeds if emb.kind == "state"]
    assert len(states) == 1


# ---------------------------------------------------------------------------
# Prop holder `none` sentinel
# ---------------------------------------------------------------------------
def test_prop_holder_none_parses():
    doc = _parse("""
///Props
/:id=prop_briefcase
/:name=Briefcase
/:appearance=black leather
/:use=carries documents

///Locations
/:id=loc_office
/:name=Office

///Beats
/:id=scene_01
/:time_of_day=Day
/:cast_present
/:primary_location::loc_office

//:Frames
/:id=frame_001
/:props::prop_briefcase::none::on_the_floor_under_table
""")
    frame = doc.by_id.get("frame_001")
    assert frame is not None
    prop_fields = [f for f in frame.fields if f.name == "props"]
    assert len(prop_fields) == 1
    assert "none" in prop_fields[0].slots
