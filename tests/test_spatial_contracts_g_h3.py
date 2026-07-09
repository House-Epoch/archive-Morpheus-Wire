"""G-H3: morpheus_spatial_v1 fixtures load + validate on Morpheus side."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.spatial.contracts_v1 import (
    FIXTURE_NAMES,
    assert_all_valid,
    contracts_dir,
    load_fixture,
    validate_fixture,
)


def test_all_fixtures_present() -> None:
    root = contracts_dir()
    assert root.is_dir(), f"missing {root}"
    for name in FIXTURE_NAMES:
        assert (root / name).is_file(), name


def test_assert_all_valid() -> None:
    assert_all_valid()


def test_place_request_rejects_camera_kind() -> None:
    data = load_fixture("acts_place_request.json")
    # inject illegal camera
    bad = json.loads(json.dumps(data))
    bad["beats"][0]["cast"].append({"id": "cam_a", "kind": "camera", "name": "Cam"})
    errs = validate_fixture("acts_place_request.json", bad)
    assert any("camera" in e.lower() for e in errs)


def test_scope_is_draft_not_pin() -> None:
    resp = load_fixture("scope_scene_response.json")
    assert resp["status"] == "draft"
    assert "world_version" not in resp or not resp.get("world_version")
    errs = validate_fixture("scope_scene_response.json", resp)
    assert errs == []


def test_build_maps_locations() -> None:
    req = load_fixture("worlds_build_request.json")
    resp = load_fixture("worlds_build_response.json")
    loc_ids = {loc["id"] for loc in req["graph"]["locations"]}
    for loc in req["graph"]["locations"]:
        for sub in loc.get("sublocations") or []:
            loc_ids.add(sub["id"])
    mapped = set(resp["construct_ref_map"]) | set(resp.get("unmapped_location_ids") or [])
    assert loc_ids <= mapped


def test_error_envelope() -> None:
    err = load_fixture("error_camera_in_place.json")
    assert err["ok"] is False
    assert err["code"] == "CAMERA_IN_PLACE_FORM"
    assert validate_fixture("error_camera_in_place.json", err) == []


def test_versioning_doc_exists() -> None:
    root = contracts_dir()
    assert (root / "VERSIONING.md").is_file()
    assert (root / "README.md").is_file()
