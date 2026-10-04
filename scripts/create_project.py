#!/usr/bin/env python3
"""Create a new MorpheusWire pipeline project from the template scaffold.

Usage:
    python3 scripts/create_project.py --name "My Story" --id my_story_001
    python3 scripts/create_project.py --name "My Story" --id my_story_001 --seed /path/to/pitch.md
    python3 scripts/create_project.py --name "My Story" --id my_story_001 --seed /path/to/pitch.md \
        --creative-freedom creative --frame-budget 220 --media-style chiaroscuro_live
"""

import argparse
import asyncio
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from dotenv import load_dotenv

from core.project_paths import default_projects_root, project_template_root
from core.morpheuswire_contracts import (
    creative_freedom_contract,
    default_dialogue_workflow,
)
from core.windows_path import path_for_io
from pipeline.source_normalization import persist_normalized_source
from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.storyatom.production_state import empty_state, save_production_state

if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(APP_DIR / ".env")
    load_dotenv(APP_DIR / ".env.local", override=True)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"
PROJECTS_DIR = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", default_projects_root())).resolve()
# Resolve via project_template_root so a stale MORPHEUSWIRE_TEMPLATE_ROOT path
# falls back to the checked-in scaffold under this app root (not an external checkout).
TEMPLATE_DIR = project_template_root(APP_DIR)

# ---------------------------------------------------------------------------
# Creative freedom tiers
# ---------------------------------------------------------------------------

CREATIVE_FREEDOM_TIERS = ("strict", "balanced", "creative")
PROJECT_SCOPES = ("film", "short_story", "comic", "trailer")

# ---------------------------------------------------------------------------
# Media style → image generation prefix
# ---------------------------------------------------------------------------

# The image-generation prefixes are defined once in the prompt assembler
# (deliberately scrubbed of scene-content directives). Import the canonical
# table so the prefix baked into onboarding_config.json matches what the
# renderer's _resolve_style_prefix actually uses — keeping a second copy here
# let the same media_style slug produce a different prefix per creation path.
from pipeline.media_style import MEDIA_STYLE_PREFIX
from pipeline.media_style import default_media_style_for_scope

# Display name → slug mapping for UI/CLI
MEDIA_STYLE_DISPLAY = {
    "new_digital_anime":  "New Digital Anime",
    "live_retro_grain":   "Live Retro Grain",
    "chiaroscuro_live":   "Chiaroscuro Live",
    "chiaroscuro_3d":     "Chiaroscuro 3d",
    "chiaroscuro_anime":  "Chiaroscuro Anime",
    "black_ink_anime":    "Black Ink Anime",
    "live_soft_light":    "Live Soft Light",
    "live_clear":         "Live Clear",
    "claymation":         "Claymation",
    "2d_animation":       "2d Animation",
    "western_comic":      "Western Comic",
}


def slugify(name: str) -> str:
    return name.lower().replace(" ", "-").replace("'", "").replace('"', "")


def normalize_project_scopes(
    project_scopes: list[str] | tuple[str, ...] | None,
    project_scope: str = "film",
) -> list[str]:
    """Deduped, ordered scope list; the explicit multi list wins over the scalar."""
    raw = list(project_scopes) if project_scopes else [project_scope]
    return list(dict.fromkeys(str(item or "").strip().lower() for item in raw if str(item or "").strip()))


def copy_project_template(source: Path, destination: Path) -> None:
    """Copy the scaffold without letting ``shutil.copytree`` drop Win32 paths.

    ``copytree`` accepts an extended-length destination at its entry point, but
    Python's recursive implementation derives normal child paths internally.
    A real user id plus ULID can therefore fail halfway through a perfectly
    valid scaffold on Windows.  Keep display paths normal and apply the
    extended namespace at every individual filesystem boundary instead.
    """
    source_io = path_for_io(source)
    destination_io = path_for_io(destination)
    destination_io.mkdir(parents=True, exist_ok=False)
    with os.scandir(source_io) as entries:
        for entry in entries:
            source_child = source / entry.name
            destination_child = destination / entry.name
            if entry.is_dir(follow_symlinks=False):
                copy_project_template(source_child, destination_child)
            else:
                shutil.copy2(
                    os.fspath(path_for_io(source_child)),
                    os.fspath(path_for_io(destination_child)),
                    follow_symlinks=False,
                )


def create_project(
    project_id: str,
    project_name: str,
    seed_file: Path | None = None,
    creative_freedom: str = "balanced",
    beat_budget: int | str | None = None,
    frame_budget: int | str | None = None,
    project_scope: str = "film",
    project_scopes: list[str] | tuple[str, ...] | None = None,
    # None -> the scope's own default. A literal here would have to be one
    # medium, and it was live-action photography for every scope including
    # comic (see media_style.DEFAULT_MEDIA_STYLE_BY_SCOPE).
    media_style: str | None = None,
    pipeline_type: str = "story_upload",
) -> Path:
    project_dir = PROJECTS_DIR / project_id

    if project_dir.exists():
        print(f"ERROR: Project directory already exists: {project_dir}")
        sys.exit(1)

    if not TEMPLATE_DIR.exists():
        print(f"ERROR: Template directory not found: {TEMPLATE_DIR}")
        sys.exit(1)

    # Validate creative freedom
    if creative_freedom not in CREATIVE_FREEDOM_TIERS:
        print(
            f"ERROR: creative freedom must be one of {CREATIVE_FREEDOM_TIERS}, got '{creative_freedom}'"
        )
        sys.exit(1)

    scopes = normalize_project_scopes(project_scopes, project_scope)
    if not scopes:
        print(f"ERROR: at least one project scope from {PROJECT_SCOPES} is required")
        sys.exit(1)
    for scope in scopes:
        if scope not in PROJECT_SCOPES:
            print(f"ERROR: project scope must be one of {PROJECT_SCOPES}, got '{scope}'")
            sys.exit(1)
    raw_beat_budget = beat_budget
    if raw_beat_budget in (None, "", "auto"):
        normalized_beat_budget = None
    else:
        try:
            normalized_beat_budget = int(raw_beat_budget)
        except (TypeError, ValueError):
            print("ERROR: beat budget must be a positive integer or 'auto'")
            sys.exit(1)
        if normalized_beat_budget < 1:
            print("ERROR: beat budget must be a positive integer or 'auto'")
            sys.exit(1)

    # An explicit frame target is the exact creation authority. Beat-only
    # callers retain the historical six-frames-per-beat behavior.
    if frame_budget is not None:
        if frame_budget in ("", "auto"):
            normalized_budget = None
            normalized_beat_budget = None
        else:
            try:
                if isinstance(frame_budget, bool) or not isinstance(frame_budget, (int, str)):
                    raise ValueError("invalid frame budget type")
                normalized_budget = int(frame_budget)
            except (TypeError, ValueError):
                print("ERROR: frame budget must be a positive integer or 'auto'")
                sys.exit(1)
            if normalized_budget < 1:
                print("ERROR: frame budget must be a positive integer or 'auto'")
                sys.exit(1)
            normalized_beat_budget = (normalized_budget + 5) // 6
    else:
        # Internal v1 readers still consume frameBudget during the cutover.
        normalized_budget = None if normalized_beat_budget is None else normalized_beat_budget * 6

    # Resolved after the scopes are validated, so the primary scope picks it.
    if not media_style:
        media_style = default_media_style_for_scope(scopes[0])

    # Validate media style
    if media_style not in MEDIA_STYLE_PREFIX:
        print(f"ERROR: Media style must be one of {list(MEDIA_STYLE_PREFIX.keys())}, got '{media_style}'")
        sys.exit(1)

    # Copy template
    # A user/ULID scoped project directory can cross Win32's legacy MAX_PATH
    # during the initial template copy.  Scaffold creation must use the same
    # extended-length boundary handling as later project writes.
    copy_project_template(TEMPLATE_DIR, project_dir)
    save_production_state(project_dir, empty_state())

    # Fill manifest placeholders
    manifest_path = project_dir / "project_manifest.json"
    manifest_io_path = path_for_io(manifest_path)
    manifest = json.loads(manifest_io_path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc).isoformat()
    slug = slugify(project_name)

    manifest["projectId"] = f"sw_lg_{project_id}"
    manifest["projectName"] = project_name
    manifest["slug"] = slug
    manifest["phases"]["phase_0"]["completedAt"] = now
    manifest_io_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    # Resolve source files
    source_files = []
    if seed_file:
        source_files.append(f"source_files/{Path(seed_file).name}")

    # Write onboarding config with full detail
    freedom = creative_freedom_contract(creative_freedom)
    onboarding = {
        "projectName": project_name,
        "projectId": f"sw_lg_{project_id}",
        "creativeFreedom": creative_freedom,
        # projectScope mirrors the primary scope for pre-multi-scope readers.
        "projectScope": scopes[0],
        "projectScopes": scopes,
        "beatBudget": "auto" if normalized_beat_budget is None else normalized_beat_budget,
        "creativeFreedomPermission": freedom["permission"],
        "creativeFreedomFailureModes": freedom["failure_modes"],
        "dialoguePolicy": freedom["dialogue_policy"],
        "dialogueWorkflow": default_dialogue_workflow(),
        "frameBudget": "auto" if normalized_budget is None else normalized_budget,
        "framesPerBeat": 6,
        "mediaStyle": media_style,
        "mediaStylePrefix": MEDIA_STYLE_PREFIX[media_style],
        "pipeline": pipeline_type,
        "pipelineEngine": PIPELINE_ENGINE,
        # Morpheuswire.io stages 1/3: Story Atom is the default authoring engine.
        # Opt into the retained in-process ensemble with storyEngine=ensemble.
        "storyEngine": "storyatom",
        "aspectRatio": "16:9",
        "style": [],
        "genre": [],
        "mood": [],
        "extraDetails": "",
        "sourceFiles": source_files,
    }
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding_io_path = path_for_io(onboarding_path)
    onboarding_io_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")

    # Copy seed file if provided
    if seed_file:
        seed_path = Path(seed_file).resolve()
        if not seed_path.exists():
            print(f"WARNING: Seed file not found: {seed_path}")
        else:
            dest = project_dir / "source_files" / seed_path.name
            shutil.copy2(os.fspath(path_for_io(seed_path)), os.fspath(path_for_io(dest)))
            if seed_path.suffix.lower() in {".txt", ".md", ".markdown", ".fountain"}:
                try:
                    record = persist_normalized_source(
                        project_dir, dest, path_for_io(dest).read_text(encoding="utf-8")
                    )
                    onboarding["normalizedSources"] = [record]
                    onboarding_io_path.write_text(
                        json.dumps(onboarding, indent=2) + "\n", encoding="utf-8"
                    )
                except (OSError, UnicodeError, ValueError) as exc:
                    print(f"WARNING: Seed source normalization skipped: {exc}")
            print(f"  Seed file copied: {dest.name}")

    print(f"Project created: {project_dir}")
    print(f"  ID:         {project_id}")
    print(f"  Name:       {project_name}")
    print(f"  Slug:       {slug}")
    print(f"  Creative:   {creative_freedom} — {freedom['permission'][:60]}...")
    print(
        "  Beat Cap:   "
        + (
            "auto (uncapped, maximum-quality full coverage)"
            if normalized_budget is None
            else str(normalized_beat_budget)
        )
    )
    print(f"  Style:      {MEDIA_STYLE_DISPLAY.get(media_style, media_style)}")
    print(f"\nNext steps:")
    print(f"  1. Add your source material to {project_dir}/source_files/")
    print(
        "  2. Run the outline stage: python -m pipeline.storyatom "
        f"--project-dir \"{project_dir}\" --stage 1"
    )

    try:
        from persistence import get_assets_persistence

        persistence = get_assets_persistence()
        if persistence is not None:
            asyncio.run(persistence.sync_project_tree(project_dir))
    except Exception:  # noqa: bare-except-ok - optional CLI sync must not abort project creation
        print("  Supabase sync skipped; the local project was created successfully.")

    return project_dir


def main():
    parser = argparse.ArgumentParser(description="Create a new MorpheusWire pipeline project")
    parser.add_argument("--name", required=True, help="Human-readable project name")
    parser.add_argument("--id", required=True, help="Project directory ID (e.g., orchids_gambit_001)")
    parser.add_argument("--seed", default=None, help="Path to source/pitch file to copy into project")
    parser.add_argument("--creative-freedom", default="balanced",
                        choices=list(CREATIVE_FREEDOM_TIERS),
                        help="Creative freedom tier (strict, balanced, creative)")
    parser.add_argument(
        "--beat-budget",
        default="auto",
        help=(
            "Maximum beat count as a positive integer, or 'auto' for uncapped, "
            "highest-effort full-story coverage"
        ),
    )
    parser.add_argument(
        "--frame-budget",
        default=None,
        help="Exact maximum frame count as a positive integer, or 'auto'; overrides --beat-budget",
    )
    parser.add_argument("--project-scope", default="film", choices=list(PROJECT_SCOPES))
    parser.add_argument(
        "--scopes",
        nargs="+",
        default=None,
        choices=list(PROJECT_SCOPES),
        help="Active project scopes (multi-select); overrides --project-scope when given",
    )
    parser.add_argument("--media-style", default=None,
                        choices=list(MEDIA_STYLE_PREFIX.keys()),
                        help="Media style determines image generation prefix "
                             "(default: the scope's own — western_comic for a comic)")
    parser.add_argument("--pipeline-type", default="story_upload",
                        choices=["story_upload", "pitch_idea", "music_video"],
                        help="Pipeline entry type")
    args = parser.parse_args()

    create_project(
        project_id=args.id,
        project_name=args.name,
        seed_file=Path(args.seed) if args.seed else None,
        creative_freedom=args.creative_freedom,
        beat_budget=args.beat_budget,
        frame_budget=args.frame_budget,
        project_scope=args.project_scope,
        project_scopes=args.scopes,
        media_style=args.media_style,
        pipeline_type=args.pipeline_type,
    )


if __name__ == "__main__":
    main()
