from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.phase3_postprocessing import (
    Phase3PostprocessingContext,
    run_phase_3_postprocessing,
)


def _context(tmp_path: Path, returncodes: dict[str, int], *, manifest: dict | None = None):
    calls: list[str] = []
    report_calls: list[Path] = []
    reconcile_calls: list[Path] = []
    written: list[dict] = []
    manifest_payload = manifest if manifest is not None else {}

    def stream_subprocess(cmd, *, cwd, label, **kwargs):
        calls.append(label)
        stdout = ""
        stderr = ""
        if label == "graph_validate_video_direction --fix":
            stdout = "ERRORS:\n  - dialogue too long\n"
        return SimpleNamespace(
            returncode=returncodes.get(label, 0),
            stdout=stdout,
            stderr=stderr,
        )

    context = Phase3PostprocessingContext(
        app_dir=tmp_path / "app",
        skills_dir=tmp_path / "skills",
        stream_subprocess=stream_subprocess,
        run_project_report=report_calls.append,
        reconcile_scene_cast_presence=reconcile_calls.append,
        read_manifest=lambda: manifest_payload,
        write_manifest=written.append,
        log=lambda message: None,
        log_ok=lambda message: None,
        log_warn=lambda message: None,
        python_executable="python",
    )
    return context, calls, report_calls, reconcile_calls, written


def test_phase3_postprocessing_runs_success_path(tmp_path: Path) -> None:
    context, calls, report_calls, reconcile_calls, written = _context(tmp_path, {})

    run_phase_3_postprocessing(tmp_path, context)

    assert calls == [
        "graph_assemble_prompts",
        "graph_validate_dialogue",
        "prompt_pair_validator",
        "graph_materialize",
        "graph_validate_video_direction",
    ]
    assert report_calls == [tmp_path]
    assert reconcile_calls == [tmp_path]
    assert written == []


def test_phase3_postprocessing_stamps_manifest_when_video_direction_fix_succeeds(tmp_path: Path) -> None:
    manifest: dict = {}
    context, calls, _report_calls, _reconcile_calls, written = _context(
        tmp_path,
        {
            "graph_validate_video_direction": 1,
            "graph_validate_video_direction --fix": 0,
        },
        manifest=manifest,
    )

    run_phase_3_postprocessing(tmp_path, context)

    assert calls[-2:] == [
        "graph_validate_video_direction",
        "graph_validate_video_direction --fix",
    ]
    assert written == [manifest]
    assert manifest["autoResolved"][0]["kind"] == "video_direction_fix"


def test_phase3_postprocessing_surfaces_video_direction_error_details(tmp_path: Path) -> None:
    context, _calls, _report_calls, _reconcile_calls, _written = _context(
        tmp_path,
        {
            "graph_validate_video_direction": 1,
            "graph_validate_video_direction --fix": 1,
        },
    )

    with pytest.raises(RuntimeError, match="Validator reported: dialogue too long"):
        run_phase_3_postprocessing(tmp_path, context)
