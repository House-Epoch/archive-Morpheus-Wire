from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.phase6_frame_worklist import FrameWorklistResult
from pipeline.phase6_video_driver import (
    Phase6VideoDriverContext,
    run_phase6_video_generation_pipeline,
)
from pipeline.phase6_video_queue import Phase6VideoQueueResult


@dataclass
class FakeTimer:
    label: str = "timer"

    def elapsed_str(self) -> str:
        return "1.0s"


class FakeGraph:
    def __init__(self, frame_ids: list[str]) -> None:
        self.frame_order = frame_ids
        self.frames = {frame_id: object() for frame_id in frame_ids}


class FakeStore:
    def __init__(self, graph: FakeGraph) -> None:
        self.graph = graph

    def load(self) -> FakeGraph:
        return self.graph


def _context(tmp_path: Path, calls: list[Any], **overrides) -> Phase6VideoDriverContext:
    values = {
        "project_dir": tmp_path,
        "manifest_path": tmp_path / "project_manifest.json",
        "phase_timers": {},
        "pipeline_run_id": "run-001",
        "phase_env": "TEST_PHASE",
        "video_gen_concurrency": 1,
        "video_refine_concurrency": 1,
        "max_segments": 4,
        "extension_segment_seconds": 7.0,
        "cyan": "cyan",
        "yellow": "yellow",
        "red": "red",
        "timer_factory": FakeTimer,
        "graph_store_factory": lambda *args, **kwargs: FakeStore(FakeGraph(["f_001"])),
        "load_rep_manifest_context": lambda *args, **kwargs: "manifest context",
        "dirty_pipeline_phases": lambda project_dir: [],
        "build_phase6_frame_worklist": lambda *args, **kwargs: FrameWorklistResult(
            frame_items=[],
            image_paths_by_fid={},
            missing=0,
            existing_clip_skips=1,
            video_updates={"f_001": "video/clips/f_001.mp4"},
            video_prompt_nodes_updated=True,
        ),
        "run_phase6_refine_generate_queue": lambda *args, **kwargs: Phase6VideoQueueResult(
            stats={
                "refined": 0,
                "refine_skipped": 0,
                "refine_failed": 0,
                "generated": 0,
                "gen_skipped": 0,
                "gen_failed": 0,
                "extended": 0,
                "extension_failed": 0,
            },
            rep_prompt_updates={"f_001": "rep prompt"},
            video_updates={"f_002": "video/clips/f_001.mp4"},
        ),
        "finalize_phase6_video_generation": lambda **kwargs: calls.append(("finalize", kwargs)),
        "safe_int": lambda value, fallback: int(value or fallback),
        "run_async": lambda value: value,
        "assemble_video_prompt": lambda *args, **kwargs: {},
        "validate_video_prompt_node": lambda value: value,
        "first_dialogue_extension_plan": lambda prompt_state: None,
        "project_relative_path": lambda project_dir, path: path.relative_to(project_dir).as_posix(),
        "frame_image_path": lambda fid: f"frames/{fid}.png",
        "refine_rep_video_prompt": lambda *args, **kwargs: {},
        "build_video_request_projection": lambda payload: payload,
        "refine_status_kind": lambda refined_by: "skipped",
        "generate_video_clip": lambda *args, **kwargs: None,
        "generate_transition_clip": lambda *args, **kwargs: None,
        "generate_frame_extension_image": lambda *args, **kwargs: None,
        "extract_video_tail": lambda *args, **kwargs: None,
        "extract_video_head": lambda *args, **kwargs: None,
        "dialogue_transcription_can_track": lambda *, dry_run: False,
        "build_transcript_dialogue_extension_plan": lambda **kwargs: None,
        "extend_dialogue_clip_from_remaining_text": lambda *args, **kwargs: None,
        "concat_video_parts": lambda *args, **kwargs: None,
        "progress_eta_suffix": lambda **kwargs: "",
        "mark_frame_video": lambda *args, **kwargs: None,
        "save_graph_projection": lambda *args, **kwargs: None,
        "collect_files_in": lambda path: [],
        "save_phase_report": lambda *args, **kwargs: None,
        "run_quality_gate": lambda phase, project_dir: True,
        "list_dir_files": lambda path: 0,
        "emit_event": lambda *args, **kwargs: None,
        "block_phase": lambda *args, **kwargs: {},
        "advance_phase": lambda completed, next_phase, dry_run: calls.append(("advance", completed, next_phase, dry_run)) or {},
        "video_clips_dir": lambda: "video/clips",
        "log": lambda message: calls.append(("log", message)),
        "log_header": lambda message: calls.append(("header", message)),
        "log_ok": lambda message: calls.append(("ok", message)),
        "log_warn": lambda message: calls.append(("warn", message)),
        "log_err": lambda message: calls.append(("err", message)),
        "live_log": lambda message, **kwargs: calls.append(("live", message, kwargs)),
        "emit_substage": lambda **kwargs: calls.append(("substage", kwargs)),
        "exit_pipeline": lambda code: (_ for _ in ()).throw(SystemExit(code)),
    }
    values.update(overrides)
    return Phase6VideoDriverContext(**values)


def test_phase6_driver_wires_worklist_queue_and_finalize(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls)

    run_phase6_video_generation_pipeline(dry_run=False, context=context)

    finalize = [call for call in calls if call[0] == "finalize"][0][1]
    assert context.phase_timers["phase_6"].elapsed_str() == "1.0s"
    assert finalize["frame_ids"] == ["f_001"]
    assert finalize["video_updates"] == {
        "f_001": "video/clips/f_001.mp4",
        "f_002": "video/clips/f_001.mp4",
    }
    assert finalize["rep_prompt_updates"] == {"f_001": "rep prompt"}
    assert finalize["video_prompt_nodes_updated"] is True


def test_phase6_driver_enables_rep_prompt_wave_by_default_with_xai_key(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[Any] = []

    def run_queue(*args, **kwargs):
        calls.append(("refine_enabled", kwargs["context"].refine_enabled))
        return Phase6VideoQueueResult(
            stats={
                "refined": 0,
                "refine_skipped": 0,
                "refine_failed": 0,
                "generated": 0,
                "gen_skipped": 0,
                "gen_failed": 0,
                "extended": 0,
                "extension_failed": 0,
            },
            rep_prompt_updates={},
            video_updates={},
        )

    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.delenv("MORPHEUSWIRE_REP_VIDEO_PROMPT_ENABLE", raising=False)
    context = _context(tmp_path, calls, run_phase6_refine_generate_queue=run_queue)

    run_phase6_video_generation_pipeline(dry_run=False, context=context)

    assert ("refine_enabled", True) in calls


def test_phase6_driver_allows_explicit_rep_prompt_wave_opt_out(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[Any] = []

    def run_queue(*args, **kwargs):
        calls.append(("refine_enabled", kwargs["context"].refine_enabled))
        return Phase6VideoQueueResult(
            stats={
                "refined": 0,
                "refine_skipped": 0,
                "refine_failed": 0,
                "generated": 0,
                "gen_skipped": 0,
                "gen_failed": 0,
                "extended": 0,
                "extension_failed": 0,
            },
            rep_prompt_updates={},
            video_updates={},
        )

    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.setenv("MORPHEUSWIRE_REP_VIDEO_PROMPT_ENABLE", "0")
    context = _context(tmp_path, calls, run_phase6_refine_generate_queue=run_queue)

    run_phase6_video_generation_pipeline(dry_run=False, context=context)

    assert ("refine_enabled", False) in calls
    assert any(
        call[0] == "warn"
        and "MORPHEUSWIRE_REP_VIDEO_PROMPT_ENABLE=0" in call[1]
        and "skipping REP video prompt wave" in call[1]
        for call in calls
    )


def test_phase6_driver_advances_when_graph_and_manifest_have_no_frames(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(
        tmp_path,
        calls,
        graph_store_factory=lambda *args, **kwargs: FakeStore(FakeGraph([])),
    )

    run_phase6_video_generation_pipeline(dry_run=True, context=context)

    assert ("advance", 6, 7, True) in calls
    assert not any(call[0] == "finalize" for call in calls)


def test_phase6_driver_surfaces_missing_source_frames_in_stats_and_logs(tmp_path: Path) -> None:
    """W7: worklist_result.missing must reach the phase outcome, not vanish."""
    calls: list[Any] = []
    context = _context(
        tmp_path,
        calls,
        build_phase6_frame_worklist=lambda *args, **kwargs: FrameWorklistResult(
            frame_items=[],
            image_paths_by_fid={},
            missing=2,
            existing_clip_skips=0,
            video_updates={},
            video_prompt_nodes_updated=False,
        ),
    )

    run_phase6_video_generation_pipeline(dry_run=False, context=context)

    finalize = [call for call in calls if call[0] == "finalize"][0][1]
    assert finalize["stats"]["missing_frame_images"] == 2
    assert any(
        call[0] == "err" and "2 frame(s) skipped" in call[1] and "composed frame image missing" in call[1]
        for call in calls
    )


def test_phase6_driver_forces_regeneration_from_env(tmp_path: Path, monkeypatch) -> None:
    calls: list[Any] = []

    def build_worklist(*args, **kwargs):
        calls.append(("worklist_force", kwargs.get("force_regenerate_existing_clips")))
        return FrameWorklistResult(
            frame_items=[],
            image_paths_by_fid={},
            missing=0,
            existing_clip_skips=0,
            video_updates={},
            video_prompt_nodes_updated=False,
        )

    monkeypatch.setenv("MORPHEUSWIRE_FORCE_PHASE6_REGEN", "1")
    context = _context(tmp_path, calls, build_phase6_frame_worklist=build_worklist)

    run_phase6_video_generation_pipeline(dry_run=False, context=context)

    assert ("worklist_force", True) in calls
