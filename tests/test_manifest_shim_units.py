"""Unit tests for the refactored manifest translation shim functions.

These tests exercise _manifest_build_name_map, _manifest_translate_entities,
and _manifest_translate_beats in isolation to ensure the refactoring preserved
all behavior.
"""
from __future__ import annotations

import pytest

from graph.cc_parser import (
    _parse_manifest_document,
    _manifest_build_name_map,
    _manifest_translate_entities,
    _manifest_translate_beats,
)


# ---------------------------------------------------------------------------
# Fixture: canonical manifest text
# ---------------------------------------------------------------------------
CANONICAL_MANIFEST = """
///Project
/:project_id=test_project
/:title=Test Project

///World
/:era=Contemporary, present day
/:description=Suburban America, summer afternoon
/:visuals=warm naturalistic light, mid-budget television register
/:culture=consumer mall culture, mid-twenties working class
//:Principles
/:rules=no supernatural elements; choices have economic weight
/:visuals=no high-contrast lighting; favor natural windows

///Cast
/:id=cast_sarah
/:name=Sarah
/:age=24
/:gender=F
/:head::eyes=hazel ::hair=auburn ::face=freckled
/:build::stature=5_6 ::upperbody=athletic ::lowerbody=lean
//:State
/:id=footlocker_uniform
/:name=Footlocker Uniform
/:clothing::top=striped_polo ::bottom=black_pants ::accessory=lanyard ::condition=fresh
//:State
/:id=casual_day1
/:name=Casual Day1
/:clothing::top=graphic_tee ::bottom=jeans ::accessory=sneakers ::condition=worn

///Cast
/:id=cast_marshall
/:name=Marshall
/:age=26
/:gender=M
/:head::eyes=brown ::hair=dark_short ::face=angular
/:build::stature=6_0 ::upperbody=lean ::lowerbody=long
//:State
/:id=casual_day1
/:name=Casual Day1
/:clothing::top=hoodie ::bottom=jeans ::accessory=sneakers ::condition=worn

///Locations
/:id=loc_mall
/:name=Mall
/:size=large
/:structures=two-story open quad with escalator
/:appearance=iridescent windows, mid-day natural light
/:views::north_facing=food_court ::south_facing=main_entrance ::east_facing=fountain ::west_facing=cinema
//:Sub_Locations
/:id=loc_mall_lower_floor
/:name=Lower Floor
/:size=medium
/:structure=open quad with seating and kiosks
/:appearance=tile floor, fountain centerpiece, escalator midground

///Props
/:id=prop_sarah_phone
/:name=Sarah Phone
/:appearance=modern smartphone, cracked screen
/:use=calls, messaging, navigating

///Props
/:id=prop_marshall_phone
/:name=Marshall Phone
/:appearance=modern smartphone, plain case
/:use=calls, messaging

///Beats
/:id=scene_01
/:title=Mall Eye Contact
/:time_of_day=Evening
/:cast_present::cast_sarah::cast_marshall
/:primary_location::loc_mall_lower_floor
/:props_present::prop_sarah_phone::prop_marshall_phone

//:Frames
/:id=frame_001
/:cast_visible::cast_sarah::left_of_frame::distant::head_facing:right::body_facing:toward_camera::footlocker_uniform=holding her phone walking through mall noticing Marshall
/:cast_visible::cast_marshall::center_frame::medium::head_facing:left::body_facing:back_to_camera::casual_day1=people watching at the mall until he notices Sarah walking by and meets her eyes
/:location::loc_mall_lower_floor
/:props::prop_sarah_phone::cast_sarah::holding
/:dialogue::cast_sarah::hurried_annoyed=Yeah ma, I just got off work, I'll pick up the dry cleaning on the way home
/:background_visual_description::busy_chatter::crowd_atmosphere=busy mall with escalator midground, open quad with seating and kiosks
/:sfx_description=loud busy chatter from large crowds
/:shot_description=wide-angle distant shot of Sarah walking from escalator while talking to her mother, locking eyes with Marshall lounging on fountainside
/:lighting::iridescent::natural_window_light::emotion=casual_busy_day
"""


@pytest.fixture
def canonical_doc():
    return _parse_manifest_document(CANONICAL_MANIFEST)


@pytest.fixture
def canonical_maps(canonical_doc):
    return _manifest_build_name_map(canonical_doc)


# ---------------------------------------------------------------------------
# _manifest_build_name_map
# ---------------------------------------------------------------------------
def test_build_name_map_cast_resolution(canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    assert name_map["cast_sarah"] == "cast_sarah"
    assert name_map["sarah"] == "cast_sarah"
    assert name_map["cast_marshall"] == "cast_marshall"
    assert name_map["marshall"] == "cast_marshall"


def test_build_name_map_location_resolution(canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    assert name_map["loc_mall"] == "loc_mall"
    assert name_map["mall"] == "loc_mall"
    assert name_map["loc_mall_lower_floor"] == "loc_mall_lower_floor"
    assert name_map["lower_floor"] == "loc_mall_lower_floor"


def test_build_name_map_prop_resolution(canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    assert name_map["prop_sarah_phone"] == "prop_sarah_phone"
    assert name_map["sarah_phone"] == "prop_sarah_phone"
    assert name_map["prop_marshall_phone"] == "prop_marshall_phone"


def test_build_name_map_cast_meta(canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    assert "cast_sarah" in cast_meta
    assert cast_meta["cast_sarah"]["name"] == "Sarah"
    assert "cast_marshall" in cast_meta
    assert cast_meta["cast_marshall"]["name"] == "Marshall"


def test_build_name_map_loc_meta(canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    assert "loc_mall" in loc_meta
    assert loc_meta["loc_mall"]["name"] == "Mall"


def test_build_name_map_prop_meta(canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    assert "prop_sarah_phone" in prop_meta
    assert prop_meta["prop_sarah_phone"]["name"] == "Sarah Phone"


# ---------------------------------------------------------------------------
# _manifest_translate_entities
# ---------------------------------------------------------------------------
def test_translate_entities_produces_setting(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton = _manifest_translate_entities(canonical_doc, name_map, cast_meta, loc_meta, prop_meta)
    assert any("///SETTING:" in line for line in skeleton)
    assert any("world_description=Suburban America" in line for line in skeleton)


def test_translate_entities_produces_cast(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton = _manifest_translate_entities(canonical_doc, name_map, cast_meta, loc_meta, prop_meta)
    cast_lines = [line for line in skeleton if "///CAST:" in line]
    assert len(cast_lines) == 2
    assert any("cast_sarah" in line for line in cast_lines)
    assert any("cast_marshall" in line for line in cast_lines)


def test_translate_entities_cast_has_state_variants(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton = _manifest_translate_entities(canonical_doc, name_map, cast_meta, loc_meta, prop_meta)
    variant_lines = [line for line in skeleton if "[//:variants" in line]
    assert len(variant_lines) == 3  # sarah has 2 states, marshall has 1


def test_translate_entities_produces_location(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton = _manifest_translate_entities(canonical_doc, name_map, cast_meta, loc_meta, prop_meta)
    loc_lines = [line for line in skeleton if "///LOCATION:" in line]
    assert len(loc_lines) == 1
    assert any("loc_mall" in line for line in loc_lines)


def test_translate_entities_location_has_sublocations(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton = _manifest_translate_entities(canonical_doc, name_map, cast_meta, loc_meta, prop_meta)
    subloc_lines = [line for line in skeleton if "[//:sublocations" in line]
    assert len(subloc_lines) == 1


def test_translate_entities_produces_props(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton = _manifest_translate_entities(canonical_doc, name_map, cast_meta, loc_meta, prop_meta)
    prop_lines = [line for line in skeleton if "///PROP:" in line]
    assert len(prop_lines) == 2


# ---------------------------------------------------------------------------
# _manifest_translate_beats
# ---------------------------------------------------------------------------
def test_translate_beats_produces_beat_lines(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton: list[str] = []
    creative = _manifest_translate_beats(canonical_doc, name_map, cast_meta, loc_meta, prop_meta, [], skeleton)
    assert any("///BEAT:" in line for line in creative)
    assert any("scene_01" in line for line in creative)


def test_translate_beats_appends_beats_to_skeleton(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton: list[str] = []
    _manifest_translate_beats(canonical_doc, name_map, cast_meta, loc_meta, prop_meta, [], skeleton)
    assert any("///BEAT:" in line for line in skeleton)


def test_translate_beats_produces_frame_markers(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton: list[str] = []
    creative = _manifest_translate_beats(canonical_doc, name_map, cast_meta, loc_meta, prop_meta, [], skeleton)
    # Frame markers start with "/// cast:" or similar
    assert any("cast_sarah" in line and "cast_marshall" in line for line in creative)


def test_translate_beats_produces_dialogue_blocks(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton: list[str] = []
    creative = _manifest_translate_beats(canonical_doc, name_map, cast_meta, loc_meta, prop_meta, [], skeleton)
    assert any("SARAH" in line for line in creative)
    assert any("dry cleaning" in line for line in creative)


def test_translate_beats_produces_frame_contracts(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton: list[str] = []
    creative = _manifest_translate_beats(canonical_doc, name_map, cast_meta, loc_meta, prop_meta, [], skeleton)
    assert any("///FRAME_CONTRACT:" in line for line in creative)
    assert any("beat_id=scene_01" in line for line in creative)
    assert any("composition.angle" in line for line in creative)
    assert any("environment.lighting.direction" in line for line in creative)


def test_translate_beats_resolves_cast_state_tags(canonical_doc, canonical_maps):
    name_map, cast_meta, loc_meta, prop_meta = canonical_maps
    skeleton: list[str] = []
    creative = _manifest_translate_beats(canonical_doc, name_map, cast_meta, loc_meta, prop_meta, [], skeleton)
    assert any("footlocker_uniform" in line for line in creative)
    assert any("casual_day1" in line for line in creative)


# ---------------------------------------------------------------------------
# End-to-end: _manifest_legacy_from_document wrapper
# ---------------------------------------------------------------------------
def test_legacy_wrapper_returns_two_strings():
    from graph.cc_parser import _manifest_legacy_from_document
    warnings: list[str] = []
    skeleton, creative = _manifest_legacy_from_document(CANONICAL_MANIFEST, warnings)
    assert isinstance(skeleton, str)
    assert isinstance(creative, str)
    assert len(skeleton) > 0
    assert len(creative) > 0
    assert "///CAST:" in skeleton
    assert "///BEAT:" in skeleton
    assert "///FRAME_CONTRACT:" in creative
