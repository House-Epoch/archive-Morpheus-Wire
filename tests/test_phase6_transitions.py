from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from pipeline.phase6_transitions import (
    Phase6TransitionContext,
    build_transition_pairs,
    missing_untracked_transition_pair_ids,
    run_phase6_clip_transitions,
    transition_record_is_tracked,
)


def _write_clip(path: Path, size: int = 6000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"v" * size)


def _context(tmp_path: Path, calls: list[Any], *, generator=None) -> Phase6TransitionContext:
    def extract_tail(source_path: Path, tail_path: Path, *, tail_seconds: float, dry_run: bool):
        calls.append(("tail", source_path, tail_path, tail_seconds, dry_run))
        _write_clip(tail_path)
        return subprocess.CompletedProcess([], 0, stdout="", stderr="")

    def extract_head(source_path: Path, head_path: Path, *, head_seconds: float, dry_run: bool):
        calls.append(("head", source_path, head_path, head_seconds, dry_run))
        _write_clip(head_path)
        return subprocess.CompletedProcess([], 0, stdout="", stderr="")

    def generate_transition(*args, **kwargs):
        calls.append(("generate", args, kwargs))
        out_path = args[4]
        _write_clip(out_path)
        return subprocess.CompletedProcess([], 0, stdout="ok", stderr="")

    return Phase6TransitionContext(
        project_dir=tmp_path,
        dry_run=False,
        pipeline_run_id="run-001",
        phase_env="TEST_PHASE",
        extract_video_tail=extract_tail,
        extract_video_head=extract_head,
        generate_transition_clip=generator or generate_transition,
        project_relative_path=lambda project_dir, path: path.relative_to(project_dir).as_posix(),
        progress_eta_suffix=lambda **kwargs: "",
        emit_substage=lambda **kwargs: calls.append(("substage", kwargs)),
        log=lambda message: calls.append(("log", message)),
        log_ok=lambda message: calls.append(("ok", message)),
        log_warn=lambda message: calls.append(("warn", message)),
        log_err=lambda message: calls.append(("err", message)),
        live_log=lambda message, **kwargs: calls.append(("live", message, kwargs)),
        video_file_is_valid=lambda path: path.exists() and path.stat().st_size > 5000,
    )


def _manifest(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "video" / "transitions" / "manifest.json").read_text(encoding="utf-8"))


def test_build_transition_pairs_uses_adjacent_frame_video_updates(tmp_path: Path) -> None:
    _write_clip(tmp_path / "video/clips/f_001.mp4")
    _write_clip(tmp_path / "video/clips/f_002.mp4")
    _write_clip(tmp_path / "video/clips/f_003.mp4")

    pairs = build_transition_pairs(
        tmp_path,
        ["f_001", "f_002", "f_003"],
        {
            "f_001": "video/clips/f_001.mp4",
            "f_002": "video/clips/f_002.mp4",
            "f_003": "video/clips/f_003.mp4",
        },
    )

    assert [pair.pair_id for pair in pairs] == ["f_001__f_002", "f_002__f_003"]
    assert pairs[0].output_path == tmp_path / "video/transitions/f_001__f_002.mp4"


def test_run_phase6_transitions_generates_manifest_and_seedance_payload(tmp_path: Path) -> None:
    calls: list[Any] = []
    _write_clip(tmp_path / "video/clips/f_001.mp4")
    _write_clip(tmp_path / "video/clips/f_002.mp4")

    stats = run_phase6_clip_transitions(
        frame_ids=["f_001", "f_002"],
        video_updates={"f_001": "video/clips/f_001.mp4", "f_002": "video/clips/f_002.mp4"},
        force_regenerate=False,
        context=_context(tmp_path, calls),
    )

    generate_call = [call for call in calls if call[0] == "generate"][0]
    assert generate_call[2]["duration"] == -1
    assert generate_call[2]["resolution"] == "480p"
    assert generate_call[2]["model"] == "bytedance/seedance-2.0-fast"
    assert generate_call[2]["generate_audio"] is True
    assert stats["complete"] == 1
    record = _manifest(tmp_path)["transitions"][0]
    assert record["status"] == "complete"
    assert record["attemptCount"] == 1
    assert record["sourceClipRefs"] == {
        "previous": "video/clips/f_001.mp4",
        "next": "video/clips/f_002.mp4",
    }
    assert record["extractedRefs"] == {
        "tail": "video/transitions/sources/f_001__f_002_tail.mp4",
        "head": "video/transitions/sources/f_001__f_002_head.mp4",
    }
    assert record["outputPath"] == "video/transitions/f_001__f_002.mp4"


def test_run_phase6_transitions_reuses_cache(tmp_path: Path) -> None:
    calls: list[Any] = []
    _write_clip(tmp_path / "video/clips/f_001.mp4")
    _write_clip(tmp_path / "video/clips/f_002.mp4")
    _write_clip(tmp_path / "video/transitions/f_001__f_002.mp4")
    manifest_path = tmp_path / "video/transitions/manifest.json"
    manifest_path.write_text(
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

    stats = run_phase6_clip_transitions(
        frame_ids=["f_001", "f_002"],
        video_updates={"f_001": "video/clips/f_001.mp4", "f_002": "video/clips/f_002.mp4"},
        force_regenerate=False,
        context=_context(tmp_path, calls),
    )

    assert stats["skipped_cache"] == 1
    assert not any(call[0] == "generate" for call in calls)
    assert _manifest(tmp_path)["transitions"][0]["status"] == "skipped_cache"


def test_run_phase6_transitions_marks_skipped_failed_after_three_attempts(tmp_path: Path) -> None:
    calls: list[Any] = []
    _write_clip(tmp_path / "video/clips/f_001.mp4")
    _write_clip(tmp_path / "video/clips/f_002.mp4")

    def fail_generate(*args, **kwargs):
        calls.append(("generate", args, kwargs))
        return subprocess.CompletedProcess([], 1, stdout="", stderr="/home/me/failure")

    stats = run_phase6_clip_transitions(
        frame_ids=["f_001", "f_002"],
        video_updates={"f_001": "video/clips/f_001.mp4", "f_002": "video/clips/f_002.mp4"},
        force_regenerate=False,
        context=_context(tmp_path, calls, generator=fail_generate),
    )

    assert stats["skipped_failed"] == 1
    assert len([call for call in calls if call[0] == "generate"]) == 3
    record = _manifest(tmp_path)["transitions"][0]
    assert record["status"] == "skipped_failed"
    assert record["attemptCount"] == 3
    assert "/home/" not in record["error"]


def test_missing_source_record_remains_untracked_for_phase_gate(tmp_path: Path) -> None:
    calls: list[Any] = []
    _write_clip(tmp_path / "video/clips/f_001.mp4")

    stats = run_phase6_clip_transitions(
        frame_ids=["f_001", "f_002"],
        video_updates={"f_001": "video/clips/f_001.mp4"},
        force_regenerate=False,
        context=_context(tmp_path, calls),
    )

    record = _manifest(tmp_path)["transitions"][0]
    assert stats["skipped_missing_source"] == 1
    assert record["status"] == "skipped_missing_source"
    assert transition_record_is_tracked(record) is False
    assert missing_untracked_transition_pair_ids(tmp_path, ["f_001", "f_002"]) == ["f_001__f_002"]


def test_manifest_seeds_prior_records_so_interrupts_do_not_lose_them(tmp_path: Path) -> None:
    """O10: incremental manifest writes must still contain prior complete records."""
    calls: list[Any] = []
    for fid in ("f_001", "f_002", "f_003", "f_004"):
        _write_clip(tmp_path / f"video/clips/{fid}.mp4")
    _write_clip(tmp_path / "video/transitions/f_003__f_004.mp4")
    manifest_path = tmp_path / "video/transitions/manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "transitions": [
                    {
                        "pairId": "f_003__f_004",
                        "status": "complete",
                        "attemptCount": 1,
                        "outputPath": "video/transitions/f_003__f_004.mp4",
                    },
                    {
                        "pairId": "f_900__f_901",
                        "status": "complete",
                        "outputPath": "video/transitions/f_900__f_901.mp4",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    generate_count = {"n": 0}

    def generate_then_interrupt(*args, **kwargs):
        generate_count["n"] += 1
        if generate_count["n"] > 1:
            raise KeyboardInterrupt  # interrupt mid-run, after pair 1 completed
        out_path = args[4]
        _write_clip(out_path)
        return subprocess.CompletedProcess([], 0, stdout="ok", stderr="")

    try:
        run_phase6_clip_transitions(
            frame_ids=["f_001", "f_002", "f_003", "f_004"],
            video_updates={fid: f"video/clips/{fid}.mp4" for fid in ("f_001", "f_002", "f_003", "f_004")},
            force_regenerate=False,
            context=_context(tmp_path, calls, generator=generate_then_interrupt),
        )
    except KeyboardInterrupt:
        pass

    records = {record["pairId"]: record for record in _manifest(tmp_path)["transitions"]}
    # Pair 1 completed before the interrupt and was written incrementally.
    assert records["f_001__f_002"]["status"] == "complete"
    # The previously complete pair 3 record survived even though it was never
    # re-processed this run (previously the manifest was rebuilt from {}).
    assert records["f_003__f_004"]["status"] == "complete"
    # Records for pairs no longer in the timeline are dropped.
    assert "f_900__f_901" not in records


def test_missing_source_with_prior_complete_record_keeps_complete_status(tmp_path: Path) -> None:
    """O10: a completed transition must not be demoted when its source clip vanishes."""
    calls: list[Any] = []
    _write_clip(tmp_path / "video/clips/f_001.mp4")
    # f_002 source clip is missing, but the transition output exists and was complete.
    _write_clip(tmp_path / "video/transitions/f_001__f_002.mp4")
    manifest_path = tmp_path / "video/transitions/manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "transitions": [
                    {
                        "pairId": "f_001__f_002",
                        "status": "complete",
                        "attemptCount": 1,
                        "outputPath": "video/transitions/f_001__f_002.mp4",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    stats = run_phase6_clip_transitions(
        frame_ids=["f_001", "f_002"],
        video_updates={"f_001": "video/clips/f_001.mp4"},
        force_regenerate=False,
        context=_context(tmp_path, calls),
    )

    record = _manifest(tmp_path)["transitions"][0]
    assert stats["skipped_missing_source"] == 0
    assert stats["skipped_cache"] == 1
    assert record["status"] == "complete"
    assert transition_record_is_tracked(record) is True
    assert missing_untracked_transition_pair_ids(tmp_path, ["f_001", "f_002"]) == []


def test_transition_manifest_does_not_expose_absolute_local_paths(tmp_path: Path) -> None:
    calls: list[Any] = []
    _write_clip(tmp_path / "video/clips/f_001.mp4")
    _write_clip(tmp_path / "video/clips/f_002.mp4")

    run_phase6_clip_transitions(
        frame_ids=["f_001", "f_002"],
        video_updates={
            "f_001": str(tmp_path / "video/clips/f_001.mp4"),
            "f_002": str(tmp_path / "video/clips/f_002.mp4"),
        },
        force_regenerate=False,
        context=_context(tmp_path, calls),
    )

    payload = json.dumps(_manifest(tmp_path))
    assert str(tmp_path) not in payload
    assert "/home/" not in payload
    assert "file://" not in payload
