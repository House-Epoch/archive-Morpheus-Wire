from __future__ import annotations

import pytest

# G-C4: constructs BeatNode with frame_ids / primary_location (v1 scene shape).
pytestmark = pytest.mark.ontology_v1

from pipeline.graph.schema import BeatNode, CastNode, FrameNode, LocationNode
from scripts.generate_phase_comparison_report import (
    audit_dialogue_preservation,
    audit_location_translation,
    build_phase3,
)


def test_phase_comparison_report_accepts_dict_dialogue(tmp_path) -> None:
    phase1 = {
        "entities": {
            "cast": [CastNode(cast_id="cast_nova", name="Nova")],
            "locations": [LocationNode(location_id="loc_rooftop", name="Rooftop")],
            "props": [],
        }
    }
    frame = FrameNode(
        frame_id="f_001",
        scene_id="scene_01",
        sequence_index=1,
        location_id="loc_rooftop",
        cast_ids=["cast_nova"],
        shot_description="medium close shot",
    )
    dialogue = {
        "text_coordinate": "dlg_f_001_01",
        "startFrame": "f_001",
        "endFrame": "f_001",
        "text": "Hold the signal steady.",
    }
    phase2 = {
        "scenes": {
            "scenes": {
                "scene_01": BeatNode(
                    beat_id="scene_01",
                    primary_location="loc_rooftop",
                    frame_ids=["f_001"],
                )
            },
            "frames": [frame],
            "dialogue": [dialogue],
            "cast_states": [],
        }
    }

    graph = build_phase3(phase1, phase2, tmp_path)

    assert graph.dialogue["dlg_f_001_01"]["text"] == "Hold the signal steady."
    assert audit_dialogue_preservation(phase2, graph) == []


def test_phase_comparison_report_accepts_current_location_direction_fields(tmp_path) -> None:
    location = LocationNode(
        location_id="loc_rooftop",
        name="Rooftop",
        northfacing="a skyline edge with service antennas",
    )
    phase1 = {
        "entities": {
            "cast": [],
            "locations": [location],
            "props": [],
        }
    }
    phase2 = {
        "scenes": {
            "scenes": {},
            "frames": [],
            "dialogue": [],
            "cast_states": [],
        }
    }

    graph = build_phase3(phase1, phase2, tmp_path)

    assert audit_location_translation(phase1, graph) == []
