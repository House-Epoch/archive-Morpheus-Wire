from __future__ import annotations

from pathlib import Path

from PIL import Image

from pipeline.graph.prompt_assembler import (
    assemble_all_prompts,
    assemble_image_prompt,
    assemble_video_prompt,
    frame_prompt_node_to_handler_prompt,
)
from pipeline.graph.schema import (
    FrameCastVisible,
    FrameDialogueTurn,
    FramePromptNode,
    FramePropVisible,
    FrameSensitivityHints,
    CastStateVariant,
    PropStateVariant,
    SubLocationNode,
)
from pipeline.graph.reference_collector import ReferenceImageCollector
from pipeline.graph.runtime_state import save_graph_projection
from pipeline.graph.store import GraphStore
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph


def _write_image(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 128), (90, 40, 110)).save(path)


def test_frame_prompt_uses_cast_id_name_refs_and_frame_visible_facts(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/variants/cast_nova_alert.png")

    frame = graph.frames["f_001"]
    frame.cast_visible = [
        FrameCastVisible(
            cast_id="cast_nova",
            position="frame_left",
            depth="foreground",
            head_facing="head_facing_right",
            body_facing="body_facing_toward_camera",
            eye_direction="toward the relay tower",
            state="alert_state",
            action="holding position beside the console",
            movement="still except for a guarded glance",
            acting_cue="tense attention",
            interaction_document="watching the relay tower without touching the pager",
            media_path="cast/variants/cast_nova_alert.png",
        )
    ]
    if "f_001" in graph.frame_prompt_nodes:
        graph.frame_prompt_nodes["f_001"].cast_media_paths = {"cast_nova": "cast/variants/cast_nova_alert.png"}

    prompt_data = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)
    generation_text = "\n".join(
        [
            prompt_data["prompt"],
            prompt_data["prompt_sheet_nodes_text"],
        ]
    )

    assert "cast_nova (Nova)" not in prompt_data["prompt"]
    assert "cast_nova" not in prompt_data["prompt"]
    assert "Nova:" in prompt_data["prompt_sheet_nodes_text"]
    assert "cast_id: cast_nova" not in prompt_data["prompt_sheet_nodes_text"]
    assert "position: frame_left" in prompt_data["prompt_sheet_nodes_text"]
    assert "depth: foreground" in prompt_data["prompt_sheet_nodes_text"]
    assert "head_facing: head_facing_right" in prompt_data["prompt_sheet_nodes_text"]
    assert "body_facing: body_facing_toward_camera" in prompt_data["prompt_sheet_nodes_text"]
    assert "eye_direction: toward the relay tower" in prompt_data["prompt_sheet_nodes_text"]
    assert "state: alert_state" not in prompt_data["prompt_sheet_nodes_text"]
    assert "action: holding position beside the console" in prompt_data["prompt_sheet_nodes_text"]
    assert "movement: still except for a guarded glance" in prompt_data["prompt_sheet_nodes_text"]
    assert "acting_cue: tense attention" in prompt_data["prompt_sheet_nodes_text"]
    assert "interaction_document: watching the relay tower" in prompt_data["prompt_sheet_nodes_text"]
    assert "position: frame_left" not in prompt_data["prompt"]
    assert "eye_direction: toward the relay tower" not in prompt_data["prompt"]
    assert "body_facing: body_facing_toward_camera" not in prompt_data["prompt"]
    assert "interaction_document: watching the relay tower" not in prompt_data["prompt"]
    assert "cast/variants/cast_nova_alert.png" in prompt_data["reference_images"]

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


def test_frame_prompt_text_uses_declared_cast_state_tag_not_composite_id(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/variants/cast_nova_alert.png")

    graph.cast["cast_nova"].age = "default"
    frame = graph.frames["f_001"]
    frame.cast_visible = [
        FrameCastVisible(
            cast_id="cast_nova",
            position="frame_center",
            depth="foreground",
            state="alert_state",
            active_state_tag="alert_state",
            active_age="default",
            media_path="cast/variants/cast_nova_alert.png",
        )
    ]
    graph.frame_prompt_nodes["f_001"] = FramePromptNode(
        frame_id="f_001",
        parent_beat_id=frame.parent_beat_id,
        visible_cast_ids=["cast_nova"],
        cast_media_paths={"cast_nova": "cast/variants/cast_nova_alert.png"},
        frame=frame,
    )

    prompt_data = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=tmp_path)
    generation_text = "\n".join(
        [
            prompt_data["prompt"],
            prompt_data["prompt_sheet_nodes_text"],
        ]
    )

    assert "state: alert_state" not in generation_text
    assert "age: default" not in generation_text
    assert "species:" not in generation_text
    assert "cast_nova_default_alert_state" not in generation_text


def test_frame_prompt_node_is_direct_image_generation_input(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/composites/cast_nova_ref.png")
    _write_image(tmp_path / "cast/variants/cast_nova_base.png")
    _write_image(tmp_path / "locations/primary/loc_rooftop.png")
    _write_image(tmp_path / "locations/primary/loc_rooftop_antenna_bay.png")
    graph.sublocations["loc_rooftop_antenna_bay"] = SubLocationNode(
        location_id="loc_rooftop_antenna_bay",
        parent_location_id="loc_rooftop",
        name="Antenna Bay",
        description="tight bay around the rooftop antenna mast",
        media_path="locations/primary/loc_rooftop_antenna_bay.png",
    )

    frame = graph.frames["f_001"]
    frame.location_id = "loc_rooftop_antenna_bay"
    frame.cast_visible = [
        FrameCastVisible(
            cast_id="cast_nova",
            position="frame_center",
            depth="foreground",
            head_facing="head_facing_forward",
            body_facing="body_facing_toward_camera",
            state="base",
            interaction_document="listening before answering",
            media_path="cast/variants/cast_nova_base.png",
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
        location_id="loc_rooftop_antenna_bay",
        cast_media_paths={"cast_nova": "cast/variants/cast_nova_base.png"},
        location_media_paths={
            "loc_rooftop": "locations/primary/loc_rooftop.png",
            "loc_rooftop_antenna_bay": "locations/primary/loc_rooftop.png",
        },
        cast_state_prompts={
            "cast_nova": "FORBIDDEN STORY ATOM CAST APPEARANCE",
        },
        location_prompt_text="FORBIDDEN LOCATION ENTITY TEXT",
        frame=frame,
    )

    prompt_data = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=tmp_path)

    assert prompt_data["assembled_from"] == "frame_prompt_node"
    assert "cast/variants/cast_nova_base.png" in prompt_data["reference_images"]
    assert "cast/composites/cast_nova_ref.png" not in prompt_data["reference_images"]
    assert "locations/primary/loc_rooftop_antenna_bay.png" in prompt_data["reference_images"]
    assert "locations/primary/loc_rooftop.png" not in prompt_data["reference_images"]
    assert "Nova:" in prompt_data["prompt_sheet_nodes_text"]
    assert "cast_id: cast_nova" not in prompt_data["prompt_sheet_nodes_text"]
    assert "FORBIDDEN STORY ATOM CAST APPEARANCE" not in prompt_data["prompt"]
    assert "FORBIDDEN STORY ATOM CAST APPEARANCE" not in prompt_data["prompt_sheet_nodes_text"]
    assert "FORBIDDEN LOCATION ENTITY TEXT" not in prompt_data["prompt"]
    assert "FORBIDDEN LOCATION ENTITY TEXT" not in prompt_data["prompt_sheet_nodes_text"]
    assert "interaction_document: listening before answering" in prompt_data["prompt_sheet_nodes_text"]
    assert "This exact spoken line" not in prompt_data["prompt"]
    assert "dlg_direct_001" not in prompt_data["prompt"]
    assert "soft relay hum" not in prompt_data["prompt"]
    assert "quiet room tone" not in prompt_data["prompt"]
    assert prompt_data["dialogue_coverage_ids"] == ["dlg_direct_001"]
    assert prompt_data["dialogue_coverage_roles"] == ["speaker_sync"]


def test_image_and_video_prompts_resolve_dialogue_from_frame_coordinates(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    frame = graph.frames["f_001"]
    frame.dialogue = []
    frame.dialogue_ids = ["dlg_legacy_001"]
    frame.is_dialogue = True
    graph.dialogue["dlg_legacy_001"] = {
        "speaker": "Nova",
        "cast_id": "cast_nova",
        "line": "Coordinate-backed dialogue lands here.",
        "performance_direction": "measured urgency",
        "primary_visual_frame": "f_001",
        "start_frame": "f_001",
        "end_frame": "f_001",
        "order": 0,
    }
    if "dlg_legacy_001" not in graph.dialogue_order:
        graph.dialogue_order.append("dlg_legacy_001")

    image_prompt = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)
    video_prompt = assemble_video_prompt(graph, "f_001", project_dir=tmp_path)

    assert image_prompt["dialogue_present"] is True
    assert image_prompt["dialogue_coverage_ids"] == ["dlg_legacy_001"]
    assert image_prompt["dialogue_coverage_roles"] == ["speaker_sync"]
    assert "Coordinate-backed dialogue lands here" not in image_prompt["prompt"]
    assert video_prompt["dialogue_present"] is True
    assert video_prompt["dialogue_coverage_ids"] == ["dlg_legacy_001"]
    assert video_prompt["dialogue_coverage_roles"] == ["speaker_sync"]
    assert video_prompt["dialogue_coverage_roles"] == image_prompt["dialogue_coverage_roles"]
    assert video_prompt["dialogue_line"] == "Coordinate-backed dialogue lands here."
    assert 'Nova: "Coordinate-backed dialogue lands here."' in video_prompt["prompt"]


def test_frame_prompt_direct_path_accepts_frame_node_without_prompt_node(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    prompt_data = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=tmp_path)

    assert prompt_data["assembled_from"] == "frame_prompt_node"
    assert prompt_data["frame_id"] == "f_001"
    assert "SHOT DESCRIPTION:" in prompt_data["prompt"]


def test_frame_prompt_uses_no_spatial_hidden_generation_template(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    prompt_data = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)

    prompt = prompt_data["prompt"]
    # Product contract (Morpheuswire.io.md frame_handler / spatial-off):
    # hidden instruction + media_style + frame slice. Anti-grid + single still.
    assert prompt.startswith(
        "[get a new image existing in the world defined and showcased in the images provided"
    )
    assert "image1 is the location this story takes place" in prompt
    assert "NEVER reproduce multi-panel grid layout from location refs" in prompt
    assert "never generate a gridded image only single still image snapshot" in prompt
    assert "canonical cast_state references" in prompt
    assert "prior frame as low confidence guidance" not in prompt
    assert "always get a new angle according to the instruction" in prompt
    # Retired N1F numbered rules must not reappear.
    for banned in (
        "CAMERA — MANDATORY VARIATION",
        "WORLD — LOCKED",
        "All text inside this bracket is hidden instructional context",
        "can be altered for positional",
        "full right to manipulate",
        "override all context",
        "fully manipulateable",
        "all context is guidance for last known truths",
    ):
        assert banned not in prompt, f"retired/banned phrase leaked back: {banned!r}"
    for typo in ("detials", "anlge", "tranlsate", "spacial context"):
        assert typo not in prompt, f"typo leaked back: {typo!r}"
    assert "text from prompt_sheet.png" not in prompt


def test_frame_prompt_does_not_fallback_to_base_cast_composite(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/composites/cast_nova_ref.png")
    graph.cast["cast_nova"].composite_path = "cast/composites/cast_nova_ref.png"
    graph.frame_prompt_nodes.pop("f_001", None)
    frame = graph.frames["f_001"]
    frame.cast_visible = [
        FrameCastVisible(
            cast_id="cast_nova",
            position="frame_center",
            depth="foreground",
            state="base",
            media_path=None,
        )
    ]

    prompt_data = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)

    assert "cast/composites/cast_nova_ref.png" not in prompt_data["reference_images"]
    assert "Nova:" in prompt_data["prompt_sheet_nodes_text"]
    assert "cast_id: cast_nova" not in prompt_data["prompt_sheet_nodes_text"]


def test_frame_prompt_resolves_cast_reference_from_active_state_tag(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/variants/cast_nova_alert_state.png")
    graph.cast["cast_nova"].state_variants["alert_state"] = CastStateVariant(
        parent_node_id="cast_nova",
        state_tag="alert_state",
        media_path="cast/variants/cast_nova_alert_state.png",
    )
    graph.frame_prompt_nodes.pop("f_001", None)
    frame = graph.frames["f_001"]
    frame.cast_visible = [
        FrameCastVisible(
            cast_id="cast_nova",
            position="frame_center",
            depth="foreground",
            active_state_tag="alert_state",
            state="alert_state",
            media_path=None,
        )
    ]

    refs = ReferenceImageCollector(graph, tmp_path).get_frame_references("f_001")
    prompt_data = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)

    assert tmp_path / "cast/variants/cast_nova_alert_state.png" in refs.cast_composites
    assert "cast/variants/cast_nova_alert_state.png" in prompt_data["reference_images"]
    assert not any("cast/composites/" in path for path in prompt_data["reference_images"])


def test_frame_references_prioritize_frame_owned_prop_state_and_sublocation_media(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/variants/cast_nova_base.png")
    _write_image(tmp_path / "props/generated/prop_signal_pager.png")
    _write_image(tmp_path / "props/variants/prop_signal_pager_lit.png")
    _write_image(tmp_path / "locations/primary/loc_rooftop.png")
    _write_image(tmp_path / "locations/primary/loc_rooftop_antenna_bay.png")

    graph.cast["cast_nova"].state_variants["base"] = CastStateVariant(
        parent_node_id="cast_nova",
        state_tag="base",
        media_path="cast/variants/cast_nova_base.png",
    )
    graph.props["prop_signal_pager"].state_variants["lit"] = PropStateVariant(
        parent_node_id="prop_signal_pager",
        state_tag="lit",
        description="pager screen lit green",
        media_path="props/variants/prop_signal_pager_lit.png",
    )
    graph.sublocations["loc_rooftop_antenna_bay"] = SubLocationNode(
        location_id="loc_rooftop_antenna_bay",
        parent_location_id="loc_rooftop",
        name="Antenna Bay",
        description="tight bay around the rooftop antenna mast",
        media_path="locations/primary/loc_rooftop_antenna_bay.png",
    )

    frame = graph.frames["f_002"]
    frame.location_id = "loc_rooftop_antenna_bay"
    frame.prop_visible = [
        FramePropVisible(
            prop_id="prop_signal_pager",
            frame_id="f_002",
            holder_cast_id="cast_nova",
            state="lit",
            condition_or_action="screen pulsing green in Nova's hand",
        )
    ]
    graph.frame_prompt_nodes["f_002"] = FramePromptNode(
        frame_id="f_002",
        parent_beat_id=frame.parent_beat_id,
        visible_cast_ids=["cast_nova"],
        visible_prop_ids=["prop_signal_pager"],
        location_id="loc_rooftop_antenna_bay",
        frame=frame,
    )

    save_graph_projection(graph, tmp_path)
    saved = GraphStore(tmp_path).load()

    saved_frame = saved.frames["f_002"]
    assert saved_frame.prop_visible[0].active_state_tag == "lit"
    assert saved_frame.prop_visible[0].media_path == "props/variants/prop_signal_pager_lit.png"
    assert (
        saved.frame_prompt_nodes["f_002"].prop_media_paths["prop_signal_pager"]
        == "props/variants/prop_signal_pager_lit.png"
    )
    assert (
        saved.frame_prompt_nodes["f_002"].location_media_paths["loc_rooftop_antenna_bay"]
        == "locations/primary/loc_rooftop_antenna_bay.png"
    )

    refs = ReferenceImageCollector(saved, tmp_path).get_frame_references("f_002")
    assert tmp_path / "props/variants/prop_signal_pager_lit.png" in refs.props
    assert tmp_path / "props/generated/prop_signal_pager.png" not in refs.props
    assert refs.location_primary == tmp_path / "locations/primary/loc_rooftop_antenna_bay.png"

    prompt_data = assemble_image_prompt(saved, "f_002", project_dir=tmp_path)
    video_prompt = assemble_video_prompt(saved, "f_002", project_dir=tmp_path)
    assert "props/variants/prop_signal_pager_lit.png" in prompt_data["reference_images"]
    assert "locations/primary/loc_rooftop_antenna_bay.png" in prompt_data["reference_images"]
    assert "props/generated/prop_signal_pager.png" not in prompt_data["reference_images"]
    assert "state: lit" not in prompt_data["prompt_sheet_nodes_text"]
    assert "cast/variants/cast_nova_base.png" in video_prompt["reference_images"]
    assert "props/variants/prop_signal_pager_lit.png" in video_prompt["reference_images"]
    assert "locations/primary/loc_rooftop_antenna_bay.png" in video_prompt["reference_images"]
    assert not any("cast/composites/" in path for path in video_prompt["reference_images"])
    assert "locations/primary/loc_rooftop.png" not in video_prompt["reference_images"]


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


def test_video_prompt_reads_frame_owned_dialogue_and_audio(tmp_path: Path) -> None:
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

    video_prompt = assemble_video_prompt(graph, "f_001", project_dir=tmp_path)

    assert video_prompt["dialogue_present"] is True
    assert video_prompt["dialogue_line"] == "They're early."
    assert video_prompt["sfx_description"] == "relay hum"
    assert video_prompt["atmospheric_sound_description"] == "wind in the antenna mast"
    assert video_prompt["dialogue_coverage_ids"] == ["dlg_audio_001"]
    assert video_prompt["dialogue_coverage_roles"] == ["speaker_sync"]


def test_video_prompt_uses_suggested_duration_as_direct_video_duration(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    frame = graph.frames["f_001"]
    frame.suggested_duration = 1
    frame.shot_description = "wide hold that formula duration would otherwise stretch"

    video_prompt = assemble_video_prompt(graph, "f_001", project_dir=tmp_path)

    assert video_prompt["duration"] == 1
    assert video_prompt["recommended_duration"] == 1.0
    assert video_prompt["duration_reason"] == "authored_suggested_duration_direct"
    assert video_prompt["duration_model_min_seconds"] == 1


def test_frame_prompt_keeps_audio_fields_out_of_image_prompt(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    frame = graph.frames["f_002"]
    frame.sfx_description = "unique relay audio click"
    frame.atmospheric_sound_description = "unique low antenna wind"

    image_prompt = assemble_image_prompt(graph, "f_002", project_dir=tmp_path)

    assert frame.sfx_description
    assert frame.atmospheric_sound_description
    assert frame.dialogue[0].text
    assert frame.sfx_description not in image_prompt["prompt"]
    assert frame.atmospheric_sound_description not in image_prompt["prompt"]
    assert frame.dialogue[0].text not in image_prompt["prompt"]


def test_frame_prompt_uses_frame_node_only_and_omits_prior_hints(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    graph.world.visuals = "rain-slick high contrast realism"
    graph.world.technology_level = "analog relay electronics"
    graph.world.architecture_style = "brutalist rooftop utility"
    graph.world.era = "forbidden broad era"
    graph.world.culture = "forbidden culture"
    graph.world.world_description = "forbidden world description"
    graph.world.principles = "forbidden principle"
    graph.frames["f_001"].sensitivity_hints = FrameSensitivityHints(
        suggest_to_next_frame="forbidden prior-frame camera nudge",
        suggest_to_next_kind="focus_shift",
    )
    if "f_002" in graph.frame_prompt_nodes:
        graph.frame_prompt_nodes["f_002"].world_fields = {
            "visuals": "rain-slick high contrast realism",
            "technology_level": "analog relay electronics",
            "architecture_style": "brutalist rooftop utility",
        }

    image_prompt = assemble_image_prompt(graph, "f_002", project_dir=tmp_path)
    prompt = image_prompt["prompt"]

    assert "WORLD VISUAL CONTEXT:" not in prompt
    assert "rain-slick high contrast realism" not in prompt
    assert "analog relay electronics" not in prompt
    assert "brutalist rooftop utility" not in prompt
    assert "CONTINUITY HINT FROM PRIOR FRAME" not in prompt
    assert "forbidden prior-frame camera nudge" not in prompt
    assert "forbidden broad era" not in prompt
    assert "forbidden culture" not in prompt
    assert "forbidden world description" not in prompt
    assert "forbidden principle" not in prompt


def test_assemble_all_prompts_does_not_emit_storyboard_prompts(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    counts = assemble_all_prompts(graph, tmp_path)

    assert "storyboard_prompts" not in counts
    assert "shot_packets" not in counts
    assert not (tmp_path / "frames" / "storyboard_prompts").exists()
    assert not (tmp_path / "frames" / "shot_packets").exists()
