#!/usr/bin/env python3
"""Localhost Morpheus-agent loop — no Railway, no Studio required.

List sockets, see which plates are missing, and plan a single-state regen
before spending. Point this at a Morpheus project dir or a Story Atom sandbox.

Examples (from the MW worktree):

    python scripts/morpheus_agent_local.py sockets --project tests/fixtures/storyatom_sandbox/orchid_florist_v15
    python scripts/morpheus_agent_local.py missing --project tests/fixtures/storyatom_sandbox/orchid_florist_v15
    python scripts/morpheus_agent_local.py plan --project ... --state state_mei_bridal_flowering
    python scripts/morpheus_agent_local.py regen --project ... --state state_mei_bridal_flowering
    python scripts/morpheus_agent_local.py regen --project ... --state state_mei_bridal_flowering --live
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


def _print_table(rows: list[dict]) -> None:
    if not rows:
        print("(none)")
        return
    print(f"{'item':<48} {'kind':<10} {'media':<5} path")
    for row in rows:
        flag = "yes" if row.get("present") else "NO"
        print(f"{row['item']:<48} {row['kind']:<10} {flag:<5} {row.get('media') or '-'}")


def main(argv: list[str] | None = None) -> int:
    from pipeline.llm.agent_local import inventory, missing, open_project, plan_state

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

    args = parser.parse_args(argv)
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
