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
the document map, the wiki PDF and the report. Each medium's call artifacts land
under `agents/wave_<w>/<agent>/<scope>/`, and this script **checks** that they
did: it takes a census of `agents/` between scope tails and ends the run by saying
whether any path was written by two media. That check is the point of the whole
arrangement — four media once shared one set of files and nothing said so, and a
silent overwrite is only ever found by looking for it.

    python scripts/run_scopes.py --source "path/to/episode.docx" \
        --sandbox-root "C:/Users/me/Downloads/story-atom-runs" --name ep1

Add --dry-run to see the plan and the cost of nothing.

**This script is the argument for the frame budget belonging to the RUN.** One
intake, one shared spine, four scoped tails — and a feature and a trailer of the
same story do not want the same number of pictures. So `--frame-budget` here
takes either one number for every medium or `scope=N` pairs, and each scoped tail
is invoked with its own: `--frame-budget feature-length=800 comic=150 trailer=40`.
A budget that belonged to the project could only ever be one of those four, and
the other three would be cut at a size nobody chose.
"""

from __future__ import annotations

import argparse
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


def frame_budgets(values: list[str] | None, scopes: list[str]) -> dict[str, int]:
    """`--frame-budget` as `{scope: budget}`. Empty where none was given.

    Two forms, because two things get asked for. A bare number is one budget for
    every medium — the right answer when the question is "what does this story
    cost at 400 frames in four forms". `scope=N` is a budget per medium, which is
    the answer once somebody has looked at the four and decided a trailer is
    forty shots and a feature is eight hundred frames. Both may appear together
    and the bare number is then the default for the media nobody named.

    A pair naming a scope this run is not cutting raises, and a value that is not
    a whole number raises. Neither is repaired: a budget silently dropped is a
    tail cut at a size nobody chose, and it is indistinguishable afterwards from
    one nobody budgeted.
    """
    if not values:
        return {}
    default: int | None = None
    named: dict[str, int] = {}
    for raw in values:
        text = str(raw).strip()
        if "=" in text:
            scope, _, number = text.partition("=")
            scope = scope.strip()
            if scope not in scopes:
                raise ValueError(
                    f"--frame-budget names {scope!r} and this run cuts "
                    f"{', '.join(scopes)}. Nothing here guesses which you meant."
                )
            named[scope] = _whole(number, text)
            continue
        default = _whole(text, text)
    return {scope: named.get(scope, default) for scope in scopes if
            named.get(scope, default) is not None}


def _whole(text: str, shown: str) -> int:
    try:
        value = int(text.strip())
    except ValueError as exc:
        raise ValueError(
            f"--frame-budget {shown!r} is not a whole number of frames"
        ) from exc
    if value < 0:
        raise ValueError(f"--frame-budget {shown!r} is negative; use 0 for no budget")
    return value


def run(args: list[str], env: dict[str, str], *, echo: bool = True) -> int:
    if echo:
        print(f"\n$ {' '.join(args)}", flush=True)
    started = time.time()
    proc = subprocess.run(args, env=env, cwd=str(ROOT))
    if echo:
        print(f"  [{time.time() - started:.0f}s, exit {proc.returncode}]", flush=True)
    return proc.returncode


# --------------------------------------------------------------------------- #
# The overwrite check
# --------------------------------------------------------------------------- #
#
# The fault this harness now checks for was silent for a whole live run: four
# media wrote one set of call artifacts and only the fourth survived, and nothing
# anywhere said a file had been replaced. A layout fix is worth nothing if the
# next overwrite is equally quiet, so the harness watches rather than trusts.
#
# It watches by fingerprint and not by reading the layout back, on purpose. A
# check that asserted "wave 3 has a comic/ subdirectory" would only ever confirm
# the rule it was written beside; this one takes a census of `agents/` between
# scope tails and reports any path two media both wrote, whatever the layout says
# should have happened. If a wave is added to SCOPED_WAVES and forgotten in
# SCOPE_BRANCHING_WAVES, this is what notices.


def census(agents_root: Path) -> dict[str, tuple[int, int]]:
    """Every file under `agents/`, as path -> (size, mtime_ns).

    Size and mtime rather than a digest: the prefix files carry the whole
    manuscript and there are hundreds of them per scope, and the question here is
    "was this path written again", which a changed mtime answers. Two writes of
    identical bytes still move the mtime, and that is the case that matters most
    — five of wave 3's six lenses send four media the same payload, and four
    identical answers are still three answers nobody can read.

    It watches every file rather than the prefix alone, and it has to. The runner
    writes `prefix.md` only where one is absent, so under the old layout the
    FIRST medium's prefix stayed put and every later one silently skipped it —
    which is precisely why the live run's wave-3 prompt read feature-length while
    its nodes read comic, and why nothing looked out of place. What each medium
    does rewrite unconditionally is its prompt, output, usage and problems files,
    and those are the four this notices.
    """
    if not agents_root.is_dir():
        return {}
    found: dict[str, tuple[int, int]] = {}
    for path in agents_root.rglob("*"):
        if not path.is_file():
            continue
        stat = path.stat()
        found[path.relative_to(agents_root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return found


def written_since(
    before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]
) -> set[str]:
    """Paths that are new, or whose size or mtime moved."""
    return {rel for rel, stamp in after.items() if before.get(rel) != stamp}


def collisions(by_scope: dict[str, set[str]]) -> dict[str, list[str]]:
    """Paths more than one scope wrote, as path -> the scopes that wrote it."""
    writers: dict[str, list[str]] = {}
    for scope, paths in by_scope.items():
        for rel in paths:
            writers.setdefault(rel, []).append(scope)
    return {rel: scopes for rel, scopes in writers.items() if len(scopes) > 1}


def report_collisions(by_scope: dict[str, set[str]], agents_root: Path) -> bool:
    """Print the verdict. True when every scope's artifacts are its own."""
    clashing = collisions(by_scope)
    total = sum(len(paths) for paths in by_scope.values())

    print(f"\n{'=' * 62}\nARTIFACTS — did each medium keep its own?\n{'=' * 62}")
    print(f"  under {agents_root}")
    for scope, paths in by_scope.items():
        mark = "-- " if not paths else "ok "
        print(f"  {mark}{scope:<18}{len(paths):>6} files written")

    if not by_scope:
        print("\n  no scope ran, so nothing was checked.")
        return True
    empty = [scope for scope, paths in by_scope.items() if not paths]
    if empty:
        # A silent pass because nothing was written is the same failure wearing a
        # tick, so it is called out rather than counted as clean.
        print(
            f"\n  {', '.join(empty)} wrote no call artifacts at all. That is not a "
            f"clean result — a collision check over an empty set always passes."
        )
    if not clashing:
        print(
            f"\n  no scoped artifact path was written twice: {total} files, "
            f"{len(by_scope)} media, no path shared by two of them."
        )
        return not empty

    print(f"\n  {len(clashing)} path(s) written by more than one medium:\n")
    for rel in sorted(clashing)[:20]:
        print(f"    {rel}\n      written by {', '.join(sorted(clashing[rel]))}")
    if len(clashing) > 20:
        print(f"    ... and {len(clashing) - 20} more")
    print(
        "\n  Each of those holds one medium's bytes and was paid for by several. "
        "\n  The prompt on disk no longer describes the call that produced the "
        "\n  nodes in the store, and nothing downstream can tell."
    )
    return False


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--sandbox-root", required=True, type=Path)
    p.add_argument("--name", default="run")
    p.add_argument("--freedom", default="balanced",
                   choices=("strict", "balanced", "creative"))
    p.add_argument("--scopes", nargs="+", default=list(DEFAULT_SCOPES))
    p.add_argument(
        "--frame-budget",
        nargs="+",
        default=None,
        metavar="N|SCOPE=N",
        help="Frames per cut. One number for every medium, or scope=N pairs, or "
             "both. Omit for no budget, which is how every run behaved before",
    )
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    if not a.source.exists():
        print(f"no such source: {a.source}", file=sys.stderr)
        return 1

    try:
        budgets = frame_budgets(a.frame_budget, list(a.scopes))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1

    # The two lists above are a dispatch plan; the roster is the authority on
    # which waves actually branch by medium, and it is what decides where the
    # artifacts land. A wave the roster branches at but this script runs in the
    # shared pass would be run once for four media; a wave it branches at that
    # this script never runs per scope would never be built for three of them.
    # Both are quiet failures, so they are checked before anything is paid for.
    from storyatom.waves.spec import SCOPE_BRANCHING_WAVES

    misplaced = sorted(set(SHARED_WAVES) & set(SCOPE_BRANCHING_WAVES))
    unrun = sorted(set(SCOPE_BRANCHING_WAVES) - set(SCOPED_WAVES))
    if misplaced or unrun:
        if misplaced:
            print(f"waves {', '.join(misplaced)} branch by medium and this script "
                  f"runs them in the shared pass.", file=sys.stderr)
        if unrun:
            print(f"waves {', '.join(unrun)} branch by medium and this script "
                  f"never runs them per scope.", file=sys.stderr)
        return 1

    a.sandbox_root.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["STORYATOM_SANDBOX_ROOT"] = str(a.sandbox_root)
    py = [sys.executable, "-m", "storyatom"]

    print(f"source   {a.source}")
    print(f"artifacts{'':1} {a.sandbox_root}")
    print(f"freedom  {a.freedom}")
    print(f"scopes   {', '.join(a.scopes)}")
    print(
        "budgets  "
        + (
            ", ".join(f"{scope} {budgets[scope]}" for scope in a.scopes if scope in budgets)
            or "none — chrono uncapped, the scopes' own bands govern"
        )
    )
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
    # The census is taken with the shared spine already on disk, so waves 1, 2
    # and 2.5 are in `before` from the start and are never attributed to a scope.
    # They are also never rewritten here, because no scope tail runs them.
    agents_root = a.sandbox_root / project / "agents"
    before = census(agents_root)

    failed: list[str] = []
    wrote: dict[str, set[str]] = {}
    for scope in a.scopes:
        budget = budgets.get(scope)
        print(f"\n{'=' * 62}\nSCOPE — {scope}"
              + (f" at {budget} frames" if budget is not None else "")
              + f"\n{'=' * 62}")
        # The budget goes on the SCOPED invocation and never on the intake above,
        # which is the whole point of resolving it per run: waves 1-2.5 are one
        # pass for every medium and carry no budget at all, and each tail is then
        # cut at its own size against those same shared nodes.
        scoped_flags = [] if budget is None else ["--frame-budget", str(budget)]
        rc = run(py + ["run", "--project", project, "--waves", *SCOPED_WAVES,
                       "--freedom", a.freedom, "--scope", scope, *scoped_flags,
                       "--gate", "none"], env)
        after = census(agents_root)
        wrote[scope] = written_since(before, after)
        before = after
        if rc != 0:
            failed.append(scope)
            print(f"  {scope} did not finish; continuing with the rest.")
            continue
        # Wave 8, for this medium only. One project holds every branch over the
        # same shared nodes, so an unscoped package would render four cuts into
        # one document — right for reading the whole graph, wrong as a
        # deliverable for any single medium.
        # The budget travels to `package` too, so REPORT.md's landing section says
        # what this medium was asked for. Without it the package would read the
        # project's default and print a comic's counts against a feature's budget.
        run(py + ["package", "--project", project, "--scope", scope, *scoped_flags], env)
        # Re-baselined after packaging too: `package` writes under `map/`,
        # `graph/` and `wiki/` and not under `agents/`, and if that ever stops
        # being true its writes belong to the scope that caused them rather than
        # to the next one.
        before = census(agents_root)

    # ---- did each medium keep its own artifacts? ------------------------
    kept = report_collisions(wrote, agents_root)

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
    if not kept:
        print("\nartifacts collided: see the section above.")
    return 1 if (failed or not kept) else 0


if __name__ == "__main__":
    raise SystemExit(main())
