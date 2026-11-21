"""Story Atom cast age/state ID contract ↔ wire translate / UI / media paths."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from media.paths import cast_state_variant_rel, cast_variant_path


FIXTURE_SANDBOX = (
    Path(__file__).resolve().parent / "fixtures" / "storyatom_sandbox" / "blue-door-fixture"
)
CAST_GRAPH_EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "story_atom"
    / "engine"
    / "schemas"
    / "cast_graph_example.json"
)


def test_v15_event_tokens_reach_beats_and_frames() -> None:
    """A v1.5 beat's events are cids, and its state tokens are bare strings.

    translate keeps only dict events, so an unexpanded id list read as "this
    beat has no events": no cast_states, no prop_states, no dialogue_ids, and
    the beat action fell back to intent. The state token is a single string,
    which the list-only normalizer dropped. Frames name a sublocation directly
    (75 of 92 on the orchid-florist sandbox) and it was discarded, which is
    what kept the sublocation's authored degree views out of the prompt.
    """
    from pipeline.storyatom.v15_graph import (
        _normalize_cast_age_state_list,
        _normalize_prop_state_list,
        project_beats,
        project_frames,
    )

    # A bare token must normalize, not vanish.
    rows = _normalize_cast_age_state_list(
        "cast_mei at age_mei_adolescent in state_mei_rehearsal"
    )
    assert rows == [
        {
            "cast_id": "cast_mei",
            "age_id": "age_mei_adolescent",
            "state_id": "state_mei_rehearsal",
        }
    ]
    assert _normalize_prop_state_list("prop_letter in mode_letter_open")
    assert _normalize_cast_age_state_list("") == []

    graph = {
        "nodes": [
            {"cid": "beat_scene_0001_0001", "type": "beat", "fields": {
                "cid": "beat_scene_0001_0001", "scene_id": "scene_0001",
                "delivery_order": 1, "intent": "the intent",
                "events": ["evt_beat_scene_0001_0001_0001"],
                "dialogue": ["dlg_0001"]}},
            {"cid": "evt_beat_scene_0001_0001_0001", "type": "event", "fields": {
                "cid": "evt_beat_scene_0001_0001_0001",
                "description": "Madame Chou taps Mei's wrist twice.",
                "cast_age_state": "cast_mei at age_mei_adolescent in state_mei_rehearsal",
                "prop_state": "prop_letter in mode_letter_open",
                "location": "subloc_lu_xian_pavilion_mei_room",
                "edges": [{"to": "beat_scene_0001_0001", "type": "belongs_to"}]}},
            {"cid": "frame_scene_0001_0001", "type": "frame", "fields": {
                "cid": "frame_scene_0001_0001",
                "evt_id": "evt_beat_scene_0001_0001_0001",
                "location": "subloc_lu_xian_pavilion_mei_room",
                "composition": "the room", "shot": "wide", "angle": "level",
                "view": "rad_240",
                "light": {"hour": "dusk turning to night", "light": "lantern glow"},
                "weather": {"weather": "clear evening"}}},
        ],
        "edges": [],
    }

    beat = project_beats(graph)["by_scene"]["scene_0001"]["beats"][0]
    event = beat["events"][0]
    assert isinstance(event, dict), "event cids must expand to their evt_ node"
    assert event["description"] == "Madame Chou taps Mei's wrist twice."
    assert event["entities"]["present"]["cast_age_state"][0]["cast_id"] == "cast_mei"
    assert event["entities"]["present"]["prop_state"][0]["prop_id"] == "prop_letter"
    # The belongs_to edge list must not shadow the legacy edges dict.
    assert event["edges"] == {}

    frame = project_frames(graph)[0]
    assert frame["time_of_day"] == "dusk turning to night"
    assert frame["atmosphere"] == "lantern glow; clear evening"
    assert frame["location"] == "subloc_lu_xian_pavilion_mei_room"


def test_frame_selects_the_degree_view_its_shot_faces() -> None:
    """The SA view token IS the environment reference selector.

    media_runtime resolves selected_location_view_ids to that single camera
    view's asset and hands the model the one correct cell instead of the
    contact-sheet grid plate (six viewpoints, separator bands, baked corner
    labels). SA states the token on every frame (92/92) and it went nowhere,
    so the renderer fell back to the grid.
    """
    from pipeline.storyatom.v15_graph import project_scenes

    graph = {
        "nodes": [
            {"cid": "scene_0001", "type": "scene", "fields": {
                "cid": "scene_0001", "number": 1, "title": "the upper window",
                "events": ["chr_0001"]}},
            {"cid": "chr_0001", "type": "index", "fields": {
                "cid": "chr_0001", "line": "the pavilion is introduced",
                "participants": ["loc_lu_xian_pavilion", "cast_mei",
                                 "prop_jade_pin", "subloc_lu_xian_pavilion_mei_room"],
                "dialogue": ["dlg_0001"]}},
        ],
        "edges": [],
    }
    scene = project_scenes(graph)[0]
    # A scene states nothing itself; its chronicle rows carry all of it.
    assert scene["props_present"] == ["prop_jade_pin"]
    assert scene["sublocations"] == ["subloc_lu_xian_pavilion_mei_room"]
    assert scene["dialogue"] == ["dlg_0001"]
    assert scene["entities"]["props"] == ["prop_jade_pin"]


def test_comic_panels_and_trailer_cuts_map_like_film() -> None:
    """A comic panel and a trailer cut are the same shapes under other names.

    project_frames falls back to panel_ nodes and project_scenes to cut_ nodes,
    but the v1.5 field mappings had only been applied to the frame_ and scene_
    branches: panels reached the renderer with no hour and no atmosphere, and
    cuts carried no props, no sub-spaces and no dialogue.
    """
    from pipeline.storyatom.v15_graph import (
        load_project_graph,
        project_frames,
        project_scenes,
    )

    comic = {"nodes": [
        {"cid": "panel_p1_01", "type": "panel", "fields": {
            "cid": "panel_p1_01", "parent_page_id": "page_001",
            "composition": "Mei at the window", "location": "subloc_room",
            "light": {"hour": "dawn", "light": "grey light"},
            "weather": {"weather": "rain"},
            "cast_age_state": "cast_mei at age_mei_adult in state_mei_rehearsal"}},
    ], "edges": []}
    panel = project_frames(comic)[0]
    assert panel["time_of_day"] == "dawn"
    assert panel["atmosphere"] == "grey light; rain"
    assert panel["cast_age_state"][0]["cast_id"] == "cast_mei"

    trailer = {"nodes": [
        {"cid": "cut_0001", "type": "cut", "fields": {
            "cid": "cut_0001", "title": "the wager", "events": ["chr_0001"]}},
        {"cid": "chr_0001", "type": "index", "fields": {
            "cid": "chr_0001", "line": "the bet is made",
            "participants": ["loc_hall", "cast_mei", "prop_go_board", "subloc_booth"],
            "dialogue": ["dlg_0001"]}},
    ], "edges": []}
    cut = project_scenes(trailer)[0]
    assert cut["props_present"] == ["prop_go_board"]
    assert cut["sublocations"] == ["subloc_booth"]
    assert cut["dialogue"] == ["dlg_0001"]
    assert cut["cast_present"] == ["cast_mei"]
    assert cut["location"] == "loc_hall"


def test_a_scope_only_package_still_loads(tmp_path) -> None:
    """SA writes project_graph.json AND a scoped sibling; base stays preferred.

    Both translate to the same graph -- the scoped file only adds the wave-8/9
    media leaves translate does not read -- so this is a fallback so a package
    that wrote only the scoped export does not return None and fail the scope.
    """
    from pipeline.storyatom.v15_graph import load_project_graph

    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "project_graph.comic.json").write_text(
        json.dumps({"nodes": [{"cid": "panel_p1_01", "type": "panel", "fields": {}}]}),
        encoding="utf-8",
    )
    assert load_project_graph(tmp_path)["nodes"][0]["cid"] == "panel_p1_01"

    (graph_dir / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "frame_0001", "type": "frame", "fields": {}}]}),
        encoding="utf-8",
    )
    assert load_project_graph(tmp_path)["nodes"][0]["cid"] == "frame_0001"


def test_package_agent_prompt_is_what_gets_rendered() -> None:
    """Wave 8 assembles the prompt; Morpheus must feed it through.

    package_agent writes the prompt Story Atom intends a picture to be drawn
    from -- composition, focus, staging, the aesthetic register and its
    restraint clauses -- onto an image_ leaf keyed by ``picture``. Morpheus
    re-composed its own from shot/angle/view + composition, so the register and
    the restraint never reached the renderer. Those leaves live only in the
    scope-suffixed export, which is why the loader prefers it.
    """
    from pipeline.storyatom.v15_graph import _packaged_prompts, project_frames

    graph = {"nodes": [
        {"cid": "frame_scene_0001_0001", "type": "frame", "fields": {
            "cid": "frame_scene_0001_0001", "composition": "the canal",
            "shot": "wide", "angle": "level", "view": "rad_240"}},
        {"cid": "image_frame_scene_0001_0001", "type": "image", "fields": {
            "of": "media_frame_scene_0001_0001",
            "picture": "frame_scene_0001_0001", "kind": "image",
            "prompt": "composition\nthe canal\n\nregister (aes)\nlow warm light"}},
    ], "edges": []}

    assert _packaged_prompts(graph) == {
        "frame_scene_0001_0001": "composition\nthe canal\n\nregister (aes)\nlow warm light"
    }
    frame = project_frames(graph)[0]
    assert frame["packaged_prompt"].startswith("composition")
    assert "register (aes)" in frame["packaged_prompt"]

    # A package without wave-8 leaves leaves it empty, so translate falls back.
    del graph["nodes"][1]
    assert project_frames(graph)[0]["packaged_prompt"] == ""


def test_comic_page_number_and_sfx_come_from_the_authored_nodes() -> None:
    """SA authors the page (wave 4) and its panels' sfx; both were unread.

    The page number was parsed out of the panel cid, which gives up on a
    page_scene_0001_0002 style id, and sfx_lettering reached the panel row and
    stopped there, so no page ever carried onomatopoeia.
    """
    from pipeline.storyatom.v15_graph import project_frames

    graph = {"nodes": [
        {"cid": "page_0021", "type": "page", "fields": {
            "cid": "page_0021", "number": 21, "recto_verso": "recto",
            "panel_budget": 2, "dialogue": ["dlgx_chr_0031_0001"]}},
        {"cid": "panel_page_0021_0001", "type": "panel", "fields": {
            "cid": "panel_page_0021_0001", "page_id": "page_0021",
            "description": "the counting house", "location": "subloc_countinghouse",
            "cast_age_state": ["cast_ren at age_ren_grown in state_ren_walked"],
            "prop_state": ["prop_ledger in mode_ledger_shut"],
            "dialogue": [{"id": "dlgx_chr_0031_0001", "lettering": "balloon"}],
            "sfx_lettering": ["a low THUD against the counter"]}},
    ], "edges": []}

    panel = project_frames(graph)[0]
    assert panel["layout"]["page"] == 21
    assert panel["parent_page_id"] == "page_0021"
    assert panel["sfx_lettering"] == ["a low THUD against the counter"]
    # dlg_/dlgx_ ids survive with their lettering style.
    assert panel["dialogue"] == [{"id": "dlgx_chr_0031_0001", "lettering": "balloon"}]
    assert panel["cast_age_state"][0]["state_id"] == "state_ren_walked"
    assert panel["prop_state"][0]["state_id"] == "mode_ledger_shut"


def test_frame_inherits_extra_and_crowd_participants_from_its_chronicle() -> None:
    """A picture's evt_ pointer is canonical visibility when the frame is compact."""
    from pipeline.storyatom.v15_graph import project_frames

    graph = {"nodes": [
        {"cid": "chr_market_arrival", "type": "index", "fields": {
            "participants": ["xtr_porter", "crd_market", "cast_mei", "prop_basket"],
            "dialogue": ["dlg_market_001"],
        }},
        {"cid": "frame_market_arrival", "type": "frame", "fields": {
            "evt_id": "chr_market_arrival", "composition": "arrival at the market",
        }},
    ], "edges": []}

    frame = project_frames(graph)[0]
    assert {row["cast_id"] for row in frame["cast_age_state"]} == {
        "cast_mei", "xtr_porter", "crd_market",
    }
    assert frame["props"] == ["prop_basket"]
    assert frame["dialogue"] == ["dlg_market_001"]
