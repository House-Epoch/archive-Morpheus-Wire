from __future__ import annotations

from pathlib import Path
from typing import Any, NoReturn

import pytest

from pipeline.morpheus_pipeline.execution import MorpheusPhaseResult, _parse_bundle, _write_compat_manifest
from pipeline.phases.phase_2_writer import Phase2WriterContext, run_phase_2_writer


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.2s"


def _fail(message: str) -> NoReturn:
    raise RuntimeError(message)


def _context(tmp_path: Path, calls: list[Any]) -> Phase2WriterContext:
    return Phase2WriterContext(
        project_dir=tmp_path,
        phase_timers={},
        single_manifest_mode_enabled=lambda: False,
        run_legacy_prose_writer=lambda dry_run, timers: calls.append(("legacy_writer", dry_run)),
        timer_factory=FakeTimer,
        manifest_doc_path=lambda base: base / "creative_output" / "manifest.md",
        manifest_document_issues=lambda base: [],
        block_phase=lambda phase, reason, details, dry_run: calls.append(("block_phase", phase, reason, details, dry_run)),
        save_phase_report=lambda phase, timer, agent, result, files: calls.append(
            ("save_phase_report", phase, agent, len(files))
        ),
        advance_phase=lambda completed, next_phase, dry_run: calls.append(("advance_phase", completed, next_phase, dry_run)),
        fail=_fail,
        log=lambda *args: calls.append(("log", *args)),
        log_header=lambda message: calls.append(("log_header", message)),
        log_ok=lambda message: calls.append(("log_ok", message)),
        emit_substage=lambda **kwargs: calls.append(("emit_substage", kwargs)),
    )


def test_run_phase_2_writer_runs_morpheus_story_and_advances(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_run(base: Path) -> MorpheusPhaseResult:
        calls.append(("morpheus_phase_2", base))
        return MorpheusPhaseResult(2, "morpheus_story", [base / "morpheus/story.dsl"], "story ok")

    monkeypatch.setattr("pipeline.morpheus_pipeline.execution.run_phase_2_story", fake_run)

    run_phase_2_writer(_context(tmp_path, calls), dry_run=False)

    assert ("morpheus_phase_2", tmp_path) in calls
    assert ("save_phase_report", 2, "morpheus_story", 1) in calls
    assert ("advance_phase", 2, 3, False) in calls
    assert not any(call[0] == "legacy_writer" for call in calls)


def test_run_phase_2_writer_dry_run_advances_without_agent(tmp_path: Path) -> None:
    calls: list[Any] = []

    run_phase_2_writer(_context(tmp_path, calls), dry_run=True)

    assert ("advance_phase", 2, 3, True) in calls
    assert not any(call[0] == "save_phase_report" for call in calls)


def test_run_phase_2_writer_blocks_on_morpheus_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_run(_base: Path) -> MorpheusPhaseResult:
        raise ValueError("bad story")

    monkeypatch.setattr("pipeline.morpheus_pipeline.execution.run_phase_2_story", fake_run)

    with pytest.raises(RuntimeError, match="Morpheus Phase 2 failed"):
        run_phase_2_writer(_context(tmp_path, calls), dry_run=False)

    assert any(call[0] == "block_phase" and call[2] == "morpheus_story_agent_failed" for call in calls)


def test_write_compat_manifest_satisfies_legacy_resume_marker(tmp_path: Path) -> None:
    (tmp_path / "source_files").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text('{"frameBudget": "1"}', encoding="utf-8")
    bundle = _parse_bundle(
        """///WORLD
/:summary_test world
///
///CAST_HERO
/:summary_cartographer
///
///LOCATION_ARCHIVE
/:visual_description_quiet archive
///
///SERIES_MAIN
/:chapter_1_CHAPTER_1
///
///CHAPTER_1
/:chapter_id_CHAPTER_1
/:act_1_ACT_1
///
///ACT_1
/:act_id_ACT_1
/:scene_1_SCENE_1
///
""",
        """///SCENE_1
/:scene_id_SCENE_1
/:parent_act_ACT_1
//:BEAT_1
/:event_finds the glowing map
///
""",
    )

    path = _write_compat_manifest(tmp_path, bundle)
    text = path.read_text(encoding="utf-8")

    assert "///World" in text
    assert "///Cast" in text
    assert "///Locations" in text
    assert "///Props" in text
    assert "///Beats" in text
    assert text.count("//:Frame") == 1
    assert len(text.strip()) >= 1000
