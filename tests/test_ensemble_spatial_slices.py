from __future__ import annotations

import json
from pathlib import Path

from pipeline.ensemble.runner import EnsemblePipeline
from pipeline.ensemble.spatial_slices import (
    SpatialFrameActsSlice,
    build_spatial_world_slice,
    spatial_slice_schema,
)
from pipeline.graph.v5.models import NarrativeGraphV5
from pipeline.frame_grid import build_beat_grid_packet
from tests.test_ensemble_pipeline_v31 import FakeClient, _context_json, _project


class SpatialSliceClient(FakeClient):
    def generate_json(self, **kwargs):
        if kwargs["schema_name"] != "spatial_act_schema":
            payload = super().generate_json(**kwargs)
            if kwargs["schema_name"] == "spatial_3d_location_schema":
                context = _context_json(kwargs["prompt"])
                assert context["spatial_graph_slice"]["slice_kind"] == "spatial_world_build"
                assert context["spatial_graph_slice_hash"]
            elif kwargs["schema_name"] == "beat_schema":
                context = _context_json(kwargs["prompt"])
                assert context["spatial_acts_slice"]["slice_kind"] == "spatial_scene_acts"
                assert context["spatial_acts_slice"]["canonical_worlds"]["loc_observatory"]
            return payload

        self.calls.append("spatial_act_schema")
        context = _context_json(kwargs["prompt"])
        spatial_slice = context["spatial_acts_slice"]
        assert spatial_slice["slice_kind"] == "spatial_beat_acts"
        assert spatial_slice["beat_id"] == "beat_light_lantern"
        assert spatial_slice["location_id"] == "loc_observatory"
        assert spatial_slice["cast_spawn_map"] == {"cast_mara": "Mara"}
        return {
            "beat_id": "beat_light_lantern",
            "t": 0.0,
            "lines": ["A @t=0 Mara adj=prop_lantern face=prop_lantern pose=lean"],
            "coverage": ["staged Mara against the approved lantern"],
            "logic_checks": ["used only BUILD and graph IDs from the beat slice"],
            "assumptions": [],
            "missing_dependencies": [],
        }


def test_spatial_world_slice_is_a_typed_graph_projection(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    result = EnsemblePipeline(project, client=FakeClient(document_id)).run(
        through_phase=1,
        auto_approve=True,
        approval_actor="test",
    )
    graph = NarrativeGraphV5.model_validate_json(Path(result.graph_path).read_text(encoding="utf-8"))

    spatial_slice = build_spatial_world_slice(graph)

    assert spatial_slice.slice_kind == "spatial_world_build"
    assert spatial_slice.graph_schema_version == 5
    assert spatial_slice.location_slices[0].location["location_id"] == "loc_observatory"
    assert spatial_slice.location_slices[0].cast[0]["cast_id"] == "cast_mara"
    assert spatial_slice.location_slices[0].props[0]["prop_id"] == "prop_lantern"
    assert len(spatial_slice.content_hash) == 64
    assert spatial_slice_schema("spatial_world_build")["properties"]["slice_kind"]["const"] == (
        "spatial_world_build"
    )
    assert spatial_slice_schema("spatial_frame_acts")["required"]


def test_compiled_acts_and_frame_slice_drive_native_spatial_placement(
    tmp_path: Path, monkeypatch
) -> None:
    # Spatial is opt-in and off in the shipped image, so a test that asserts
    # native placement has to turn it on itself. Reading the ambient env meant
    # this only passed under CI's spatial-on job and never covered anything a
    # deploy actually runs.
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
    monkeypatch.setenv("MORPHEUSWIRE_SPATIAL_BACKEND", "native3d")
    project, document_id = _project(tmp_path)
    result = EnsemblePipeline(project, client=SpatialSliceClient(document_id)).run(
        through_phase=4,
        auto_approve=True,
        approval_actor="test",
    )
    graph = NarrativeGraphV5.model_validate_json(Path(result.graph_path).read_text(encoding="utf-8"))
    frame = graph.frames[0]
    payload = json.loads((project / frame.act_frame.artifact_id).read_text(encoding="utf-8"))
    spatial_slice = SpatialFrameActsSlice.model_validate(payload["spatial_acts_slice"])
    placements = {item["entity_id"]: item for item in payload["placements"]}

    assert spatial_slice.frame_id == frame.frame_id
    assert spatial_slice.act_lines == [
        "A @t=0 Mara adj=prop_lantern face=prop_lantern pose=lean"
    ]
    assert payload["spatial_acts_slice_hash"] == spatial_slice.content_hash
    assert payload["validation"]["spatial_acts_slice_valid"] is True
    assert payload["validation"]["act_tableau_subject_count"] == 1
    assert placements["cast_mara"]["position"]["x"] == 0.8
    assert placements["prop_lantern"]["position"]["x"] == 0.0
    assert placements["cast_mara"]["posture"] == "lean"
    assert placements["cast_mara"]["looking_at"] == "prop_lantern"


def test_degraded_grid_uses_references_and_frame_prose_without_native_previs() -> None:
    packet = build_beat_grid_packet(
        "beat_degraded",
        [
            (
                f"frame_{index}",
                {
                    "prompt": f"Detailed frame description {index}",
                    "reference_images": ["locations/primary/loc_grid.png"],
                },
            )
            for index in range(6)
        ],
        allow_description_fallback=True,
    )

    assert packet["spatial_mode"] == "description_fallback"
    assert packet["native_previs_references"] == []
    assert "Spatial3D is unavailable" in packet["prompt"]
    assert "Detailed frame description 5" in packet["prompt"]
