# -*- coding: utf-8 -*-
"""Assemble the Prompts Index from waves/spec.py, not from memory."""
import io, os, sys, subprocess
REPO = r"C:\Users\thriv\Documents\Project Box\0.creation engine\story-atom"
sys.path.insert(0, REPO)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from storyatom import policy as P
from storyatom.waves import spec as S
from storyatom.agents import roles

OUTDIR = r"C:\Users\thriv\Documents\Project Box\0.creation engine\Creation Engine\06_planning\Story Atom v1.5\prompts"
# Agents whose prompt note is still owed. Empty: `chrono_agent`, `beat_agent`,
# `frame_agent` and `synopsis_agent` were the last four and all four now build —
# chrono in `build_notes.py`, beat and frame in `build_wave45_notes.py`, synopsis
# in `build_wave12_notes.py`. Kept as a hook rather than deleted, because a new
# agent lands in `spec.py` before it lands in a generator.
OFF_LIMITS: set[str] = set()

head = subprocess.run(["git", "-C", REPO, "rev-parse", "--short", "HEAD"],
                      capture_output=True, text=True).stdout.strip()

ps = roles.default_prompts()
POLICIES = {k: P.resolve_policy("balanced", k) for k in P.SCOPE_KEYS}

def overlays_for(agent):
    out = []
    for k, pol in POLICIES.items():
        if ps.overlay_path(agent, pol).is_file():
            out.append(pol.scope.overlay_dir())
    return out

def note_link(agent):
    if agent in OFF_LIMITS:
        return "*owed*"
    return "[[prompts/%s\\|%s]]" % (agent, agent)

def fanout_cell(spec):
    if spec.fanout == S.FANOUT_NONE:
        return "`none` — one call"
    if spec.fanout == S.FANOUT_ROSTER_THEN_EACH:
        kind = "nodes" if spec.roster_emits == S.NODES else "plan"
        return "`roster_then_each` (roster→%s)" % kind
    return "`%s`" % spec.fanout

def over_cell(spec):
    # Waves 6, 7, and 9 fan over the medium's wave-4 container.
    if spec.wave in (S.FRAME_WAVE, S.PATCH_WAVE, "9"):
        return "the scope's wave-4 container — `scene_` / `page_` / `cut_`"
    if spec.fanout_over:
        return "`%s`" % spec.fanout_over
    if spec.fanout == S.FANOUT_ROSTER_THEN_EACH:
        return "`%s` (its own roster's units)" % (spec.roster_unit or "unit")
    return "—"

def owns_cell(spec):
    if spec.emits == S.PATCHES:
        return "patches " + ", ".join("`%s`" % f for f in spec.patch_fields)
    return "mints " + ", ".join("`%s`" % n for n in spec.namespaces)

md = []
w = md.append

w("""---
tags: [story-atom/v1.5, prompts, index]
---

# Prompts Index

The front door to this folder. One row per agent; the **Prompt note** column goes to the
verbatim prompt — the role file, the scope overlay, the output mandate, the role anchor and
the worked example, exactly as that agent receives them.

Everything they *share* is documented once, here:
**[[The Payload — What Every Agent Is Handed]]** — the thirteen segments, the generic system
message, the resolved run policy for every scope × freedom, the output-mandate envelope, the
standing instruction, the anchor, the ask and the prefix boundary.

Design context: [[Agent Roster v1.5]] · [[Architecture v1.5]] · [[Context Assembly v1.5]] ·
[[Canon and Naming v1.5]]. Every agent also has a **design note** at
`Story Atom v1.5/<agent>` — same filename, one folder up — which says what the agent is *for*
rather than what it is *handed*.

> [!info] Source of every column
> Read out of `storyatom/waves/spec.py` (`AGENTS`, `WAVE_ORDER`, `fanout_over_for`) and
> `agent_prompts/scope/<scope>/<agent>.md` on disk, at commit `%s`. Model tier, image access
> and `emits` are **derived from the wave** in `_spec`, never chosen per agent — so a new
> agent at wave 5 cannot arrive on the wrong model because somebody forgot a column.
""" % head)

w("""
---

## The roster

| Agent | Wave | Model | Fan-out | Fans out over | Owns | Scope-sensitive | Scope overlay | Prompt note |
|---|---|---|---|---|---|---|---|---|""")

for wave in S.WAVE_ORDER:
    for spec in S.agents_at(wave):
        ov = overlays_for(spec.name)
        ov_cell = ", ".join("`%s`" % o for o in ov) if ov else "—"
        w("| `%s` | %s | `%s` | %s | %s | %s | %s | %s | %s |" % (
            spec.name, spec.wave, spec.model, fanout_cell(spec), over_cell(spec),
            owns_cell(spec), "**yes**" if spec.scope_sensitive else "no",
            ov_cell, note_link(spec.name)))

w("| `assistant_agent` | — | — | — | — | mints nothing | — | — | %s |" % note_link("assistant_agent"))

n_agents = len(S.AGENTS)
w(f"""
**{n_agents + 1} rows:** {n_agents} agents in `waves/spec.py` (including mechanical `package_agent` at wave 8), plus `assistant_agent`.
**`package_agent` is in the table but `agents_for("8")` is empty** — it owns media namespaces; assemble is mechanical.
**`assistant_agent` is deliberately absent from `waves/spec.py`** — it sits outside the wave
model, mints nothing, and is invoked by a person rather than dispatched by a wave. It has a
role file at `agent_prompts/roles/assistant_agent.md` and no spec row, no worked example, and
`roles.output_mandate("assistant_agent")` raises rather than composing a generic one. Putting
a row in the table for it would make it something a runner could schedule.
""")

w("""
---

## Reading the columns

**Wave.** %s. Waves 0 (intake) and 8 (package) are mechanical and dispatch nothing; they are
in the order because the runner walks it, and a wave with nothing to dispatch is not the same
thing as a wave that does not exist.

**Model.** Derived from the wave, and it tracks **decision authority, not cost**. Waves %s run
`deepseek-v4` because in each of them the decisions have already been made and the call is
composing inside a specification — entities, geometry, palette, motion and wardrobe are all
supplied. Everything else is `grok-4.3`, *including all of wave 7* (a patch is small, but
continuity across a chunk is judgment and it is the last chance to catch a break) and
*including wave 3.2* (a `dlgx_` line is words that will be spoken on screen, invented where
the source wrote none — the least constrained decision in the back half of the pipeline).

**Fan-out.** Four shapes, and every one of them divides the work into units that each get
**exactly one call**: %s. There is deliberately no shape for "ask again" — `continuations`
was deleted rather than left unused, because a dead fan-out shape that still exists is one
somebody re-adopts. Neither `dialogue_agent` nor `chrono_agent` was ever truncated; the loop
was licensing an early stop, and dialogue never reached roughly 40%% of the speech in the
source after seven passes whose entire purpose was completeness.

**Fans out over.** Waves 6 and 7 cannot write their container into the table, because it is a
property of the medium — and it is the *same* container for both, resolved by
`fanout_over_for`. Wave 7's four lenses therefore check across exactly the span wave 6
authored across.

**Owns.** No two agents claim the same namespace prefix, which is what makes a fully parallel
wave safe and what replaced v1's 2,845 lines of id normalisation. At wave 7 the same rule runs
one level down: one lens owns one **field**, and the disjointness of `position`/`bearing`,
`light`/`weather`, `sound` and `state` is the only reason four passes over one chunk need no
merge step.

**Scope-sensitive.** %d of 29. It is what decides whether a wave's artifacts are filed per
medium: `SCOPE_BRANCHING_WAVES` is derived from this column, and today it is %s. It is a
property of the **wave**, not the agent — five of wave 3's six lenses are scope-blind and
their payloads are byte-identical across four media, and they are still four separate calls,
billed four times, answered four times by a model that is not deterministic. A scope directory
says *this call was made during the comic run*; it does not claim the payload differed.

**Scope overlay.** `agent_prompts/scope/<scope>/<agent>.md`, appended to segment 7 straight
after the role file. Only a handful exist, and the absence is the normal case: an overlay lets
a scope re-brief an agent without forking the base role file, and most agents do the same job
in every medium. A trailer beat and a comic beat are different jobs, not the same job at a
different size — which is what the ones that exist are for.

> [!bug] One overlay on disk can never load
> `agent_prompts/scope/comic/scene_agent.md` exists, and under `comic` the wave-4 branch is
> `page_agent` — `scene_agent` is not dispatched at all, so `PromptSet.overlay_path` never
> reads that file. The column above reports what is on disk, which is why it shows `comic`
> against `scene_agent`. Worth resolving in the repo, not here.
""" % (
    " · ".join("`%s`" % x for x in S.WAVE_ORDER),
    " and ".join("`%s`" % x for x in S.DEEPSEEK_WAVES),
    " · ".join("`%s`" % x for x in S.FANOUT_SHAPES),
    sum(1 for s in S.AGENTS.values() if s.scope_sensitive),
    " · ".join("`%s`" % x for x in S.SCOPE_BRANCHING_WAVES),
))

w("""
---

## Which agents actually run

The table is the roster view. Three things decide the **dispatch** view, and `agents_for`
resolves all three:

**Wave 4 is exclusive — one agent, always.** The other two are not "skipped", they are a
different medium.

| scope | wave 4 | wave 5 |
|---|---|---|""")
for k in P.SCOPE_KEYS:
    sc = P.SCOPES[k]
    w("| `%s` | `%s` → `%s_` | %s |" % (
        k, sc.wave4_agent, sc.wave4_container,
        ("`%s` → `%s_`" % (sc.wave5_agent, sc.wave5_container)) if sc.wave5_agent else "**none**"))

w("""
The trailer having no wave 5 is the point of the trailer: running a cut through beats would
rebuild the chronology the cut exists to break, so the cut goes straight to frames.
`agents_for("5", trailer)` returns an empty list, not a stand-in.

**Wave 3.2 is gated by the freedom tier, and it is the only gated wave.** Under `STRICT`,
`agents_for("3.2", …)` returns an empty list: **no call is made.** Not a call that emits
nothing — the emptiness of `dlgx_` is the only way a `STRICT` run can be checked, and an agent
that ran and chose to emit nothing is indistinguishable from one that ran and drifted.
Everywhere else the tier is a directive in segment 2.5 and the agent decides.

**P10:** no wave-7 lens is chained. `state_tracker_agent` was removed; appearance continuity
is a graph walk (`applies_over` → `chr_`). `runs_chained` remains derived from `chunk_handoff`
for any future handoff that needs it. Blocking still gets a boundary-frame handoff (already
in the store from wave 6 / panel wave 5 — not a predecessor call).

| lens | `chunk_handoff` | chained | what it is handed |
|---|---|---|---|""")
for name in ("blocking_agent", "atmosphere_agent", "sfx_agent"):
    sp = S.AGENTS[name]
    hint = {
        "none": "nothing from the chunk before — fully parallel",
        "boundary_frame": "the previous chunk's last frame, **as wave 6 composed it** — already in the store before wave 7 opens, so it costs no ordering",
        "exit_state": "the previous chunk's closing value of **its own field** — a predecessor *call's* answer, so chunk N+1 is assembled only after chunk N returns",
    }[sp.chunk_handoff]
    w("| `%s` | `%s` | %s | %s |" % (name, sp.chunk_handoff, "**yes**" if sp.runs_chained else "no", hint))

w("""
Field ownership answers **who may write**. The handoff answers **when they may run**. Wave 7
now has three parallel patch lenses only (blocking · atmosphere · sfx).

---

## Related

- [[The Payload — What Every Agent Is Handed]] — everything in this folder that is shared
- [[Agent Roster v1.5]] — the same table in prose, with the reasoning
- [[Architecture v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] · [[Pipeline v1.5]]
""")

text = "\n".join(md)
path = os.path.join(OUTDIR, "Prompts Index.md")
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("WROTE", path)
print(len(text), "chars,", text.count("\n") + 1, "lines")
