import json
from pathlib import Path

from pipeline.phase2_graph_healer import healer_context, run_graph_healer


def _parse_pipe_tag_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for segment in body.split("|"):
        key, sep, value = segment.partition("=")
        if sep:
            fields[key.strip()] = value.strip()
    return fields


def _write_healer_project(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir()
    (creative_dir / "outline_skeleton.md").write_text(
        "\n".join(
            [
                "///CAST: id=cast_mei | name=Mei",
                "///LOCATION: id=loc_shop | name=Shop",
                "///SCENE: id=scene_01 | title=Kept",
                "///SCENE: id=scene_02 | title=Filtered",
                "///FRAME: scene=scene_01 | frame=1",
                "///FRAME: scene=scene_02 | frame=1",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (creative_dir / "creative_output.md").write_text(
        "\n".join(
            [
                "/// cast:Mei | cam:medium",
                "Mei waits.",
                "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1",
                "| shot_description: kept frame",
                "| cast.cast_mei.facing_direction: forward",
                "/// cast:Lin | cam:medium",
                "Lin waits.",
                "///FRAME_CONTRACT: scene_id=scene_02 | local_frame=1",
                "| shot_description: filtered frame",
                "| cast.cast_lin.facing_direction: forward",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def test_healer_context_filters_to_issue_scenes(tmp_path):
    _write_healer_project(tmp_path)

    context = healer_context(
        tmp_path,
        ["HARD scene_01 missing cast.cast_mei.eye_direction"],
        parse_pipe_tag_fields=_parse_pipe_tag_fields,
    )

    assert "title=Kept" in context
    assert "title=Filtered" not in context
    assert "scene_id=scene_01" in context
    assert "kept frame" in context
    assert "scene_id=scene_02" not in context
    assert "filtered frame" not in context


def test_run_graph_healer_calls_model_and_applies_payload(tmp_path):
    _write_healer_project(tmp_path)
    calls: dict[str, object] = {}

    def generate_multi_agent(**kwargs):
        calls["model_kwargs"] = kwargs
        return (
            json.dumps(
                {
                    "patches": [
                        {
                            "scene": "scene_01",
                            "local_frame": 1,
                            "fields": {"cast.cast_mei.eye_direction": "forward"},
                        }
                    ]
                }
            ),
            "response-id",
        )

    def build_prompt_cache_key(*parts):
        calls["cache_parts"] = parts
        return "cache-key"

    def apply_graph_healer_payload(project_dir: Path, payload: dict, issues: list[str]) -> dict:
        calls["applied"] = (project_dir, payload, issues)
        return {"applied": True, "patches_applied": 1}

    result = run_graph_healer(
        tmp_path,
        ["HARD scene_01 missing cast.cast_mei.eye_direction"],
        phase_2_healer_model="model-a",
        parse_pipe_tag_fields=_parse_pipe_tag_fields,
        generate_multi_agent=generate_multi_agent,
        parse_healer_json=json.loads,
        build_prompt_cache_key=build_prompt_cache_key,
        apply_graph_healer_payload=apply_graph_healer_payload,
    )

    assert result == {"applied": True, "patches_applied": 1, "model": "model-a"}
    assert calls["cache_parts"][0] == "phase2-graph-healer"
    assert calls["model_kwargs"]["cache_key"] == "cache-key"
    assert calls["model_kwargs"]["model"] == "model-a"
    assert "Failure report:" in calls["model_kwargs"]["prompt"]
    assert calls["applied"][0] == tmp_path
