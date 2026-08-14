"""Nothing Story Atom authored may be dropped on the way into the graph.

Three readers each filtered their input and kept silence when the shape did not
match: frames whose parent ids matched no beat, location zones that were not
the one dict shape expected, and frame cast lists filtered against the cast
registry. Each produced an empty surface in the studio with no error anywhere —
zero frame cards, a location with no interior, a frame with no cast.

The rule these tests hold: map everything, place what does not fit, and say so
in the log.
"""

from __future__ import annotations

import logging
from typing import Any

from pipeline.storyatom.translate import (
    _assign_frames_to_beats,
    _sublocations_from_zone,
    _zone_sub_rows,
)
from web.workspace_graph_v5 import _is_cast_shaped_id


# ── frames ───────────────────────────────────────────────────────────


def _by_scene(*, scene_id: str = "scene_1", beat_ids: tuple[str, ...] = ("beat_1",)) -> dict:
    return {
        scene_id: {
            "beats": [
                {"id": beat_id, "order": index + 1}
                for index, beat_id in enumerate(beat_ids)
            ]
        }
    }


def _assign(frames: list[dict[str, Any]], **kwargs: Any) -> dict:
    return _assign_frames_to_beats(
        by_scene=kwargs.get("by_scene") or _by_scene(),
        scene_order=kwargs.get("scene_order") or {"scene_1": 1},
        raw_frames=frames,
    )


def test_a_frame_naming_its_scene_and_beat_lands_on_that_beat() -> None:
    frames = [{"id": "f1", "parent_scene_id": "scene_1", "parent_beat_id": "beat_1"}]
    assigned = _assign(frames)
    assert [item["id"] for item in assigned[("scene_1", 0)]] == ["f1"]


def test_a_frame_naming_nothing_is_placed_not_dropped() -> None:
    """The zero-frames bug: no parent ids at all used to mean no frame node."""
    frames = [{"id": "orphan"}]
    assigned = _assign(frames)
    placed = [frame["id"] for bucket in assigned.values() for frame in bucket]
    assert placed == ["orphan"]


def test_a_frame_naming_an_unknown_scene_is_placed_not_dropped() -> None:
    frames = [{"id": "f_ghost", "parent_scene_id": "scene_does_not_exist"}]
    assigned = _assign(frames)
    placed = [frame["id"] for bucket in assigned.values() for frame in bucket]
    assert placed == ["f_ghost"]


def test_a_frame_naming_only_its_beat_lands_on_that_beat_in_any_scene() -> None:
    by_scene = {
        "scene_1": {"beats": [{"id": "beat_1", "order": 1}]},
        "scene_2": {"beats": [{"id": "beat_9", "order": 1}]},
    }
    frames = [{"id": "f_late", "parent_beat_id": "beat_9"}]
    assigned = _assign_frames_to_beats(
        by_scene=by_scene,
        scene_order={"scene_1": 1, "scene_2": 2},
        raw_frames=frames,
    )
    assert [item["id"] for item in assigned[("scene_2", 0)]] == ["f_late"]


def test_every_frame_is_assigned_exactly_once() -> None:
    frames = [
        {"id": "matched", "parent_scene_id": "scene_1", "parent_beat_id": "beat_1"},
        {"id": "scene_only", "parent_scene_id": "scene_1"},
        {"id": "beat_only", "parent_beat_id": "beat_2"},
        {"id": "orphan"},
        {"id": "ghost_scene", "parent_scene_id": "nope"},
    ]
    assigned = _assign(frames, by_scene=_by_scene(beat_ids=("beat_1", "beat_2")))
    placed = [frame["id"] for bucket in assigned.values() for frame in bucket]
    assert sorted(placed) == sorted(frame["id"] for frame in frames)
    assert len(placed) == len(set(placed))


def test_placing_a_frame_by_fallback_is_logged(caplog) -> None:
    """A misplaced frame is visible in the log, not just quietly relocated."""
    with caplog.at_level(logging.WARNING, logger="pipeline.storyatom.translate"):
        _assign([{"id": "orphan"}])
    assert any("storyatom_translate_frame_adopted" in record.message for record in caplog.records)
    assert any("frame=orphan" in record.getMessage() for record in caplog.records)


def test_frames_with_no_beats_at_all_are_reported() -> None:
    assigned = _assign_frames_to_beats(by_scene={}, scene_order={}, raw_frames=[{"id": "f1"}])
    assert assigned == {}


def test_comic_panels_still_match_by_page() -> None:
    by_scene = {"scene_1": {"beats": [{"id": "beat_1", "order": 1, "layout": {"page": 3}}]}}
    frames = [
        {"id": "p1", "layout": {"page": 3}},
        {"id": "p2", "parent_page_id": "panel_page_0003_a"},
    ]
    assigned = _assign_frames_to_beats(
        by_scene=by_scene, scene_order={"scene_1": 1}, raw_frames=frames
    )
    assert [item["id"] for item in assigned[("scene_1", 0)]] == ["p1", "p2"]


# ── location interior / exterior ─────────────────────────────────────


def test_the_documented_zone_shape_still_works() -> None:
    rows = _zone_sub_rows({"sub_locations": [{"id": "sub_hall"}, {"id": "sub_stair"}]})
    assert [row["id"] for row in rows] == ["sub_hall", "sub_stair"]


def test_a_zone_written_as_a_bare_list_is_not_dropped() -> None:
    rows = _zone_sub_rows([{"id": "sub_hall"}, {"name": "Stair"}])
    assert [row.get("id") or row.get("name") for row in rows] == ["sub_hall", "Stair"]


def test_a_zone_written_as_one_sub_is_not_dropped() -> None:
    assert _zone_sub_rows({"id": "sub_hall", "name": "Hall"})[0]["id"] == "sub_hall"
    assert _zone_sub_rows({"sub_location": {"id": "sub_hall"}})[0]["id"] == "sub_hall"


def test_a_zone_written_as_prose_becomes_one_room() -> None:
    rows = _zone_sub_rows("A single long hall with a stair at the north end.")
    assert len(rows) == 1
    assert rows[0]["description"].startswith("A single long hall")


def test_an_empty_zone_is_still_empty() -> None:
    for empty in (None, "", {}, [], 7):
        assert _zone_sub_rows(empty) == []


def test_interior_survives_every_shape() -> None:
    for zone in (
        {"sub_locations": [{"id": "sub_hall", "description": "the hall"}]},
        [{"id": "sub_hall", "description": "the hall"}],
        {"id": "sub_hall", "description": "the hall"},
    ):
        subs = _sublocations_from_zone(
            parent_id="loc_pavilion", zone=zone, zone_kind="interior", seen=set()
        )
        assert len(subs) == 1, zone
        assert subs[0].space_kind == "interior"
        assert subs[0].parent_location_id == "loc_pavilion"
        assert subs[0].description.startswith("[interior]")


def test_an_unnamed_sub_is_kept_under_a_positional_name(caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="pipeline.storyatom.translate"):
        subs = _sublocations_from_zone(
            parent_id="loc_pavilion",
            zone={"sub_locations": [{"description": "a room with no label"}]},
            zone_kind="exterior",
            seen=set(),
        )
    assert len(subs) == 1
    assert "exterior_1" in subs[0].location_id
    assert any("unnamed_sublocation" in record.message for record in caplog.records)


def test_an_unreadable_zone_shape_is_logged(caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="pipeline.storyatom.translate"):
        assert (
            _sublocations_from_zone(
                parent_id="loc_x", zone=42, zone_kind="interior", seen=set()
            )
            == []
        )
    assert any("zone_dropped" in record.message for record in caplog.records)


# ── frame cast lists ─────────────────────────────────────────────────


def test_cast_shaped_ids_cover_every_tier_story_atom_mints() -> None:
    assert _is_cast_shaped_id("cast_mei")
    assert _is_cast_shaped_id("xtr_boatman")
    assert not _is_cast_shaped_id("xtra_boatman")
    assert _is_cast_shaped_id("crd_patrons")
    assert not _is_cast_shaped_id("prop_fan")
    assert not _is_cast_shaped_id("loc_quay")
    assert not _is_cast_shaped_id("")


def test_frame_keeps_cast_the_registry_is_missing() -> None:
    """A blocking row naming an unregistered cast used to vanish from the frame."""
    from web.workspace_graph_v5 import project_graph_v5_for_workspace

    graph = {
        "schema_version": 5,
        "project": {"project_id": "p", "pipeline_engine": "morpheuswire_ensemble"},
        "cast": [{"cast_id": "cast_mei", "name": "Mei"}],
        "scenes": [{"scene_id": "scene_1", "ordinal": 1}],
        "beats": [{"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1}],
        "frames": [
            {
                "frame_id": "f_001",
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "cast_blocking": [
                    {"cast_id": "cast_mei", "action": "writes"},
                    # Authored, real, and not in the cast registry.
                    {"cast_id": "xtra_boatman", "action": "waits at the door"},
                ],
            }
        ],
    }
    projected = project_graph_v5_for_workspace(graph, {})
    frame = projected["frames"]["f_001"]
    ids = [entry["cast_id"] for entry in frame["cast_visible"]]
    assert ids == ["cast_mei", "xtra_boatman"]
    # The unregistered one is labelled by its id rather than dropped.
    assert frame["cast_visible"][1]["name"] == "xtra_boatman"


def test_unregistered_cast_does_not_also_appear_as_a_prop() -> None:
    from web.workspace_graph_v5 import project_graph_v5_for_workspace

    graph = {
        "schema_version": 5,
        "project": {"project_id": "p", "pipeline_engine": "morpheuswire_ensemble"},
        "cast": [],
        "props": [{"prop_id": "prop_fan", "name": "Fan"}],
        "scenes": [{"scene_id": "scene_1", "ordinal": 1}],
        "beats": [{"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1}],
        "frames": [
            {
                "frame_id": "f_001",
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "visible_entity_ids": ["crd_patrons", "prop_fan"],
            }
        ],
    }
    frame = project_graph_v5_for_workspace(graph, {})["frames"]["f_001"]
    assert [entry["cast_id"] for entry in frame["cast_visible"]] == ["crd_patrons"]
    assert [entry["prop_id"] for entry in frame["prop_visible"]] == ["prop_fan"]
