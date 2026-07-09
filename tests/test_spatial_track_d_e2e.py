"""Track D e2e soft path: claim graph → Gate B world pin → place/cam → act_frame.

No live MapCog required. Proves production-test path with spatial soft-mock.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from pipeline.phases.phase_1_claim import run_claim_mode_phase1
from pipeline.spatial.frame_act_form import (
    PlaceFormValidationError,
    build_place_form_for_frame,
    validate_place_form,
)
from pipeline.spatial.gates import approve_graph_gate_b, approve_scene_gate_a
from pipeline.spatial.location_map import validate_construct_ref_map
from pipeline.spatial.stamp_policy import (
    apply_stamp_policy_to_continuity_prompt,
    prior_frame_may_override_geometry,
)
from pipeline.spatial.world_export import load_world_pin, run_world_build
from pipeline.graph.store import GraphStore

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "claims"


def _claim_project(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "claim")
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_ENRICH_MOCK", "1")
    monkeypatch.delenv("MORPHEUSWIRE_MAPCOG_URL", raising=False)
    monkeypatch.delenv("MAPCOG_URL", raising=False)
    proj = tmp_path / "d_e2e"
    (proj / "source_files").mkdir(parents=True)
    (proj / "source_files" / "story.txt").write_text(
        "LIN at the customs desk.\nBRANT on the quay.\n", encoding="utf-8"
    )
    claims = proj / "creative_output" / "claims"
    claims.mkdir(parents=True)
    shutil.copy(FIXTURES / "canned_bible.json", claims / "bible_claim.json")
    shutil.copy(FIXTURES / "canned_story.json", claims / "story_claim.json")
    run_claim_mode_phase1(proj, allow_llm=False, project_id="d_e2e")
    return proj


def test_place_form_rejects_cameras() -> None:
    bad = {
        "act": {
            "act_instance": {
                "items": [{"id": "cam_a", "kind": "camera", "name": "Cam"}],
                "beats": [],
            }
        }
    }
    try:
        validate_place_form(bad)
        assert False, "expected CAMERA_IN_PLACE_FORM"
    except PlaceFormValidationError as exc:
        assert exc.code == "CAMERA_IN_PLACE_FORM"


def test_full_soft_spatial_pipeline(tmp_path: Path, monkeypatch) -> None:
    proj = _claim_project(tmp_path, monkeypatch)
    store = GraphStore(proj)
    graph = store.load()

    # Gate A does not set world pin
    a = approve_scene_gate_a(proj, "beat_001", graph=graph, force_s0_status="draft")
    assert a["status"] == "approved"
    assert load_world_pin(proj) == {} or not load_world_pin(proj).get("world_version")

    # Gate B: mock pin + acts
    b = approve_graph_gate_b(proj, graph=graph, run_acts=True)
    assert b["ok"] is True
    assert b.get("phase2Allowed") is True
    pin = load_world_pin(proj)
    assert pin.get("construct_ref_map")
    assert pin.get("world_version") is not None

    # G-M3: locations mapped (or report missing without raise when fail_closed False)
    report = validate_construct_ref_map(
        graph, pin.get("construct_ref_map") or {}, fail_closed=False
    )
    assert "required" in report

    # Place form no cameras
    fid = list(graph.frame_order or graph.frames.keys())[0]
    form = build_place_form_for_frame(
        graph, fid, world_version=pin["world_version"], construct_ref_map=pin["construct_ref_map"]
    )
    validate_place_form(form)

    # act_frame written
    graph2 = store.load()
    stamped = 0
    for fid, fr in graph2.frames.items():
        ref = getattr(fr, "act_frame", None)
        if ref is None:
            continue
        path = getattr(ref, "act_frame_path", None) or (
            ref.get("act_frame_path") if isinstance(ref, dict) else ""
        )
        if path and (proj / path).is_file():
            stamped += 1
            raw = json.loads((proj / path).read_text(encoding="utf-8"))
            assert raw.get("camera_facing")
    assert stamped >= 1, "expected at least one act_frame.json"

    # G-M5: stamp locks prompt geometry
    sample = next(iter(graph2.frames.values()))
    act = getattr(sample, "act_frame", None)
    if act is not None and hasattr(act, "model_dump"):
        act_d = act.model_dump(mode="json")
    elif isinstance(act, dict):
        act_d = act
    else:
        act_d = {}
    # load payload file if needed
    ap = act_d.get("act_frame_path") or ""
    if ap and (proj / ap).is_file():
        payload = json.loads((proj / ap).read_text(encoding="utf-8"))
        prompt = {"prompt": "shot", "camera_facing": "north"}
        apply_stamp_policy_to_continuity_prompt(prompt, act_frame=payload)
        assert prompt.get("stamp_geometry_locked") is True
        assert prior_frame_may_override_geometry(prompt) is False


def test_gate_b_without_graph_still_allows_phase2(tmp_path: Path) -> None:
    r = approve_graph_gate_b(tmp_path, graph=None)
    assert r["ok"] is True
    assert r.get("phase2Allowed") is True
