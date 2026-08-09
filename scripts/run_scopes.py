"""One source, four media, one shared spine — and an invoice per scope.

This is the harness for the question the pipeline exists to answer: what does the
same story cost, and produce, as a feature, a short, a comic and a trailer?

It runs the way the architecture is shaped rather than the way a script would
naturally be written. Waves 1, 2 and 2.5 are **scope-independent** — one register,
one cast, one set of places, one dialogue extract serve every medium — so they run
ONCE. Scope first reaches `chrono_agent` at wave 3 as an event grain, and
everything downstream of it branches, so waves 3 through 8 run per scope against
the same stored nodes. Running four separate projects would pay for the shared
half four times and, worse, would produce four different casts to compare four
cuts across.

Artifacts go wherever `--sandbox-root` points, via `STORYATOM_SANDBOX_ROOT`, which
moves the entire sandbox — the store, every call's prompt and response, the graph,
the document map, the wiki PDF and the report.

    python scripts/run_scopes.py --source "path/to/episode.docx" \
        --sandbox-root "C:/Users/me/Downloads/story-atom-runs" --name ep1

Add --dry-run to see the plan and the cost of nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Waves 1-2.5 serve every medium. Scope reaches chrono at 3 and branches from there.
SHARED_WAVES = ("1", "2", "2.5")
SCOPED_WAVES = ("3", "3.2", "3.5", "4", "5", "6", "7", "8")
DEFAULT_SCOPES = ("feature-length", "short-film", "comic", "trailer")


def run(args: list[str], env: dict[str, str], *, echo: bool = True) -> int:
    if echo:
        print(f"\n$ {' '.join(args)}", flush=True)
    started = time.time()
    proc = subprocess.run(args, env=env, cwd=str(ROOT))
    if echo:
        print(f"  [{time.time() - started:.0f}s, exit {proc.returncode}]", flush=True)
    return proc.returncode


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--sandbox-root", required=True, type=Path)
    p.add_argument("--name", default="run")
    p.add_argument("--freedom", default="balanced",
                   choices=("strict", "balanced", "creative"))
    p.add_argument("--scopes", nargs="+", default=list(DEFAULT_SCOPES))
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    if not a.source.exists():
        print(f"no such source: {a.source}", file=sys.stderr)
        return 1

    a.sandbox_root.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["STORYATOM_SANDBOX_ROOT"] = str(a.sandbox_root)
    py = [sys.executable, "-m", "storyatom"]

    print(f"source   {a.source}")
    print(f"artifacts{'':1} {a.sandbox_root}")
    print(f"freedom  {a.freedom}")
    print(f"scopes   {', '.join(a.scopes)}")
    print(f"plan     waves {' '.join(SHARED_WAVES)} once, then "
          f"{' '.join(SCOPED_WAVES)} per scope")
    if a.dry_run:
        print("\n(dry run — nothing called, nothing spent)")
        return 0

    # ---- wave 0 ---------------------------------------------------------
    out = subprocess.run(py + ["intake", str(a.source), "--name", a.name],
                         env=env, cwd=str(ROOT), capture_output=True, text=True)
    sys.stdout.write(out.stdout)
    if out.returncode != 0:
        sys.stderr.write(out.stderr)
        return out.returncode
    project = ""
    for line in out.stdout.splitlines():
        if line.lower().startswith("project:"):
            project = line.split(":", 1)[1].strip()
    if not project:
        print("could not read the project id back from intake", file=sys.stderr)
        return 1

    # ---- the shared spine, once ----------------------------------------
    print(f"\n{'=' * 62}\nSHARED SPINE — one pass for every medium\n{'=' * 62}")
    rc = run(py + ["run", "--project", project, "--waves", *SHARED_WAVES,
                   "--freedom", a.freedom, "--gate", "none"], env)
    if rc != 0:
        print("the shared spine failed; the scoped tails would build on nothing.",
              file=sys.stderr)
        return rc

    # ---- one tail per scope --------------------------------------------
    failed: list[str] = []
    for scope in a.scopes:
        print(f"\n{'=' * 62}\nSCOPE — {scope}\n{'=' * 62}")
        rc = run(py + ["run", "--project", project, "--waves", *SCOPED_WAVES,
                       "--freedom", a.freedom, "--scope", scope, "--gate", "none"], env)
        if rc != 0:
            failed.append(scope)
            print(f"  {scope} did not finish; continuing with the rest.")
            continue
        # Wave 8, for this medium only. One project holds every branch over the
        # same shared nodes, so an unscoped package would render four cuts into
        # one document — right for reading the whole graph, wrong as a
        # deliverable for any single medium.
        run(py + ["package", "--project", project, "--scope", scope], env)

    # ---- what it cost ---------------------------------------------------
    print(f"\n{'=' * 62}\nINVOICE\n{'=' * 62}")
    run(py + ["usage", "--project", project, "--by-wave"], env)

    sandbox = a.sandbox_root / project
    print(f"\nartifacts  {sandbox}")
    for rel in ("store.db", "graph/project_graph.json", "wiki/project_wiki.pdf",
                "REPORT.md", "map"):
        path = sandbox / rel
        mark = "ok " if path.exists() else "-- "
        print(f"  {mark}{rel}")

    if failed:
        print(f"\nscopes that did not finish: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
