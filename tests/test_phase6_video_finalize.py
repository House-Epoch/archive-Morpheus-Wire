from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from pipeline.phase6_video_finalize import (
    Phase6VideoFinalizeContext,
    enforce_phase6_video_clip_gate,
    finalize_phase6_video_generation,
)


@dataclass
class FakeFrame:
    rep_video_prompt: str = ""


class FakeGraph:
    def __init__(self) -> None:
        self.frames = {"f_001": FakeFrame(), "f_002": FakeFrame()}


class FakeTimer:
    def elapsed_str(self) -> str:
        return "1.2s"


def _context(**overrides) -> Phase6VideoFinalizeContext:
    values = {
        "pipeline_run_id": "run-001",
        "phase_env": "TEST_PHASE",
        "mark_frame_video": lambda *args, **kwargs: None,
        "save_graph_projection": lambda *args, **kwargs: None,
        "collect_files_in": lambda clips_dir: [],
        "save_phase_report": lambda *args, **kwargs: None,
        "run_quality_gate": lambda phase, project_dir: True,
        "list_dir_files": lambda clips_dir: 0,
        "emit_event": lambda *args, **kwargs: None,
        "block_phase": lambda *args, **kwargs: {},
        "advance_phase": lambda completed, next_phase, dry_run: {},
        "video_clips_dir": lambda: "video/clips",
        "log": lambda message: None,
        "log_ok": lambda message: None,
        "log_warn": lambda message: None,
        "exit_pipeline": lambda code: (_ for _ in ()).throw(SystemExit(code)),
    }
    values.update(overrides)
    return Phase6VideoFinalizeContext(**values)


def _stats(**overrides) -> dict[str, int]:
    values = {"gen_failed": 0, "refine_failed": 0, "extension_failed": 0}
    values.update(overrides)
    return values


def test_finalize_applies_graph_updates_reports_and_advances(tmp_path, monkeypatch) -> None:
    clips_dir = tmp_path / "video" / "clips"
    clips_dir.mkdir(parents=True)
    clip_path = clips_dir / "f_001.mp4"
    clip_path.write_bytes(b"video")
    transition_dir = tmp_path / "video" / "transitions"
    transition_dir.mkdir(parents=True)
    (transition_dir / "manifest.json").write_text(
        json.dumps(
            {
                "transitions": [
                    {
                        "pairId": "f_001__f_002",
                        "status": "skipped_failed",
                        "attemptCount": 3,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    graph = FakeGraph()
    marked: list[dict] = []
    saved: list[tuple] = []
    reports: list[tuple] = []
    warnings: list[str] = []
    advances: list[tuple] = []
    timer = FakeTimer()
    monkeypatch.setenv("TEST_PHASE", "phase-six-env")

    def mark_frame_video(graph_arg, fid, rel_path, **kwargs):
        marked.append({"graph": graph_arg, "fid": fid, "rel_path": rel_path, **kwargs})

    finalize_phase6_video_generation(
        project_dir=tmp_path,
        clips_dir=clips_dir,
        graph=graph,
        store="store",
        frame_ids=["f_001", "f_002"],
        rep_prompt_updates={"f_001": "refined prompt"},
        video_updates={"f_002": "video/clips/f_001.mp4"},
        video_prompt_nodes_updated=False,
        stats=_stats(),
        timer=timer,
        dry_run=False,
        context=_context(
            mark_frame_video=mark_frame_video,
            save_graph_projection=lambda *args, **kwargs: saved.append((args, kwargs)),
            collect_files_in=lambda clips: [clip_path],
            save_phase_report=lambda *args, **kwargs: reports.append((args, kwargs)),
            run_quality_gate=lambda phase, project_dir: False,
            log_warn=warnings.append,
            advance_phase=lambda completed, next_phase, dry_run: advances.append((completed, next_phase, dry_run)) or {},
        ),
    )

    assert graph.frames["f_001"].rep_video_prompt == "refined prompt"
    assert marked == [
        {
            "graph": graph,
            "fid": "f_002",
            "rel_path": "video/clips/f_001.mp4",
            "run_id": "run-001",
            "actor": "video_generation",
            "phase": "phase-six-env",
        }
    ]
    assert saved == [((graph, tmp_path), {"store": "store"})]
    assert reports == [((6, timer, "phase_6_programmatic", None, [clip_path]), {})]
    assert warnings == ["Phase 6 quality gate has warnings — proceeding"]
    assert advances == [(6, 7, False)]


def test_enforce_clip_gate_blocks_when_no_expected_clips_land(tmp_path) -> None:
    events: list[dict] = []
    blocks: list[tuple] = []
    warnings: list[str] = []

    with pytest.raises(SystemExit) as exc:
        enforce_phase6_video_clip_gate(
            project_dir=tmp_path,
            clips_dir=tmp_path / "video" / "clips",
            frame_ids=["f_001", "f_002"],
            stats=_stats(gen_failed=2, refine_failed=1, extension_failed=3),
            dry_run=False,
            context=_context(
                emit_event=lambda project_dir, **kwargs: events.append({"project_dir": project_dir, **kwargs}),
                block_phase=lambda *args, **kwargs: blocks.append(args) or {},
                log_warn=warnings.append,
            ),
        )

    assert exc.value.code == 43
    assert events[0]["details"] == {
        "reason": "video_clips_incomplete",
        "expected_clips": 2,
        "produced_clips": 0,
        "missing_clip_frame_ids": ["f_001", "f_002"],
        "expected_transition_pairs": 1,
        "missing_transition_pair_ids": ["f_001__f_002"],
        "gen_failed": 2,
        "refine_failed": 1,
        "extension_failed": 3,
        "missing_frame_images": 0,
        "transition_skipped_failed": 0,
    }
    assert blocks == [
        (
            6,
            "video_clips_incomplete",
            {
                "expected_clips": 2,
                "produced_clips": 0,
                "missing_clip_frame_ids": ["f_001", "f_002"],
                "expected_transition_pairs": 1,
                "missing_transition_pair_ids": ["f_001__f_002"],
                "gen_failed": 2,
                "refine_failed": 1,
                "extension_failed": 3,
                "missing_frame_images": 0,
                "transition_skipped_failed": 0,
            },
            False,
        )
    ]
    assert warnings == [
        "Phase 6 checkpointed as blocked: 0/2 clips generated. "
        "Operator must heal video generation and retry; pipeline will NOT auto-advance to Phase 7."
    ]


def test_enforce_clip_gate_blocks_when_transition_pair_was_never_attempted(tmp_path) -> None:
    clips_dir = tmp_path / "video" / "clips"
    clips_dir.mkdir(parents=True)
    (clips_dir / "f_001.mp4").write_bytes(b"video")
    (clips_dir / "f_002.mp4").write_bytes(b"video")
    events: list[dict] = []
    blocks: list[tuple] = []
    warnings: list[str] = []

    with pytest.raises(SystemExit) as exc:
        enforce_phase6_video_clip_gate(
            project_dir=tmp_path,
            clips_dir=clips_dir,
            frame_ids=["f_001", "f_002"],
            video_updates={},
            stats=_stats(),
            dry_run=False,
            context=_context(
                emit_event=lambda project_dir, **kwargs: events.append({"project_dir": project_dir, **kwargs}),
                block_phase=lambda *args, **kwargs: blocks.append(args) or {},
                log_warn=warnings.append,
            ),
        )

    assert exc.value.code == 43
    assert events[0]["details"]["reason"] == "video_transitions_unattempted"
    assert blocks[0][1] == "video_transitions_unattempted"
    assert warnings == [
        "Phase 6 checkpointed as blocked: 1 transition pair(s) were never attempted. "
        "Operator must heal transition generation and retry; pipeline will NOT auto-advance to Phase 7."
    ]


def _tracked_transition_manifest(tmp_path) -> None:
    transition_dir = tmp_path / "video" / "transitions"
    transition_dir.mkdir(parents=True, exist_ok=True)
    (transition_dir / "manifest.json").write_text(
        json.dumps(
            {
                "transitions": [
                    {"pairId": "f_001__f_002", "status": "complete", "attemptCount": 1}
                ]
            }
        ),
        encoding="utf-8",
    )


def test_enforce_clip_gate_blocks_on_failure_stats_even_when_clip_files_exist(tmp_path) -> None:
    """O9/W7: a partial/stale clip on disk must not let failed frames pass the gate."""
    clips_dir = tmp_path / "video" / "clips"
    clips_dir.mkdir(parents=True)
    (clips_dir / "f_001.mp4").write_bytes(b"video")
    (clips_dir / "f_002.mp4").write_bytes(b"video")
    _tracked_transition_manifest(tmp_path)
    events: list[dict] = []
    blocks: list[tuple] = []
    warnings: list[str] = []

    with pytest.raises(SystemExit) as exc:
        enforce_phase6_video_clip_gate(
            project_dir=tmp_path,
            clips_dir=clips_dir,
            frame_ids=["f_001", "f_002"],
            stats=_stats(extension_failed=1),
            dry_run=False,
            context=_context(
                emit_event=lambda project_dir, **kwargs: events.append({"project_dir": project_dir, **kwargs}),
                block_phase=lambda *args, **kwargs: blocks.append(args) or {},
                log_warn=warnings.append,
            ),
        )

    assert exc.value.code == 43
    assert events[0]["details"]["reason"] == "video_generation_failures"
    assert blocks[0][1] == "video_generation_failures"
    assert any("extension_failed=1" in message for message in warnings)


def test_enforce_clip_gate_blocks_on_missing_frame_images_stat(tmp_path) -> None:
    clips_dir = tmp_path / "video" / "clips"
    clips_dir.mkdir(parents=True)
    (clips_dir / "f_001.mp4").write_bytes(b"video")
    (clips_dir / "f_002.mp4").write_bytes(b"video")
    _tracked_transition_manifest(tmp_path)
    blocks: list[tuple] = []

    with pytest.raises(SystemExit):
        enforce_phase6_video_clip_gate(
            project_dir=tmp_path,
            clips_dir=clips_dir,
            frame_ids=["f_001", "f_002"],
            stats={**_stats(), "missing_frame_images": 1},
            dry_run=False,
            context=_context(block_phase=lambda *args, **kwargs: blocks.append(args) or {}),
        )

    assert blocks[0][1] == "video_generation_failures"
    assert blocks[0][2]["missing_frame_images"] == 1


def test_enforce_clip_gate_exception_blocks_instead_of_advancing(tmp_path) -> None:
    """O11: a gate exception must block phase advancement, not be swallowed."""
    blocks: list[tuple] = []
    warnings: list[str] = []

    class ExplodingStats(dict):
        def get(self, *args, **kwargs):
            raise RuntimeError("stats backend exploded")

    with pytest.raises(SystemExit) as exc:
        enforce_phase6_video_clip_gate(
            project_dir=tmp_path,
            clips_dir=tmp_path / "video" / "clips",
            frame_ids=["f_001"],
            stats=ExplodingStats(),
            dry_run=False,
            context=_context(
                block_phase=lambda *args, **kwargs: blocks.append(args) or {},
                log_warn=warnings.append,
            ),
        )

    assert exc.value.code == 43
    assert blocks[0][1] == "video_clip_gate_error"
    assert "stats backend exploded" in blocks[0][2]["error"]
    assert any("blocking Phase 6" in message for message in warnings)


def test_finalize_dry_run_skips_outputs_and_advances(tmp_path) -> None:
    saved: list[tuple] = []
    reports: list[tuple] = []
    advances: list[tuple] = []

    finalize_phase6_video_generation(
        project_dir=tmp_path,
        clips_dir=tmp_path / "video" / "clips",
        graph=FakeGraph(),
        store="store",
        frame_ids=["f_001"],
        rep_prompt_updates={"f_001": "dry run prompt"},
        video_updates={"f_001": "video/clips/f_001.mp4"},
        video_prompt_nodes_updated=True,
        stats=_stats(),
        timer=FakeTimer(),
        dry_run=True,
        context=_context(
            save_graph_projection=lambda *args, **kwargs: saved.append((args, kwargs)),
            save_phase_report=lambda *args, **kwargs: reports.append((args, kwargs)),
            advance_phase=lambda completed, next_phase, dry_run: advances.append((completed, next_phase, dry_run)) or {},
        ),
    )

    assert saved == []
    assert reports == []
    assert advances == [(6, 7, True)]
