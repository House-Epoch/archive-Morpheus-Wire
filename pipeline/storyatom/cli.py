"""Thin CLI for the story-atom execution spine.

Runs one wire stage against a project directory, translates the sandbox into
the strict graph-v5 checkpoint, and prints a JSON result::

    py -3 -m pipeline.storyatom --project-dir <dir> --stage 1
    py -3 -m pipeline.storyatom --project-dir <dir> --stage 3 --package-wiki
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pipeline.graph.v5.models import NarrativeGraphV5
from pipeline.project_runtime_config import (
    SUPPORTED_PROJECT_SCOPES,
    read_onboarding_config,
)
from pipeline.storyatom.adapter import (
    DEFAULT_TIMEOUT_SECONDS,
    StoryAtomEngine,
    StoryAtomError,
    StoryAtomStageError,
    SubprocessStoryAtomEngine,
    package_wiki,
    run_stage1,
    run_stage3,
    run_stage4,
    sandbox_root,
    storyatom_project_id,
)
from pipeline.storyatom.translate import (
    translate_stage1,
    translate_stage3,
    translate_stage4,
    write_graph,
    write_spatial_degraded_report,
)


_WIRE_SCOPES = SUPPORTED_PROJECT_SCOPES
_WIRE_FREEDOMS = {"strict", "balanced", "creative"}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pipeline.storyatom",
        description="Run the vendored story-atom stages against one wire project",
    )
    parser.add_argument("--project-dir", required=True, type=Path)
    parser.add_argument("--stage", required=True, type=int, choices=(1, 3, 4))
    parser.add_argument(
        "--engine",
        choices=("subprocess", "fixture"),
        default="subprocess",
        help="subprocess spawns the vendored CLI; fixture copies the deterministic sandbox",
    )
    parser.add_argument("--package-wiki", action="store_true")
    parser.add_argument(
        "--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS,
        help="subprocess timeout in seconds",
    )
    return parser.parse_args(argv)


def _build_engine(args: argparse.Namespace) -> StoryAtomEngine:
    if args.engine == "fixture":
        from pipeline.storyatom.testing import FixtureStoryAtomEngine

        return FixtureStoryAtomEngine()
    return SubprocessStoryAtomEngine(timeout_seconds=args.timeout)


def _load_existing_graph(project_dir: Path) -> NarrativeGraphV5 | None:
    graph_path = project_dir / "graph" / "narrative_graph.v5.json"
    if not graph_path.is_file():
        return None
    return NarrativeGraphV5.model_validate_json(graph_path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    project_dir = args.project_dir.resolve()
    engine = _build_engine(args)
    payload: dict[str, object] = {
        "ok": False,
        "stage": args.stage,
        "engine": args.engine,
        "projectDir": str(project_dir),
    }
    try:
        config = read_onboarding_config(project_dir)
        project_id = storyatom_project_id(project_dir, config)
        payload["projectId"] = project_id
        payload["sandboxDir"] = str(sandbox_root(project_dir) / project_id)

        if args.stage == 1:
            result = run_stage1(project_dir, engine)
        elif args.stage == 3:
            result = run_stage3(project_dir, engine)
        else:
            result = run_stage4(project_dir, engine)
        payload.update(
            {
                "returncode": result.returncode,
                "phases": list(result.phases),
                "stdoutTail": result.stdout_tail,
                "stderrTail": result.stderr_tail,
            }
        )
        if not result.ok:
            print(json.dumps(payload, indent=2))
            return 1

        sandbox_dir = result.sandbox_dir
        existing = _load_existing_graph(project_dir)
        if args.stage == 1:
            scope = str(config.get("projectScope") or "film")
            freedom = str(config.get("creativeFreedom") or "balanced")
            graph = translate_stage1(
                sandbox_dir,
                project_name=str(config.get("projectName") or project_dir.name),
                project_id=str(config.get("projectId") or project_dir.name),
                scope=scope if scope in _WIRE_SCOPES else "film",
                creative_freedom=freedom if freedom in _WIRE_FREEDOMS else "balanced",
                media_style=str(config.get("mediaStyle") or ""),
                media_style_prefix=str(config.get("mediaStylePrefix") or ""),
                existing_graph=existing,
            )
        elif args.stage == 3:
            if existing is None:
                raise StoryAtomStageError(
                    "stage 3 translation requires the stage-1 graph checkpoint at "
                    f"{project_dir / 'graph' / 'narrative_graph.v5.json'}"
                )
            graph = translate_stage3(sandbox_dir, existing)
        else:
            if existing is None:
                raise StoryAtomStageError(
                    "stage 4 translation requires the stage-3 graph checkpoint at "
                    f"{project_dir / 'graph' / 'narrative_graph.v5.json'}"
                )
            graph = translate_stage4(sandbox_dir, existing)
        graph_path = write_graph(project_dir, graph)
        payload["graphPath"] = str(graph_path)
        payload["contentHash"] = graph.content_hash
        if args.stage in {3, 4}:
            payload["spatialDegradedReport"] = str(
                write_spatial_degraded_report(
                    project_dir,
                    graph,
                    failed_at=f"storyatom_stage{args.stage}",
                )
            )

        if args.package_wiki:
            wiki_result = package_wiki(project_dir, engine)
            payload["wikiPdf"] = str(wiki_result.wiki_pdf) if wiki_result.wiki_pdf else ""
            if not wiki_result.ok:
                payload["error"] = "story-atom package failed"
                print(json.dumps(payload, indent=2))
                return 1
        payload["ok"] = True
        print(json.dumps(payload, indent=2))
        return 0
    except StoryAtomError as exc:
        payload["error"] = str(exc)
        print(json.dumps(payload, indent=2), file=sys.stderr)
        return 2


__all__ = ["main", "parse_args"]
