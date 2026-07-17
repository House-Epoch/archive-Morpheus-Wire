"""Part A — the SYNCHRONOUS per-scene frame-authoring round loop.

Covers the current frame-authoring architecture contract Part A §4.3/§4.4:
  * authored camera_intent + per-cast (x,z) surface onto the cold-placement
    skeleton (the contract -> scene_intent path);
  * the loop runs N synchronous rounds (all frames advance together) and routes
    the call through the VISION endpoint when grounding images are present;
  * round 1 grounds on the floorplan only; rounds 2+ also carry the camera-view +
    3x3 storyboard board;
  * per-frame LAST-GOOD retention keeps a frame's prior-round contract when a
    later round fails;
  * the settled AUTHORED coordinates are persisted over the deterministic sidecar;
  * round_total<=1 is the legacy single, text-only pass.

Rendering is monkeypatched to a fast stub here (the real renders are covered by
tests/test_frame_storyboard.py), so this suite exercises the loop control-flow
without the directional engine.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from pipeline.graph import phase2_node_rep as p


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #

def test_contract_to_skeleton_surfaces_authored_coords() -> None:
    contract = {
        "frame_id": "s1_f1",
        "camera_intent": {"mode": "focus", "on": "cast_a", "x": 0.1, "z": -0.3, "facing": "north"},
        "cast_bundles": [
            {"cast_id": "cast_a", "fields": {"x": 0.25, "z": -0.5, "facing_direction": "forward", "posture": "standing"}},
            {"cast_id": "cast_b", "fields": {"posture": "sitting"}},  # no x,z -> still listed
        ],
    }
    marker = {"cast_in_frame": ["cast_a", "cast_b"], "prop_in_frame": ["prop_x"]}
    skel = p._contract_to_skeleton(contract, marker)
    assert skel["id"] == "s1_f1"
    assert skel["cast_ids"] == ["cast_a", "cast_b"]
    assert skel["prop_ids"] == ["prop_x"]
    assert skel["camera_intent"]["on"] == "cast_a"
    placements = {r["entity_id"]: r for r in skel["cast_placements"]}
    assert placements["cast_a"]["x"] == 0.25 and placements["cast_a"]["z"] == -0.5
    # cast_b authored no coordinates -> no x/z keys (falls to deterministic spread)
    assert "x" not in placements["cast_b"]


def test_contract_to_skeleton_preserves_contract_entity_visibility() -> None:
    """Contract bundles remain visible even when legacy marker lists omit them."""
    contract = {
        "frame_id": "s1_f2",
        "cast_bundles": [{"cast_id": "cast_new", "fields": {}}],
        "prop_bundles": [{"prop_id": "prop_star_map", "fields": {}}],
    }
    skel = p._contract_to_skeleton(contract, {"cast_in_frame": [], "prop_in_frame": []})
    assert skel["cast_ids"] == ["cast_new"]
    assert skel["prop_ids"] == ["prop_star_map"]


def test_neighbor_text_describes_adjacent_cameras() -> None:
    best = {
        "s1_f1": {"camera_intent": {"mode": "focus", "on": "cast_a", "facing": "north", "x": 0.0, "z": 0.6},
                  "cast_bundles": [{"cast_id": "cast_a", "fields": {"x": 0.1, "z": -0.2}}]},
        "s1_f3": {"camera_intent": {"mode": "global", "facing": "east", "x": -0.7, "z": 0.0},
                  "cast_bundles": []},
    }
    txt = p._frame_authoring_neighbor_text(["s1_f1", "s1_f2", "s1_f3"], "s1_f2", best)
    assert "previous frame s1_f1" in txt and "next frame s1_f3" in txt
    assert "facing=north" in txt and "facing=east" in txt


# --------------------------------------------------------------------------- #
# Loop harness
# --------------------------------------------------------------------------- #

def _mk_contract(frame_id: str, scene_id: str) -> dict:
    return {
        "frame_id": frame_id,
        "scene_id": scene_id,
        "local_frame": 1,
        "camera_intent": {"mode": "focus", "on": "cast_a", "x": 0.1, "z": -0.3, "facing": "north"},
        "cast_bundles": [
            {"cast_id": "cast_a", "frame_id": frame_id,
             "fields": {"x": 0.2, "z": -0.1, "facing_direction": "forward", "posture": "standing"}},
        ],
    }


class _RecordingLLM:
    """Records every call + whether images were attached; returns valid contracts.

    ``fail`` = a set of (frame_id, round_index) that should return a BAD shape so
    the loop's last-good retention can be exercised.
    """

    def __init__(self, fail: set | None = None) -> None:
        self.calls: list[dict] = []
        self.fail = fail or set()

    def _fid(self, prompt: str) -> str:
        # Provider cache keys are opaque hashes; the authored id is in the prompt.
        match = re.search(r"^frame_id:\s*(\S+)", prompt, re.MULTILINE)
        return match.group(1) if match else "frame"

    def _round(self, prompt: str) -> int:
        match = re.search(r"Authoring round\s+(\d+)\s+of", prompt)
        return int(match.group(1)) - 1 if match else 0

    def _respond(self, prompt: str, images: int) -> dict:
        fid = self._fid(prompt)
        rnd = self._round(prompt)
        self.calls.append({"frame_id": fid, "round": rnd, "images": images})
        if (fid, rnd) in self.fail:
            return {"bad": "shape"}  # validator rejects (no frame_id)
        return _mk_contract(fid, fid.split("_f")[0] if "_f" in fid else "s1")

    async def generate_json(self, *, prompt: str = "", **kwargs) -> dict:
        return self._respond(prompt, 0)

    async def generate_json_with_images(self, *, image_paths, prompt: str = "", **kwargs) -> dict:
        return self._respond(prompt, len(image_paths or []))


def _fast_grounding(frame_spawn, intents_by_frame, t0_result, *, out_dir, provider, with_camera_view):
    """Stub for _render_frame_authoring_grounding: no engine, deterministic paths."""
    images: dict[str, list[str]] = {}
    board: dict[str, str] = {}
    for scene, _marker, fid in frame_spawn:
        paths = [f"{fid}_floorplan.png"]
        if with_camera_view:
            paths.append(f"{fid}_camview.png")
            board[fid] = f"{scene['scene_id']}_board.png"
        images[fid] = paths
    return images, board


def _harness(round_total: int, *, fail: set | None = None):
    scene = {"scene_id": "s1", "location": "", "mood": [], "cast_seeds": {}, "prop_seeds": {}}
    frame_spawn = [
        (scene, {"local_frame": 1, "cast_in_frame": ["cast_a"], "prop_in_frame": []}, "s1_f1"),
        (scene, {"local_frame": 2, "cast_in_frame": ["cast_a"], "prop_in_frame": []}, "s1_f2"),
    ]
    t0_result = {
        "frame_intents": {
            "s1_f1": {"placements": [{"entity_id": "cast_a", "x": 0.0, "z": 0.0, "posture": "standing", "surface": "floor"}],
                      "camera": {"mode": "focus", "x": 0.0, "z": 0.0, "facing": "north", "on": "cast_a"}},
            "s1_f2": {"placements": [{"entity_id": "cast_a", "x": 0.0, "z": 0.0, "posture": "standing", "surface": "floor"}],
                      "camera": {"mode": "focus", "x": 0.0, "z": 0.0, "facing": "south", "on": "cast_a"}},
        },
        "floorplan_by_location": {}, "floorplan_by_scene": {}, "scene_location": {"s1": ""},
        "spatial_by_scene": {}, "setdesign_by_scene": {}, "registry": {},
    }
    spawn = {"world_lock": {"era": "present"}, "dialogue_policy": {}}
    summary = {"errors": [], "checkpoint_waves": {}, "tier_calls": {}}
    llm = _RecordingLLM(fail=fail)
    return scene, frame_spawn, t0_result, spawn, summary, llm


def _run(tmp_path: Path, round_total: int, monkeypatch, *, fail: set | None = None):
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_AUTHORING_ROUNDS", str(round_total))
    monkeypatch.setattr(p, "_render_frame_authoring_grounding", _fast_grounding)
    (tmp_path / "creative_output").mkdir(parents=True, exist_ok=True)
    scene, frame_spawn, t0_result, spawn, summary, llm = _harness(round_total, fail=fail)
    results = asyncio.run(
        p._run_frame_authoring_rounds(
            tmp_path, spawn, llm, asyncio.Semaphore(4), "sys-prompt", [],
            frame_spawn=frame_spawn,
            prose_by_scene={"s1": []},
            checkpoint_namespace="testns",
            round_total=round_total,
            t0_result=t0_result,
            summary=summary,
        )
    )
    return results, summary, llm


def test_synchronous_rounds_run_and_route_vision(tmp_path: Path, monkeypatch) -> None:
    results, summary, llm = _run(tmp_path, 3, monkeypatch)

    # 3 rounds recorded; one checkpoint wave per round.
    assert summary["tier_calls"]["t2_rounds"] == 3
    assert {"t2_frame_contract_r1", "t2_frame_contract_r2", "t2_frame_contract_r3"} <= set(summary["checkpoint_waves"])

    # Both frames produced a contract carrying authored coordinates.
    assert {c["frame_id"] for c in results} == {"s1_f1", "s1_f2"}
    for c in results:
        assert c["camera_intent"]["on"] == "cast_a"
        assert c["cast_bundles"][0]["fields"]["x"] == 0.2

    # Every call went through the VISION endpoint (grounding images present each
    # round): round 1 = floorplan only (1 image); rounds 2+ = floorplan+camview+board.
    by_round: dict[int, list[int]] = {}
    for call in llm.calls:
        by_round.setdefault(call["round"], []).append(call["images"])
    assert all(img >= 1 for img in by_round[0]), "round 1 should carry the floorplan"
    assert all(img >= 3 for img in by_round[2]), "round 3 should carry floorplan+camview+board"

    # Authored intents were persisted over the deterministic sidecar.
    assert summary["tier_calls"]["t2_authored_intents_persisted"] == 2


def test_last_good_retention_on_round_failure(tmp_path: Path, monkeypatch) -> None:
    # s1_f2 fails on the final round (idx 2) every wave -> keep its round-2 contract,
    # NOT a stub. s1_f1 succeeds throughout.
    results, summary, llm = _run(tmp_path, 3, monkeypatch, fail={("s1_f2", 2)})
    by_frame = {c["frame_id"]: c for c in results}
    assert by_frame["s1_f2"]["frame_id"] == "s1_f2"  # retained, not dropped
    # It is a real authored contract (last good), not the schema stub.
    assert by_frame["s1_f2"]["cast_bundles"][0]["fields"]["x"] == 0.2
    assert summary["tier_calls"]["t2_stubs"] == 0


def test_single_pass_is_legacy_text_only(tmp_path: Path, monkeypatch) -> None:
    results, summary, llm = _run(tmp_path, 1, monkeypatch)
    assert summary["tier_calls"]["t2_rounds"] == 1
    assert "t2_frame_contract" in summary["checkpoint_waves"]
    # No round-tagged waves, and every call is TEXT-ONLY (no grounding images).
    assert not any(k.startswith("t2_frame_contract_r") for k in summary["checkpoint_waves"])
    assert all(call["images"] == 0 for call in llm.calls)
    assert {c["frame_id"] for c in results} == {"s1_f1", "s1_f2"}
