"""What this machine would actually do if you started a run. No calls, no cost.

Every line here answers a question that has cost a real run: is the key set, which
concrete model is this tier pointing at today, how much room does an answer have
before the provider truncates it, and which waves would fire for the scope I am
about to pick. A missing DeepSeek key does not announce itself at wave 5 — it
announces itself as a run that has already spent an hour.

**The frame budget is shown here before anything is spent.** It is the cheapest
possible check on the whole feature and the first thing a person wants: the beats
the budget buys, the story events and frames it implies, and — where a project is
named — the grain that works out to over that source's real length. A budget that
asks for one beat every forty rows is a decision somebody can disagree with in
advance, and a decision nobody can disagree with after a run is a run paid for
twice.

What is deliberately **not** shown is the per-scene allowance, which is the only
cap the budget sets. Its divisor is the number of scenes wave 4 actually cuts, and
at intake there are none — a share derived from a predicted scene count would be
an allowance no scene in the piece is a share of.

    python scripts/doctor.py --frame-budget 400 --project my-story-a1b2c3d4e5
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.budget import derive  # noqa: E402
from storyatom.config import MODEL_TIERS, load_config  # noqa: E402
from storyatom.policy import SCOPES, resolve_frame_budget, resolve_policy  # noqa: E402
from storyatom.sandbox import paths as P  # noqa: E402
from storyatom.waves.spec import AGENTS, WAVE_ORDER, agents_for  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--project",
        default=None,
        help="A project id under the sandbox root. Read for its source length and "
             "its own recorded budget, so the rate below is this source's rate",
    )
    parser.add_argument(
        "--frame-budget",
        type=int,
        default=None,
        metavar="N",
        help="The budget to show the band for. Defaults to the project's, then to "
             "STORYATOM_FRAME_BUDGET, then to none",
    )
    args = parser.parse_args(argv)

    cfg = load_config()
    ok = True

    print("\nKEYS")
    for tier in MODEL_TIERS:
        s = cfg.provider_settings(tier)
        state = "set" if s.api_key else f"MISSING — set {s.api_key_env}"
        if not s.api_key:
            ok = False
        print(f"  {tier:12} {s.provider:9} {s.api_key_env:16} {state}")

    print("\nMODEL TIERS")
    for tier in MODEL_TIERS:
        s = cfg.provider_settings(tier)
        print(f"  {tier:12} -> {s.model:24} max output {s.max_output_tokens:>8,} tokens")

    print("\nWAVES")
    for wave in WAVE_ORDER:
        names = sorted(n for n, s in AGENTS.items() if s.wave == wave)
        if not names:
            continue
        tiers = {AGENTS[n].model for n in names}
        print(f"  wave {wave:4} {len(names):2} agents  [{', '.join(sorted(tiers))}]")
        print(f"           {', '.join(names)}")

    print("\nWHAT EACH SCOPE RUNS")
    for scope in SCOPES:
        policy = resolve_policy("balanced", scope, project="doctor", run="doctor")
        counts = []
        for wave in WAVE_ORDER:
            n = len(agents_for(wave, policy))
            if n:
                counts.append(f"{wave}:{n}")
        print(f"  {scope:16} {' '.join(counts)}")

    print("\nPATHS")
    print(f"  sandboxes   {cfg.sandbox_root}")
    print(f"  agents      {cfg.agents_dir}")
    roles = (
        len(list(cfg.agents_dir.glob("*/1_role.md"))) if cfg.agents_dir.exists() else 0
    )
    n_ex = (
        len(list(cfg.agents_dir.glob("*/2_emit.md"))) if cfg.agents_dir.exists() else 0
    )
    print(f"  role prompts {roles:>3}   emit packs {n_ex:>3}   agents {len(AGENTS):>3}")
    if roles < len(AGENTS) or n_ex < len(AGENTS):
        ok = False
        print("  WARNING: an agent without a role prompt cannot run, and one without an")
        print("           example is the shape of defect that has cost whole waves.")

    print("\nGATES")
    print(f"  default     {', '.join(cfg.gate_waves) if cfg.gate_waves else '(none)'}")

    print_budget(cfg, project=args.project, frame_budget=args.frame_budget)

    print("\n" + ("READY — a run would start." if ok else "NOT READY — see the lines above."))
    return 0 if ok else 1


# --------------------------------------------------------------------------- #
# The frame budget
# --------------------------------------------------------------------------- #

def _project_facts(cfg, project_id: str | None) -> tuple[int, int | None, str]:
    """`(source rows, the project's own budget, a note)` for a named project.

    Read straight off the two files rather than through `SandboxProject`, because
    this runs before anything is spent and on a machine where the project may not
    exist yet. Nothing here raises: a project that cannot be read is a note, and
    the band is still worth printing without a rate.
    """
    if not project_id:
        return 0, None, ""
    root = cfg.sandbox_root / project_id
    if not root.is_dir():
        return 0, None, f"no project {project_id} under {cfg.sandbox_root}"

    rows, recorded, note = 0, None, ""
    grid = root / P.SOURCE_GRID_JSON
    if grid.is_file():
        try:
            document = json.loads(grid.read_text(encoding="utf-8"))
            count = document.get("row_count")
            if not isinstance(count, int):
                count = len(document.get("rows") or [])
            rows = int(count)
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            note = f"{grid} could not be read ({exc}); no rate is stated"
    else:
        note = f"{project_id} has no {P.SOURCE_GRID_JSON} yet, so no rate is stated"

    status = root / P.STATUS
    if status.is_file():
        try:
            stored = json.loads(status.read_text(encoding="utf-8"))
            if stored.get("frame_budget") is not None:
                recorded = int(stored["frame_budget"])
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
    return rows, recorded, note


def print_budget(cfg, *, project: str | None, frame_budget: int | None) -> None:
    """The band this run would be capped at, before a single call is made.

    The ladder is the one `cli._resolve_policy` walks, so what this prints is
    what a run would actually use: the flag, then the project's recorded budget,
    then the environment. Printing a different number from the one a run would
    take would be worse than printing nothing.
    """
    rows, recorded, note = _project_facts(cfg, project)
    if frame_budget is not None:
        budget, source = resolve_frame_budget(frame_budget), "--frame-budget"
    elif recorded is not None:
        budget, source = max(0, recorded), f"{project}/status.json"
    else:
        budget, source = cfg.frame_budget, "STORYATOM_FRAME_BUDGET"

    print("\nFRAME BUDGET")
    if note:
        print(f"  note        {note}")
    if budget <= 0:
        print(f"  none        ({source} sets nothing)")
        print("              nothing is capped and every scope's bands govern, which")
        print("              is exactly how every run behaved before this knob existed.")
        return

    band = derive(budget)
    print(f"  budget      {budget} frames   (from {source})")
    print(f"  beats       {band.beats_total} for the whole piece "
          f"— divided by the scenes wave 4 makes, and that share is the only cap")
    print(f"  chr_        about {band.story_events} story events at "
          f"{band.events_per_story_event} beats each (expected, never capped)")
    print(f"  frames      about {band.frames_expected} at one per beat plus the "
          f"earned second")
    if rows > 0:
        print(f"  grain       one beat every {band.rows_per_beat(rows):.1f} rows, "
              f"over {rows:,} rows")
    else:
        print("  grain       not stated — name a project with --project to get it")
    print("  allowance   not derivable here: the divisor is the scene count wave 4")
    print("              actually makes, read back at wave 5 and never predicted.")
    print("  reading     the budget is a target and never a gate. A miss is reported")
    print("              after the run and it is never repaired — no list is trimmed,")
    print("              no node merged and nothing renumbered to make a total come out.")


if __name__ == "__main__":
    raise SystemExit(main())
