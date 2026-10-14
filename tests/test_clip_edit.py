"""Test multimodal surgical video touchpoint engine."""
from __future__ import annotations

from pathlib import Path

import pytest

from media.ffmpeg_runner import run_ffmpeg
from pipeline.media.clip_edit import (
    cut_segment,
    edit_node_clip,
    get_stream_info,
    inspect_video_for_touchpoint,
    plan_edit_segment,
    splice_segment,
)


def _make_dummy_mp4(path: Path, duration_sec: int = 6) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Generate test video with audio
    run_ffmpeg([
        "-y",
        "-f", "lavfi",
        "-i", f"testsrc=duration={duration_sec}:size=320x240:rate=24",
        "-f", "lavfi",
        "-i", f"sine=frequency=440:duration={duration_sec}",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-c:a", "aac",
        str(path),
    ])
    return path


def test_get_stream_info(tmp_path: Path) -> None:
    clip = _make_dummy_mp4(tmp_path / "sample.mp4", duration_sec=5)
    info = get_stream_info(clip)
    assert info["duration_sec"] >= 4.9
    assert info["width"] == 320
    assert info["height"] == 240
    assert info["has_audio"] is True


def test_plan_edit_segment() -> None:
    # 30 second clip, edit from 10.0 to 14.0s
    plan = plan_edit_segment(30.0, 10.0, 14.0, handle_sec=0.5)
    assert plan["seg_start"] == 9.5
    assert plan["seg_end"] == 14.5
    assert plan["duration_sec"] == 5.0
    assert plan["fix_start"] == 0.5
    assert plan["fix_end"] == 4.5
    assert plan["whole"] is False


def test_cut_and_splice_segment(tmp_path: Path) -> None:
    src = _make_dummy_mp4(tmp_path / "orig.mp4", duration_sec=6)
    cut = tmp_path / "cut.mp4"
    out = tmp_path / "spliced.mp4"

    # Cut segment [1.5, 3.5]
    cut_segment(src, 1.5, 3.5, cut)
    assert cut.is_file()
    cut_info = get_stream_info(cut)
    assert 1.9 <= cut_info["duration_sec"] <= 2.1

    # Splice back into original
    splice_segment(src, cut, 1.5, 3.5, out)
    assert out.is_file()
    out_info = get_stream_info(out)
    assert 5.8 <= out_info["duration_sec"] <= 6.2


def test_inspect_and_edit_node_clip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED", raising=False)
    src = _make_dummy_mp4(tmp_path / "full_take.mp4", duration_sec=8)
    
    inspection = inspect_video_for_touchpoint(
        src,
        target_description="Swap coat color from black to red on Arthur",
        start_hint_sec=2.0,
        end_hint_sec=5.0,
    )
    assert inspection["touchpoint_window"]["start_sec"] == 2.0
    assert inspection["touchpoint_window"]["end_sec"] == 5.0

    # Run end-to-end surgical clip edit
    out = tmp_path / "fixed_take.mp4"
    report = edit_node_clip(
        src,
        edit_instruction="Replace black coat with crimson trench coat",
        edit_start_sec=2.0,
        edit_end_sec=5.0,
        output_path=out,
    )

    assert Path(report["output_video"]).is_file()
    assert report["model_used"] == "seedance_2_5"
    assert report["touched_seconds"] == 4.0  # (2.0 - 0.5 to 5.0 + 0.5 = 1.5 to 5.5 = 4.0s)
    assert report["saved_seconds"] >= 3.8
    assert report["cost_efficiency_percent"] >= 45.0


def test_surgical_actor_swap_with_reference_images(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline.media.clip_edit import load_pending_clip_edit, save_pending_clip_edit
    from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter

    src = _make_dummy_mp4(tmp_path / "video" / "clips" / "chr_0001.mp4", duration_sec=8)
    ref_plate = tmp_path / "references" / "cast" / "cast_new_actor.png"
    ref_plate.parent.mkdir(parents=True, exist_ok=True)
    ref_plate.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 64)

    from tests.test_director_boards import _png

    style = tmp_path / "references" / "style" / "moodboard.png"
    _png(style)
    pending = save_pending_clip_edit(
        tmp_path,
        node_id="chr_0001",
        edit_start_sec=2.0,
        edit_end_sec=4.5,
        prompt="Replace the courier with cast_new_actor keeping identical camera motion and lighting",
        reference_images=["cast_new_actor"],
    )
    assert pending.is_file()
    loaded = load_pending_clip_edit(tmp_path)
    assert loaded is not None
    assert loaded["node_id"] == "chr_0001"
    assert loaded["reference_images"] == ["cast_new_actor"]

    captured: dict[str, object] = {}

    def fake_create_video_job(self, *, model: str, prompt: str, extra_args: list[str]):
        captured["model"] = model
        captured["prompt"] = prompt
        captured["extra_args"] = extra_args
        # Return the cut segment URI as the rendered replacement
        cut_idx = extra_args.index("--video-references") + 1
        return {"id": "job_swap_1", "_result_url": Path(extra_args[cut_idx]).as_uri()}

    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED", "1")
    monkeypatch.setattr(HiggsfieldCLIAdapter, "_create_video_job", fake_create_video_job)

    report = edit_node_clip(
        src,
        edit_instruction=loaded["prompt"],
        edit_start_sec=loaded["edit_start_sec"],
        edit_end_sec=loaded["edit_end_sec"],
        reference_images=loaded["reference_images"],
        project_dir=tmp_path,
    )
    assert Path(report["output_video"]).is_file()
    # The cast plate, then the style reference last, described as style only.
    assert len(report["reference_images"]) == 2
    assert report["reference_images"][0].endswith("cast_new_actor.png")
    assert report["reference_images"][1].endswith("moodboard.png")
    assert "Reference image 2 is the STYLE REFERENCE" in report["formatted_prompt"]
    assert "Preserve the original camera trajectory" in report["formatted_prompt"]
    assert "Use reference image 1 (cast_new_actor.png)" in report["formatted_prompt"]
    assert captured["model"] == "seedance_2_5"
    assert report["mode_used"] == "video_edit"
    assert report["api_path"] == "bytedance/seedance-2.5/video-edit"
    extra_args = list(captured["extra_args"])  # type: ignore[arg-type]
    assert "--mode" in extra_args and extra_args[extra_args.index("--mode") + 1] == "video_edit"
    assert "--video-references" in extra_args
    assert "--image-references" in extra_args
    assert extra_args[extra_args.index("--image-references") + 1].endswith("cast_new_actor.png")
    assert [extra_args[i + 1] for i, a in enumerate(extra_args) if a == "--image-references"][-1].endswith("moodboard.png")



