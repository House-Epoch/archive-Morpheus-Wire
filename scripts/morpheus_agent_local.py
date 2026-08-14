#!/usr/bin/env python3
"""Localhost Morpheus product-assistant loop — no Railway, no Studio required.

List sockets, see which plates are missing, plan a single-state regen,
or chat against the same agent Studio uses. Point this at a Morpheus
project dir or a Story Atom sandbox.

Examples (from the MW worktree):

    python scripts/morpheus_agent_local.py sockets --project tests/fixtures/storyatom_sandbox/orchid_florist_v15
    python scripts/morpheus_agent_local.py missing --project tests/fixtures/storyatom_sandbox/orchid_florist_v15
    python scripts/morpheus_agent_local.py plan --project ... --state state_mei_bridal_flowering
    python scripts/morpheus_agent_local.py regen --project ... --state state_mei_bridal_flowering
    python scripts/morpheus_agent_local.py regen --project ... --state state_mei_bridal_flowering --live
    python scripts/morpheus_agent_local.py tools --project ...
    python scripts/morpheus_agent_local.py chat --project ... --message "what's still missing?"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

SKILLS_DIR = APP_DIR / "pipeline" / "agent" / "skills"
PRODUCT_READ_TOOLS = (
    "inventory_media",
    "list_missing_media",
    "locate_change",
    "plan_media_edit",
    "preview_contact_tree",
    "plan_lineage_edit",
    "audit_project",
)
PRODUCT_WRITE_TOOLS = (
    "update_graph_node",
    "update_entity_reference_and_propagate",
    "apply_lineage_edit",
    "edit_frame",
    "run_mass_edit",
    "regenerate_frame",
)


def _print_table(rows: list[dict]) -> None:
    if not rows:
        print("(none)")
        return
    print(f"{'item':<48} {'kind':<10} {'media':<5} path")
    for row in rows:
        flag = "yes" if row.get("present") else "NO"
        print(f"{row['item']:<48} {row['kind']:<10} {flag:<5} {row.get('media') or '-'}")


def _xai_key() -> str:
    return (
        os.getenv("XAI_API_KEY")
        or os.getenv("MORPHEUSWIRE_XAI_API_KEY")
        or ""
    ).strip()


def _run_chat(project: Path, message: str | None) -> int:
    from pipeline.llm.morpheus_agent import MorpheusAgent

    key = _xai_key()
    if not key:
        print("XAI_API_KEY is not set — chat needs grok. Use sockets/missing/plan without a key.", file=sys.stderr)
        return 2
    agent = MorpheusAgent(
        api_key=key,
        project_root=project,
        repo_root=APP_DIR,
        skills_dir=SKILLS_DIR,
    )
    system_prompt = (
        "Mode: local product-delivery chat. No Studio, no Railway. "
        "Deliver and tailor THIS project. Read freely. Confirm before any mutation. "
        "Quote spend before you spend."
    )
    history: list[dict] = []

    def _turn(text: str) -> None:
        result = agent.run(
            text,
            system_prompt=system_prompt,
            mode="suggest",
            cache_key=f"{project.name}-local-chat",
            conversation_history=history,
        )
        print(result.text or "(empty)")
        if result.approval_plan:
            print("\n--- plan ---")
            print(json.dumps(result.approval_plan, indent=2, ensure_ascii=False))
        history.append({"role": "user", "content": text})
        history.append({"role": "assistant", "content": result.text or ""})

    if message:
        _turn(message)
        return 0
    print(f"Morpheus local chat · {project}")
    print("Type a request. /quit to leave. Confirm plans with 'yes' before any spend.")
    while True:
        try:
            line = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line.lower() in {"/quit", "/exit", "quit", "exit"}:
            return 0
        _turn(line)
    return 0


def _print_tools(project: Path) -> int:
    from pipeline.llm.project_tools import build_project_tools

    names = {str(tool.get("name") or "") for tool in build_project_tools(allow_mutations=True)}
    print(f"project: {project}")
    print("product reads:")
    for name in PRODUCT_READ_TOOLS:
        print(f"  {'ok' if name in names else 'MISSING':<8} {name}")
    print("product writes:")
    for name in PRODUCT_WRITE_TOOLS:
        print(f"  {'ok' if name in names else 'MISSING':<8} {name}")
    missing = [name for name in (*PRODUCT_READ_TOOLS, *PRODUCT_WRITE_TOOLS) if name not in names]
    return 0 if not missing else 2


def main(argv: list[str] | None = None) -> int:
    from pipeline.llm.agent_local import (
        contact_tree,
        inventory,
        locate_change,
        missing,
        open_project,
        plan_lineage,
        plan_state,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path, help="MW project dir or SA sandbox")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("sockets", help="Every reference socket and whether its plate exists")
    sub.add_parser("missing", help="Sockets with no media — the backward-fill list")
    plan = sub.add_parser("plan", help="What editing one state would touch")
    plan.add_argument("--state", required=True, help="state_ cid, e.g. state_mei_bridal_flowering")
    regen = sub.add_parser("regen", help="Regenerate one state plate (dry-run unless --live)")
    regen.add_argument("--state", required=True, help="state_ cid")
    regen.add_argument(
        "--live",
        action="store_true",
        help="Actually call the renderer (spends). Default is a plan only.",
    )
    locate = sub.add_parser("locate", help="Walk the graph: where does this change actually live?")
    locate.add_argument("--query", required=True, help="User words, e.g. Wren should be wearing a longer coat")
    locate.add_argument("--entity", default="", help="Optional cast_ id")
    tree = sub.add_parser("tree", help="Contact tree: what this entity touches downstream")
    tree.add_argument("--entity", required=True, help="cast_ / loc_ / state_ cid")
    lineage = sub.add_parser("lineage", help="Plan a change/replace/remove down the contact tree")
    lineage.add_argument("--entity", required=True)
    lineage.add_argument("--action", required=True, choices=("change", "replace", "remove"))
    lineage.add_argument("--replacement", default="", help="cast_ id when action=replace")
    sub.add_parser("tools", help="Confirm the product-assistant tools are bound")
    chat = sub.add_parser("chat", help="Talk to the same Morpheus agent Studio uses")
    chat.add_argument("--message", help="One-shot request. Omit for an interactive loop.")

    args = parser.parse_args(argv)
    if args.cmd == "tools":
        return _print_tools(args.project)
    if args.cmd == "chat":
        return _run_chat(args.project, args.message)

    sa = open_project(args.project)
    if not sa.ready and not (sa.graph.get("nodes") or []):
        print(f"no Story Atom graph under {args.project}", file=sys.stderr)
        return 2

    if args.cmd == "sockets":
        rows = inventory(sa)
        _print_table(rows)
        present = sum(1 for row in rows if row["present"])
        print(f"\n{present}/{len(rows)} plates on disk")
        return 0
    if args.cmd == "missing":
        rows = missing(sa)
        _print_table(rows)
        print(f"\n{len(rows)} holes")
        return 0 if not rows else 1
    if args.cmd == "locate":
        report = locate_change(sa, args.query, entity_id=args.entity)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report.get("ok") else 2
    if args.cmd == "tree":
        report = contact_tree(sa, args.entity)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report.get("ok") else 2
    if args.cmd == "lineage":
        report = plan_lineage(
            sa, args.entity, action=args.action, replacement_id=args.replacement
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report.get("ok") else 2
    if args.cmd == "plan":
        report = plan_state(sa, args.state)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report.get("ok") else 2
    if args.cmd == "regen":
        report = plan_state(sa, args.state)
        if not report.get("ok"):
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 2
        if not args.live:
            report["live"] = False
            print(json.dumps(report, indent=2, ensure_ascii=False))
            print("\n(dry-run) pass --live to spend and generate the plate", file=sys.stderr)
            return 0
        from pipeline.agent.render_v5 import render_cast_state

        live = render_cast_state(Path(args.project), args.state, force=True)
        print(json.dumps({"plan": report, "render": live}, indent=2, ensure_ascii=False))
        return 0 if live.get("ok") else 3
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
