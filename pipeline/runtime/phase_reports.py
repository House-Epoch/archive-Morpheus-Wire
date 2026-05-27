"""Phase reporting / project-report wrappers.

Extracted from ``pipeline.legacy_runner`` per B.2 slice 19 of
``docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md``.

These wrappers bind the few legacy_runner module-level path constants
(``PROJECTS_DIR``, ``APP_DIR``, ``PIPELINE_LOGS_DIR``) and the phase name
dict that the underlying ``pipeline.reporting`` library needs at call
time. Consolidating them here lets every phase driver import the
no-arg form (e.g. ``save_phase_report(...)`` with the module's active
context) instead of taking ``save_phase_report_fn`` / ``list_dir_files_fn``
/ ``run_project_report_fn`` callbacks through each phase's setup.

Setup pattern:
- ``setup_phase_reports(*, projects_dir, app_dir, logs_dir, phase_names)``
  is called once by ``pipeline.legacy_runner.main()`` after ``--project``
  resolves the paths.
- All public functions auto-resolve their dependencies from that state.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from pipeline import reporting as _pipeline_reporting
from pipeline.runtime.log import log, log_ok, log_warn
from pipeline.runtime.streaming import _stream_subprocess
from pipeline.runtime.timer import Timer
from pipeline.video_prompt_projection import generate_video_prompt_projection


@dataclass
class _PhaseReportsActiveConfig:
    projects_dir: Path
    app_dir: Path
    logs_dir: Path
    phase_names: dict[int, str]


_active: _PhaseReportsActiveConfig | None = None


def setup_phase_reports(
    *,
    projects_dir: Path,
    app_dir: Path,
    logs_dir: Path,
    phase_names: dict[int, str],
) -> None:
    """Bind the path constants + phase-name dict the wrappers need."""
    global _active
    _active = _PhaseReportsActiveConfig(
        projects_dir=projects_dir,
        app_dir=app_dir,
        logs_dir=logs_dir,
        phase_names=phase_names,
    )


def _require_active() -> _PhaseReportsActiveConfig:
    if _active is None:
        raise RuntimeError(
            "phase_reports is not initialized — call setup_phase_reports(...) "
            "before save_phase_report / _run_project_report / etc."
        )
    return _active


def save_phase_report(
    phase_num: int,
    timer: Timer,
    agent_id: str,
    result: Optional[subprocess.CompletedProcess],
    created_files: list[Path] | None = None,
) -> None:
    cfg = _require_active()
    _pipeline_reporting.save_phase_report(
        phase_num,
        timer,
        agent_id,
        result,
        created_files,
        logs_dir=cfg.logs_dir,
        phase_names=cfg.phase_names,
        log_fn=log,
    )


def collect_files_in(directory: Path) -> list[Path]:
    return _pipeline_reporting.collect_files_in(directory)


def print_file_summary(label: str, files: list[Path]) -> None:
    _pipeline_reporting.print_file_summary(label, files, log_fn=log)


def list_dir_files(directory: Path, indent: str = "  ") -> int:
    return _pipeline_reporting.list_dir_files(directory, indent=indent)


def _deploy_shared_conventions(project_dir: Path) -> None:
    cfg = _require_active()
    _pipeline_reporting.deploy_shared_conventions(project_dir, app_dir=cfg.app_dir, log_fn=log)


def _resolve_report_template() -> Path | None:
    cfg = _require_active()
    return _pipeline_reporting.resolve_report_template(projects_dir=cfg.projects_dir, app_dir=cfg.app_dir)


def _deploy_project_reporting_assets(project_dir: Path) -> Path | None:
    cfg = _require_active()
    return _pipeline_reporting.deploy_project_reporting_assets(
        project_dir,
        projects_dir=cfg.projects_dir,
        app_dir=cfg.app_dir,
        log_fn=log,
        warn_fn=log_warn,
    )


def _run_project_report(project_dir: Path) -> None:
    cfg = _require_active()
    _pipeline_reporting.run_project_report(
        project_dir,
        projects_dir=cfg.projects_dir,
        app_dir=cfg.app_dir,
        stream_subprocess=_stream_subprocess,
        generate_video_prompt_projection=generate_video_prompt_projection,
        log_fn=log,
        log_ok=log_ok,
        log_warn=log_warn,
    )


__all__ = [
    "_deploy_project_reporting_assets",
    "_deploy_shared_conventions",
    "_resolve_report_template",
    "_run_project_report",
    "collect_files_in",
    "list_dir_files",
    "print_file_summary",
    "save_phase_report",
    "setup_phase_reports",
]
