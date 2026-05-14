"""
Schema round-trip tests — every §3.3 canonical node serializes and deserializes
preserving every field. Catches accidental field drops during cluster work.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.graph.schema import (
    ProjectNode,
    WorldContext,
    VisualDirection,
    CastNode,
    CastIdentity,
    CastVoice,
    CastStateVariant,
    LocationNode,
    SubLocationNode,
    PropNode,
    PropStateVariant,
    BeatNode,
    FrameNode,
    FrameCastVisible,
    FrameDialogueTurn,
    FrameDialogueEnvironment,
    NarrativeGraph,
    Provenance,
    FieldProvenance,
)
from pipeline.graph.frame_prompt_packet import FramePromptPacket
from pipeline.graph.store import GraphStore


def _assert_roundtrip(original):
    """Assert that a Pydantic model survives dump -> validate."""
    dumped = original.model_dump(mode="json")
    restored = original.__class__.model_validate_json(original.model_dump_json())
    restored_dumped = restored.model_dump(mode="json")
    assert restored_dumped == dumped, (
        f"{original.__class__.__name__} round-trip failed:\n"
        f"  original keys: {sorted(dumped.keys())}\n"
        f"  restored keys: {sorted(restored_dumped.keys())}"
    )


def test_project_node_roundtrip():
    _assert_roundtrip(
        ProjectNode(
            project_id="roundtrip-test",
            title="Test Project",
            pipeline="story_upload",
            creative_freedom="high",
            dialogue_policy="natural",
            frame_budget=24,
            output_size="1080p",
            aspect_ratio="16:9",
            source_files=["outline.md"],
            provenance=Provenance(source_prose_chunk="test", generated_by="test"),
        )
    )


def test_world_context_roundtrip():
    _assert_roundtrip(
        WorldContext(
            era="modern",
            culture="urban",
            technology_level="advanced",
            world_description="a cyberpunk city",
            architecture_style="brutalist",
            principles="no flying cars",
        )
    )


def test_visual_direction_roundtrip():
    _assert_roundtrip(
        VisualDirection(
            media_style="live_clear",
            style_prefix="cinematic noir",
        )
    )


def test_cast_node_roundtrip():
    _assert_roundtrip(
        CastNode(
            cast_id="cast_test",
            name="Test Character",
            display_name="Test",
            personality="stoic",
            role="protagonist",
            story_summary="hero arc",
            identity=CastIdentity(
                gender="male",
                hair="short black",
                eyes="brown",
                build="athletic",
            ),
            voice=CastVoice(
                voice_description="deep",
                tone="serious",
            ),
            state_variants={
                "default": CastStateVariant(
                    parent_node_id="cast_test",
                    state_tag="default",
                    description="default state",
                    clothing="jacket",
                    top="shirt",
                    bottom="pants",
                    foot_ware="boots",
                )
            },
        )
    )


def test_location_node_roundtrip():
    _assert_roundtrip(
        LocationNode(
            location_id="loc_test",
            name="Test Location",
            description="a dark alley",
            story_summary="key scene",
            size="medium",
            structures="brick walls",
            appearance="grime-covered",
            northfacing="brick wall",
            southfacing="street entrance",
            eastfacing="fire escape",
            westfacing="dumpster",
            exterior_view="narrow urban alley",
        )
    )


def test_sublocation_node_roundtrip():
    _assert_roundtrip(
        SubLocationNode(
            location_id="sub_test",
            name="Alcove",
            parent_location_id="loc_test",
            description="shaded recess",
            size="small",
            structures="overhang",
            appearance="shadowed",
        )
    )


def test_prop_node_roundtrip():
    _assert_roundtrip(
        PropNode(
            prop_id="prop_test",
            name="Test Prop",
            description="a glowing orb",
            story_summary="macguffin",
            appearance="smooth sphere",
            use="light source",
            states=["dormant", "active"],
            state_variants={
                "active": PropStateVariant(
                    parent_node_id="prop_test",
                    state_tag="active",
                    name="Glowing Orb",
                    description="pulsing with light",
                    appearance="bright sphere",
                )
            },
        )
    )


def test_beat_node_roundtrip():
    _assert_roundtrip(
        BeatNode(
            beat_id="beat_1",
            time_of_day="night",
            cast_present=["cast_test"],
            primary_location="loc_test",
            props_present=["prop_test"],
        )
    )


def test_frame_node_roundtrip():
    _assert_roundtrip(
        FrameNode(
            frame_id="frame_1",
            scene_id="scene_1",
            sequence_index=0,
            parent_beat_id="beat_1",
            cast_visible=[FrameCastVisible(cast_id="cast_test", position="center")],
            dialogue=[FrameDialogueTurn(speaker_tag="cast_test", text="Hello")],
            dialogue_environment=FrameDialogueEnvironment(
                medium="comms",
                intensity="whisper",
                atmosphere=["static"],
            ),
            estimated_dialogue_duration_sec=5.5,
            primary_clip_duration_sec=4.0,
            video_extension_required=True,
            video_extension_count=1,
            video_extension_total_duration_sec=7.0,
            video_extension_paths=["video/extensions/f_001_ext_001.mp4"],
            video_extension_prompts=["Continue: Hello"],
            shot_description="wide shot",
            background_visual_description="dark alley",
            lighting="low-key",
            emotion="tense",
        )
    )


def test_legacy_frame_wrappers_migrate_to_flat_frame_fields():
    frame = FrameNode.model_validate({
        "frame_id": "frame_1",
        "scene_id": "beat_1",
        "sequence_index": 0,
        "cinematic_tag": {"ai_prompt_language": "close pressure frame"},
        "composition": {"shot": "close_up", "angle": "low", "movement": "slow_push"},
        "directing": {"beat_turn": "Nova realizes the trap", "background_life": "alarms pulse"},
        "environment": {
            "lighting": {"direction": "side_right", "quality": "harsh"},
            "atmosphere": {"ambient_motion": "warning lights sweep"},
            "background_depth": "corridor falls away",
        },
        "background": {
            "visible_description": "metal corridor",
            "background_sound": "alarm tone",
            "background_music": "low pulse",
        },
    })

    dumped = frame.model_dump()
    assert "composition" not in dumped
    assert "directing" not in dumped
    assert "environment" not in dumped
    assert "background" not in dumped
    assert "cinematic_tag" not in dumped
    assert "close pressure frame" in frame.shot_description
    assert "Nova realizes the trap" in frame.shot_description
    assert "warning lights sweep" in frame.background_visual_description
    assert "side_right" in frame.lighting
    assert frame.sfx_description == "alarm tone"
    assert "low pulse" in frame.atmospheric_sound_description


def test_legacy_shot_intent_packet_migrates_to_shot_description():
    packet = FramePromptPacket.model_validate({
        "frame_id": "frame_1",
        "scene_id": "beat_1",
        "sequence_index": 0,
        "shot_intent": {
            "shot": "medium_shot",
            "angle": "eye_level",
            "movement": "slow_push",
            "dramatic_purpose": "tighten the threat",
            "beat_turn": "Nova realizes the team is early",
        },
    })

    dumped = packet.model_dump()
    assert dumped["beat_id"] == "beat_1"
    assert dumped["shot_description"] == (
        "medium_shot | eye_level | slow_push | tighten the threat | Nova realizes the team is early"
    )
    assert "shot_intent" not in dumped


def test_beat_aliases_for_legacy_scene_fields():
    frame = FrameNode(frame_id="frame_1", beat_id="beat_1", sequence_index=0)
    assert frame.beat_id == "beat_1"
    assert frame.parent_beat_id == "beat_1"
    assert frame.scene_id == "beat_1"
    frame.beat_id = "beat_2"
    assert frame.parent_beat_id == "beat_2"
    assert frame.scene_id == "beat_2"

    turn = FrameDialogueTurn.model_validate({
        "dialogue_id": "dlg_1",
        "speaker": "Test",
        "raw_line": "Hello",
        "performance_direction": "quiet",
    })
    assert turn.text_coordinate == "dlg_1"
    assert turn.speaker_tag == "Test"
    assert turn.text == "Hello"
    assert turn.tone_delivery == "quiet"


def test_legacy_dialogue_registry_migrates_to_frame_dialogue():
    graph = NarrativeGraph.model_validate({
        "project": {"project_id": "dialogue-migration", "title": "Dialogue Migration"},
        "beats": {
            "beat_1": {
                "beat_id": "beat_1",
                "provenance": {"source_prose_chunk": "beat", "generated_by": "test"},
            }
        },
        "frames": {
            "frame_1": {
                "frame_id": "frame_1",
                "scene_id": "beat_1",
                "sequence_index": 0,
                "parent_beat_id": "beat_1",
                "provenance": {"source_prose_chunk": "frame", "generated_by": "test"},
            }
        },
        "frame_order": ["frame_1"],
        "beat_order": ["beat_1"],
        "dialogue": {
            "dlg_1": {
                "dialogue_id": "dlg_1",
                "beat_id": "beat_1",
                "order": 1,
                "speaker": "Nova",
                "cast_id": "cast_nova",
                "start_frame": "frame_1",
                "end_frame": "frame_1",
                "primary_visual_frame": "frame_1",
                "raw_line": "They're early.",
                "performance_direction": "hushed",
                "env_medium": "comms",
                "env_intensity": "quiet",
                "env_atmosphere": ["static"],
                "estimated_duration_sec": 5.0,
                "primary_clip_duration_sec": 4.0,
                "video_extension_required": True,
                "video_extension_count": 1,
                "video_extension_total_duration_sec": 7.0,
                "video_extension_prompt": "Continue the line.",
                "video_extension_paths": ["video/extensions/f_001_ext_001.mp4"],
                "provenance": {"source_prose_chunk": "dialogue", "generated_by": "test"},
            }
        },
        "dialogue_order": ["dlg_1"],
    })

    frame = graph.frames["frame_1"]
    assert frame.dialogue_ids == ["dlg_1"]
    assert frame.dialogue[0].text_coordinate == "dlg_1"
    assert frame.dialogue[0].text == "They're early."
    assert frame.dialogue[0].speaker_tag == "Nova"
    assert frame.dialogue_environment.medium == "comms"
    assert frame.dialogue_environment.intensity == "quiet"
    assert frame.dialogue_environment.atmosphere == ["static"]
    assert frame.estimated_dialogue_duration_sec == 5.0
    assert frame.primary_clip_duration_sec == 4.0
    assert frame.video_extension_required is True
    assert frame.video_extension_prompts == ["Continue the line."]


def test_narrative_graph_store_roundtrip(tmp_path: Path):
    """NarrativeGraph survives GraphStore save -> load."""
    graph = NarrativeGraph(
        project=ProjectNode(project_id="store-test", title="Store Test"),
        world=WorldContext(era="modern", culture="urban"),
        visual=VisualDirection(media_style="live_clear"),
        cast={"cast_test": CastNode(
            cast_id="cast_test", name="Alice",
            provenance=Provenance(source_prose_chunk="test", generated_by="test")
        )},
        locations={"loc_test": LocationNode(
            location_id="loc_test", name="Alley",
            provenance=Provenance(source_prose_chunk="test", generated_by="test")
        )},
        sublocations={"sub_test": SubLocationNode(
            location_id="sub_test", name="Nook", parent_location_id="loc_test",
            provenance=Provenance(source_prose_chunk="test", generated_by="test")
        )},
        props={"prop_test": PropNode(
            prop_id="prop_test", name="Orb",
            provenance=Provenance(source_prose_chunk="test", generated_by="test")
        )},
        beats={"beat_1": BeatNode(
            beat_id="beat_1", time_of_day="night",
            provenance=Provenance(source_prose_chunk="test", generated_by="test")
        )},
        frames={
            "frame_1": FrameNode(
                frame_id="frame_1",
                scene_id="scene_1",
                sequence_index=0,
                parent_beat_id="beat_1",
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
    )

    store = GraphStore(tmp_path)
    store.save(graph)
    loaded = store.load()

    assert loaded.project.project_id == graph.project.project_id
    assert loaded.world.era == graph.world.era
    assert loaded.cast["cast_test"].name == graph.cast["cast_test"].name
    assert loaded.locations["loc_test"].name == graph.locations["loc_test"].name
    assert loaded.beats["beat_1"].time_of_day == graph.beats["beat_1"].time_of_day
