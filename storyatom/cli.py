"""CLI: intake, run, package, serve."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import json
import tempfile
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
    p_intake.add_argument("files", nargs="*", type=Path, help="Source files")
    p_intake.add_argument("--name", required=True, help="Project display name")
    p_intake.add_argument("--freedom", default=None, choices=["strict", "balanced", "creative"])
    p_intake.add_argument("--scope", "--deliverable", dest="scope", default=None, choices=["feature_film", "short_film", "cinematic_sequence", "episode", "comic_issue", "short_story", "trailer", "full-feature", "feature-length", "short-film", "comic"])
    p_intake.add_argument("--project-mode", default="extraction", choices=["extraction", "adaptation", "original_authoring"])
    p_intake.add_argument("--target-length", type=float, default=None)
    p_intake.add_argument("--target-unit", default=None, choices=["seconds", "minutes", "pages", "words"])
    p_intake.add_argument("--density", default="standard", choices=["sparse", "standard", "dense", "custom"])
    p_intake.add_argument("--advanced-json", default=None, help="Creative overrides, anchors, locks, and advanced scope as JSON")
    p_intake.add_argument("--original-brief", default=None, help="Brief/outline for original_authoring mode")
    p_intake.add_argument("--project-id", default=None)

    p_run = sub.add_parser("run", help="Run pipeline on an existing or new project")
    p_run.add_argument("files", nargs="*", type=Path, help="Optional files (intake+run)")
    p_run.add_argument("--name", default=None)
    p_run.add_argument("--project", "--project-id", dest="project_id", default=None)
    p_run.add_argument("--freedom", default=None, choices=["strict", "balanced", "creative"])
    p_run.add_argument("--scope", "--deliverable", dest="scope", default=None, choices=["feature_film", "short_film", "cinematic_sequence", "episode", "comic_issue", "short_story", "trailer", "full-feature", "feature-length", "short-film", "comic"])
    p_run.add_argument("--project-mode", default="extraction", choices=["extraction", "adaptation", "original_authoring"])
    p_run.add_argument("--target-length", type=float, default=None)
    p_run.add_argument("--target-unit", default=None, choices=["seconds", "minutes", "pages", "words"])
    p_run.add_argument("--density", default="standard", choices=["sparse", "standard", "dense", "custom"])
    p_run.add_argument("--advanced-json", default=None)
    p_run.add_argument("--original-brief", default=None)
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
    p_usage.add_argument(
        "--json",
        action="store_true",
        help="Also print full usage.json report after the human summary",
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
    # Retries / re-queues pass a stable --project-id. create() hard-fails if
    # that sandbox already exists; open + re-ingest instead so wire worker
    # restarts don't die on SandboxError: Project already exists.
    existing = None
    if args.project_id:
        candidate = (cfg.sandbox_root.resolve() / str(args.project_id)).resolve()
        if candidate.is_dir():
            existing = SandboxProject.open(cfg.sandbox_root, args.project_id)
    if existing is not None:
        project = existing
    else:
        target = _target_length(args)
        project = SandboxProject.create(
            cfg.sandbox_root,
            args.name,
            creative_freedom=freedom,
            scope=scope,
            project_id=args.project_id,
            project_mode=args.project_mode,
            target_length=target,
            density=args.density,
            advanced=_advanced(args),
        )
    _ingest_inputs(project, args, cfg)
    if args.original_brief:
        project.update_status(original_brief=args.original_brief)
    print(f"Project: {project.project_id}")
    print(f"Sandbox: {project.root}")
    print("Compiled contract:")
    print(json.dumps(project.read_json(P.STATUS)["compiled_contract_summary"], indent=2))
    return 0


def cmd_run(cfg, args) -> int:
    freedom = args.freedom or cfg.creative_freedom
    scope = args.scope or cfg.scope
    if args.project_id and not args.files:
        project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    elif args.files or args.original_brief:
        name = args.name or (Path(args.files[0]).stem if args.files else "original-story")
        target = _target_length(args)
        project = SandboxProject.create(
            cfg.sandbox_root,
            name,
            creative_freedom=freedom,
            scope=scope,
            project_id=args.project_id,
            project_mode=args.project_mode,
            target_length=target,
            density=args.density,
            advanced=_advanced(args),
        )
        _ingest_inputs(project, args, cfg)
        if args.original_brief:
            project.update_status(original_brief=args.original_brief)
    else:
        print("Provide files and/or --project", file=sys.stderr)
        return 2

    print("Compiled contract:")
    print(json.dumps(project.read_json(P.STATUS)["compiled_contract_summary"], indent=2))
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


def _target_length(args) -> dict[str, object] | None:
    value = getattr(args, "target_length", None)
    unit = getattr(args, "target_unit", None)
    if (value is None) != (unit is None):
        raise ValueError("--target-length and --target-unit must be supplied together")
    return {"value": value, "unit": unit} if value is not None else None


def _advanced(args) -> dict[str, object] | None:
    raw = getattr(args, "advanced_json", None)
    if not raw:
        return None
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("--advanced-json must decode to an object")
    return value


def _ingest_inputs(project, args, cfg) -> None:
    paths = list(args.files)
    if not paths and not getattr(args, "original_brief", None):
        raise ValueError("Source files are required unless --original-brief is supplied")
    if paths:
        ingest_files(project, paths, max_bytes=cfg.max_upload_bytes)
        return
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "original_brief.md"
        path.write_text(args.original_brief, encoding="utf-8")
        ingest_files(project, [path], max_bytes=cfg.max_upload_bytes)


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

    from storyatom.usage.calculator import format_usage_summary

    try:
        project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    except SandboxError as e:
        print(e, file=sys.stderr)
        return 1
    if args.recompute or not project.exists("usage.json"):
        report = project.recompute_usage()
    else:
        report = project.read_json("usage.json")
        # ensure invoice-capable report (v4) or rebuild
        if report.get("format") not in (
            "storyatom.usage/v4",
            "storyatom.usage/v3",
            "storyatom.usage/v2",
        ):
            report = project.recompute_usage()
        elif "invoice" not in report or report.get("format") != "storyatom.usage/v4":
            # Older usage.json without invoice lines — rebuild from stored calls
            report = project.recompute_usage()

    totals = report.get("totals") or {}
    inv = report.get("invoice") or {}
    cur = totals.get("currency", "USD")
    grand = float(inv.get("grand_total_usd") or totals.get("total_cost_usd") or 0)
    print(f"Project {project.project_id}")
    print(
        f"INVOICE TOTAL  ${grand:.6f} {cur}  ·  "
        f"{int(totals.get('total_tokens') or 0):,} tokens  ·  "
        f"{int(totals.get('calls') or 0)} calls  ·  "
        f"{int(inv.get('line_count') or 0)} line items"
    )
    print(
        f"             input  {int(totals.get('input_tokens') or 0):,} tok "
        f"(${float(totals.get('input_cost_usd') or 0):.6f})  ·  "
        f"output {int(totals.get('output_tokens') or 0):,} tok "
        f"(${float(totals.get('output_cost_usd') or 0):.6f})"
    )
    print()
    print("Invoice items (SKU totals)")
    print(
        f"  {'SKU':<48} {'QTY':>12} {'UNIT':>12} {'AMOUNT_$':>12}"
    )
    sku_rows = inv.get("sku_totals") or list((inv.get("by_sku") or {}).values())
    if not sku_rows:
        print("  (none)")
    else:
        for r in sku_rows:
            unit = str(r.get("unit") or "tokens")
            qty = r.get("quantity") or 0
            qty_s = f"{int(qty):,}" if unit == "tokens" else f"{qty:g}"
            print(
                f"  {str(r.get('sku') or '')[:48]:<48} {qty_s:>12} {unit:>12} "
                f"{float(r.get('amount_usd') or 0):>12.6f}"
            )
        print(f"  {'':<48} {'':>12} {'TOTAL':>12} {grand:>12.6f}")
    print()
    print("By model")
    print(
        f"  {'MODEL':<28} {'CALLS':>5} {'IN_TOK':>10} {'IN_$':>10} "
        f"{'OUT_TOK':>10} {'OUT_$':>10} {'TOTAL_$':>10}"
    )
    for name, b in (report.get("by_model") or {}).items():
        print(
            f"  {name:<28} {int(b.get('calls') or 0):>5} "
            f"{int(b.get('input_tokens') or 0):>10,} "
            f"{float(b.get('input_cost_usd') or 0):>10.6f} "
            f"{int(b.get('output_tokens') or 0):>10,} "
            f"{float(b.get('output_cost_usd') or 0):>10.6f} "
            f"{float(b.get('total_cost_usd') or 0):>10.6f}"
        )
    if not (report.get("by_model") or {}):
        print("  (none)")
    print()
    print("By provider")
    for name, b in (report.get("by_provider") or {}).items():
        print(
            f"  {name:<28} {int(b.get('calls') or 0):>5} "
            f"{int(b.get('input_tokens') or 0):>10,} "
            f"{float(b.get('input_cost_usd') or 0):>10.6f} "
            f"{int(b.get('output_tokens') or 0):>10,} "
            f"{float(b.get('output_cost_usd') or 0):>10.6f} "
            f"{float(b.get('total_cost_usd') or 0):>10.6f}"
        )
    print()
    # Markdown-style summary (REPORT parity)
    print("\n".join(format_usage_summary(report)))
    if getattr(args, "json", False):
        print()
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
