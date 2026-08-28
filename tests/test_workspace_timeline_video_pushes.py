from __future__ import annotations

from web.workspace_api import _build_timeline_frames
from web.workspace_timeline import _annotate_planned_video_clips, _assign_display_numbers


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"media")


def test_timeline_frames_annotate_adjacent_shared_video_push(tmp_path):
    bundle_path = "video/clips/bundles/vpb_scene_001.mp4"
    single_path = "video/clips/f_003.mp4"
    for rel_path in (
        "frames/composed/f_001.png",
        "frames/composed/f_002.png",
        "frames/composed/f_003.png",
        bundle_path,
        single_path,
    ):
        _touch(tmp_path / rel_path)

    manifest = {
        "frames": [
            {
                "frameId": "f_001",
                "sequenceIndex": 1,
                "generatedImagePath": "frames/composed/f_001.png",
                "videoPath": bundle_path,
                "suggestedDuration": 4,
            },
            {
                "frameId": "f_002",
                "sequenceIndex": 2,
                "generatedImagePath": "frames/composed/f_002.png",
                "videoPath": bundle_path,
                "suggestedDuration": 5,
            },
            {
                "frameId": "f_003",
                "sequenceIndex": 3,
                "generatedImagePath": "frames/composed/f_003.png",
                "videoPath": single_path,
                "suggestedDuration": 3,
            },
        ]
    }

    frames = _build_timeline_frames(tmp_path, manifest)

    assert frames[0]["videoPushId"] == frames[1]["videoPushId"]
    assert frames[0]["videoPushFrameIds"] == ["f_001", "f_002"]
    assert frames[0]["videoPushRole"] == "start"
    assert frames[1]["videoPushRole"] == "end"
    assert frames[0]["videoShape"] == "bundle"
    assert frames[0]["videoPushSpan"] == 2
    assert frames[0]["videoPushDuration"] == 9.0

    assert frames[2]["videoPushId"] != frames[0]["videoPushId"]
    assert frames[2]["videoPushFrameIds"] == ["f_003"]
    assert frames[2]["videoPushRole"] == "single"
    assert frames[2]["videoShape"] == "single"


def test_planned_video_clip_is_visible_before_artifact_exists():
    timeline = [
        {"id": "f_001", "sequence": 1, "duration": 4},
        {"id": "f_002", "sequence": 2, "duration": 5},
    ]
    graph = {
        "video_clips": [
            {
                "clip_id": "clip_scene_001",
                "hero_frame_id": "f_001",
                "frame_ids": ["f_001", "f_002"],
                "duration_seconds": 9,
                "status": "rendering",
                "video_artifact_id": "",
            }
        ]
    }

    _annotate_planned_video_clips(timeline, graph)

    assert timeline[0]["videoPushId"] == "clip_scene_001"
    assert timeline[0]["videoPushFrameIds"] == ["f_001", "f_002"]
    assert timeline[0]["videoGenerationStatus"] == "rendering"
    assert timeline[1]["videoPushRole"] == "end"
    assert "videoUrl" not in timeline[0]


def test_story_atom_nested_clip_plan_is_visible_before_artifact_exists():
    timeline = [
        {"id": "frame_scene1_01", "sequence": 1, "duration": 4},
        {"id": "frame_scene1_02", "sequence": 2, "duration": 5},
    ]
    shared_plan = {
        "format": "storyatom.clip_plan.v1",
        "clips": [
            {
                "clip_id": "clip_scene_0001_0001",
                "frame_ids": ["frame_scene1_01", "frame_scene1_02"],
                "duration_s": 9,
            }
        ],
    }
    graph = {
        "schema_version": "story_atom/v1.5",
        "frames": {
            "frame_scene1_01": {"video_prompt_plan": shared_plan},
            "frame_scene1_02": {"video_prompt_plan": shared_plan},
        },
        "production_state": {"artifacts": {}},
    }

    _annotate_planned_video_clips(timeline, graph)

    assert timeline[0]["videoPushId"] == "clip_scene_0001_0001"
    assert timeline[0]["videoGenerationStatus"] == "pending"
    assert timeline[0]["videoPushDuration"] == 9.0
    assert timeline[1]["videoPushRole"] == "end"


def test_socket_column_order_is_regrouped_into_narrative_clip_order():
    timeline = [
        {"id": "scene1_frame1", "beatId": "beat_scene_0001_0001", "sequence": 1},
        {"id": "scene2_frame1", "beatId": "beat_scene_0002_0001", "sequence": 2},
        {"id": "scene1_frame2", "beatId": "beat_scene_0001_0001", "sequence": 3},
        {"id": "scene2_frame2", "beatId": "beat_scene_0002_0001", "sequence": 4},
    ]
    grouped = {
        "beat_scene_0001_0001": [timeline[0], timeline[2]],
        "beat_scene_0002_0001": [timeline[1], timeline[3]],
    }

    _assign_display_numbers(timeline, grouped, preserve_order=False)

    assert [frame["id"] for frame in timeline] == [
        "scene1_frame1",
        "scene1_frame2",
        "scene2_frame1",
        "scene2_frame2",
    ]
    assert [frame["sequence"] for frame in timeline] == [1, 2, 3, 4]
