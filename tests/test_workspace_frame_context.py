from __future__ import annotations

from pathlib import Path

import web.workspace_api as workspace_api
import web.workspace_frame_context as workspace_frame_context


def test_build_frame_context_sorts_entity_states_and_includes_dialogue(monkeypatch, tmp_path: Path) -> None:
    graph = {
        "frames": {
            "f_001": {
                "frame_id": "f_001",
                "scene_id": "beat_01",
                "location_id": "loc_rooftop",
                "location_condition_modifiers": ["rain"],
                "location_atmosphere_override": "charged",
                "location_lighting_override": "neon",
                "location_damage_level": "minor",
                "dialogue": [{"speaker_tag": "Nova", "cast_id": "cast_nova", "text": "Go."}],
                "cast_visible": [{"cast_id": "cast_zed"}, {"cast_id": "cast_ava"}],
                "prop_visible": [{"prop_id": "prop_zed"}, {"prop_id": "prop_ava"}],
            }
        },
        "scenes": {"beat_01": {"scene_id": "beat_01", "title": "Rooftop"}},
    }
    monkeypatch.setattr(workspace_frame_context, "load_graph", lambda _project_dir: graph)

    context = workspace_frame_context.build_frame_context(tmp_path, "f_001")

    assert context is not None
    assert context["scene"] == {"scene_id": "beat_01", "title": "Rooftop"}
    assert context["dialogue"] == [
        {"speaker": "Nova", "castId": "cast_nova", "line": "Go.", "performanceNote": ""}
    ]
    assert [item["cast_id"] for item in context["castStates"]] == ["cast_ava", "cast_zed"]
    assert [item["prop_id"] for item in context["propStates"]] == ["prop_ava", "prop_zed"]
    assert context["locationStates"] == [
        {
            "location_id": "loc_rooftop",
            "sublocation_id": "",
            "frame_id": "f_001",
            "condition_modifiers": ["rain"],
            "atmosphere_override": "charged",
            "lighting_override": "neon",
            "damage_level": "minor",
        }
    ]


def test_build_frame_context_returns_none_for_missing_frame(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(workspace_frame_context, "load_graph", lambda _project_dir: {"frames": {}})

    assert workspace_frame_context.build_frame_context(tmp_path, "missing") is None


def test_workspace_api_reexports_frame_context_helper() -> None:
    assert workspace_api.build_frame_context is workspace_frame_context.build_frame_context
