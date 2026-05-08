from __future__ import annotations

from pathlib import Path

from PIL import Image

from graph.schema import (
    CastFrameRole,
    CastFrameState,
    CastIdentity,
    CastNode,
    CastVoice,
    FrameNode,
    NarrativeRole,
    Posture,
)
from graph.video_bundle_planner import (
    apply_video_bundle_to_prompt,
    build_video_push_judge_contexts,
    plan_video_prompt_bundles,
)
from media_paths import validate_graph_media_path
from tests.test_pipeline_smoke_e2e import _prov, build_live_smoke_graph
from video_prompt_projection import build_video_request_projection


def _write_image(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 128), color).save(path)


def _seed_media(project_dir: Path, frame_ids: list[str]) -> None:
    _write_image(project_dir / "cast/composites/cast_nova_ref.png", (120, 30, 70))
    _write_image(project_dir / "cast/composites/cast_ion_ref.png", (20, 90, 140))
    for index, frame_id in enumerate(frame_ids, 1):
        _write_image(project_dir / f"frames/composed/{frame_id}_gen.png", (40 + index * 20, 60, 90))


def _add_second_cast(graph) -> None:
    graph.cast["cast_ion"] = CastNode(
        cast_id="cast_ion",
        name="Ion",
        identity=CastIdentity(
            age_descriptor="30s",
            gender="male",
            physical_description="tall man with a tense profile",
            wardrobe_description="gray tactical jacket",
        ),
        voice=CastVoice(voice_description="quiet baritone"),
        role=NarrativeRole.SUPPORTING,
        composite_path="cast/composites/cast_ion_ref.png",
        composite_status="generated",
        provenance=_prov("Ion stands with Nova in the same video push."),
    )


def _add_continuity_frames(graph) -> None:
    scene_id = "scene_01"
    for sequence_index, frame_id in ((3, "f_003"), (4, "f_004")):
        graph.frames[frame_id] = FrameNode(
            frame_id=frame_id,
            scene_id=scene_id,
            sequence_index=sequence_index,
            narrative_beat=f"Nova and Ion cross the rooftop in continuous motion {sequence_index}.",
            source_text="Nova and Ion move together across the roof.",
            location_id="loc_rooftop",
            action_summary="Nova and Ion move as one continuous screen action.",
            continuity_chain=True,
            previous_frame_id="f_002" if frame_id == "f_003" else "f_003",
            next_frame_id="f_004" if frame_id == "f_003" else "",
            provenance=_prov("Nova and Ion continue the rooftop movement."),
        )
        graph.cast_frame_states[f"cast_nova@{frame_id}"] = CastFrameState(
            cast_id="cast_nova",
            frame_id=frame_id,
            frame_role=CastFrameRole.SUBJECT,
            posture=Posture.WALKING,
            screen_position="frame_left",
            facing_direction="profile_right",
            emotion="focused",
            provenance=_prov("Nova walks through frame left."),
        )
        graph.cast_frame_states[f"cast_ion@{frame_id}"] = CastFrameState(
            cast_id="cast_ion",
            frame_id=frame_id,
            frame_role=CastFrameRole.SUBJECT,
            posture=Posture.WALKING,
            screen_position="frame_right",
            facing_direction="profile_right",
            emotion="alert",
            provenance=_prov("Ion walks through frame right."),
        )
    graph.frame_order.extend(["f_003", "f_004"])


def test_visual_push_decisions_create_single_bundle_with_cast_grid_reference(tmp_path):
    graph = build_live_smoke_graph(tmp_path)
    _add_second_cast(graph)
    _add_continuity_frames(graph)
    _seed_media(tmp_path, ["f_001", "f_002", "f_003", "f_004"])

    bundles = plan_video_prompt_bundles(
        graph,
        tmp_path,
        visual_push_decisions=[
            {
                "left_frame_id": "f_003",
                "right_frame_id": "f_004",
                "same_video_push": True,
                "confidence": 0.92,
                "reason": "same rendered location, cast, wardrobe, and screen direction",
            }
        ],
    )

    visual_bundle = next(bundle for bundle in bundles if bundle["bundle_type"] == "visual_video_push")
    assert visual_bundle["frame_ids"] == ["f_003", "f_004"]
    cast_grid = visual_bundle["compiled_context"]["bundle_cast_reference_image"]
    assert cast_grid.startswith("cast/composites/video_bundle_refs/")
    assert (tmp_path / cast_grid).exists()

    prompt_state = apply_video_bundle_to_prompt(
        {
            "frame_id": "f_003",
            "prompt": "Generate a cinematic motion clip.",
            "reference_images": ["cast/composites/cast_nova_ref.png", "locations/primary/loc_rooftop.png"],
        },
        visual_bundle,
    )
    assert prompt_state["reference_images"] == [
        "locations/primary/loc_rooftop.png",
        "frames/composed/f_004_gen.png",
        cast_grid,
    ]
    assert prompt_state["video_prompt_node"]["bundle_id"] == visual_bundle["bundle_id"]
    assert prompt_state["video_prompt_node"]["source_order"][:4] == [
        "dialogue",
        "tone_delivery",
        "speaker_id",
        "video_bundle_prompt",
    ]


def test_dialogue_boundary_splits_visual_push_candidates(tmp_path):
    graph = build_live_smoke_graph(tmp_path)
    _seed_media(tmp_path, ["f_001", "f_002"])

    bundles = plan_video_prompt_bundles(
        graph,
        tmp_path,
        visual_push_decisions=[
            {
                "left_frame_id": "f_001",
                "right_frame_id": "f_002",
                "same_video_push": True,
                "confidence": 0.99,
                "reason": "visually similar",
            }
        ],
    )

    assert not any(bundle["frame_ids"] == ["f_001", "f_002"] for bundle in bundles)


def test_bundle_prompt_projects_into_video_prompt_node_request():
    prompt_state = apply_video_bundle_to_prompt(
        {
            "frame_id": "f_003",
            "prompt": "Generate a cinematic motion clip.",
            "reference_images": ["locations/primary/loc_rooftop.png"],
            "duration": 8,
        },
        {
            "bundle_id": "vpb_002",
            "bundle_type": "visual_video_push",
            "frame_ids": ["f_003", "f_004"],
            "dialogue_ids": ["dlg_001"],
            "video_bundle_prompt": "Hold one continuous take as Nova and Ion cross frame together.",
            "video_bundle_prompt_status": "complete",
            "compiled_context": {
                "frame_media_paths": {"f_004": "frames/composed/f_004_gen.png"},
                "video_reference_images_by_frame": {},
                "bundle_cast_reference_image": "cast/composites/video_bundle_refs/vpb_002_cast_grid_abc.png",
                "frames": [
                    {
                        "frame_id": "f_003",
                        "sequence_index": 3,
                        "dialogue": [
                            {
                                "cast_id": "cast_nova",
                                "speaker_tag": "Nova",
                                "tone_delivery": "urgent whisper",
                                "text": "Keep moving.",
                                "text_coordinate": "dlg_001",
                            }
                        ],
                        "background_visual_description": "rain crosses the rooftop",
                        "sfx_description": "boots on wet concrete",
                        "atmospheric_sound_description": "distant thunder",
                        "shot_description": "medium two-shot tracking right",
                        "lighting": "cold rim light",
                        "emotion": "focused urgency",
                    },
                    {
                        "frame_id": "f_004",
                        "sequence_index": 4,
                        "dialogue": [
                            {
                                "cast_id": "cast_nova",
                                "speaker_tag": "Nova",
                                "tone_delivery": "urgent whisper",
                                "text": "Keep moving.",
                                "text_coordinate": "dlg_001",
                            }
                        ],
                        "background_visual_description": "the service hatch nears frame right",
                        "shot_description": "continue the same tracking move",
                    },
                ],
            },
        },
    )
    payload = build_video_request_projection(prompt_state)

    assert payload["prompt_source"] == "video_prompt_node"
    assert payload["dialogue_text"] == 'Nova: "Keep moving."'
    assert payload["video_bundle_frame_ids"] == ["f_003", "f_004"]
    motion = payload["motion_prompt"]
    assert motion.index("speaker_id cast_nova") < motion.index("Hold one continuous take")
    assert motion.index("Hold one continuous take") < motion.index("rain crosses the rooftop")
    assert motion.index("rain crosses the rooftop") < motion.index("boots on wet concrete")
    assert motion.index("boots on wet concrete") < motion.index("distant thunder")
    assert motion.index("distant thunder") < motion.index("medium two-shot tracking right")
    assert motion.index("medium two-shot tracking right") < motion.index("cold rim light")
    assert motion.index("cold rim light") < motion.index("focused urgency")
    assert payload["video_bundle_frame_ids"] == ["f_003", "f_004"]


def test_video_bundle_prompt_middle_strips_dialogue_and_audio_leaks():
    prompt_state = apply_video_bundle_to_prompt(
        {
            "frame_id": "f_003",
            "prompt": "Generate a cinematic motion clip.",
            "reference_images": [],
            "duration": 8,
        },
        {
            "bundle_id": "vpb_003",
            "bundle_type": "visual_video_push",
            "frame_ids": ["f_003", "f_004"],
            "dialogue_ids": ["dlg_001"],
            "video_bundle_prompt": (
                "0-5s: Nova crosses frame with Ion in a continuous tracking move.\n\n"
                "AUDIO DESCRIPTION:\n"
                "Native audio says \"Keep moving.\" with rain under the line.\n\n"
                "5-8s: /cut to the hatch; hold on the actors' shared eyeline."
            ),
            "video_bundle_prompt_status": "complete",
            "compiled_context": {
                "frames": [
                    {
                        "frame_id": "f_003",
                        "sequence_index": 3,
                        "dialogue": [
                            {
                                "cast_id": "cast_nova",
                                "speaker_tag": "Nova",
                                "tone_delivery": "urgent whisper",
                                "text": "Keep moving.",
                                "text_coordinate": "dlg_001",
                            }
                        ],
                        "background_visual_description": "rain crosses the rooftop",
                        "sfx_description": "boots on wet concrete",
                        "atmospheric_sound_description": "distant thunder",
                        "shot_description": "medium two-shot tracking right",
                        "lighting": "cold rim light",
                        "emotion": "focused urgency",
                    }
                ],
            },
        },
    )
    payload = build_video_request_projection(prompt_state)
    motion = payload["motion_prompt"]

    assert payload["dialogue_text"] == 'Nova: "Keep moving."'
    assert "Nova crosses frame with Ion" in motion
    assert "/cut to the hatch" in motion
    assert "AUDIO DESCRIPTION" not in motion
    assert "Native audio says" not in motion
    assert '"Keep moving."' not in motion


def test_video_push_judge_contexts_and_bundle_video_paths_are_graph_safe(tmp_path):
    graph = build_live_smoke_graph(tmp_path)
    _seed_media(tmp_path, ["f_001", "f_002"])

    contexts = build_video_push_judge_contexts(graph, tmp_path)
    assert contexts[0]["image_path"] == "frames/composed/f_001_gen.png"
    assert contexts[0]["image_exists"] is True

    assert (
        validate_graph_media_path("frame_video", "f_003", "video/clips/bundles/vpb_002.mp4")
        == "video/clips/bundles/vpb_002.mp4"
    )
    assert (
        validate_graph_media_path("frame_video", "f_003", "video/clips/f_003_extended.mp4")
        == "video/clips/f_003_extended.mp4"
    )
