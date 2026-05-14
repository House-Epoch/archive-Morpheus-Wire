from __future__ import annotations

from web.workspace_api import _build_timeline_frames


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
