from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.phases.phase_7_export import Phase7ExportContext, run_phase_7_export


class FakeResult:
    def __init__(self, *, stdout: str = "", stderr: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.7s"


class FakeStore:
    def load(self) -> object:
        return object()


def _write_bytes(path: Path, size: int = 12_000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"0" * size)


def _context(
    tmp_path: Path,
    calls: list[Any],
    *,
    manifest: dict[str, Any],
    ffmpeg_writes_outputs: bool = True,
) -> Phase7ExportContext:
    def run_ffmpeg(args: list[str], **kwargs: Any) -> FakeResult:
        calls.append(("ffmpeg", kwargs.get("step_label"), kwargs.get("dry_run")))
        if ffmpeg_writes_outputs and not kwargs.get("dry_run"):
            _write_bytes(Path(args[-1]))
        return FakeResult()

    def run_ffprobe(args: list[str], **kwargs: Any) -> FakeResult:
        calls.append(("ffprobe", kwargs.get("step_label")))
        if "csv=p=0" in args:
            return FakeResult(stdout="audio\n")
        return FakeResult(
            stdout=json.dumps(
                {
                    "format": {"duration": "8.5", "size": "12000", "bit_rate": "1000000"},
                    "streams": [
                        {"codec_name": "h264", "width": 1280, "height": 720},
                        {"codec_name": "aac", "sample_rate": "48000"},
                    ],
                }
            )
        )

    def adjust_dialogue_segments(base: Path, _graph: object) -> int:
        calls.append(("adjust_dialogue", base))
        return 0

    return Phase7ExportContext(
        project_dir=tmp_path,
        phase_timers={},
        timer_factory=FakeTimer,
        read_manifest=lambda: manifest,
        video_clips_dir=lambda: Path("video") / "clips",
        run_ffmpeg=run_ffmpeg,
        run_ffprobe=run_ffprobe,
        graph_store_factory=lambda *_args, **_kwargs: FakeStore(),
        adjust_dialogue_segments_from_real_durations=adjust_dialogue_segments,
        mark_project_complete=lambda **kwargs: calls.append(("mark_complete", kwargs)),
        collect_files_in=lambda path: [path / "artifact.mp4"],
        save_phase_report=lambda phase, timer, agent, result, files: calls.append(
            ("save_report", phase, agent, len(files))
        ),
        emit_substage=lambda **kwargs: calls.append(("substage", kwargs)),
        log=lambda *args: calls.append(("log", *args)),
        log_header=lambda message: calls.append(("header", message)),
        log_ok=lambda message: calls.append(("ok", message)),
        log_warn=lambda message: calls.append(("warn", message)),
        log_err=lambda message: calls.append(("err", message)),
    )


def test_run_phase_7_export_dry_run_returns_final_path(tmp_path: Path) -> None:
    calls: list[Any] = []
    _write_bytes(tmp_path / "video" / "clips" / "f_001.mp4")
    context = _context(
        tmp_path,
        calls,
        manifest={"slug": "demo", "frames": [{"sequenceIndex": 1, "frameId": "f_001"}]},
    )

    export_path = run_phase_7_export(context, dry_run=True)

    assert export_path.endswith("video/export/project_demo_final.mp4")
    assert ("ffmpeg", "normalize f_001.mp4", True) in calls
    assert not any(call[0] == "mark_complete" for call in calls)


def test_run_phase_7_export_closes_manifest_for_valid_export(tmp_path: Path) -> None:
    calls: list[Any] = []
    clip_path = tmp_path / "video" / "clips" / "f_001.mp4"
    _write_bytes(clip_path)
    context = _context(
        tmp_path,
        calls,
        manifest={
            "slug": "demo",
            "frames": [
                {
                    "sequenceIndex": 1,
                    "frameId": "f_001",
                    "videoPath": "video/clips/f_001.mp4",
                }
            ],
        },
    )

    export_path = run_phase_7_export(context, dry_run=False)

    assert Path(export_path).exists()
    assert ("adjust_dialogue", tmp_path) in calls
    mark_calls = [call for call in calls if call[0] == "mark_complete"]
    assert mark_calls
    assert mark_calls[0][1]["export_path"] == "video/export/project_demo_final.mp4"
    assert mark_calls[0][1]["export_duration"] == 8.5
    assert ("save_report", 7, "ffmpeg_export", 2) in calls


def test_run_phase_7_export_interleaves_complete_transitions(tmp_path: Path) -> None:
    calls: list[Any] = []
    for rel in (
        "video/clips/f_001.mp4",
        "video/clips/f_002.mp4",
        "video/transitions/f_001__f_002.mp4",
    ):
        _write_bytes(tmp_path / rel)
    (tmp_path / "video/transitions/manifest.json").write_text(
        json.dumps(
            {
                "transitions": [
                    {
                        "pairId": "f_001__f_002",
                        "status": "complete",
                        "outputPath": "video/transitions/f_001__f_002.mp4",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    context = _context(
        tmp_path,
        calls,
        manifest={
            "slug": "demo",
            "frames": [
                {"sequenceIndex": 1, "frameId": "f_001", "videoPath": "video/clips/f_001.mp4"},
                {"sequenceIndex": 2, "frameId": "f_002", "videoPath": "video/clips/f_002.mp4"},
            ],
        },
    )

    run_phase_7_export(context, dry_run=False)

    concat_lines = (tmp_path / "video/assembled/concat_list.txt").read_text(encoding="utf-8").splitlines()
    assert [Path(line.removeprefix("file '").removesuffix("'")).name for line in concat_lines] == [
        "f_001.mp4",
        "f_001__f_002.mp4",
        "f_002.mp4",
    ]


def test_run_phase_7_export_blocks_immediately_when_no_clips_exist(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls, manifest={"slug": "demo", "frames": []})

    with pytest.raises(RuntimeError, match="no video clips found"):
        run_phase_7_export(context, dry_run=False)

    assert any(call[0] == "err" and "No clips found" in call[1] for call in calls)
    assert not any(call[0] == "save_report" for call in calls)
    assert not any(call[0] == "mark_complete" for call in calls)
