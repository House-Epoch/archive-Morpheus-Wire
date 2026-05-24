from __future__ import annotations

from pathlib import Path
from typing import Any, NoReturn

import pytest

from pipeline.phases.phase_2_writer import Phase2WriterContext, run_phase_2_writer


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.2s"


def _fail(message: str) -> NoReturn:
    raise RuntimeError(message)


def _context(
    tmp_path: Path,
    calls: list[Any],
    *,
    manifest_mode: bool,
    issues: list[str] | None = None,
) -> Phase2WriterContext:
    manifest_path = tmp_path / "creative_output" / "manifest.md"

    return Phase2WriterContext(
        project_dir=tmp_path,
        phase_timers={},
        single_manifest_mode_enabled=lambda: manifest_mode,
        run_legacy_prose_writer=lambda dry_run, timers: calls.append(("legacy_writer", dry_run, timers)),
        run_node_rep_writer=lambda dry_run, timers: calls.append(("node_rep_writer", dry_run, timers)),
        timer_factory=FakeTimer,
        manifest_doc_path=lambda base: manifest_path,
        manifest_document_issues=lambda base: calls.append(("manifest_issues", base)) or list(issues or []),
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


def test_run_phase_2_writer_delegates_to_legacy_prose_writer(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls, manifest_mode=False)

    run_phase_2_writer(context, dry_run=False)

    assert calls == [("legacy_writer", False, context.phase_timers)]


def test_run_phase_2_writer_manifest_dry_run_advances(tmp_path: Path) -> None:
    calls: list[Any] = []

    run_phase_2_writer(_context(tmp_path, calls, manifest_mode=True), dry_run=True)

    assert ("advance_phase", 2, 3, True) in calls
    assert not any(call[0] == "manifest_issues" for call in calls)
    assert not any(call[0] == "save_phase_report" for call in calls)


def test_run_phase_2_writer_manifest_success_runs_node_rep(tmp_path: Path) -> None:
    calls: list[Any] = []
    manifest_path = tmp_path / "creative_output" / "manifest.md"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text("manifest", encoding="utf-8")

    context = _context(tmp_path, calls, manifest_mode=True)
    run_phase_2_writer(context, dry_run=False)

    assert ("manifest_issues", tmp_path) in calls
    assert ("node_rep_writer", False, context.phase_timers) in calls
    assert not any(call[0] == "save_phase_report" for call in calls)
    assert not any(call[0] == "advance_phase" for call in calls)


def test_run_phase_2_writer_manifest_issues_block_and_fail(tmp_path: Path) -> None:
    calls: list[Any] = []

    with pytest.raises(RuntimeError, match="Cannot advance Phase 2"):
        run_phase_2_writer(
            _context(tmp_path, calls, manifest_mode=True, issues=["missing //:Frames"]),
            dry_run=False,
        )

    assert ("block_phase", 2, "manifest_missing_or_invalid", {"issues": ["missing //:Frames"]}, False) in calls
    assert not any(call[0] == "advance_phase" for call in calls)
