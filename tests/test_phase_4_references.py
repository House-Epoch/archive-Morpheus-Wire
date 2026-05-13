from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.phases.phase_4_references import Phase4ReferencesContext, run_phase_4_references


class FakeResult:
    returncode = 0


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.4s"


class FakeLogger:
    def debug(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def _context(tmp_path: Path, calls: list[Any]) -> Phase4ReferencesContext:
    manifest_path = tmp_path / "project_manifest.json"
    if not manifest_path.exists():
        manifest_path.write_text(json.dumps({"cast": [], "locations": [], "props": []}), encoding="utf-8")

    return Phase4ReferencesContext(
        project_dir=tmp_path,
        manifest_path=manifest_path,
        skills_dir=tmp_path / "skills",
        pipeline_run_id="run-test",
        phase_timers={},
        pipeline_logger=FakeLogger(),
        timer_factory=FakeTimer,
        stream_subprocess=lambda *args, **kwargs: calls.append(("stream", kwargs.get("label"))) or FakeResult(),
        programmatic_image_checks=lambda base: calls.append(("image_checks", base)) or [],
        programmatic_asset_validation_and_regen=lambda base: calls.append(("asset_validation", base)),
        run_project_report=lambda base: calls.append(("project_report", base)),
        generate_project_cover_art=lambda base, **kwargs: calls.append(("cover", base, kwargs)),
        list_dir_files=lambda path: calls.append(("list_dir", path.name)),
        collect_files_in=lambda path: [path / "artifact.png"],
        save_phase_report=lambda phase, timer, agent, result, files: calls.append(
            ("save_report", phase, agent, len(files))
        ),
        run_quality_gate=lambda phase, base: calls.append(("quality_gate", phase, base)) or True,
        block_phase=lambda phase, reason, details, dry_run: calls.append(("block_phase", phase, reason, details, dry_run)),
        advance_phase=lambda completed, next_phase, dry_run: calls.append(("advance", completed, next_phase, dry_run)),
        emit_event=lambda *args, **kwargs: calls.append(("event", kwargs.get("event"), kwargs.get("details"))),
        emit_substage=lambda **kwargs: calls.append(("substage", kwargs)),
        log=lambda *args: calls.append(("log", *args)),
        log_header=lambda message: calls.append(("header", message)),
        log_ok=lambda message: calls.append(("ok", message)),
        log_warn=lambda message: calls.append(("warn", message)),
    )


def test_run_phase_4_references_dry_run_advances_without_subprocesses(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls)

    run_phase_4_references(context, dry_run=True)

    assert context.phase_timers["phase_4"].elapsed_str() == "0.4s"
    assert ("advance", 4, 5, True) in calls
    assert not any(call[0] == "stream" for call in calls)


def test_run_phase_4_references_blocks_when_manifest_references_incomplete(tmp_path: Path) -> None:
    calls: list[Any] = []
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"cast": [{"castId": "cast_a"}], "locations": [], "props": []}),
        encoding="utf-8",
    )
    context = _context(tmp_path, calls)

    with pytest.raises(SystemExit) as exc:
        run_phase_4_references(context, dry_run=False)

    assert exc.value.code == 42
    assert any(call[0] == "block_phase" and call[2] == "reference_assets_incomplete" for call in calls)
    assert not any(call[0] == "advance" for call in calls)
