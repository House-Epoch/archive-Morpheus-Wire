"""Story Atom main → Morpheus video contract: speech, seams, and duration."""

from __future__ import annotations

from pathlib import Path

from pipeline.ensemble.clip_dialogue import trim_clip_to_logical_seconds
from pipeline.storyatom.packages.clip_transport import (
    plan_provider_windows,
    provider_request_seconds,
)
from pipeline.storyatom.packages.execute import (
    _v2_extension_transport,
    _v2_primary_overflow_transport,
)
from pipeline.storyatom.packages.video_capabilities import default_video_capabilities
from pipeline.storyatom.packages.clip_runtime import clip_owned_prompt, clip_runtime_spec


def _clip(
    *,
    duration_s: int = 6,
    extension_s: int = 0,
    primary_dialogue: list[dict] | None = None,
    extension_dialogue: list[dict] | None = None,
    motion_timeline: list[dict] | None = None,
    extension_timeline: list[dict] | None = None,
) -> dict:
    return {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": "clip_scene_0001_0001",
        "clip_id": "clip_scene_0001_0001",
        "container_id": "scene_0001",
        "frames_consumed": ["frame_001"],
        "frames": [{"frame_id": "frame_001", "role": "opening_anchor", "order": 1}],
        "opening_anchor_context": {
            "frame_id": "frame_001",
            "role": "opening_anchor",
            "authored_frame": {"composition": "The beat begins.", "light": "Hard side light."},
        },
        "duration_s": duration_s,
        "voices": [
            {
                "cast_id": "cast_bowen",
                "pitch": "mid",
                "timbre": "clear",
                "tone": "warm",
                "delivery": "measured",
            }
        ],
        "acting": {"dialogue": list(primary_dialogue or [])},
        "motion": {
            "direction": "Hold the opening mark, then travel.",
            "timeline": list(motion_timeline or []),
        },
        "extension": {
            "budget_s": extension_s,
            "dialogue": list(extension_dialogue or []),
            "motion_direction": "Continue the authored extension.",
            "timeline": list(
                extension_timeline
                or (
                    [{"kind": "hold", "start_s": 0.0, "end_s": float(extension_s)}]
                    if extension_s
                    else []
                )
            ),
        },
        "references": {
            "required": [
                {"reference_id": "frame_001", "role": "opening_anchor", "required": True}
            ],
            "optional": [],
        },
        "provider_ready": True,
    }


def test_capabilities_keep_primary_and_continuation_models_apart() -> None:
    caps = default_video_capabilities()
    assert caps.primary_model == "grok-imagine-video-1.5"
    assert caps.continuation_model == "grok-imagine-video"
    assert not hasattr(caps, "model")


def test_six_second_primary_needs_no_extension() -> None:
    package = _clip(duration_s=6)
    spec = clip_runtime_spec(package)
    assert spec.duration_s == 6
    assert spec.extension_duration_s == 0
    primary_s, prompts, durations = _v2_primary_overflow_transport(package, 6)
    assert primary_s == 6
    assert prompts == ()
    assert durations == ()


def test_fourteen_second_primary_moves_seam_off_spk_crossing_ten() -> None:
    package = _clip(
        duration_s=14,
        primary_dialogue=[
            {
                "dialogue_id": "spk_dlg_0001_0001",
                "speaker_id": "cast_bowen",
                "speaker_name": "Bowen",
                "text": "Jack Jones already cut it.",
                "start_s": 9.1,
                "end_s": 11.0,
                "tone": "tight",
                "line_delivery": "under breath",
                "delivery": "quietly",
            }
        ],
    )
    primary_s, prompts, durations = _v2_primary_overflow_transport(package, 14)
    assert primary_s == 9.1
    assert durations == (4.9,)
    assert abs(primary_s + sum(durations) - 14.0) < 1e-6
    assert "Jack Jones already cut it." in prompts[0]
    windows = plan_provider_windows(
        14.0,
        dialogue=((9.1, 11.0),),
        label="v2 primary",
    )
    assert windows == ((0.0, 9.1), (9.1, 14.0))


def test_ten_second_primary_plus_five_second_authored_extension() -> None:
    package = _clip(
        duration_s=10,
        extension_s=5,
        extension_dialogue=[
            {
                "dialogue_id": "dlgx_0001",
                "speaker_id": "cast_bowen",
                "speaker_name": "Bowen",
                "text": "Then we make ours better.",
                "start_s": 1.0,
                "end_s": 3.0,
                "delivery": "firm",
            }
        ],
    )
    primary_s, overflow, overflow_s = _v2_primary_overflow_transport(package, 10)
    assert primary_s == 10
    assert overflow == ()
    prompts, durations = _v2_extension_transport(package, 5)
    assert durations == (5.0,)
    assert "Then we make ours better." in prompts[0]


def test_fifteen_second_extension_keeps_multiple_spk_and_dlgx() -> None:
    package = _clip(
        duration_s=6,
        extension_s=15,
        extension_dialogue=[
            {
                "dialogue_id": "spk_dlg_0002_0001",
                "speaker_id": "cast_bowen",
                "speaker_name": "Bowen",
                "text": "First chunk.",
                "start_s": 8.2,
                "end_s": 10.4,
            },
            {
                "dialogue_id": "dlgx_0002",
                "speaker_id": "cast_bowen",
                "speaker_name": "Bowen",
                "text": "Authored whole line.",
                "start_s": 12.0,
                "end_s": 13.5,
            },
        ],
        extension_timeline=[
            {"kind": "move", "start_s": 0.0, "end_s": 8.0},
            {"kind": "settle", "start_s": 8.0, "end_s": 15.0},
        ],
    )
    prompts, durations = _v2_extension_transport(package, 15)
    assert abs(sum(durations) - 15.0) < 1e-6
    assert all(2.0 <= item <= 10.0 for item in durations)
    joined = "\n".join(prompts)
    assert "First chunk." in joined
    assert "Authored whole line." in joined
    assert joined.count("First chunk.") == 1
    assert joined.count("Authored whole line.") == 1


def test_motion_only_extension_uses_motion_boundary() -> None:
    package = _clip(
        duration_s=6,
        extension_s=14,
        extension_timeline=[
            {"kind": "move", "start_s": 0.0, "end_s": 8.5},
            {"kind": "settle", "start_s": 8.5, "end_s": 14.0},
        ],
    )
    _prompts, durations = _v2_extension_transport(package, 14)
    assert durations == (8.5, 5.5)


def test_mixed_spk_and_native_dlgx_survive_runtime() -> None:
    package = _clip(
        duration_s=8,
        primary_dialogue=[
            {
                "dialogue_id": "spk_dlg_0001_0001",
                "speaker_id": "cast_bowen",
                "speaker_name": "Bowen",
                "text": "Chunked speech.",
                "start_s": 1.0,
                "end_s": 2.2,
                "tone": "soft",
                "line_delivery": "under breath",
                "delivery": "quietly",
                "voice": {"pitch": "mid", "timbre": "clear", "tone": "warm", "delivery": "measured"},
            },
            {
                "dialogue_id": "dlgx_0003",
                "speaker_id": "cast_bowen",
                "speaker_name": "Bowen",
                "text": "Native authored line.",
                "start_s": 3.0,
                "end_s": 4.5,
                "tone": "steady",
                "line_delivery": "measured",
                "delivery": "even",
            },
        ],
    )
    spec = clip_runtime_spec(package)
    assert "spk_dlg_0001_0001" in spec.dialogue_ids
    assert "dlgx_0003" in spec.dialogue_ids
    prompt = clip_owned_prompt(package)
    assert "Chunked speech." in prompt
    assert "Native authored line." in prompt
    assert "line_tone=soft" in prompt
    assert "line_delivery=under breath" in prompt


def test_provider_integer_request_ceils_but_trim_keeps_logical_duration(tmp_path: Path) -> None:
    assert provider_request_seconds(6.3) == 7
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"fake")
    calls: list[list[str]] = []

    def probe(_args: list[str], **_kwargs: object) -> object:
        return type("R", (), {"stdout": "7.000\n", "returncode": 0})()

    def ffmpeg(args: list[str], **_kwargs: object) -> None:
        calls.append(list(args))
        Path(args[-1]).write_bytes(b"trimmed")

    trim_clip_to_logical_seconds(
        clip,
        6.3,
        run_ffmpeg_fn=ffmpeg,
        run_ffprobe_fn=probe,
    )
    assert any("-t" in item and "6.300" in item for item in (calls[0],) if calls)
    assert clip.read_bytes() == b"trimmed"
