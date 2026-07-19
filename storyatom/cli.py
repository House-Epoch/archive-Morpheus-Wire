"""CLI: intake, run, package, serve."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from storyatom.config import load_config
from storyatom.ingest.multi import ingest_files
from storyatom.pipeline import PipelineOrchestrator
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxError, SandboxProject


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(prog="storyatom", description="Story Atom agent pipeline sandbox")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_intake = sub.add_parser("intake", help="Create project and ingest multi-format sources")
    p_intake.add_argument("files", nargs="+", type=Path, help="Source files")
    p_intake.add_argument("--name", required=True, help="Project display name")
    p_intake.add_argument("--freedom", default=None, choices=["strict", "balanced", "creative"])
    p_intake.add_argument("--scope", default=None, choices=["full-feature", "feature-length", "short-film", "comic", "trailer"])
    p_intake.add_argument("--project-id", default=None)

    p_run = sub.add_parser("run", help="Run pipeline on an existing or new project")
    p_run.add_argument("files", nargs="*", type=Path, help="Optional files (intake+run)")
    p_run.add_argument("--name", default=None)
    p_run.add_argument("--project", "--project-id", dest="project_id", default=None)
    p_run.add_argument("--freedom", default=None, choices=["strict", "balanced", "creative"])
    p_run.add_argument("--scope", default=None, choices=["full-feature", "feature-length", "short-film", "comic", "trailer"])
    phase_group = p_run.add_mutually_exclusive_group()
    phase_group.add_argument(
        "--from-phase",
        default=None,
        choices=["world", "story", "enrich", "scenes", "beats", "frames", "package"],
        help="Resume from this phase through package",
    )
    phase_group.add_argument(
        "--phases",
        nargs="+",
        choices=["world", "story", "enrich", "scenes", "beats", "frames", "package"],
        help="Ordered full/partial phase plan; dependencies must already exist when omitted",
    )

    p_pkg = sub.add_parser("package", help="Coalesce graph + wiki PDF only (no LLM)")
    p_pkg.add_argument("--project", "--project-id", dest="project_id", required=True)

    p_status = sub.add_parser("status", help="Print project status")
    p_status.add_argument("--project", "--project-id", dest="project_id", required=True)

    p_usage = sub.add_parser("usage", help="Print / recompute token usage and USD cost")
    p_usage.add_argument("--project", "--project-id", dest="project_id", required=True)
    p_usage.add_argument(
        "--recompute",
        action="store_true",
        help="Rebuild cost totals from stored provider token counts",
    )

    p_serve = sub.add_parser("serve", help="Start web intake service")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)

    args = parser.parse_args(argv)
    cfg = load_config()

    if args.cmd == "intake":
        return cmd_intake(cfg, args)
    if args.cmd == "run":
        return cmd_run(cfg, args)
    if args.cmd == "package":
        return cmd_package(cfg, args)
    if args.cmd == "status":
        return cmd_status(cfg, args)
    if args.cmd == "usage":
        return cmd_usage(cfg, args)
    if args.cmd == "serve":
        return cmd_serve(cfg, args)
    return 1


def cmd_intake(cfg, args) -> int:
    freedom = args.freedom or cfg.creative_freedom
    scope = args.scope or cfg.scope
    project = SandboxProject.create(
        cfg.sandbox_root,
        args.name,
        creative_freedom=freedom,
        scope=scope,
        project_id=args.project_id,
    )
    ingest_files(project, list(args.files), max_bytes=cfg.max_upload_bytes)
    print(f"Project: {project.project_id}")
    print(f"Sandbox: {project.root}")
    return 0


def cmd_run(cfg, args) -> int:
    freedom = args.freedom or cfg.creative_freedom
    scope = args.scope or cfg.scope
    if args.project_id and not args.files:
        project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    elif args.files:
        name = args.name or Path(args.files[0]).stem
        project = SandboxProject.create(
            cfg.sandbox_root,
            name,
            creative_freedom=freedom,
            scope=scope,
            project_id=args.project_id,
        )
        ingest_files(project, list(args.files), max_bytes=cfg.max_upload_bytes)
    else:
        print("Provide files and/or --project", file=sys.stderr)
        return 2

    if args.from_phase:
        start = PipelineOrchestrator.PHASE_ORDER.index(args.from_phase)
        selected_phases = list(PipelineOrchestrator.PHASE_ORDER[start:])
    else:
        selected_phases = PipelineOrchestrator.normalize_phase_plan(args.phases)
    xai_phases = {"world", "story", "scenes", "beats"}
    deepseek_phases = {"enrich", "frames"}
    if xai_phases.intersection(selected_phases) and not cfg.xai_api_key:
        print("XAI_API_KEY is not set in .env", file=sys.stderr)
        return 2
    if deepseek_phases.intersection(selected_phases) and not (cfg.deepseek_api or cfg.xai_api_key):
        print("DEEPSEEK_API or fallback XAI_API_KEY is required for enrich/frames", file=sys.stderr)
        return 2

    orch = PipelineOrchestrator(cfg, project)
    asyncio.run(orch.run(from_phase=args.from_phase, phases=args.phases))
    print(f"Completed: {project.project_id}")
    print(f"Graph: {project.resolve(P.PROJECT_GRAPH)}")
    print(f"Story atom: {project.resolve(P.STORY_ATOM)}")
    print(f"Wiki:  {project.resolve(P.PROJECT_WIKI_PDF)}")
    return 0


def cmd_package(cfg, args) -> int:
    try:
        project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    except SandboxError as e:
        print(e, file=sys.stderr)
        return 1
    orch = PipelineOrchestrator(cfg, project)
    orch.package()
    project.update_status(status="completed", phase="package", progress_pct=100)
    print(f"Packaged: {project.project_id}")
    print(f"Graph: {project.resolve(P.PROJECT_GRAPH)}")
    print(f"Story atom: {project.resolve(P.STORY_ATOM)}")
    print(f"Wiki:  {project.resolve(P.PROJECT_WIKI_PDF)}")
    return 0


def cmd_status(cfg, args) -> int:
    try:
        project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    except SandboxError as e:
        print(e, file=sys.stderr)
        return 1
    import json

    print(json.dumps(project.read_json("status.json"), indent=2))
    return 0


def cmd_usage(cfg, args) -> int:
    import json

    try:
        project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    except SandboxError as e:
        print(e, file=sys.stderr)
        return 1
    if args.recompute or not project.exists("usage.json"):
        report = project.recompute_usage()
    else:
        report = project.read_json("usage.json")
        # ensure v3 billing surface fields present
        if report.get("format") not in ("storyatom.usage/v3", "storyatom.usage/v2"):
            report = project.recompute_usage()

    totals = report.get("totals") or {}
    print(
        f"Project {project.project_id}: "
        f"{totals.get('total_tokens', 0)} tokens · "
        f"${totals.get('total_cost_usd', 0):.6f} {totals.get('currency', 'USD')} · "
        f"{totals.get('calls', 0)} calls"
    )
    for name, b in (report.get("by_provider") or {}).items():
        print(
            f"  {name}: in={b.get('input_tokens', 0)} out={b.get('output_tokens', 0)} "
            f"cost=${b.get('total_cost_usd', 0):.6f}"
        )
    print(json.dumps(report, indent=2))
    return 0


def cmd_serve(cfg, args) -> int:
    import uvicorn
    from storyatom.serve import create_app

    host = args.host or cfg.host
    port = args.port or cfg.port
    app = create_app(cfg)
    uvicorn.run(app, host=host, port=port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
