from __future__ import annotations


def test_overlay_restores_dialogue_and_speakers_without_overwriting_package() -> None:
    from pipeline.storyatom.packages.clip_runtime import overlay_clip_plan_row

    package = {
        "clip_id": "clip_1",
        "duration_s": 4,
        "frames_consumed": ["frame_1"],
        "dialogue": [],
        "speakers": [],
    }
    row = {
        "clip_id": "clip_1",
        "frame_ids": ["frame_1"],
        "dialogue": [
            {"id": "dlg_1", "speaker": "cast_ren", "text": "Stay."},
        ],
        "speakers": ["cast_ren"],
    }

    merged = overlay_clip_plan_row(package, row)

    assert merged["dialogue"] == row["dialogue"]
    assert merged["speakers"] == ["cast_ren"]
    assert merged["frames_consumed"] == ["frame_1"]

    authored = {**package, "dialogue": [{"speaker": "cast_ren", "text": "Mine."}]}
    preserved = overlay_clip_plan_row(authored, row)
    assert preserved["dialogue"] == authored["dialogue"]


def test_legacy_voice_suffix_keeps_only_owned_speaker_and_audio_fx() -> None:
    from pipeline.storyatom.packages.clip_runtime import clip_owned_prompt

    package = {
        "clip_id": "clip_1",
        "duration_s": 4,
        "frames_consumed": ["frame_1"],
        "speakers": ["cast_ren"],
        "timeline": [
            {
                "kind": "dialogue",
                "speaker": "cast_ren",
                "text": "Walk.",
                "dialogue_id": "dlg_1",
            }
        ],
        # Deliberately no structured voices[] so compatibility fallback runs.
        "prompt": (
            "CAMERA: slow push in\n"
            "cast_ren: Walk.\n"
            "cast_lyra: Not yours.\n"
            "Speaker Voice Details\n"
            "cast_ren: pitch low; timbre gravelled; tone level; delivery unhurried\n"
            "cast_lyra: pitch high; timbre bright; tone sharp; delivery clipped\n"
            "Audio FX\n"
            "Room tone: quiet ventilation\n"
        ),
    }

    prompt = clip_owned_prompt(package)

    assert "cast_ren: Walk." in prompt
    assert "cast_lyra: Not yours." not in prompt
    suffix = prompt.split("Speaker Voice Details", 1)[-1]
    assert "cast_ren: pitch low" in suffix
    assert "cast_lyra: pitch high" not in suffix
    assert "Audio FX" in suffix
    assert "Room tone: quiet ventilation" in suffix
