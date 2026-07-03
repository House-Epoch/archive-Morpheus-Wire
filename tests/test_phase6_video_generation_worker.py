from __future__ import annotations

import json
import subprocess

from pipeline.phase6_video_generation_worker import (
    VideoGenerationWorkerContext,
    process_generation_item,
)


def _context(tmp_path, **overrides) -> VideoGenerationWorkerContext:
    def generate_frame_extension_image(*args, **kwargs):
        out_path = args[3]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"image")
        return subprocess.CompletedProcess([], 0)

    values = {
        "project_dir": tmp_path,
        "dry_run": False,
        "max_segments": 4,
        "extension_segment_seconds": 7.0,
        "cyan": "cyan",
        "yellow": "yellow",
        "red": "red",
        "generate_video_clip": lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        "generate_frame_extension_image": generate_frame_extension_image,
        "dialogue_transcription_can_track": lambda *, dry_run: False,
        "build_transcript_dialogue_extension_plan": lambda **kwargs: None,
        "extend_dialogue_clip_from_remaining_text": lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        "concat_video_parts": lambda part_paths, out_path, **kwargs: subprocess.CompletedProcess([], 0),
        "project_relative_path": lambda project_dir, path: path.relative_to(project_dir).as_posix(),
        "log": lambda message: None,
        "log_warn": lambda message: None,
        "log_err": lambda message: None,
    }
    values.update(overrides)
    return VideoGenerationWorkerContext(**values)


def _item(tmp_path, *, extension_plan=None, dialogue_text: str = "", update_frame_ids=None):
    image_path = tmp_path / "frames" / "f_001.png"
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    return (
        1,
        "f_001",
        image_path,
        "video prompt",
        dialogue_text,
        6,
        out_path,
        extension_plan,
        list(update_frame_ids or ["f_001"]),
        ["ref.png"],
        "sheet text",
    )


def test_process_generation_item_records_generated_video_update(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")
    calls: list[tuple] = []

    def generate_video_clip(*args, **kwargs):
        calls.append((*args, kwargs))
        return subprocess.CompletedProcess([], 0)

    result = process_generation_item(
        _item(tmp_path),
        context=_context(tmp_path, generate_video_clip=generate_video_clip),
        total=1,
    )

    assert result.stats_delta["generated"] == 1
    assert result.video_updates == {"f_001": "video/clips/f_001.mp4"}
    assert result.status == "complete"
    assert result.color == "cyan"
    assert calls[0][-1] == {
        "reference_images": ["ref.png"],
        "prompt_sheet_video_text": "sheet text",
        "dry_run": False,
    }


def test_process_generation_item_handles_existing_clip_skip_without_extension(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")

    result = process_generation_item(
        _item(tmp_path),
        context=_context(tmp_path, generate_video_clip=lambda *args, **kwargs: None),
        total=1,
    )

    assert result.stats_delta["gen_skipped"] == 1
    assert result.video_updates == {"f_001": "video/clips/f_001.mp4"}
    assert result.status == "skipped"
    assert result.color == "yellow"


def test_process_generation_item_extends_dialogue_plan_and_updates_extended_path(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")
    extension_calls: list[dict] = []

    def extend_dialogue_clip_from_remaining_text(frame_id, source_path, extension_plan, **kwargs):
        extension_calls.append(
            {
                "frame_id": frame_id,
                "source_path": source_path,
                "extension_plan": extension_plan,
                **kwargs,
            }
        )
        kwargs["out_path"].write_bytes(b"extended")
        return subprocess.CompletedProcess([], 0)

    plan = {"extension_count": 2, "extension_segment_duration_sec": 8, "extension_prompt": "extend prompt"}
    result = process_generation_item(
        _item(tmp_path, extension_plan=plan, update_frame_ids=["f_001", "f_002"]),
        context=_context(
            tmp_path,
            generate_video_clip=lambda *args, **kwargs: None,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            extend_dialogue_clip_from_remaining_text=extend_dialogue_clip_from_remaining_text,
        ),
        total=1,
    )

    assert result.stats_delta["gen_skipped"] == 1
    assert result.stats_delta["extended"] == 1
    assert result.video_updates == {
        "f_001": "video/clips/f_001_extended.mp4",
        "f_002": "video/clips/f_001_extended.mp4",
    }
    assert result.status == "dialogue verified/extended"
    assert result.color == "cyan"
    assert extension_calls[0]["duration"] == 8
    assert extension_calls[0]["fallback_prompt"] == "extend prompt"


def test_process_generation_item_skips_dialogue_extension_without_transcription(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")
    warnings: list[str] = []
    extension_calls: list[dict] = []

    result = process_generation_item(
        _item(
            tmp_path,
            extension_plan={
                "dialogue_text": "Carmen: unfinished line",
                "extension_count": 2,
                "extension_prompt": "extend prompt",
            },
        ),
        context=_context(
            tmp_path,
            generate_video_clip=lambda *args, **kwargs: None,
            log_warn=warnings.append,
            extend_dialogue_clip_from_remaining_text=lambda *args, **kwargs: extension_calls.append(kwargs),
        ),
        total=1,
    )

    assert extension_calls == []
    assert result.stats_delta["gen_skipped"] == 1
    assert result.stats_delta["extended"] == 0
    assert result.video_updates == {"f_001": "video/clips/f_001.mp4"}
    assert warnings == [
        "  f_001: dialogue extension skipped because transcription tracking is unavailable"
    ]


def test_process_generation_item_builds_transcript_plan_for_dialogue_measurement(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")
    build_calls: list[dict] = []
    extension_calls: list[dict] = []

    def build_plan(**kwargs):
        build_calls.append(kwargs)
        return {"extension_count": 1, "extension_prompt": "generated extension"}

    def extend_dialogue_clip_from_remaining_text(*args, **kwargs):
        extension_calls.append(kwargs)
        return subprocess.CompletedProcess([], 0)

    result = process_generation_item(
        _item(tmp_path, dialogue_text="spoken line"),
        context=_context(
            tmp_path,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            build_transcript_dialogue_extension_plan=build_plan,
            extend_dialogue_clip_from_remaining_text=extend_dialogue_clip_from_remaining_text,
        ),
        total=1,
    )

    assert build_calls == [
        {
            "dialogue_text": "spoken line",
            "fallback_prompt": "video prompt",
            "segment_seconds": 7.0,
            "primary_clip_seconds": 6,
        }
    ]
    assert len(extension_calls) == 1
    assert result.stats_delta["generated"] == 1
    assert result.stats_delta["extended"] == 0


def test_process_generation_item_chunks_long_dialogue_before_original_generation(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    generated_dialogue: list[str] = []
    extension_calls: list[dict] = []
    dialogue_text = (
        "Carmen: They're early. I steady my hands, lift the red balloon higher, "
        "and keep smiling because everyone is watching, but I need one quiet breath "
        "before I tell them the truth before the room goes silent."
    )

    def generate_video_clip(
        fid,
        image_path,
        video_prompt,
        dur,
        output_path,
        dialogue,
        *,
        reference_images,
        prompt_sheet_video_text,
        dry_run,
    ):
        generated_dialogue.append(dialogue)
        assert reference_images == ["ref.png"]
        assert prompt_sheet_video_text == "sheet text"
        assert dry_run is False
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return subprocess.CompletedProcess([], 0)

    def extend_dialogue_clip_from_remaining_text(frame_id, source_path, extension_plan, **kwargs):
        extension_calls.append({"extension_plan": extension_plan, **kwargs})
        return subprocess.CompletedProcess([], 0)

    result = process_generation_item(
        _item(
            tmp_path,
            dialogue_text=dialogue_text,
            extension_plan={
                "dialogue_text": dialogue_text,
                "speaker": "Carmen",
                "extension_count": 1,
                "extension_dialogue_chunk_word_count": 15,
                "extension_prompt": "video prompt",
            },
        ),
        context=_context(
            tmp_path,
            max_segments=6,
            generate_video_clip=generate_video_clip,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            extend_dialogue_clip_from_remaining_text=extend_dialogue_clip_from_remaining_text,
        ),
        total=1,
    )

    assert generated_dialogue == [
        'Carmen: "They\'re early. I steady my hands, lift the red balloon higher, '
        'and keep smiling because"'
    ]
    assert extension_calls[0]["original_dialogue_text"] == dialogue_text
    assert extension_calls[0]["extension_plan"]["extension_count"] > 1
    assert result.stats_delta["generated"] == 1


def test_process_generation_item_moves_overflow_dialogue_to_frame_extension(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_VIDEO_GENERATION_STEP_AUDIT", "1")
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    generated: list[dict] = []
    frame_images: list[dict] = []
    extension_calls: list[dict] = []
    concat_calls: list[dict] = []
    streamed_logs: list[str] = []
    dialogue_text = "Carmen: " + " ".join(f"word{i}" for i in range(1, 77))

    def generate_video_clip(
        fid,
        image_path,
        video_prompt,
        dur,
        output_path,
        dialogue,
        *,
        reference_images,
        prompt_sheet_video_text,
        dry_run,
    ):
        generated.append(
            {
                "fid": fid,
                "image_path": image_path,
                "prompt": video_prompt,
                "dialogue": dialogue,
                "output_path": output_path,
            }
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"video")
        return subprocess.CompletedProcess([], 0)

    def generate_frame_extension_image(fid, source_image_path, prompt, output_path, **kwargs):
        frame_images.append(
            {
                "fid": fid,
                "source_image_path": source_image_path,
                "prompt": prompt,
                "output_path": output_path,
                **kwargs,
            }
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"image")
        return subprocess.CompletedProcess([], 0)

    def extend_dialogue_clip_from_remaining_text(frame_id, source_path, extension_plan, **kwargs):
        extension_calls.append(
            {
                "frame_id": frame_id,
                "source_path": source_path,
                "extension_plan": extension_plan,
                **kwargs,
            }
        )
        kwargs["out_path"].write_bytes(b"extended")
        return subprocess.CompletedProcess([], 0)

    def concat_video_parts(part_paths, final_out_path, **kwargs):
        concat_calls.append({"part_paths": part_paths, "out_path": final_out_path, **kwargs})
        final_out_path.write_bytes(b"stitched")
        return subprocess.CompletedProcess([], 0)

    result = process_generation_item(
        _item(tmp_path, dialogue_text=dialogue_text),
        context=_context(
            tmp_path,
            generate_video_clip=generate_video_clip,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            build_transcript_dialogue_extension_plan=lambda **kwargs: {
                "dialogue_text": dialogue_text,
                "speaker": "Carmen",
                "extension_count": 5,
                "extension_dialogue_chunk_word_count": 15,
                "extension_segment_duration_sec": 7,
                "extension_prompt": "MOTION:\nHold continuity.",
            },
            extend_dialogue_clip_from_remaining_text=extend_dialogue_clip_from_remaining_text,
            generate_frame_extension_image=generate_frame_extension_image,
            concat_video_parts=concat_video_parts,
            log=streamed_logs.append,
        ),
        total=1,
    )

    assert len(generated) == 2
    assert generated[0]["fid"] == "f_001"
    assert generated[0]["dialogue"].startswith('Carmen: "word1 word2')
    assert len(frame_images) == 1
    assert frame_images[0]["fid"] == "f_001_frame_ext01"
    assert frame_images[0]["source_image_path"] == tmp_path / "frames" / "f_001.png"
    assert frame_images[0]["output_path"] == out_path.with_name("f_001_frame_ext01_image.png")
    assert "MAIN SPEAKER SUBJECT: Carmen" in frame_images[0]["prompt"]
    assert generated[1]["fid"] == "f_001_frame_ext01"
    assert generated[1]["image_path"] == out_path.with_name("f_001_frame_ext01_image.png")
    assert "FRAME EXTENSION CAMERA:" in generated[1]["prompt"]
    assert generated[1]["dialogue"].startswith('Carmen: "word61 word62')
    assert extension_calls[0]["extension_plan"]["extension_count"] == 3
    assert extension_calls[1]["extension_plan"]["extension_count"] == 1
    assert concat_calls[0]["out_path"] == out_path.with_name("f_001_frame_extended.mp4")
    assert result.video_updates == {"f_001": "video/clips/f_001_frame_extended.mp4"}
    assert result.stats_delta["extended"] == 2
    assert any("video-step" in message for message in streamed_logs)

    audit_jsonl = tmp_path / "logs" / "video_generation_steps" / "video_generation_steps.jsonl"
    rows = [json.loads(line) for line in audit_jsonl.read_text(encoding="utf-8").splitlines()]
    events = [row["event"] for row in rows]
    assert events == [
        "video_worker_item_start",
        "dialogue_family_plan",
        "primary_generate_request",
        "primary_generate_result",
        "primary_dialogue_extension_request",
        "primary_dialogue_extension_result",
        "frame_extension_image_request",
        "frame_extension_image_result",
        "frame_extension_generate_request",
        "frame_extension_generate_result",
        "frame_extension_dialogue_extension_request",
        "frame_extension_dialogue_extension_result",
        "frame_extension_concat_request",
        "frame_extension_concat_result",
        "video_worker_item_result",
    ]
    assert [row["step_index"] for row in rows] == list(range(1, len(rows) + 1))
    plan_row = rows[1]["payload"]
    assert plan_row["family_count"] == 2
    assert [family["extension_count"] for family in plan_row["families"]] == [3, 1]
    frame_image_row = rows[6]["payload"]
    assert frame_image_row["frame_extension_index"] == 1
    assert "MAIN SPEAKER SUBJECT: Carmen" in frame_image_row["prompt"]
    frame_generate_row = rows[8]["payload"]
    assert frame_generate_row["frame_extension_index"] == 1
    assert frame_generate_row["image"]["path"].endswith("f_001_frame_ext01_image.png")
    assert "FRAME EXTENSION CAMERA:" in frame_generate_row["video_prompt"]
    concat_row = rows[12]["payload"]
    assert len(concat_row["part_paths"]) == 2
    final_row = rows[-1]["payload"]
    assert final_row["video_updates"] == {"f_001": "video/clips/f_001_frame_extended.mp4"}


def test_process_generation_item_counts_zero_exit_without_output_file_as_failed(tmp_path) -> None:
    """W7: returncode==0 with no produced file must not count as generated."""
    errors: list[str] = []

    result = process_generation_item(
        _item(tmp_path),  # out_path is never written
        context=_context(
            tmp_path,
            generate_video_clip=lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
            log_err=errors.append,
        ),
        total=1,
    )

    assert result.stats_delta["generated"] == 0
    assert result.stats_delta["gen_failed"] == 1
    assert result.video_updates == {}
    assert result.status == "failed (no output file)"
    assert result.color == "red"
    assert any("produced no video file" in message for message in errors)


def test_process_generation_item_does_not_record_partial_clip_when_family_fails(tmp_path) -> None:
    """O9: a failed family k must not persist the partial family-0 clip as final."""
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    dialogue_text = "Carmen: " + " ".join(f"word{i}" for i in range(1, 77))

    def generate_video_clip(fid, _image_path, _prompt, _dur, output_path, *_args, **_kwargs):
        if fid == "f_001":
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(b"video")
            return subprocess.CompletedProcess([], 0)
        # family 1 video generation fails
        return subprocess.CompletedProcess([], 7)

    def extend_dialogue_clip_from_remaining_text(frame_id, source_path, extension_plan, **kwargs):
        kwargs["out_path"].write_bytes(b"extended")
        return subprocess.CompletedProcess([], 0)

    result = process_generation_item(
        _item(tmp_path, dialogue_text=dialogue_text),
        context=_context(
            tmp_path,
            generate_video_clip=generate_video_clip,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            build_transcript_dialogue_extension_plan=lambda **kwargs: {
                "dialogue_text": dialogue_text,
                "speaker": "Carmen",
                "extension_count": 5,
                "extension_dialogue_chunk_word_count": 15,
                "extension_segment_duration_sec": 7,
                "extension_prompt": "MOTION:\nHold continuity.",
            },
            extend_dialogue_clip_from_remaining_text=extend_dialogue_clip_from_remaining_text,
            log_err=errors.append,
        ),
        total=1,
    )

    assert result.stats_delta["extension_failed"] == 1
    assert result.stats_delta["generated"] == 0
    assert result.stats_delta["gen_failed"] == 1
    assert result.video_updates == {}
    assert result.color == "red"
    assert "dialogue extension" in result.status
    assert any(
        "f_001" in message and "family 1" in message and "NOT recorded" in message
        for message in errors
    )
    errors: list[str] = []

    result = process_generation_item(
        _item(tmp_path),
        context=_context(
            tmp_path,
            generate_video_clip=lambda *args, **kwargs: subprocess.CompletedProcess([], 9),
            log_err=errors.append,
        ),
        total=1,
    )

    assert result.stats_delta["gen_failed"] == 1
    assert result.video_updates == {}
    assert result.status == "failed (exit=9)"
    assert result.color == "red"
    assert errors == ["  f_001 clip generation failed (exit=9)"]
