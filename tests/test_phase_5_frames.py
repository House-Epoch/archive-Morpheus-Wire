from __future__ import annotations

from pathlib import Path
from typing import Any, NoReturn

import pytest

from pipeline.phases.phase_5_frames import Phase5FramesContext, run_phase_5_frames


class FakeResult:
    returncode = 0


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.5s"


class FakeStore:
    def load(self) -> object:
        return object()


def _fail(message: str) -> NoReturn:
    raise RuntimeError(message)


def _context(
    tmp_path: Path,
    calls: list[Any],
    *,
    manifest: dict[str, Any] | None = None,
    generated: tuple[int, int, int] = (1, 0, 0),
) -> Phase5FramesContext:
    return Phase5FramesContext(
        project_dir=tmp_path,
        skills_dir=tmp_path / "skills",
        phase_timers={},
        frame_continuity_ladder=True,
        frame_continuity_lookback=12,
        frame_gen_concurrency=3,
        timer_factory=FakeTimer,
        read_manifest=lambda: manifest or {"worldGrounding": {"era": "1994"}},
        graph_store_factory=lambda *_args, **_kwargs: FakeStore(),
        audit_phase4_assets=lambda: {
            "missing_cast": [],
            "missing_locations": [],
            "missing_props": [],
            "total_missing": 0,
        },
        programmatic_asset_validation_and_regen=lambda base: calls.append(("asset_regen", base)),
        generate_final_frames=lambda dry_run: calls.append(("generate", dry_run)) or generated,
        stream_subprocess=lambda *args, **kwargs: calls.append(("stream", kwargs.get("label"))) or FakeResult(),
        run_project_report=lambda base: calls.append(("project_report", base)),
        list_dir_files=lambda path: calls.append(("list_dir", path)),
        collect_files_in=lambda path: [path / "f_001.png"],
        save_phase_report=lambda phase, timer, agent, result, files: calls.append(("save_report", phase, agent, len(files))),
        run_quality_gate=lambda phase, base: calls.append(("quality_gate", phase, base)) or True,
        advance_phase=lambda completed, next_phase, dry_run: calls.append(("advance", completed, next_phase, dry_run)),
        fail=_fail,
        emit_substage=lambda **kwargs: calls.append(("substage", kwargs)),
        log=lambda *args: calls.append(("log", *args)),
        log_header=lambda message: calls.append(("header", message)),
        log_ok=lambda message: calls.append(("ok", message)),
        log_warn=lambda message: calls.append(("warn", message)),
        log_err=lambda message: calls.append(("err", message)),
    )


def test_run_phase_5_frames_dry_run_generates_and_advances(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls)

    run_phase_5_frames(context, dry_run=True)

    assert ("generate", True) in calls
    assert ("advance", 5, 6, True) in calls
    assert not any(call[0] == "stream" for call in calls)


def test_run_phase_5_frames_blocks_missing_world_lock_when_enrichment_enabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_ENTITY_ENRICH_ENABLE", "1")

    with pytest.raises(RuntimeError, match="missing world lock"):
        run_phase_5_frames(_context(tmp_path, calls, manifest={"worldGrounding": {}}), dry_run=False)

    assert any(call[0] == "err" for call in calls)
    assert not any(call[0] == "advance" for call in calls)


def test_run_phase_5_frames_does_not_advance_when_generation_fails(tmp_path: Path) -> None:
    calls: list[Any] = []

    with pytest.raises(RuntimeError, match="failed for 1 frame"):
        run_phase_5_frames(_context(tmp_path, calls, generated=(0, 0, 1)), dry_run=True)

    assert ("generate", True) in calls
    assert not any(call[0] == "advance" for call in calls)
