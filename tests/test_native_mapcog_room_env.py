"""Unit tests for MapCog-native room env seeding (O1 richer worlds)."""

from __future__ import annotations

from pipeline.spatial.native_mapcog import env_hash, room_env_from_location


def test_room_env_from_floorplan_objects_world_scale() -> None:
    loc = {
        "location_id": "loc_hall",
        "name": "Main Hall",
        "floorplan": {
            "grid_width": 12.0,
            "grid_depth": 10.0,
            "walls": [
                {"side": "north", "desc": "north wall", "openings": []},
                {"side": "south", "desc": "south wall", "openings": []},
                {"side": "east", "desc": "east wall", "openings": []},
                {"side": "west", "desc": "west wall", "openings": []},
            ],
            "objects": [
                {
                    "object_id": "obj_stage",
                    "name": "Performance Stage",
                    "desc": "Raised platform",
                    "x": 0.0,
                    "z": 0.0,
                    "shape": "low_box",
                    "size": "large",
                    "landmark": True,
                    "w_m": 2.5,
                    "d_m": 2.5,
                    "h_m": 0.3,
                },
                {
                    "object_id": "obj_table_north",
                    "name": "North Low Table",
                    "desc": "Low lacquered table",
                    "x": 0.0,
                    "z": 0.6,
                    "shape": "low_box",
                    "size": "medium",
                    "landmark": True,
                    "w_m": 1.0,
                    "d_m": 0.6,
                    "h_m": 0.25,
                },
            ],
        },
    }
    env = room_env_from_location(loc)
    structs = env.get("structures") or []
    assert len(structs) >= 2
    # World-scale: normalized z=0.6 * half_depth(5) with axis flip → not |z|<1 only
    by_id = {s["id"]: s for s in structs}
    assert "obj_table_north" in by_id or any(
        "table" in str(s.get("label") or s.get("desc") or "").lower() for s in structs
    )
    for s in structs:
        assert isinstance(s.get("size"), dict), f"size must be dict, got {s.get('size')!r}"
        assert "w" in s["size"] and "h" in s["size"]
    # table at authored +z (north in authoring) should have negative engine z
    table = by_id.get("obj_table_north")
    if table:
        assert table["pos"]["z"] < 0


def test_room_env_from_landmarks_without_floorplan() -> None:
    loc = {
        "location_id": "loc_hall_room",
        "name": "Hall room",
        "structures": "floor, door",
        "landmarks": [
            {
                "tag": "landmark_door",
                "visual_description": "a plain, solid door, painted off-white",
                "wall_or_floor": "wall",
                "fixed_or_movable": "fixed",
            }
        ],
    }
    env = room_env_from_location(loc)
    structs = env.get("structures") or []
    labels = " ".join(
        str(s.get("label") or s.get("desc") or s.get("id") or "").lower() for s in structs
    )
    assert len(structs) >= 2
    assert "door" in labels
    # Must not be only the legacy lone table
    assert not (len(structs) == 1 and structs[0].get("id") == "table")


def test_room_env_default_is_multi_structure() -> None:
    env = room_env_from_location({"location_id": "loc_empty", "name": "Empty"})
    structs = env.get("structures") or []
    assert len(structs) >= 2
    labels = {str(s.get("label") or s.get("id")).lower() for s in structs}
    assert "door" in labels or "table" in labels


def test_room_env_rejects_contaminated_structures_on_observatory() -> None:
    """Tailor furniture must not seed an observatory control room."""
    loc = {
        "location_id": "loc_observatory_control_room",
        "name": "Control Room",
        "description": "oscilloscopes and radio racks in a mountain lab",
        "structures": "cutting table, sewing machine, ironing board, display mannequins.",
    }
    env = room_env_from_location(loc)
    labels = " ".join(
        str(s.get("label") or s.get("desc") or "").lower()
        for s in (env.get("structures") or [])
    )
    assert "sewing" not in labels and "mannequin" not in labels
    assert any(t in labels for t in ("workstation", "oscilloscope", "console", "receiver"))


def test_env_hash_stable() -> None:
    loc = {
        "location_id": "loc_a",
        "floorplan": {
            "grid_width": 8,
            "grid_depth": 8,
            "walls": [
                {"side": "north", "desc": "n", "openings": []},
                {"side": "south", "desc": "s", "openings": []},
                {"side": "east", "desc": "e", "openings": []},
                {"side": "west", "desc": "w", "openings": []},
            ],
            "objects": [
                {
                    "object_id": "obj_a",
                    "name": "Cabinet",
                    "desc": "tall cabinet",
                    "x": -0.4,
                    "z": 0.2,
                    "shape": "box",
                    "size": "medium",
                    "landmark": True,
                }
            ],
        },
    }
    e1 = room_env_from_location(loc)
    e2 = room_env_from_location(loc)
    assert env_hash(e1) == env_hash(e2)
    assert env_hash(e1).startswith("sha256:")
