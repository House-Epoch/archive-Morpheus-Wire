#!/usr/bin/env python3
"""Recover project cover images for projects that never spawned one.

Covers normally spawn at the end of reference build (stage 2) with a safety
net at frame-generation start, and the gateway bridge only heals covers for
projects whose phase 4 is complete. Projects that never reached any of those
paths sit without ``reports/project_cover.png`` forever and the dashboard
falls back to a placeholder. This script sweeps the projects root, finds
projects with a missing or invalid cover, and spawns one for each:

- default: full model generation through the ``sw_fresh_generation`` skill;
  when generation fails the deterministic fallback poster is written instead
- ``--fallback-only``: skip the model call and write the deterministic poster
  directly (stamped ``fallback``, which stays in
  ``PROJECT_COVER_REFRESHABLE_STATUSES`` so the pipeline upgrades it to real
  cover art the next time reference build or frame generation runs)
- ``--refresh-fallbacks``: also re-attempt generation for projects stuck on a
  ``fallback``/``healed_fallback`` poster
- ``--dry-run``: report what would be recovered without writing anything

User-uploaded covers are never touched. Recovered covers are synced to
Supabase Storage when persistence is configured, and the ``user_projects``
row's ``cover_image_url`` is stamped (best-effort) so the dashboard stops
serving the placeholder.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

repo_root = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from core.project_paths import default_projects_root
from core.telemetry import PHASE_ENV, RUN_ID_ENV
from pipeline.project_cover import (
    PROJECT_COVER_REFRESHABLE_STATUSES,
    ProjectCoverContext,
    build_project_cover_summary,
    generate_project_cover_art,
    project_cover_generation_status,
    project_cover_is_user_uploaded,
    project_cover_is_valid,
    run_project_cover_subprocess,
    sync_project_cover_outputs,
)

COVER_STATE_UPLOADED = "uploaded"
COVER_STATE_VALID = "valid"
COVER_STATE_REFRESHABLE = "refreshable"
COVER_STATE_MISSING = "missing"


def classify_project_cover(project_dir: Path) -> str:
    valid = project_cover_is_valid(project_dir)
    if valid and project_cover_is_user_uploaded(project_dir):
        return COVER_STATE_UPLOADED
    if not valid:
        return COVER_STATE_MISSING
    if project_cover_generation_status(project_dir) in PROJECT_COVER_REFRESHABLE_STATUSES:
        return COVER_STATE_REFRESHABLE
    return COVER_STATE_VALID


def iter_project_dirs(projects_root: Path) -> list[Path]:
    if not projects_root.exists():
        return []
    return [
        path
        for path in sorted(projects_root.iterdir())
        if path.is_dir() and path.name != "_template" and not path.name.startswith(".")
    ]


def plan_recovery(
    project_dirs: list[Path],
    *,
    refresh_fallbacks: bool,
) -> list[tuple[Path, str]]:
    plan: list[tuple[Path, str]] = []
    for project_dir in project_dirs:
        state = classify_project_cover(project_dir)
        if state == COVER_STATE_MISSING or (
            refresh_fallbacks and state == COVER_STATE_REFRESHABLE
        ):
            plan.append((project_dir, state))
    return plan


def _fallback_only_subprocess(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess:
    # A nonzero returncode with no output on disk routes generate_project_cover_art
    # straight to its deterministic fallback poster without dialing any model.
    return subprocess.CompletedProcess(
        cmd, 1, "", "fallback-only recovery requested; skipped model generation"
    )


def build_recovery_context(*, fallback_only: bool) -> ProjectCoverContext:
    def log(message: str, *_args) -> None:
        print(message)

    def log_warn(message: str) -> None:
        print(message, file=sys.stderr)

    summary_builder = None
    if fallback_only:
        # The deterministic poster does not need the LLM summary either.
        summary_builder = lambda project_dir: build_project_cover_summary(  # noqa: E731
            project_dir, log_warn=log_warn, use_llm=False
        )
    return ProjectCoverContext(
        skills_dir=repo_root / "pipeline" / "agent" / "skills",
        pipeline_run_id=os.getenv(RUN_ID_ENV, "cover_recovery"),
        phase=os.getenv(PHASE_ENV, "project_cover_recovery"),
        stream_subprocess=_fallback_only_subprocess if fallback_only else run_project_cover_subprocess,
        log=log,
        log_ok=log,
        log_warn=log_warn,
        build_project_cover_summary=summary_builder,
        sync_outputs=lambda project_dir, status: sync_project_cover_outputs(
            project_dir,
            status=status,
            log_warn=log_warn,
        ),
    )


def recover_project_cover(
    project_dir: Path,
    state: str,
    *,
    context: ProjectCoverContext,
) -> str:
    generate_project_cover_art(
        project_dir,
        dry_run=False,
        context=context,
        force_reference_refresh=state == COVER_STATE_REFRESHABLE,
    )
    return project_cover_generation_status(project_dir)


async def stamp_dashboard_rows(recovered: list[Path]) -> None:
    """Best-effort: point user_projects.cover_image_url at the fresh cover."""
    try:
        from persistence import get_assets_persistence

        persistence = get_assets_persistence()
    except Exception as exc:  # noqa: bare-except-ok - printed below; stamping is cosmetic
        print(f"Supabase persistence unavailable; skipping row stamps: {exc}", file=sys.stderr)
        return
    if persistence is None:
        print("Supabase persistence not configured; skipping dashboard row cover stamps.")
        return
    for project_dir in recovered:
        cover_path = project_dir / "reports" / "project_cover.png"
        try:
            version = cover_path.stat().st_mtime_ns
        except OSError:
            continue
        try:
            await persistence.update_user_project_listing_fields(
                project_dir.name,
                {"cover_image_url": f"/bridge/projects/{project_dir.name}/cover?v={version}"},
            )
        except Exception as exc:  # noqa: bare-except-ok - printed below; row patch must not fail the sweep
            print(
                f"{project_dir.name}: dashboard row cover stamp skipped: {exc}",
                file=sys.stderr,
            )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Spawn cover images for projects whose cover never generated.",
    )
    parser.add_argument(
        "--project",
        action="append",
        help="Limit the sweep to specific project directory name(s); repeatable.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report which projects would be recovered without writing anything.",
    )
    parser.add_argument(
        "--fallback-only",
        action="store_true",
        help="Write the deterministic fallback poster instead of calling the image model.",
    )
    parser.add_argument(
        "--refresh-fallbacks",
        action="store_true",
        help="Also regenerate projects currently stuck on a fallback/healed_fallback poster.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Recover at most N projects this run (0 = no limit).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
        load_dotenv(repo_root / ".env")
        os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

    projects_root = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", default_projects_root())).resolve()
    project_dirs = iter_project_dirs(projects_root)
    if args.project:
        wanted = set(args.project)
        unknown = wanted - {path.name for path in project_dirs}
        if unknown:
            print(
                f"Projects not found under {projects_root}: {', '.join(sorted(unknown))}",
                file=sys.stderr,
            )
            return 1
        project_dirs = [path for path in project_dirs if path.name in wanted]
    if not project_dirs:
        print(f"No projects found under {projects_root}.")
        return 0

    plan = plan_recovery(project_dirs, refresh_fallbacks=args.refresh_fallbacks)
    skipped = len(project_dirs) - len(plan)
    if args.limit > 0:
        plan = plan[: args.limit]
    if not plan:
        print(
            f"All {len(project_dirs)} project(s) already have a cover "
            "(or a user-uploaded one); nothing to recover."
        )
        return 0

    print(f"{len(plan)} project(s) need cover recovery ({skipped} already covered):")
    for project_dir, state in plan:
        print(f"  - {project_dir.name} [{state}]")
    if args.dry_run:
        print("Dry run: no covers were generated.")
        return 0

    context = build_recovery_context(fallback_only=args.fallback_only)
    recovered: list[Path] = []
    failures: list[str] = []
    for project_dir, state in plan:
        print(f"\n=== {project_dir.name} ===")
        try:
            status = recover_project_cover(project_dir, state, context=context)
        except Exception as exc:  # noqa: bare-except-ok - printed below; keep sweeping remaining projects
            failures.append(project_dir.name)
            print(f"{project_dir.name}: cover recovery failed: {exc}", file=sys.stderr)
            continue
        if project_cover_is_valid(project_dir):
            recovered.append(project_dir)
            print(f"{project_dir.name}: cover spawned (status={status or 'generated'})")
        else:
            failures.append(project_dir.name)
            print(
                f"{project_dir.name}: cover still missing after recovery attempt",
                file=sys.stderr,
            )

    if recovered:
        asyncio.run(stamp_dashboard_rows(recovered))

    print(f"\nDone. recovered={len(recovered)} failed={len(failures)} skipped={skipped}")
    if failures:
        print("Failed: " + ", ".join(failures), file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
