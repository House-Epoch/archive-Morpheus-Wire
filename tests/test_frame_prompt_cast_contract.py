from __future__ import annotations

from pathlib import Path

from PIL import Image

from graph.api import build_shot_packet
from graph.prompt_assembler import assemble_image_prompt
from graph.schema import FrameCastVisible
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph


def _write_image(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 128), (90, 40, 110)).save(path)


def test_frame_prompt_uses_cast_id_name_refs_and_frame_visible_facts(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/composites/cast_nova_ref.png")

    frame = graph.frames["f_001"]
    frame.cast_visible = [
        FrameCastVisible(
            cast_id="cast_nova",
            position="frame_left",
            depth="foreground",
            head_facing="head_facing_right",
            body_facing="body_facing_toward_camera",
            state="alert_state",
            interaction_document="watching the relay tower without touching the pager",
        )
    ]

    shot_packet = build_shot_packet(graph, "f_001")
    assert shot_packet.cast_invariants == ["Nova | cast_id cast_nova"]

    prompt_data = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)
    generation_text = "\n".join(
        [
            prompt_data["prompt"],
            prompt_data["prompt_sheet_nodes_text"],
        ]
    )

    assert "cast_nova (Nova)" in prompt_data["prompt"]
    assert "cast_id: cast_nova" in prompt_data["prompt_sheet_nodes_text"]
    assert "position: frame_left" in prompt_data["prompt_sheet_nodes_text"]
    assert "depth: foreground" in prompt_data["prompt_sheet_nodes_text"]
    assert "head_facing: head_facing_right" in prompt_data["prompt_sheet_nodes_text"]
    assert "body_facing: body_facing_toward_camera" in prompt_data["prompt_sheet_nodes_text"]
    assert "state: alert_state" in prompt_data["prompt_sheet_nodes_text"]
    assert "interaction_document: watching the relay tower" in prompt_data["prompt_sheet_nodes_text"]
    assert "cast/composites/cast_nova_ref.png" in prompt_data["reference_images"]

    forbidden_cast_detail = [
        "lean woman",
        "shoulder-length auburn hair",
        "hard watchful stare",
        "weatherproof black coat",
        "charcoal sweater",
        "appearance:",
        "wearing:",
        "pose_lock:",
    ]
    for forbidden in forbidden_cast_detail:
        assert forbidden not in generation_text
