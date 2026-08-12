#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from persistence import get_assets_persistence
from core.project_paths import default_projects_root

PROJECTS_DIR = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", default_projects_root())).resolve()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sync one or all local project scaffolds to Supabase Storage."
    )
    parser.add_argument(
        "--project-id",
        help="Sync only this exact project directory name.",
    )
    parser.add_argument(
        "--include-story-atom-store",
        action="store_true",
        help="Include the closed Story Atom store.db checkpoint (terminal/recovery sync only).",
    )
    args = parser.parse_args()
    if args.include_story_atom_store and not str(args.project_id or "").strip():
        parser.error("--include-story-atom-store requires --project-id")
    return args


def _project_dirs(projects_root: Path, project_id: str | None) -> list[Path]:
    return [
        path
        for path in sorted(projects_root.iterdir())
        if path.is_dir()
        and path.name != "_template"
        # Only an omitted filter retains the historical all-projects mode.
        # Preserve supplied values exactly so an empty shell variable can
        # never widen a recovery sync to every active project.
        and (project_id is None or path.name == project_id)
    ]


async def main() -> None:
    args = _parse_args()
    if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
        load_dotenv(APP_DIR / ".env")
        os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"
    persistence = get_assets_persistence()
    if persistence is None:
        raise SystemExit("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for backfill.")

    project_dirs = _project_dirs(PROJECTS_DIR, args.project_id)
    if not project_dirs:
        suffix = f" matching {args.project_id!r}" if args.project_id else ""
        print(f"No projects found to sync{suffix}.")
        return

    total_synced = 0
    total_skipped = 0
    for project_dir in project_dirs:
        result = await persistence.sync_project_tree(
            project_dir,
            include_story_atom_store=args.include_story_atom_store,
        )
        total_synced += int(result["synced"])
        total_skipped += int(result["skipped"])
        print(f"{project_dir.name}: synced={result['synced']} skipped={result['skipped']}")

    print(f"Done. synced={total_synced} skipped={total_skipped}")


if __name__ == "__main__":
    asyncio.run(main())
