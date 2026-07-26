"""STEP 3 — Phase 2 Tier-0 scene construction (spatial-distance + set-designer
agents + cold item-placement + the shift of cast blocking to the grid).

Verifies pipeline/graph/phase2_node_rep.run_tier0_scene_construction:
  * the two grid-authoring agents run and their outputs are recorded as
    sensitivities,
  * the deterministic cold item-placement collapses them into per-frame
    FrameSceneIntents,
  * both sidecars (frame_intent.json + scene_identity.json) are written,
  * each frame's FrameSceneIntent validates against the schema model,
  * the identity registry maps cast members to distinct colors,
  * stubs keep the run alive when an agent returns garbage (fail-safe).

Offline: a fake Phase2RepLLM returns canned JSON keyed by cache_key; no real
network. Observability PDFs suppressed via MORPHEUSWIRE_OBSERVABILITY_REPORTS=0.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from pipeline.graph.phase2_node_rep import run_tier0_scene_construction
from pipeline.graph.schema_support import FrameSceneIntent
from pipeline.manifest_language import (
    FRAME_INTENT_SIDECAR_REL,
    SCENE_IDENTITY_SIDECAR_REL,
    load_frame_intent_sidecar,
    load_scene_identity_sidecar,
)


# ── fixtures ────────────────────────────────────────────────────────────────
def _spawn() -> dict:
    """A tiny 1-scene / 2-frame spawn manifest."""
    return {
        "scenes": [
            {
                "scene_id": "scene_01",
                "title": "The Wager",
                "location": "loc_teahouse",
                "time_of_day": "evening",
                "mood": ["tense"],
                "pacing": "measured",
                "cast_in_scene": ["cast_mei", "cast_lin"],
                "prop_in_scene": ["prop_go_board"],
                "frame_count": 2,
                "frame_blueprints": [
                    {"local_frame": 1, "cast_in_frame": ["cast_mei", "cast_lin"],
                     "prop_in_frame": ["prop_go_board"]},
                    {"local_frame": 2, "cast_in_frame": ["cast_mei", "cast_lin"],
                     "prop_in_frame": ["prop_go_board"]},
                ],
                "location_seeds": {"loc_teahouse": {"description": "a quiet teahouse"}},
                "scene_pack": {},
            }
        ],
        "cast_roster": ["cast_mei", "cast_lin"],
        "prop_roster": ["prop_go_board"],
        "world_lock": {"era": "Edo period"},
        "dialogue_policy": {},
        "cast_seeds": {
            "cast_mei": {"name": "Mei"},
            "cast_lin": {"name": "Lin"},
        },
        "prop_seeds": {"prop_go_board": {"name": "Go Board"}},
    }


class _CannedLLM:
    """Returns canned spatial + set-designer JSON keyed by cache_key."""

    async def generate_json(self, **kwargs):
        properties = (kwargs.get("schema") or {}).get("properties") or {}
        if "spatial_sensitivities" in properties:
            return {
                "scene_id": "scene_01",
                # Coherent pins astride the centre table (spread 0.6 <= the
                # co-framing incoherence threshold ~0.66, each within 0.6 of the
                # surface) so the deterministic co-framing floor leaves these
                # healthy advisory pins UNTOUCHED — the spatial sensitivity still
                # wins. (A wider/corner-flung pair would now be re-flanked tight;
                # see tests/test_scene_construction.py.)
                "spatial_sensitivities": [
                    {"node_id": "cast_mei", "kind": "spatial_distance",
                     "field": "spatial_position", "x": -0.3, "z": 0.0,
                     "relationship": "across the board from cast_lin",
                     "reason": "the wager is a face-off", "confidence": 0.8},
                    {"node_id": "cast_lin", "kind": "spatial_distance",
                     "field": "spatial_position", "x": 0.3, "z": 0.0,
                     "relationship": "across the board from cast_mei",
                     "reason": "the wager is a face-off", "confidence": 0.8},
                ],
            }
        if "floorplan" in properties:
            return {
                "scene_id": "scene_01",
                "location_id": "loc_teahouse",
                "floorplan": {
                    "grid_width": 8.0,
                    "grid_depth": 8.0,
                    "walls": [
                        {"side": "north", "desc": "a shoji screen", "openings": []},
                        {"side": "south", "desc": "a scroll wall", "openings": []},
                        {"side": "east", "desc": "an alcove", "openings": []},
                        {"side": "west", "desc": "a corridor", "openings": ["a sliding door"]},
                    ],
                    "objects": [
                        {"object_id": "obj_low_table", "name": "low table",
                         "desc": "a lacquered tea table", "x": 0.0, "z": 0.0,
                         "landmark": True,
                         "rationale": "supports the authored Go board and seats both players"},
                    ],
                },
            }
        raise AssertionError(f"unexpected cache_key: {cache_key}")


def _run(spawn: dict, project_dir: Path, llm) -> dict:
    return asyncio.run(
        run_tier0_scene_construction(
            project_dir,
            spawn,
            llm=llm,
            sem=asyncio.Semaphore(4),
            checkpoint_namespace="testns",
            sp_spatial="SPATIAL SYSTEM PROMPT",
            sp_setdesign="SET DESIGNER SYSTEM PROMPT",
            context_files=[],
        )
    )


# ── tests ───────────────────────────────────────────────────────────────────
def test_tier0_records_sensitivities_and_writes_sidecars(tmp_path: Path) -> None:
    result = _run(_spawn(), tmp_path, _CannedLLM())

    # Sensitivities recorded (cast spatial pins + named set object).
    assert result["sensitivities_recorded"] >= 3
    agent_ids = {s["agent_id"] for s in result["sensitivities"]}
    assert "spatial_distance_agent" in agent_ids
    assert "set_designer_agent" in agent_ids
    # No stubs needed — the canned LLM is schema-valid.
    assert result["spatial_stubs"] == 0
    assert result["setdesign_stubs"] == 0

    # Both sidecars written to creative_output/.
    frame_intent_path = tmp_path / FRAME_INTENT_SIDECAR_REL
    scene_identity_path = tmp_path / SCENE_IDENTITY_SIDECAR_REL
    assert frame_intent_path.exists(), "frame_intent.json not written"
    assert scene_identity_path.exists(), "scene_identity.json not written"

    frame_intents = load_frame_intent_sidecar(tmp_path)
    registry = load_scene_identity_sidecar(tmp_path)
    assert frame_intents, "frame_intent sidecar empty"
    assert registry, "scene_identity sidecar empty"


def test_tier0_frame_intents_are_valid_and_grid_blocked(tmp_path: Path) -> None:
    result = _run(_spawn(), tmp_path, _CannedLLM())
    frame_intents = result["frame_intents"]

    # Both frames placed.
    assert set(frame_intents) == {"scene_01__f001", "scene_01__f002"}

    for fid, intent_json in frame_intents.items():
        # Each FrameSceneIntent validates against the schema model.
        intent = FrameSceneIntent.model_validate(intent_json)
        assert intent.camera is not None
        eids = {p.entity_id for p in intent.placements}
        assert {"cast_mei", "cast_lin"}.issubset(eids)
        # Cast pinned to the authored grid x (the coherent spatial sensitivity
        # won — the co-framing floor leaves these healthy pins untouched).
        by_id = {p.entity_id: p for p in intent.placements}
        assert by_id["cast_mei"].x == pytest.approx(-0.3, abs=1e-6)
        assert by_id["cast_lin"].x == pytest.approx(0.3, abs=1e-6)


def test_tier0_registry_maps_cast_to_distinct_colors(tmp_path: Path) -> None:
    result = _run(_spawn(), tmp_path, _CannedLLM())
    registry = result["registry"]

    assert "cast_mei" in registry and "cast_lin" in registry
    mei_color = registry["cast_mei"]["color"]["hex"]
    lin_color = registry["cast_lin"]["color"]["hex"]
    assert mei_color != lin_color, "cast members must get distinct colors"
    # Named set object carried into the registry with its rationale.
    assert "obj_low_table" in registry
    assert registry["obj_low_table"]["type"] == "set_object"
    assert registry["obj_low_table"]["rationale"]
    assert registry["obj_low_table"]["name"] == "low table"


def test_tier0_required_native_rejects_garbage_instead_of_inventing_room(
    tmp_path: Path, monkeypatch
) -> None:
    class _GarbageLLM:
        async def generate_json(self, **kwargs):
            return {"unexpected": "shape"}

    # The refusal only exists when native3d is required, which is NOT the
    # shipped default (Dockerfile sets MORPHEUSWIRE_NATIVE3D_REQUIRED=0). This
    # used to read the ambient env and so only passed because CI pinned it to
    # 1 -- the mirror image of test_tier0_explicit_degraded_mode below, which
    # has always set it to 0 explicitly.
    monkeypatch.setenv("MORPHEUSWIRE_NATIVE3D_REQUIRED", "1")
    with pytest.raises(RuntimeError, match="will not substitute a heuristic room"):
        _run(_spawn(), tmp_path, _GarbageLLM())
    # Stubs kicked in for both agents — the run stays alive.
    # Still produces valid frame intents + sidecars (stub floorplan + spread).


def test_tier0_explicit_degraded_mode_may_use_legacy_stubs(
    tmp_path: Path, monkeypatch
) -> None:
    class _GarbageLLM:
        async def generate_json(self, **kwargs):
            return {"unexpected": "shape"}

    monkeypatch.setenv("MORPHEUSWIRE_NATIVE3D_REQUIRED", "0")
    result = _run(_spawn(), tmp_path, _GarbageLLM())
    assert result["spatial_stubs"] == 1
    assert result["setdesign_stubs"] == 1
    assert result["frame_intents_written"] >= 1
