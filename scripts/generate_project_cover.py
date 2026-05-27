#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

repo_root = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from core.project_paths import default_projects_root
from core.telemetry import PHASE_ENV, RUN_ID_ENV
from pipeline.project_cover import (
    ProjectCoverContext,
    generate_project_cover_art,
    run_project_cover_subprocess,
    sync_project_cover_outputs,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a project cover image for an existing MorpheusWire project.")
    parser.add_argument(
        "--project",
        required=True,
        help="Project directory name under projects/.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    projects_root = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", default_projects_root())).resolve()
    project_dir = projects_root / args.project
    if not project_dir.exists():
        print(f"Project not found: {project_dir}", file=sys.stderr)
        return 1

    def log(message: str, *_args) -> None:
        print(message)

    def log_warn(message: str) -> None:
        print(message, file=sys.stderr)

    context = ProjectCoverContext(
        skills_dir=repo_root / "pipeline" / "agent" / "skills",
        pipeline_run_id=os.getenv(RUN_ID_ENV, "manual_project_cover"),
        phase=os.getenv(PHASE_ENV, "project_cover"),
        stream_subprocess=run_project_cover_subprocess,
        log=log,
        log_ok=log,
        log_warn=log_warn,
        sync_outputs=lambda cover_project_dir, status: sync_project_cover_outputs(
            cover_project_dir,
            status=status,
            log_warn=log_warn,
        ),
    )
    generate_project_cover_art(project_dir, dry_run=False, context=context)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
