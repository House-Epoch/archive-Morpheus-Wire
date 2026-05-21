from __future__ import annotations

from pathlib import Path
from typing import Any, NoReturn

import pytest

from pipeline.morpheus_pipeline import execution as morpheus_execution
from pipeline.morpheus_pipeline.execution import MorpheusPhaseResult
from pipeline.phases.phase_1_outline import Phase1OutlineContext, run_phase_1_outline


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.1s"


def _fail(message: str) -> NoReturn:
    raise RuntimeError(message)


def _context(tmp_path: Path, calls: list[Any]) -> Phase1OutlineContext:
    context = Phase1OutlineContext(
        project_dir=tmp_path,
        phase_timers={},
        single_manifest_mode_enabled=lambda: False,
        run_manifest_agent=lambda dry_run, timers: calls.append(("manifest_agent", dry_run)),
        run_narrative=lambda dry_run, timers: calls.append(("run_narrative", dry_run)),
        get_skeleton_only_mode=lambda: False,
        set_skeleton_only_mode=lambda value: calls.append(("set_skeleton_only", value)),
        timer_factory=FakeTimer,
        build_bible=lambda base: {},
        build_scene_packs=lambda base: {},
        collect_files_in=lambda directory: [],
        save_phase_report=lambda phase, timer, agent, result, files: calls.append(
            ("save_phase_report", phase, agent, len(files))
        ),
        run_quality_gate=lambda phase, base: True,
        advance_phase=lambda completed, next_phase, dry_run: calls.append(("advance_phase", completed, next_phase, dry_run)),
        fail=_fail,
        log=lambda *args: calls.append(("log", *args)),
        log_header=lambda message: calls.append(("log_header", message)),
        log_ok=lambda message: calls.append(("log_ok", message)),
        log_warn=lambda message: calls.append(("log_warn", message)),
    )
    return context


def test_run_phase_1_outline_runs_morpheus_and_advances(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_run(base: Path) -> MorpheusPhaseResult:
        calls.append(("morpheus_phase_1", base))
        return MorpheusPhaseResult(1, "morpheus_outline", [base / "morpheus/outline.dsl"], "ok")

    monkeypatch.setattr("pipeline.morpheus_pipeline.execution.run_phase_1_outline", fake_run)

    run_phase_1_outline(_context(tmp_path, calls), dry_run=False)

    assert ("morpheus_phase_1", tmp_path) in calls
    assert ("save_phase_report", 1, "morpheus_outline", 1) in calls
    assert ("advance_phase", 1, 2, False) in calls
    assert not any(call[0] == "run_narrative" for call in calls)


def test_run_phase_1_outline_dry_run_advances_without_agent(tmp_path: Path) -> None:
    calls: list[Any] = []

    run_phase_1_outline(_context(tmp_path, calls), dry_run=True)

    assert ("advance_phase", 1, 2, True) in calls
    assert not any(call[0] == "save_phase_report" for call in calls)


def test_run_phase_1_outline_fails_on_morpheus_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_run(_base: Path) -> MorpheusPhaseResult:
        raise ValueError("bad outline")

    monkeypatch.setattr("pipeline.morpheus_pipeline.execution.run_phase_1_outline", fake_run)

    with pytest.raises(RuntimeError, match="Morpheus Phase 1 failed"):
        run_phase_1_outline(_context(tmp_path, calls), dry_run=False)


def test_morpheus_phase_1_accepts_singleton_structural_tags(tmp_path: Path) -> None:
    (tmp_path / "source_files").mkdir()
    (tmp_path / "source_files" / "pitch.md").write_text(
        "A cartographer enters a quiet archive and finds a glowing rail map.",
        encoding="utf-8",
    )

    class FakeClient:
        def generate_text(self, **_kwargs: Any) -> str:
            return """///WORLD
  /:era_near future
  /:advancement_archival transit maps
  /:capabilities_city-scale cartography
///SERIES
  /:summary_a single short project
  /:chapter_1_CHAPTER_1
///CHAPTER
  /:chapter_id_CHAPTER_1
  /:parent_series_SERIES
  /:summary_the map reveals the city moved
  /:act_1_ACT_1
///ACT
  /:act_id_ACT_1
  /:parent_chapter_CHAPTER_1
  /:summary_the discovery
  /:scene_1_SCENE_1
///
"""

    result = morpheus_execution.run_phase_1_outline(tmp_path, llm_client=FakeClient())

    assert result.stage_name == "morpheus_outline"
    assert (tmp_path / "morpheus" / "outline.raw.txt").exists()
    plan = (tmp_path / "morpheus" / "plan_entities.json").read_text(encoding="utf-8")
    assert "CHAPTER_1" in plan
