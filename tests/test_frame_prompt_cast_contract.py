from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from graph.api import build_shot_packet, build_storyboard_grids
from graph.prompt_assembler import (
    assemble_all_prompts,
    assemble_image_prompt,
    frame_prompt_node_to_handler_prompt,
)
from graph.schema import FrameCastVisible, FrameDialogueTurn, FramePromptNode
from handlers.storyboard import StoryboardHandler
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


def test_frame_prompt_node_is_direct_image_generation_input(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/composites/cast_nova_ref.png")
    _write_image(tmp_path / "locations/primary/loc_rooftop.png")

    frame = graph.frames["f_001"]
    frame.cast_visible = [
        FrameCastVisible(
            cast_id="cast_nova",
            position="frame_center",
            depth="foreground",
            head_facing="head_facing_forward",
            body_facing="body_facing_toward_camera",
            state="base",
            interaction_document="listening before answering",
            media_path="cast/composites/cast_nova_ref.png",
        )
    ]
    frame.dialogue = [
        FrameDialogueTurn(
            cast_id="cast_nova",
            speaker_tag="Nova",
            tone_delivery="low and controlled",
            text="This exact spoken line must not enter the image prompt.",
            text_coordinate="dlg_direct_001",
        )
    ]
    frame.shot_description = "medium close frame centered on the listening operator"
    frame.background_visual_description = "relay lights pulse across the wall"
    frame.sfx_description = "soft relay hum"
    frame.atmospheric_sound_description = "quiet room tone"
    frame.lighting = "cool screen spill"
    frame.emotion = "focused restraint"
    graph.frame_prompt_nodes["f_001"] = FramePromptNode(
        frame_id="f_001",
        parent_beat_id=frame.parent_beat_id,
        prompt_text=(
            "medium close frame centered on the listening operator "
            "This exact spoken line must not enter the image prompt."
        ),
        visible_cast_ids=["cast_nova"],
        location_id="loc_rooftop",
        cast_media_paths={"cast_nova": "cast/composites/cast_nova_ref.png"},
        location_media_paths={"loc_rooftop": "locations/primary/loc_rooftop.png"},
        cast_state_prompts={
            "cast_nova": "frame_center foreground head_facing_forward body_facing_toward_camera base listening"
        },
        frame=frame,
    )

    prompt_data = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=tmp_path)

    assert prompt_data["assembled_from"] == "frame_prompt_node"
    assert "cast/composites/cast_nova_ref.png" in prompt_data["reference_images"]
    assert "locations/primary/loc_rooftop.png" in prompt_data["reference_images"]
    assert "cast_id: cast_nova" in prompt_data["prompt_sheet_nodes_text"]
    assert "interaction_document: listening before answering" in prompt_data["prompt_sheet_nodes_text"]
    assert "This exact spoken line" not in prompt_data["prompt"]
    assert "dlg_direct_001" in prompt_data["prompt"]


def test_frame_prompt_node_direct_path_rejects_legacy_graphs(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    try:
        frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=tmp_path)
    except KeyError as exc:
        assert "FramePromptNode missing for f_001" in str(exc)
    else:
        raise AssertionError("direct FramePromptNode path should reject missing prompt nodes")


def test_forward_cast_schema_excludes_legacy_derived_metrics(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    cast = graph.cast["cast_nova"]
    cast.arc_summary = "legacy arc"
    cast.voice_notes = "legacy voice notes"
    cast.relationships = [{"id": "legacy"}]
    cast.importance_score = 0.99
    cast.dialogue_line_count = 3
    cast.scene_count = 2
    cast.first_appearance = "scene_01"
    cast.scenes_present = ["scene_01"]

    dumped = cast.model_dump()

    for key in (
        "arc_summary",
        "voice_notes",
        "relationships",
        "importance_score",
        "dialogue_line_count",
        "scene_count",
        "first_appearance",
        "scenes_present",
    ):
        assert key not in dumped


def test_shot_audio_beat_keeps_ambience_out_of_dialogue_packet(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    frame = graph.frames["f_001"]
    frame.sfx_description = "relay hum"
    frame.atmospheric_sound_description = "wind in the antenna mast"
    frame.dialogue = [
        FrameDialogueTurn(
            cast_id="cast_nova",
            speaker_tag="Nova",
            tone_delivery="hushed",
            text="They're early.",
            text_coordinate="dlg_audio_001",
        )
    ]
    frame.dialogue_ids = []
    graph.dialogue = {}
    graph.dialogue_order = []

    packet = build_shot_packet(graph, "f_001")

    assert packet.audio.dialogue_present is True
    assert packet.audio.turns[0].line == "They're early."
    assert packet.audio.ambient_layers == []
    assert packet.audio.background_music is None


def test_shot_packet_reads_frame_owned_location_state_dict(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    packet = build_shot_packet(graph, "f_002")

    assert (
        "Location state: condition=fresh rain beads on the ledge; "
        "atmosphere=colder and more compressed as the pager lights her face; "
        "lighting=the pager glow adds a sharp green accent to the roofline"
    ) in packet.continuity_deltas
    assert "location modifiers fresh rain beads on the ledge" in packet.location_invariants
    assert (
        "location atmosphere colder and more compressed as the pager lights her face"
        in packet.location_invariants
    )
    assert (
        "location lighting the pager glow adds a sharp green accent to the roofline"
        in packet.location_invariants
    )


def test_assemble_all_prompts_writes_storyboard_grid_prompt(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    build_storyboard_grids(graph)

    counts = assemble_all_prompts(graph, tmp_path)
    prompt_path = tmp_path / "frames" / "storyboard_prompts" / "grid_01_grid.json"
    prompt = json.loads(prompt_path.read_text(encoding="utf-8"))

    assert counts["storyboard_prompts"] == 1
    assert prompt["grid_id"] == "grid_01"
    assert prompt["grid"] == "2x1"
    assert prompt["frame_ids"] == ["f_001", "f_002"]
    assert prompt["refs"] == [
        "cast/composites/cast_nova_ref.png",
        "locations/primary/loc_rooftop.png",
        "props/generated/prop_signal_pager.png",
    ]


def test_storyboard_cell_extraction_creates_output_directory(tmp_path: Path) -> None:
    composite = tmp_path / "composite.png"
    Image.new("RGB", (200, 100), (25, 75, 125)).save(composite)
    output_dir = tmp_path / "nested" / "frames"

    paths = StoryboardHandler._extract_cells(composite, "2x1", output_dir, ["f_001", "f_002"])

    assert [path.name for path in paths] == ["f_001.png", "f_002.png"]
    assert (output_dir / "f_001.png").exists()
    assert (output_dir / "f_002.png").exists()
