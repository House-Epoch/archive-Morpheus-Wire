from __future__ import annotations

from pathlib import Path
from typing import Any, NoReturn

import pytest

from pipeline.phases.phase_1_outline import Phase1OutlineContext, run_phase_1_outline


@pytest.fixture(autouse=True)
def _manifest_stage1_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests exercise hermetic manifest Phase 1, not S6 claim default."""
    monkeypatch.setenv("MORPHEUSWIRE_STAGE1_MODE", "manifest")


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.1s"


def _fail(message: str) -> NoReturn:
    raise RuntimeError(message)


def _context(
    tmp_path: Path,
    calls: list[Any],
    *,
    manifest_mode: bool = False,
    skeleton_only: bool = False,
    phase_timers: dict[str, Any] | None = None,
    quality_gate: bool = True,
) -> Phase1OutlineContext:
    state = {"skeleton_only": skeleton_only}

    def set_skeleton_only(value: bool) -> None:
        calls.append(("set_skeleton_only", value))
        state["skeleton_only"] = value

    def run_narrative(dry_run: bool, timers: dict[str, Any]) -> None:
        calls.append(("run_narrative", dry_run, timers is context.phase_timers))
        (tmp_path / "creative_output").mkdir(exist_ok=True)
        (tmp_path / "creative_output" / "outline_skeleton.md").write_text("skeleton", encoding="utf-8")
        timers["phase_1"] = FakeTimer()

    def collect_files_in(directory: Path) -> list[Path]:
        calls.append(("collect_files_in", directory.name))
        return [directory / "artifact.txt"]

    context = Phase1OutlineContext(
        project_dir=tmp_path,
        phase_timers=phase_timers if phase_timers is not None else {},
        single_manifest_mode_enabled=lambda: manifest_mode,
        run_manifest_agent=lambda dry_run, timers: calls.append(("manifest_agent", dry_run, timers is context.phase_timers)),
        run_narrative=run_narrative,
        get_skeleton_only_mode=lambda: state["skeleton_only"],
        set_skeleton_only_mode=set_skeleton_only,
        timer_factory=FakeTimer,
        build_bible=lambda base: calls.append(("build_bible", base)) or {"cast": "bible/cast.json"},
        build_scene_packs=lambda base: calls.append(("build_scene_packs", base)) or {"scene_01": "scene_packs/scene_01.json"},
        collect_files_in=collect_files_in,
        save_phase_report=lambda phase, timer, agent, result, files: calls.append(
            ("save_phase_report", phase, agent, len(files))
        ),
        run_quality_gate=lambda phase, base: calls.append(("quality_gate", phase, base)) or quality_gate,
        advance_phase=lambda completed, next_phase, dry_run: calls.append(("advance_phase", completed, next_phase, dry_run)),
        fail=_fail,
        log=lambda *args: calls.append(("log", *args)),
        log_header=lambda message: calls.append(("log_header", message)),
        log_ok=lambda message: calls.append(("log_ok", message)),
        log_warn=lambda message: calls.append(("log_warn", message)),
    )
    return context


def test_run_phase_1_outline_delegates_to_manifest_agent_in_manifest_mode(tmp_path: Path) -> None:
    calls: list[Any] = []

    run_phase_1_outline(_context(tmp_path, calls, manifest_mode=True), dry_run=False)

    assert calls == [("manifest_agent", False, True)]


def test_run_phase_1_outline_builds_bible_scene_packs_and_advances(tmp_path: Path) -> None:
    calls: list[Any] = []

    run_phase_1_outline(_context(tmp_path, calls), dry_run=False)

    assert ("set_skeleton_only", True) in calls
    assert ("set_skeleton_only", False) in calls
    assert any(call[0] == "run_narrative" for call in calls)
    assert any(call[0] == "build_bible" for call in calls)
    assert any(call[0] == "build_scene_packs" for call in calls)
    assert ("save_phase_report", 1, "phase_1_creative_outline", 3) in calls
    assert ("quality_gate", 1, tmp_path) in calls
    assert ("advance_phase", 1, 2, False) in calls


def test_run_phase_1_outline_restores_existing_skeleton_only_mode(tmp_path: Path) -> None:
    calls: list[Any] = []

    run_phase_1_outline(_context(tmp_path, calls, skeleton_only=True), dry_run=False)

    assert ("set_skeleton_only", True) in calls
    assert ("advance_phase", 1, 2, False) not in calls


def test_run_phase_1_outline_fails_when_skeleton_is_missing(tmp_path: Path) -> None:
    calls: list[Any] = []

    context = _context(tmp_path, calls)
    context = Phase1OutlineContext(
        **{
            **context.__dict__,
            "run_narrative": lambda dry_run, timers: calls.append(("run_narrative", dry_run)),
        }
    )

    with pytest.raises(RuntimeError, match="outline skeleton missing"):
        run_phase_1_outline(context, dry_run=False)
