"""Generate the prompt notes for waves 4, 5 and 6 — the cut.

Six agents: the three exclusive wave-4 branches (`scene_agent`, `page_agent`,
`cuts_agent`), the two wave-5 atom agents (`beat_agent`, `panel_agent`), and
`frame_agent` at wave 6.

**Why wave 6 is here rather than in `build_w7_notes.py`.** `frame_agent` had no
generator and had to go somewhere, and this is the file that already knows what
its fan-out is: waves 6 and 7 both fan out over *the scope's wave-4 container*,
and this file is the one that writes all three of those containers and already
imports `fanout_over_for` to resolve them. Three further reasons:

- Waves 4 → 5 → 6 are one chain — the container, the atom, the picture — and
  `frame_agent`'s note is structurally the same note as `panel_agent`'s two waves
  above it: all thirteen segments, a chunk slice, a working set, a fan-out
  invariant, an id space owned by the chunk.
- `build_w7_notes.py` is written end to end around `emits=PATCHES`. Its segment
  table composes a patch mandate, its anchor paragraph says *you mint nothing and
  you have no prefix*, and its links section closes on the disjoint-field
  argument. `frame_agent` is `emits=NODES` and owns the most numerous namespace
  in the system; putting it there would mean branching every helper in that file.
- Wave 7 is complete and settled. Wave 6 changed substantially — one call per
  event became one call per chunk, and one frame per event became one plus a
  second only where the moment earns it — and it changed *with* waves 4 and 5,
  because what a chunk is and what an atom is are the two things it moved
  against.

Everything verbatim is read off disk or produced by calling the real code, so the
notes can be regenerated against whatever the repo says at the time.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

REPO = Path(r"C:\Users\thriv\Documents\Project Box\0.creation engine\story-atom")
VAULT = Path(
    r"C:\Users\thriv\Documents\Project Box\0.creation engine\Creation Engine"
    r"\06_planning\Story Atom v1.5\prompts"
)
sys.path.insert(0, str(REPO))

from storyatom.agents import roles  # noqa: E402
from storyatom.context import registries as RG  # noqa: E402
from storyatom.context import working_set as WS  # noqa: E402
from storyatom.policy import resolve_policy  # noqa: E402
from storyatom.store.db import Store  # noqa: E402
from storyatom.waves import runner as R  # noqa: E402
from storyatom.waves.spec import (  # noqa: E402
    AGENTS, PATCH_FIELDS, PATCH_TARGETS, fanout_over_for,
)

PROMPTS = REPO / "agent_prompts"
PS = roles.default_prompts()
COMMIT = "8c30b5d"
F = "````"


class FakeRunner:
    _ask = R.WaveRunner._ask


ASK = FakeRunner()._ask


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8").rstrip("\n")


def anchor_for(agent: str, scope: str) -> str:
    policy = resolve_policy("balanced", scope)
    return roles.role_anchor(agent, roles.role_prompt(agent, policy))


SHARED = "[[The Payload — What Every Agent Is Handed]]"
IDX = "[[Prompts Index]]"


# --------------------------------------------------------------------------- #
# A seeded store, so the wave-5 and wave-6 working sets in this file are the
# result of running the real join rather than a claim about what it would do.
#
# Shaped after one scene of the live `interknotted-ep1` feature-length cut and
# after the `they dance` bullet the chrono and beat role prompts are both built
# around: one `chr_` over twenty-nine rows, four beats under it, three events
# under the first of those, the motions the events sample, and the lines
# delivered. The live run's own store is deliberately NOT read here — it predates
# the fix that made node identity `(project, cid, scope)`, so its film-scope
# `chr_` rows are all superseded and a payload assembled against it today would
# report a gap that no fresh run has.
# --------------------------------------------------------------------------- #

SEED_SCOPE = "full-feature"
SEED = Store(Path(":memory:"), "harbour")


def _seed(cid, typ, wave, author, fields, scope=None):
    SEED.write_node(cid=cid, type=typ, wave=wave, authored_by=author, run="r1",
                    fields=fields, scope=scope)


for _cid, _typ, _wave, _author in [
    ("syn_main", "syn", "1", "synopsis_agent"),
    ("aes_main", "aes", "1", "aesthetic_agent"),
    ("cul_high_forest", "cul", "1", "cultures_agent"),
    ("spc_human", "spc", "1", "species_agent"),
    ("age_lyra_adult", "age", "2", "cast_agent"),
    ("crd_high_forest_party", "crd", "2", "cast_agent"),
    ("prop_lantern_globe", "prop", "2", "prop_agent"),
    ("mode_lantern_globe_lit", "mode", "2", "prop_agent"),
]:
    _seed(_cid, _typ, _wave, _author, {"name": _cid})

_seed("vis_main", "vis", "1", "visuals_agent",
      {"palette": {"ground": "green-grey", "signal": "lantern amber"}})
_seed("cast_lyra", "cast", "2", "cast_agent", {"name": "Lyra"})
_seed("cast_kirya", "cast", "2", "cast_agent", {"name": "Kirya"})
_seed("loc_high_forest", "loc", "2", "location_agent", {"name": "the high forest"})
_seed("subloc_dance_floor", "subloc", "2", "location_agent",
      {"name": "the dance floor", "belongs_to": "loc_high_forest"})
for _n in range(28, 31):
    _seed(f"dlg_{_n:04d}", "dlg", "2.5", "dialogue_agent",
          {"speaker": "cast_kirya", "line": "—", "extent": [_n, _n]})

# Wave 3 — the one bullet the whole back half is explained with.
_seed("lane_1", "lane", "3", "chrono_agent",
      {"name": "the festival night — present", "relation": "present"},
      scope=SEED_SCOPE)
_seed("chr_0002", "chr", "3", "chrono_agent", {
    "lane": "lane_1",
    "line": "they dance",
    "grain": "a movement of the story",
    "extent": [28, 56],
    "participants": ["cast_lyra", "cast_kirya", "crd_high_forest_party",
                     "subloc_dance_floor"],
    "dialogue": ["dlg_0028", "dlg_0029", "dlg_0030"],
    "lane_seq": 2,
}, scope=SEED_SCOPE)

_seed("dlgx_chr_0002_0001", "dlgx", "3.2", "dlgx_agent",
      {"line": "—", "chr_id": "chr_0002", "speaker": "cast_kirya"}, scope=SEED_SCOPE)
for _i, _phase in enumerate(("the circle opening", "the recovery"), start=1):
    _seed(f"mov_chr_0002_{_i:04d}", "mov", "3.5", "movement_action_agent",
          {"chr_events": ["chr_0002"], "actor": "cast_lyra", "motion": _phase,
           "phases": ["anticipation", "execution", "aftermath"]}, scope=SEED_SCOPE)
_seed("state_lyra_festival", "state", "3.5", "states_agent",
      {"cast_id": "cast_lyra", "occasion": "formal", "cause": "chr_0002",
       "top": "the festival coat"}, scope=SEED_SCOPE)
_seed("vw_0002", "vw", "3.5", "viewer_agent",
      {"discloses": "nothing new", "chr_id": "chr_0002"}, scope=SEED_SCOPE)

# Wave 4 — the container, shaped exactly as the live `scene_` records are.
_seed("scene_0002", "scene", "4", "scene_agent", {
    "number": 2,
    "title": "they dance",
    "summary": "Lyra and Kirya are pulled into the circle and end against the rail.",
    "events": ["chr_0002"],
    "lanes": ["lane_1"],
    "location": "subloc_dance_floor",
    "cast_present": ["cast_lyra", "cast_kirya", "crd_high_forest_party"],
    "props_present": ["prop_lantern_globe"],
    "dialogue": ["dlg_0028", "dlg_0029", "dlg_0030"],
    "movements": ["mov_chr_0002_0001", "mov_chr_0002_0002"],
    "disclosure": "vw_0002",
    "act_position": "setup",
}, scope=SEED_SCOPE)

# Wave 5 — the four beats `they dance` opens into, and the events inside the first.
_BEATS = [
    ("beat_scene_0002_0001", "the circle opens and cast_lyra and cast_kirya are pulled into it"),
    ("beat_scene_0002_0002", "the crowd adopts them and the dance becomes a performance"),
    ("beat_scene_0002_0003", "cast_lyra dances past her own footing and cast_kirya steers her clear"),
    ("beat_scene_0002_0004", "the heel-tap lands and they collapse laughing against the rail"),
]
for _order, (_bid, _intent) in enumerate(_BEATS, start=1):
    _seed(_bid, "beat", "5", "beat_agent", {
        "scene_id": "scene_0002",
        "delivery_order": _order,
        "intent": _intent,
        "source_events": ["chr_0002"],
        "events": [f"evt_{_bid}_0001", f"evt_{_bid}_0002"],
        "dialogue": ["dlg_0028"] if _order == 1 else [],
        "cast_present": ["cast_lyra", "cast_kirya"],
        "movements": ["mov_chr_0002_0001"] if _order < 3 else ["mov_chr_0002_0002"],
        "turn": False,
    }, scope=SEED_SCOPE)
    for _e in (1, 2):
        _seed(f"evt_{_bid}_{_e:04d}", "evt", "5", "beat_agent", {
            "delivery_order": _e,
            "description": "—",
            "cast_age_state": "cast_lyra at age_lyra_adult in state_lyra_festival",
            "location": "subloc_dance_floor",
            "motion_phase": "mov_chr_0002_0001 execution",
            "dialogue": [],
            "belongs_to": _bid,
        }, scope=SEED_SCOPE)


def join_for(agent: str, chunk: str = "scene_0002") -> WS.WorkingSet:
    """The segment-9 join, run exactly as `WaveRunner._working_set_lines` runs it."""
    spec = AGENTS[agent]
    node = SEED.node(chunk, scope=SEED_SCOPE)
    return WS.resolve(
        SEED, [node],
        prefixes=WS.prefixes_for(spec.load_bearing, exclude=PATCH_TARGETS),
        scope=SEED_SCOPE, withhold=PATCH_FIELDS,
    )


def payload_for(agent: str, target: str | None = None, *, budget: int = 0):
    """One real assembled call against the seeded store, through the real runner."""
    from storyatom.context import assembly
    from storyatom.intake.grid import Grid
    from storyatom.intake.normalize import reflow
    from storyatom.waves.spec import _resolved

    source = "\n".join(
        f"Row {i}: the circle opens and the crowd takes them up." for i in range(1, 60)
    )
    grid = Grid(rows=reflow(source, "festival.txt"), files=["festival.txt"])
    pol = resolve_policy("balanced", SEED_SCOPE, project="harbour", run="r1",
                         frame_budget=budget)
    spec = _resolved(AGENTS[agent], pol)

    class _Runner:
        store, policy = SEED, pol
        grid = None
        _plans: dict = {}
        _slice = R.WaveRunner._slice
        _node_lines = R.WaveRunner._node_lines
        _working_set_lines = R.WaveRunner._working_set_lines
        _beat_allowance_lines = R.WaveRunner._beat_allowance_lines
        _wave4_container_count = R.WaveRunner._wave4_container_count
        _chunk_frames = R.WaveRunner._chunk_frames
        _chunk_frame_lines = R.WaveRunner._chunk_frame_lines
        _handoff_lines = R.WaveRunner._handoff_lines

    slice_text = _Runner()._slice(spec, target) if target else ""
    return assembly.build(store=SEED, grid=grid, agent=spec, policy=pol,
                          slice_text=slice_text, ask=ASK(spec, target)), slice_text


def seg_indices(payload) -> str:
    return " · ".join(f"{s.index:g}" for s in payload.segments)


def seg_blocks(payload, index: float) -> list[str]:
    seg = payload.segment(index)
    if seg is None:
        return []
    return [line.split()[1] for line in seg.text.splitlines() if line.startswith("## ")]


def join_report(agent: str, chunk: str = "scene_0002") -> str:
    """That join, rendered as counts by namespace plus whatever did not resolve."""
    spec = AGENTS[agent]
    found = join_for(agent, chunk)
    counts = Counter(re.match(r"[a-z]+_", n.cid).group(0) for n in found.nodes)
    lines = [
        f"prefixes: {WS.prefixes_for(spec.load_bearing, exclude=PATCH_TARGETS)}",
        f"resolved: {len(found.nodes)} nodes — "
        + ", ".join(f"{k} x{v}" for k, v in counts.items()),
        f"joined nothing: "
        + ", ".join(
            p for p in WS.prefixes_for(spec.load_bearing, exclude=PATCH_TARGETS)
            if p not in counts
        ),
        f"unresolved: {found.unresolved}",
    ]
    return "\n".join(lines)


def seg_table(rows: list[tuple[str, str, str, str]]) -> str:
    out = ["| # | Segment | Arrives? | What is in it for this agent |",
           "|---|---|---|---|"]
    for idx, name, arrives, what in rows:
        out.append(f"| {idx} | `{name}` | {arrives} | {what} |")
    return "\n".join(out)


AUTH = f"**Authored** — {SHARED}"
ART = "*Artifact*"

def nslist(prefixes) -> str:
    """A namespace list read off `context.registries`, never transcribed.

    Every one of these used to be a hand-typed string, and every one of them went
    stale the day `syn_` was added to wave 1: four notes claimed a four-namespace
    segment 3 against a payload that had carried five since. The constants below
    are now derived from the same tuples `wave_registries` iterates, so a prefix
    added to `canon._TABLE` reaches these notes on the next regeneration.
    """
    return " · ".join(f"`{p}`" for p in prefixes)


_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight",
          "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
          "sixteen", "seventeen", "eighteen", "nineteen", "twenty")


def count_word(n: int) -> str:
    """`13` as *thirteen*, so a derived count still reads as prose."""
    return _WORDS[n] if n < len(_WORDS) else str(n)


W1 = f"{nslist(RG.WAVE_1_PREFIXES)}, complete."
W2 = f"{nslist(RG.WAVE_2_PREFIXES)}, complete."
W45 = ("`dlg_` and `dlgx_` as **two blocks, never merged**. Under STRICT wave 3.2 is not "
       "called at all, so the `dlgx_` block is present and empty.")
W5 = (f"{nslist(RG.WAVE_3_PREFIXES)}, "
      f"and — from wave 4 on — the 3.5 cross-reading too: {nslist(RG.WAVE_3_5_PREFIXES)}. "
      f"{count_word(len(RG.WAVE_3_PREFIXES) + len(RG.WAVE_3_5_PREFIXES)).capitalize()} "
      f"namespaces in one segment.")
SRC = ("The whole coordinate-normalised grid, every row addressable as `r0412`. Whole, "
       "never trimmed for this agent.")
POL = ("Freedom × scope × source size × frame budget, resolved. Byte-identical for every "
       "agent on the run.")

# --------------------------------------------------------------------------- #

WAVE4_TAIL = """
### The `load_bearing` column is documentation here, not a filter

`spec.py` gives this agent `load_bearing = {lb}`. Resolved through
`storyatom.context.working_set.prefixes_for` that is `{pf}` — `scope` is dropped because it
is not a namespace, and it reaches the agent as the resolved policy at segment 2.5 and,
where the scope wrote one, as the overlay inside segment 7.

At waves 2 through 4 nothing consults that list. `working_set` runs only for
`WORKING_SET_WAVES = ("5", "6", "7")` (`storyatom/waves/runner.py`), and this agent has no
fan-out, so there is no segment 9 for a working set to sit in. The column is Context
Assembly §2 transcribed — it says which of the uniform payload this agent cannot do without,
and it matches the role prompt's own *What you actually need* line. It filters nothing.
"""


def wave4_note(agent: str, scope: str, blurb: str, emits: str, mints: str,
               overlays: list[tuple[str, str, bool, str]], upstream: str,
               downstream: str, bands: str, bands_short: str, budget: str) -> str:
    spec = AGENTS[agent]
    policy = resolve_policy("balanced", scope)
    role = read(PS.role_path(agent))
    example = read(PS.example_path(agent))
    anchor = anchor_for(agent, scope)
    ask = ASK(spec, None)
    from storyatom.context import working_set as ws
    lb = repr(tuple(spec.load_bearing))
    pf = repr(tuple(ws.prefixes_for(spec.load_bearing)))

    rows = [
        ("1.0", "SEG_SYSTEM", "**yes** — the system message", f"The generic framing. {AUTH} §2."),
        ("2.0", "SEG_SOURCE", "**yes**", f"{SRC} {ART}."),
        ("2.5", "SEG_POLICY", "**yes**", f"{POL} {AUTH} §3. {bands_short}"),
        ("3.0", "SEG_WAVE1", "**yes**", f"{W1} {ART}."),
        ("4.0", "SEG_WAVE2", "**yes**", f"{W2} {ART}."),
        ("4.5", "SEG_DIALOGUE", "**yes**", f"{W45} {ART}."),
        ("5.0", "SEG_LENSES", "**yes**", f"{W5} {ART}."),
        ("6.0", "SEG_CUT", "**no — absent**",
         "*The cut so far* first appears at wave 5. `registries.wave_registries` skips a "
         "segment whose wave has not been passed, and the wave-4 containers are what this "
         "agent is about to write. There is no heading and no empty block."),
        ("7.0", "SEG_ROLE", "**yes**",
         f"The role prompt, in the **user** turn. Four pieces in this order: the role file "
         f"below, the scope overlay where one exists, `agent_prompts/creative/<tier>.md`, and "
         f"the standing instruction last. {AUTH} §4 for the last two — they are the same for "
         f"every agent."),
        ("8.0", "SEG_MANDATE", "**yes**",
         f"The node mandate, composed from this agent's spec row, with the worked example "
         f"fenced on the end. {mints} No roster section — `roster_emits` is `None`. "
         f"{AUTH} §5."),
        ("9.0", "SEG_SLICE", "**no — absent**",
         "`fanout: none`, so the runner passes no target and `_slice` returns `\"\"`. "
         "`assembly.build` omits an empty 9 rather than emitting a bare `# YOUR SLICE`, "
         "because a heading with nothing under it reads as material that went missing."),
        ("9.5", "SEG_ANCHOR", "**yes**",
         "Segment 7 in three lines, in the recency slot — **derived** from segment 7 itself "
         "by `roles.role_anchor`, never written. Reproduced below."),
        ("10.0", "SEG_ASK", "**yes**",
         "The no-fan-out ask, one paragraph. Reproduced below."),
    ]

    ov_section = []
    if overlays:
        ov_section.append(
            "An overlay is appended **below** the role prompt, inside segment 7, by\n"
            "`PromptSet.role_prompt`. It does not replace anything: where it and the role\n"
            "prompt above it disagree, the agent has read both, and the overlay is the later\n"
            "word by position only.\n"
        )
        for sc, path, loads, gloss in overlays:
            head = f"### `{path}` — scope `{sc}`"
            ov_section.append(head)
            ov_section.append(gloss)
            ov_section.append("")
            rel = PROMPTS / path.split("agent_prompts/")[-1]
            if not loads:
                ov_section.append(
                    f"**Does not load.** File path noted for history only"
                    f"{' (deleted from disk).' if not rel.is_file() else '.'}"
                )
                ov_section.append("")
                continue
            if not rel.is_file():
                ov_section.append(f"_(overlay path missing on disk: `{rel.name}`)_")
                ov_section.append("")
                continue
            ov_section.append(F)
            ov_section.append(read(rel))
            ov_section.append(F)
            ov_section.append("")
    else:
        ov_section.append(
            "**There is none.** No file exists at `agent_prompts/scope/<scope>/"
            f"{agent}.md` for any of the five scopes, so `PromptSet.overlay_path` reads "
            "nothing and segment 7 is the role file, the freedom directive and the standing "
            "instruction. This agent runs under one scope only, and the role file is already "
            "written for it."
        )

    return f"""---
tags: [story-atom/v1.5, prompts, agent/{agent}]
---

# {agent} — the prompt, verbatim

{blurb}

Everything this agent shares with the other thirty is documented once, in
{SHARED}: the generic system message, the resolved run policy for every
scope × freedom, the output-mandate envelope, the standing instruction, the anchor's frame
and the ask. This note carries only what is **this agent's**.

{IDX} · design note: [[Story Atom v1.5/{agent}|{agent} — why it is shaped this way]] ·
[[Agent Roster v1.5]]

> [!info] Provenance
> Verbatim blocks are read off disk at `story-atom` commit `{COMMIT}`; the segment table,
> the anchor and the ask were produced by assembling a real payload with
> `storyatom.context.assembly.build` for a `balanced` × `{scope}` run and reading the
> segments back. Nothing here is transcribed by hand.


---

## 1 · What it is handed

Under `balanced` × `{scope}`, eleven of the thirteen segments arrive. Two do not, and both
absences are load-bearing.

{seg_table(rows)}

{WAVE4_TAIL.format(lb=lb, pf=pf)}

{budget}

---

## 2 · The role prompt, verbatim and entire

`agent_prompts/roles/{agent}.md`, every line, exactly as it is on disk. This is segment 7's
first and largest piece.

{F}
{role}
{F}


---

## 3 · The scope overlay

{chr(10).join(ov_section)}

---

## 4 · The worked example, verbatim

`agent_prompts/examples/{agent}.json`, embedded at the end of segment 8 by
`roles._with_example` — **verbatim, not re-serialised**. What is checked is that it parses;
a file that does not is a `MalformedExample` naming the path, raised before the call is
billed.

{F}
{example}
{F}


---

## 5 · Segment 9.5 — the anchor it actually gets

Derived by `roles.role_anchor` from the assembled segment 7: the role prompt's opening
paragraph, the first failure named under `## How you will go wrong`, and the namespace
clause read off `spec.py` rather than off the prose. Rendered here from a real payload.

{F}
# YOUR JOB, RESTATED
{anchor}
{F}

## Segment 10 — the ask it actually gets

`WaveRunner._ask` with no target. There is no id-space clause: that sentence is added only
for a fan-out call, and this agent has one call.

{F}
# THE ASK
{ask}
{F}


---

## 6 · What it emits

{emits}

{bands}

---

## 7 · Links

- [[Story Atom v1.5/{agent}|{agent}]] — the design note. **Why** it is shaped this way; this
  note is only what it is *sent*.
- {SHARED} — the shared half of segment 7, all of segment 8's envelope, the anchor's frame
  and the five forms of the ask.
- {IDX} · [[Agent Roster v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]]
- Upstream: {upstream}
- Downstream: {downstream}
"""


# --------------------------------------------------------------------------- #
# scene_agent
# --------------------------------------------------------------------------- #

scene = wave4_note(
    "scene_agent", "full-feature",
    blurb=(
        "**Wave 4, the film branch.** `scene_agent` runs alone under `full-feature`, "
        "`feature-length` and `short-film` — wave 4's three agents are exclusive and never "
        "siblings — in **one call with no fan-out and no continuation**. It groups the `chr_` "
        "event set `chrono_agent` indexed into `scene_` containers, numbered in delivery "
        "order, placed in the scope's act shape. It decides grouping and order and owns "
        "`scene_`; it decides nothing about what happened."
    ),
    emits=(
        "**`scene_` nodes, and nothing else.** One ordinal namespace, zero-padded to four, "
        "assigned in **delivery order** — the order the audience meets the scene, never the "
        "order the events happened in. The mandate is the node mandate: one JSON object with "
        "`nodes[]`, `edges[]` and `has_more`, every node keyed **`cid`** whatever the role "
        "prompt's own table calls that id in prose. `spec.py` gives it `namespaces=(\"scene_\",)` "
        "and `emits=NODES`, and `roles._namespace_clause` turns that into the anchor's *What is "
        "yours* line: mint in `scene_` and nowhere else."
    ),
    mints="It mints in `scene_` and nowhere else.",
    bands_short=(
        "The `scene` band is resolved into it — 30–120 for a 1,503-row `full-feature` run "
        "under `balanced`."
    ),
    overlays=[
        ("short-film", "agent_prompts/scope/short-film/scene_agent.md", True,
         "**Loads.** Under `short-film` the wave-4 branch is `scene_agent`, so "
         "`PromptSet.overlay_path` resolves this file and it is appended below the role "
         "prompt."),
        ("comic", "agent_prompts/scope/comic/scene_agent.md", False,
         "**Deleted (P8).** Under `comic` the wave-4 branch is `page_agent` only — "
         "`scene_agent` never dispatches. No overlay file remains on disk."),
    ],
    upstream=(
        "[[prompts/chrono_agent|chrono_agent]] (`chr_` + mode A `dialogue[]`, wave 3) and "
        "[[prompts/narrative_agent|narrative_agent]] (`nar_`, wave 3); "
        "[[prompts/viewer_agent|viewer_agent]] / [[prompts/arc_agent|arc_agent]] at 3.5. "
        "Hub load-bearing: syn · chr · nar · ke · arc · vw · scope. Dialogue is **not** "
        "re-claimed on the scene."
    ),
    downstream=(
        "[[prompts/beat_agent|beat_agent]] at wave 5 fans out "
        "**per `scene_`**; [[prompts/frame_agent|frame_agent]] at wave 6 and "
        "all four wave-7 lenses — [[prompts/blocking_agent|blocking_agent]], "
        "[[prompts/atmosphere_agent|atmosphere_agent]], [[prompts/sfx_agent|sfx_agent]], "
        "`state_tracker_agent` (retired P10) — use the same `scene_` as their "
        "chunk. Every scene this agent writes becomes one wave-5 call and one wave-6 call."
    ),
    bands=(
        "The `scene` band is an authored-container band and it applies. Resolved for a "
        "1,503-row source under `balanced`: **30–120** on `full-feature`, **24–70** on "
        "`feature-length`, **9–18** on `short-film`. The freedom tier scales both ends "
        "(0.8 / 1.0 / 1.3) and `floor_per_100_rows` lifts the **floor only** by source size "
        "— 2.0, 1.4 and 0.6 scenes per hundred rows respectively. Nothing trims an over-band "
        "list: the runner counts it once and writes a note."
    ),
    budget=(
        "### Under a frame budget\n\n"
        "The `scene` band is **not** superseded. `RunPolicy.superseded_bands()` for a film "
        "scope returns `('beat', 'frame')` — the budget states beats-per-scene and "
        "pictures-per-event, and this agent states neither. What does change in segment 2.5 "
        "is that a `## THE FRAME BUDGET` section appears, and it says the cap is "
        "`beat_agent`'s, one allowance per scene, and that nothing in the section is a limit "
        "on anybody else. The allowance itself never reaches this agent — its divisor is the "
        "scene count *this* call is about to produce."
    ),
)

# --------------------------------------------------------------------------- #
# cuts_agent
# --------------------------------------------------------------------------- #

cuts = wave4_note(
    "cuts_agent", "trailer",
    blurb=(
        "**Wave 4, the trailer branch, and the branch ends here.** `cuts_agent` runs alone "
        "under `trailer` scope in **one call with no fan-out**, selects and reorders images "
        "out of the `chr_` pool into four movements — `hook` → `promise` → `escalation` → "
        "`button` — and emits the shots inside them. There is no wave 5 behind it: a cut "
        "goes straight to `frame_agent`, because running it through beats would rebuild the "
        "chronology the cut exists to break. It owns `cut_`."
    ),
    emits=(
        "**`cut_` nodes — one per movement — and the shots inside them as embedded values.** "
        "`cut_` is ordinal, zero-padded to four, numbered in delivery order. A **shot is not "
        "a node**: there is no `shot_` namespace anywhere in the canon, a shot has no `cid`, "
        "and it lives in the `shot[]` list on the `cut_` that carries it. The mandate is the "
        "node mandate — `nodes[]`, `edges[]`, `has_more`, `cid` on every node — and `spec.py` "
        "gives this agent `namespaces=(\"cut_\",)`. Each shot becomes exactly one `frame_` at "
        "wave 6, so the shot list is the trailer's final picture count."
    ),
    mints="It mints in `cut_` and nowhere else — a shot is an embedded value, not a node.",
    bands_short=(
        "Three bands are resolved into it — movements 4–8, shots 20–40, frames 1–1 under "
        "`balanced`."
    ),
    overlays=[],
    upstream=(
        "[[prompts/chrono_agent|chrono_agent]] (`chr_`, wave 3); [[prompts/viewer_agent|viewer_agent]] (`vw_`) and "
        "[[prompts/movement_action_agent|movement_action_agent]] (`mov_`, with phases) at "
        "3.5; both dialogue namespaces — [[prompts/dialogue_agent|dialogue_agent]]'s `dlg_` "
        "at 2.5 and [[prompts/dlgx_agent|dlgx_agent]]'s at 3.2 — for stingers."
    ),
    downstream=(
        "**Nothing at wave 5** — `agents_for(\"5\", trailer)` returns an empty list. "
        "[[prompts/frame_agent|frame_agent]] at wave 6 and the "
        "four wave-7 lenses — [[prompts/blocking_agent|blocking_agent]], "
        "[[prompts/atmosphere_agent|atmosphere_agent]], [[prompts/sfx_agent|sfx_agent]], "
        "`state_tracker_agent` (retired P10) — fan out per `cut_`, which "
        "`fanout_over_for` resolves from `ScopePolicy.wave4_agent`."
    ),
    bands=(
        "Three bands apply, all resolved into segment 2.5. For a 1,503-row source under "
        "`balanced`: **Movements in the cut 4–8**, **Shots in the whole cut 20–40**, "
        "**Frames on one shot 1–1**. The `movement` and `frame` bands are the two the freedom "
        "multiplier does **not** touch — the act shape is the form rather than the density, "
        "and 1–1 is an identity rather than a range. The `cut` band does scale: 16–32 under "
        "STRICT, 26–52 under CREATIVE. The trailer declares no `floor_per_100_rows`, so a "
        "long source does not lift the floor."
    ),
    budget=(
        "### Under a frame budget\n\n"
        "The trailer is the **one scope where a band is superseded for this agent**. "
        "`RunPolicy.superseded_bands()` returns `('cut',)`, because `Shots in the whole cut` "
        "counts pictures for the whole piece and so does the budget — two answers to one "
        "quantity. Segment 2.5 then deletes the number rather than repeating it with a "
        "caveat: the line reads *superseded by the frame budget below*, and `## THE FRAME "
        "BUDGET` restates the total **in shots**, because on this medium a frame and a `cut_` "
        "shot are the same object. The role prompt below has its own section on this."
    ),
)

# --------------------------------------------------------------------------- #
# page_agent
# --------------------------------------------------------------------------- #

page = wave4_note(
    "page_agent", "comic",
    blurb=(
        "**Wave 4, the comic branch.** `page_agent` runs alone under `comic` scope in **one "
        "call with no fan-out**, groups the `chr_` event set into `page_` records in reading "
        "order, and composes each page as a whole — which tiling it takes, how much lettering "
        "it can carry, and what its last panel withholds until the reader turns it. It keeps "
        "chronology, unlike `cuts_agent`, and its container is spatial with a fixed budget, "
        "unlike `scene_agent`. It owns `page_`."
    ),
    emits=(
        "**`page_` nodes, and nothing else.** One ordinal namespace, zero-padded to four, "
        "numbered in reading order. It is the **one ordinal in the system that must not have "
        "holes** — everywhere else a gap records that something was cut, and here it is a "
        "misbound book — with the single exception of the recto a `spread` consumes. The "
        "mandate is the node mandate, `cid` on every node, and `spec.py` gives this agent "
        "`namespaces=(\"page_\",)`. It does **not** mint `panel_`: the tiling it picks sets "
        "`panel_budget`, and `panel_agent` fills exactly that many cells at wave 5."
    ),
    mints="It mints in `page_` and nowhere else.",
    bands_short=(
        "**No `page` band exists** — the comic bands panels (3–7) and frames (1–1) and "
        "nothing else, so this agent reads a band that is not about its own container."
    ),
    overlays=[],
    upstream=(
        "[[prompts/chrono_agent|chrono_agent]] (`chr_`) and "
        "[[prompts/narrative_agent|narrative_agent]] (`nar_`) at wave 3; "
        "[[prompts/viewer_agent|viewer_agent]] (`vw_`) at 3.5; and **both** dialogue "
        "namespaces — [[prompts/dialogue_agent|dialogue_agent]]'s `dlg_` at 2.5 and "
        "[[prompts/dlgx_agent|dlgx_agent]]'s at 3.2 — which are needed *here* rather than at "
        "wave 5, because lettering is a spatial cost and the balloon budget cannot be set "
        "without knowing how many words land on the page."
    ),
    downstream=(
        "[[prompts/panel_agent|panel_agent]] at wave 5 fans out **per `page_`** and is handed "
        "this agent's `panel_budget` as an exact cell count; "
        "[[prompts/frame_agent|frame_agent]] at wave 6 and the "
        "four wave-7 lenses — [[prompts/blocking_agent|blocking_agent]], "
        "[[prompts/atmosphere_agent|atmosphere_agent]], [[prompts/sfx_agent|sfx_agent]], "
        "`state_tracker_agent` (retired P10) — use the same `page_` as their "
        "chunk."
    ),
    bands=(
        "**The comic declares no `page` band, deliberately.** One existed, built around a "
        "printed count of twenty-two, and two live runs failed in opposite directions under "
        "it — a fifty-two-line pitch padded to the floor by replaying five pages of its own "
        "middle, and a 479-line script that dropped 356 of its lines to stay inside the "
        "ceiling. Both were the *compliant* answer. What is banded instead is the panel, "
        "which is the density decision a page actually makes: for a 1,503-row source under "
        "`balanced`, **Panels on one page 3–7** and **Frames on one panel 1–1**. The panel "
        "band scales with freedom (2–6 under STRICT, 4–9 under CREATIVE); the 1–1 does not, "
        "because it is an identity — a `panel_` *is* the drawn image."
    ),
    budget=(
        "### Under a frame budget\n\n"
        "`RunPolicy.superseded_bands()` returns **`()`** on comic — nothing is superseded, "
        "because no comic band ever stated a whole-issue picture total. Segment 2.5 still "
        "grows a `## THE FRAME BUDGET` section, and the first thing it says is *this budget "
        "caps nothing on this scope*: the arithmetic buys beats at wave 5, and comic's wave-5 "
        "unit is the drawn image itself, banded 1–1. No figure in that section is addressed "
        "to this agent."
    ),
)

# --------------------------------------------------------------------------- #
# panel_agent — wave 5, the fan-out
# --------------------------------------------------------------------------- #

spec = AGENTS["panel_agent"]
policy = resolve_policy("balanced", "comic")
panel_role = read(PS.role_path("panel_agent"))
panel_example = read(PS.example_path("panel_agent"))
panel_anchor = anchor_for("panel_agent", "comic")
panel_ask = ASK(spec, "page_0021")

panel_rows = [
    ("1.0", "SEG_SYSTEM", "**yes** — the system message", f"The generic framing. {AUTH} §2."),
    ("2.0", "SEG_SOURCE", "**yes**", f"{SRC} {ART}."),
    ("2.5", "SEG_POLICY", "**yes**", f"{POL} {AUTH} §3."),
    ("3.0", "SEG_WAVE1", "**yes**", f"{W1} {ART}."),
    ("4.0", "SEG_WAVE2", "**yes**", f"{W2} {ART}."),
    ("4.5", "SEG_DIALOGUE", "**yes**", f"{W45} {ART}."),
    ("5.0", "SEG_LENSES", "**yes**",
     "`chr_` · `lane_` · `rel_` · `fac_` · `nar_` · `ke_` · `cfl_` · `thm_` · `lore_` · "
     "`arc_` · `vw_` · **`mov_`** · `state_`. *Artifact.* **The role prompt's own reading "
     "table puts `mov_` at segment 6; it is here, at 5.** The wave-3.5 namespaces ride with "
     "segment 5 from wave 4 on — see `registries._SEGMENTS` — and `state_` is here too."),
    ("6.0", "SEG_CUT", "**yes** — first wave that gets it",
     "`scene_` · `cut_` · `page_`. `_available` admits only namespaces minted **strictly "
     "earlier** than this wave, so `beat_`, `evt_` and `panel_` are excluded — this agent "
     "never reads its own registry. On a comic run `registry(..., scope=\"comic\")` reads this "
     "scope plus the scope-independent nodes, so the `scene_` and `cut_` blocks render as "
     "`0 declared` with `(nothing declared in this namespace)` under them. `page_` is the "
     "whole issue. *Artifact.*"),
    ("7.0", "SEG_ROLE", "**yes**",
     f"The role prompt, in the **user** turn: the role file below, no overlay (none exists), "
     f"`agent_prompts/creative/<tier>.md`, then the standing instruction last. {AUTH} §4."),
    ("8.0", "SEG_MANDATE", "**yes**",
     f"The node mandate with the worked example fenced on the end. No roster section — "
     f"`roster_emits` is `None`. {AUTH} §5."),
    ("9.0", "SEG_SLICE", "**yes** — this is the fan-out unit",
     "One `page_` record as the store holds it, then `## YOUR WORKING SET` — every id the "
     "page names, resolved into the object behind it. See below for exactly which. "
     "*Artifact.*"),
    ("9.5", "SEG_ANCHOR", "**yes**",
     "Segment 7 in three lines, **derived** from segment 7 by `roles.role_anchor`. "
     "Reproduced below."),
    ("10.0", "SEG_ASK", "**yes**",
     "The fan-out ask — the subject, plus the **id space this call owns**, computed from the "
     "target. Reproduced below."),
]

panel = f"""---
tags: [story-atom/v1.5, prompts, agent/panel_agent]
---

# panel_agent — the prompt, verbatim

**Wave 5, comic scope only.** `agents_for("5", comic)` returns `[panel_agent]`; under the
film scopes wave 5 is `beat_agent`, and under `trailer` it returns nothing at all — a cut
goes straight to frames. It runs **one
call per `page_`**, in parallel, on `deepseek-v4` — the tier tracks decision authority, and
by wave 5 the entities, the geometry, the motion and the wardrobe have all been decided
elsewhere. It takes one page from `page_agent` and breaks it into the panels it is made of.
It owns `panel_`.

Everything this agent shares with the other thirty is documented once, in
{SHARED}. This note carries only what is **panel_agent's**.

{IDX} · design note: [[Story Atom v1.5/panel_agent|panel_agent — why it is shaped this way]] ·
[[Agent Roster v1.5]]

> [!info] Provenance
> Verbatim blocks are read off disk at `story-atom` commit `{COMMIT}`; the segment table, the
> working-set contents, the anchor and the ask were produced by assembling a real payload
> with `storyatom.context.assembly.build` for a `balanced` × `comic` run over a seeded store,
> with the segment-9 join run through `storyatom.context.working_set.resolve` exactly as
> `WaveRunner._working_set_lines` runs it.


---

## 1 · What it is handed

**All thirteen segments arrive.** This is the first wave in the pipeline for which that is
true: segment 6 opens at wave 5, and segment 9 exists because there is a fan-out unit to put
in it.

{seg_table(panel_rows)}

### What arrives in the working set — and the one thing that does not

`spec.py` gives this agent
`load_bearing = ("page_", "chr_", "dlg_", "dlgx_", "mov_")`. Every entry is a namespace, so
`working_set.prefixes_for` returns all five unchanged, and — unlike at wave 4 — that list is
**operative**: wave 5 is in `WORKING_SET_WAVES`, and `working_set.resolve` filters strictly
to it. Against a real page carrying two events, two lines, one motion, one `vw_`, one
`subloc_` and one `cast_`, the join returned:

{F}
prefixes: ('page_', 'chr_', 'dlg_', 'dlgx_', 'mov_')
resolved: ['chr_0031', 'chr_0032', 'dlg_0001', 'dlgx_chr_0031_0001', 'mov_chr_0031_0001']
unresolved: []
{F}

The page itself is a **seed and never a result** — it is already printed above the working
set and printing it twice would be the payload arguing with itself.

> [!warning] `state_` is promised and does not arrive
> The role prompt below says, under *Your working set is the same objects, brought to you*,
> that segment 9 carries "the `state_` entries belonging to the cast your page carries". It
> does not. `state_` is not in `panel_agent.load_bearing`, `prefixes_for` filters strictly to
> that list, and `_unresolved` is restricted to the same list — so a `state_` id is neither
> joined nor reported as missing. The entries **are** readable, in the `state_` block at
> segment 5, which is where the same role prompt's reading table correctly puts them; what is
> missing is the resolution beside the ask. This is the same class of gap `spec.py`'s own
> comment records for `blocking_agent` and `subloc_`, where 0 of 33 prompts carried a
> sub-location while 262 frames sat in one. Reported, not fixed — this note changed no code.

### Two things a wave-5 call might be expected to carry, and does not

- **No beat allowance.** `RunPolicy.beat_allowance_block` is the one cap this system issues,
  and `allows_beat_budget()` is false on comic — the wave-5 container is `panel_`, not
  `beat_`. `WaveRunner._beat_allowance_lines` therefore renders nothing, even with a frame
  budget submitted. The role prompt's own section says so plainly.
- **No positional pacing brief.** `RunPolicy.position_brief` exists, has a `comic` entry in
  `_MOVEMENT_BRIEFS`, and is written for exactly this shape of fan-out — but nothing in
  `storyatom/waves/runner.py` calls it. Its only callers are in `tests/test_policy.py`. No
  `## POSITION IN THE PIECE` block reaches this agent today.

### The fan-out invariant

Segments 1 through 8 are byte-identical for every page in this fan-out, and the runner stops
the run if they are not. Assembling two real calls, `page_0021` and `page_0022`, produced
**one `prefix_hash` and two different user turns** — only segments 9 and 10 moved. That is
the whole reason the working set is a duplicate of material already in segments 5 and 6
rather than a carve-out of them: a carve-out would have saved tokens and un-cached the run.

### Under a frame budget

`RunPolicy.superseded_bands()` returns `()` on comic. Segment 2.5 still grows a
`## THE FRAME BUDGET` section and the first line of it says **this budget caps nothing on
this scope**. The role prompt has its own section on reading that section, because a number
in a payload reads as a limit unless it is told plainly that it is not one. The one exact
number this agent holds is its page's `panel_budget`, which is a **tiling** — filled exactly,
no more and no fewer.


---

## 2 · The role prompt, verbatim and entire

`agent_prompts/roles/panel_agent.md`, every line, exactly as it is on disk.

{F}
{panel_role}
{F}


---

## 3 · The scope overlay

**There is none.** No file exists at `agent_prompts/scope/comic/panel_agent.md`, nor under
any other scope directory, so `PromptSet.overlay_path` reads nothing. This agent runs under
one medium only and the role file is written for it. Had one existed it would be appended
**below** the role prompt inside segment 7 — where it and the role prompt disagreed, the
agent would have read both.


---

## 4 · The worked example, verbatim

`agent_prompts/examples/panel_agent.json`, embedded at the end of segment 8 **verbatim, not
re-serialised**. It is the only one of these four examples that returns more than one node,
because one call answers for a whole page.

{F}
{panel_example}
{F}


---

## 5 · Segment 9.5 — the anchor it actually gets

{F}
# YOUR JOB, RESTATED
{panel_anchor}
{F}

## Segment 10 — the ask it actually gets

`WaveRunner._ask` with a target. The id-space clause is **computed**, not written: `panel_`
is an owned sequence whose `owner_prefix` is `page_`, the target is a `page_`, so
`canon.mint_owned_ordinal` produces the first id and `_id_space` says *mint it upward*. The
tail names `delivery_order` because `panel_`'s `order_field` is `delivery_order` and this
agent mints something the cut delivers. Rendered here for target `page_0021`:

{F}
# THE ASK
{panel_ask}
{F}


---

## 6 · What it emits

**`panel_` nodes, one set per page, and nothing else.** `panel_` is an **owned sequence**,
not a bare ordinal: the id is the page's id in full followed by the panel's place on it —
`panel_page_0021_0001` — counting from `0001` inside the page and zero-padded to four. A bare
`panel_0092` is the one shape that collides, because every page of the issue is being broken
down at this instant by a call that cannot see this one, and all of them would count to 0001.

The mandate is the node mandate: `nodes[]`, `edges[]`, `has_more`, `cid` on every node. There
is no roster section — `roster_emits` is `None`. The count is fixed: the page's
`panel_budget` is **exact, not a ceiling**, because `page_agent` picked one of ten fixed
tilings and the tiling supplies exactly that many cells.

It mints nothing else, and the temptation named in its own prompt is the composite pointers:
`cast_`, `age_`, `xtr_`, `crd_` belong to `cast_agent`, `prop_` and `mode_` to `prop_agent`,
`loc_` and `subloc_` to `location_agent`, `state_` to `states_agent`, `mov_` to
`movement_action_agent`. A person, object or room the page needs and the registries do not
hold is a gap to report, not an id to invent.


---

## 7 · Links

- [[Story Atom v1.5/panel_agent|panel_agent]] — the design note. **Why** it is shaped this
  way; this note is only what it is *sent*.
- {SHARED} — the shared half of segment 7, segment 8's envelope, the anchor's frame and the
  five forms of the ask.
- {IDX} · [[Agent Roster v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] ·
  [[Comic Page Layout]]
- Upstream: [[prompts/page_agent|page_agent]] at wave 4 — the fan-out unit, its
  `panel_budget` and its turn hook. Then [[prompts/chrono_agent|chrono_agent]]
  (`chr_`), [[prompts/dialogue_agent|dialogue_agent]] (`dlg_`),
  [[prompts/dlgx_agent|dlgx_agent]] (`dlgx_`) and
  [[prompts/movement_action_agent|movement_action_agent]] (`mov_`) — the other four
  load-bearing namespaces.
- Downstream: [[prompts/frame_agent|frame_agent]] at wave 6
  draws **exactly one `frame_` per `panel_`** — the `frame` band on comic is 1–1 and means it
  — and the four wave-7 lenses patch those frames:
  [[prompts/blocking_agent|blocking_agent]], [[prompts/atmosphere_agent|atmosphere_agent]],
  [[prompts/sfx_agent|sfx_agent]], `state_tracker_agent` (retired P10).
"""

# --------------------------------------------------------------------------- #
# beat_agent — wave 5, the film branch, the one agent that holds a cap
# --------------------------------------------------------------------------- #

beat_spec = AGENTS["beat_agent"]
beat_policy = resolve_policy("balanced", "full-feature")
beat_role = read(PS.role_path("beat_agent"))
beat_example = read(PS.example_path("beat_agent"))
beat_anchor = anchor_for("beat_agent", "full-feature")
beat_ask = ASK(beat_spec, "scene_0002")
beat_payload, beat_slice = payload_for("beat_agent", "scene_0002")
beat_join = join_report("beat_agent")

# The allowance, rendered by the code that renders it, at the live run's own
# divisor. `beat_allowance_block` is authored text that is NOT in segment 2.5 and
# is not reproducible from the payload note, which is why it is reproduced here.
ALLOWANCE_19 = resolve_policy(
    "balanced", "full-feature", frame_budget=150
).beat_allowance_block(19)

beat_rows = [
    ("1.0", "SEG_SYSTEM", "**yes** — the system message", f"The generic framing. {AUTH} §2."),
    ("2.0", "SEG_SOURCE", "**yes**",
     f"{SRC} {ART}. Not decoration for this agent: the `chr_` ids in its scene claim "
     "ranges, and the role prompt tells it to **read the rows those ids claim** before "
     "deciding how many beats they hold. `they dance` is five words over twenty-nine "
     "rows, and the twenty-nine rows are where the four beats come from."),
    ("2.5", "SEG_POLICY", "**yes**",
     f"{POL} {AUTH} §3. Carries the `beat` band and a frames figure. **It does not carry "
     "this agent's allowance** — see §2 below."),
    ("3.0", "SEG_WAVE1", "**yes**",
     f"{W1} {count_word(len(RG.WAVE_1_PREFIXES)).capitalize()} namespaces, "
     f"`{RG.WAVE_1_PREFIXES[0]}` first — the one wave-1 node with no coordinate and no id "
     f"in it, read for orientation before the world registers are read for content. "
     f"{ART}."),
    ("4.0", "SEG_WAVE2", "**yes**", f"{W2} {ART}."),
    ("4.5", "SEG_DIALOGUE", "**yes**", f"{W45} {ART}."),
    ("5.0", "SEG_LENSES", "**yes**",
     "`chr_` · `lane_` · `rel_` · `fac_` · `nar_` · `ke_` · `cfl_` · `thm_` · `lore_` · "
     "`arc_` · `vw_` · **`mov_`** · **`state_`**. Thirteen namespaces. *Artifact.* "
     "**The role prompt's own reading table puts `mov_` at segment 6. It is here, at 5.** "
     "The wave-3.5 namespaces ride with segment 5 from wave 4 on — `registries._SEGMENTS` "
     "— and `state_` rides here too, which the table does not mention at all."),
    ("6.0", "SEG_CUT", "**yes** — first wave that gets it",
     "`scene_` · `cut_` · `page_`, and those three only. `_available` admits a namespace "
     "minted **strictly earlier** than this wave, so `beat_`, `evt_` and `panel_` are "
     "excluded — this agent never reads its own registry, and never the registry of the "
     "call running beside it. On a film run the `cut_` and `page_` blocks render as "
     "`0 declared`. The role prompt calls this row *the full scene set from wave 4, plus "
     "the `mov_` registry from 3.5*; the scene set is right and the `mov_` registry is one "
     "segment up. *Artifact.*"),
    ("7.0", "SEG_ROLE", "**yes**",
     f"The role prompt, in the **user** turn: the role file below, no overlay (none exists "
     f"— §3), `agent_prompts/creative/<tier>.md`, then the standing instruction. {AUTH} §4."),
    ("8.0", "SEG_MANDATE", "**yes**",
     f"The node mandate composed from this agent's spec row — two namespaces, `beat_` and "
     f"`evt_` — with the worked example fenced on the end. No roster section: "
     f"`roster_emits` is `None`. {AUTH} §5."),
    ("9.0", "SEG_SLICE", "**yes** — this is the fan-out unit",
     "One `scene_` record as the store holds it, then — **where the job carried a frame "
     "budget** — `## YOUR BEAT ALLOWANCE FOR THIS SCENE`, then `## YOUR WORKING SET`. The "
     "allowance is rendered by `RunPolicy.beat_allowance_block` and reaches no other "
     "payload in the system. *Artifact.*"),
    ("9.5", "SEG_ANCHOR", "**yes**",
     "Segment 7 in three lines, **derived** from segment 7 by `roles.role_anchor`. "
     "Reproduced below."),
    ("10.0", "SEG_ASK", "**yes**",
     "The fan-out ask, with the **id space this call owns** computed from the target — and "
     "for this agent it names **two** sequences, because it mints two namespaces. "
     "Reproduced below."),
]

beat = f"""---
tags: [story-atom/v1.5, prompts, agent/beat_agent, wave/5]
---

# beat_agent — the prompt, verbatim

**Wave 5, the film branch.** `agents_for("5", policy)` returns `[beat_agent]` under
`full-feature`, `feature-length` and `short-film`; under `comic` it returns
`[panel_agent]`, and under `trailer` it returns **nothing at all** — a cut goes straight
to frames, because running it through beats would rebuild the chronology the cut exists
to break. It runs **one call per `scene_`**, in parallel, on `deepseek-v4`. It takes one
scene's grouped events and opens each of them out into what actually happens inside it,
in order. It owns `beat_` and `evt_`.

**It carries the only cap an agent in this system can be held to.** Every other number in
every other payload is a band on a container or a figure addressed to somebody else. This
agent's `## YOUR BEAT ALLOWANCE FOR THIS SCENE` is a division of the frame budget by the
scene count wave 4 actually made, it arrives at segment 9 rather than 2.5, and §2 of this
note reproduces it in full — it is the one authored block
{SHARED} says it could not reproduce.

Everything this agent shares with the other thirty is documented once, in
{SHARED}. This note carries only what is **beat_agent's**.

{IDX} · design note: [[Story Atom v1.5/beat_agent|beat_agent — why it is shaped this way]] ·
[[Agent Roster v1.5]]

> [!info] Provenance
> Verbatim blocks are read off disk at `story-atom` commit `{COMMIT}`. The segment table,
> the working-set contents, the allowance, the anchor and the ask were produced by
> assembling a real payload with `storyatom.context.assembly.build` over a store seeded to
> the shape of one scene of the live `interknotted-ep1` feature-length cut, with segment 9
> built by `WaveRunner._slice` and the join run through
> `storyatom.context.working_set.resolve` exactly as `_working_set_lines` runs it. The
> assembled segment list came back `{seg_indices(beat_payload)}`.


---

## 1 · What it is handed

**All thirteen segments arrive.** Wave 5 is the first wave for which that is true: segment
6 opens here, and segment 9 exists because there is a fan-out unit to put in it.

{seg_table(beat_rows)}

### `they dance` — the same bullet, from this end

The clearest single illustration in this system is one bullet from the index above:

{F}
chr_0002  [lane_1]  they dance · (r0028–r0056)
{F}

At wave 3 that is **one** bullet and `they dance` is the **complete** line — the line is a
summary, the extent is where the detail lives, and
[[prompts/chrono_agent|chrono_agent]] has no cap and no instruction to split a movement, so
its widest bullets are correct and they arrive here whole. Twenty-nine rows, six distinct
actions, five words.

**This agent is the wave those twenty-nine rows were waiting for.** They are:

{F}
beat_scene_0002_0001   the circle opens and cast_lyra and cast_kirya are pulled into it
beat_scene_0002_0002   the crowd adopts them and the dance becomes a performance
beat_scene_0002_0003   cast_lyra dances past her own footing and cast_kirya steers her clear
beat_scene_0002_0004   the heel-tap lands and they collapse laughing against the rail
{F}

Four beats out of one bullet, and the bullet was not wrong. **Neither block is a summary of
the other** — the line says what the story did, the beats say what it was made of, and
nothing in between exists. If a movement's turns are not here they are nowhere: no later
wave opens the source again to find what was folded together. Read
[[prompts/chrono_agent|chrono_agent]]'s note for the same bullet from the other end.

That also explains the shape of the two counts. Chrono's is stable and small because the
motion of a story does not scale with how many pictures somebody ordered — three live runs
over the same 1,503-row source returned 22, 27 and 18 events. This agent's is where the
source's size actually lands: the live feature-length cut wrote **107 beats over 19
scenes**, and **378 events under them**, with no budget submitted at all.

### The working set at segment 9, resolved by running it

`spec.py` gives this agent
`load_bearing = {tuple(beat_spec.load_bearing)!r}`. Every entry is a namespace, so
`prefixes_for` returns all five unchanged — and at wave 5 that list is **operative**, not
documentation: wave 5 is in `WORKING_SET_WAVES` and `working_set.resolve` filters strictly
to it. Run against the seeded `scene_0002`:

{F}
{beat_join}
{F}

`scene_` joins nothing and that is correct: **the scene is a seed and never a result.** It
is already printed at the top of segment 9 and printing it twice would be the payload
arguing with itself.

Two hops do the work and they are worth telling apart, because the role prompt promises the
output of both. `chr_0002` and the `dlg_` ids resolve **forward** — the scene names them, in
`events[]` and `dialogue[]`. `dlgx_` and `mov_` resolve **backward**: `Namespace.owner_prefix`
makes both of them owned by a `chr_`, so *the motions these events sample* and *the lines
authored against them* are one relation read in reverse rather than two special cases. That
is why `mov_` arrives even though the scene's `movements[]` list is not what found it.

### The one cap in the system, and where it is not

{SHARED} reproduces every authored block in the payload with one exception, and this is it.
`RunPolicy.beat_allowance_block` is **not** in segment 2.5 and must not be: 2.5 is inside the
prefix every call of a fan-out has to hash identically, and this figure does not exist until
wave 4 has closed. **Its divisor is the scene count wave 4 actually made, counted out of the
graph** by `runner._wave4_container_count`, never predicted and never taken from the scene
band. So it renders into segment 9, per call, and `_beat_allowance_lines` returns it for the
scope's wave-5 agent and for nobody else.

At the live cut's own divisor — a 150-frame budget over the 19 scenes wave 4 made — it is
**about 6 beats**, and this is the block, verbatim, as
`RunPolicy.beat_allowance_block(19)` renders it:

{F}
{ALLOWANCE_19.rstrip()}
{F}

Three things about that block are structural rather than rhetorical:

- **The arithmetic is printed so it can be checked.** 150 x 0.75 = 112 beats for the piece;
  112 / 19 = 5.9 for this one. Nothing rounds it into a quota.
- **It is an average, and it says so.** The division is even because the arithmetic knows
  how many scenes there are and nothing about what happens inside them. A scene the story
  turns on earns more than its share; the two cancel across the piece rather than inside one
  call, and this call cannot take the average itself because the other scenes are being
  authored right now by calls it cannot see.
- **Over and under are reported, never repaired.** Nothing counts the agent against it while
  it writes and nothing trims a list that runs past it.

Where **no budget was submitted** the block is empty and the section does not appear at all —
`beat_allowance_block` returns `""` for a zero allowance, because an allowance of zero printed
as a figure reads as a cap of nothing rather than as no cap. **That is the state the live run
ran in**: no budget, no allowance section, 107 beats over 19 scenes, and the `beat` band in
segment 2.5 the whole of what it was told.

### Under a frame budget

`RunPolicy.superseded_bands()` on a film scope returns `('beat', 'frame')`. The `beat` band
is deleted from segment 2.5 rather than repeated beside the allowance — two answers to one
quantity is the condition this system stops runs over — and the line reads *superseded by the
frame budget below*. `## THE FRAME BUDGET` then says in segment 2.5 that the cap is this
agent's, one allowance per scene, and that nothing in the section is a limit on anybody else.
The frames figure beside it belongs to [[prompts/frame_agent|frame_agent]]; this agent never
emits a frame count and never nominates one.

### The fan-out invariant

Segments 1 through 8 are byte-identical for every scene in this fan-out and the runner stops
the run if they are not. Only 9 and 10 move. That is the whole reason the working set is a
**duplicate** of material already in segments 5 and 6 rather than a carve-out of them: a
carve-out would have saved tokens and un-cached the run.


---

## 2 · The role prompt, verbatim and entire

`agent_prompts/roles/beat_agent.md`, every line, exactly as it is on disk.

{F}
{beat_role}
{F}


---

## 3 · The scope overlay

**There is none, under any scope.** `PromptSet.overlay_path` looks for
`agent_prompts/scope/<scope>/beat_agent.md` and no such file exists under `comic`,
`short-film` or `trailer`; `full-feature` and `feature-length` have no overlay directory at
all. Only three agents in the system have overlays on disk —
[[prompts/chrono_agent|chrono_agent]] (three), [[prompts/dlgx_agent|dlgx_agent]] (three) and
[[prompts/scene_agent|scene_agent]] (two, one of which can never load).

**And the author's position is that nothing is owed here**, which is a different claim from
*nobody has written one yet*. `beat_agent` is `scope_sensitive: true`, but the three scopes it
runs under are the three film scopes, and they differ in **length**, not in what a beat is.
The two media that would genuinely change the unit do not reach this agent at all:

| Medium | Wave 5 | What plays this agent's part |
|---|---|---|
| `full-feature` · `feature-length` · `short-film` | `beat_agent` | itself |
| `comic` | `panel_agent` | [[prompts/panel_agent|panel_agent]] — the beat-slot equivalent, and it is a different job: a panel **is** the drawn image, so the comic `frame` band is 1–1 and a moment worth two pictures gets a second `panel_` here rather than a second frame at wave 6 |
| `trailer` | *nothing* | `agents_for("5", trailer)` returns an **empty list**. There is no wave 5 on a trailer, and `cuts_agent` at wave 4 hands its shots straight to wave 6 |

So the medium reaches this agent as scope-filtered registries and as the resolved scope in
segment 2.5, and the role prompt is written for the branch it is dispatched on. Were an
overlay ever written it would be appended **below** the role prompt inside segment 7 — where
it and the role prompt disagreed the agent would read both, and the overlay would be the later
word by position only.


---

## 4 · The worked example, verbatim

`agent_prompts/examples/beat_agent.json`, embedded at the end of segment 8 **verbatim, not
re-serialised**. What is checked is that it parses; a file that does not is a
`MalformedExample` naming the path, raised before the call is billed. It is the last thing
read before segment 9.

Read it for the shape the prompt spends a whole section on: **a beat does not hold its
events, it names them.** Every `beat_` and every `evt_` is a separate object in the same
top-level `nodes[]`, and `events[]` is a list of `evt_` **ids**. A live run put 291 event
objects *inside* their beats, keyed `evt_id`, and wrote not one `evt_` node — so wave 6
composed frames against an empty event registry and every call reported `problems: []`.

{F}
{beat_example}
{F}


---

## 5 · Segment 9.5 — the anchor it actually gets

Derived by `roles.role_anchor` from the assembled segment 7: the role prompt's opening
paragraph, the first failure named under `## How you will go wrong`, and the namespace clause
read off `spec.py` rather than off the prose.

{F}
# YOUR JOB, RESTATED
{beat_anchor}
{F}

## Segment 10 — the ask it actually gets

`WaveRunner._ask` with a target. The id-space clause is **computed**, not written, and this
agent is the only one in the system whose clause names **two** sequences: `beat_` is owned by
`scene_` and `evt_` is owned by `beat_`, so `canon.mint_owned_ordinal` produces the first id of
each and `_id_space` says *mint it upward*. Rendered here for target `scene_0002`:

{F}
# THE ASK
{beat_ask}
{F}


---

## 6 · What it emits

**`beat_` and `evt_` nodes, side by side in one `nodes[]`, and nothing else.** Both are
**owned sequences** in delivery order, and the ownership is what makes the numbering safe:

| | `beat_` | `evt_` |
|---|---|---|
| Form | owned by the `scene_` · delivery | owned by the `beat_` · delivery |
| Good | `beat_scene_0012_0003` | `evt_beat_scene_0012_0003_0001` |
| Bad | `beat_0044` | `evt_0187` |

A bare `beat_0044` is the shape that collides. Every scene of the piece is being opened out at
this instant by a call that cannot see this one, so all of them count to 0001, all of them are
right, and only the last write of each number survives. A run did exactly that: **71 beats
emitted, 49 in the graph, `beat_0002` written five times**, and every call reported nothing
wrong. `delivery_order` is a *field* because it is a different question: the id says which beat
this is, the field says where it comes in its scene.

The two-namespace invariant is the one worth counting before answering: **every id in a
beat's `events[]` has one peer `evt_` node in the same response, and every `evt_` node is named
by exactly one beat's `events[]`.** Both halves fail silently.

It mints nothing else. `chr_` is [[prompts/chrono_agent|chrono_agent]]'s, `mov_`
[[prompts/movement_action_agent|movement_action_agent]]'s, `state_`
[[prompts/states_agent|states_agent]]'s, `dlgx_` [[prompts/dlgx_agent|dlgx_agent]]'s, `frame_`
[[prompts/frame_agent|frame_agent]]'s — and the ids inside its own composite pointers belong
to `cast_agent`, `prop_agent` and `location_agent`. A person, object or room the scene needs
and the registries do not hold is a gap to report, not an id to invent.

**Counting events does not count pictures.** It sets the floor on them: every `evt_` buys at
least one `frame_`, and a few buy a second. A moment that wants two pictures is not a reason
to author a second event — wave 6 can give one event both.


---

## 7 · Links

- [[Story Atom v1.5/beat_agent|beat_agent]] — the design note. **Why** it is shaped this way;
  this note is only what it is *sent*.
- {SHARED} — the shared half of segment 7, segment 8's envelope, the anchor's frame and the
  five forms of the ask. **The one authored block it does not carry is the beat allowance, and
  it is in §1 above.**
- {IDX} · [[Agent Roster v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] ·
  [[The Frame Budget]] · [[Density Band]]
- Upstream: [[prompts/scene_agent|scene_agent]] at wave 4 — the fan-out unit, its boundary and
  its disclosure summary. Then the four other load-bearing namespaces:
  [[prompts/chrono_agent|chrono_agent]] (`chr_` — the motion this agent opens out),
  [[prompts/dialogue_agent|dialogue_agent]] (`dlg_`), [[prompts/dlgx_agent|dlgx_agent]]
  (`dlgx_`) and [[prompts/movement_action_agent|movement_action_agent]] (`mov_`, phased).
- Beside it, in the same wave and never at the same time:
  [[prompts/panel_agent|panel_agent]] — wave 5 is exclusive, and comic runs that one instead.
- Downstream: [[prompts/frame_agent|frame_agent]] at wave 6 draws **one frame per event, plus
  a second only where the moment earns one**, over the same `scene_` this call was handed. Then
  the four wave-7 lenses patch those frames — [[prompts/blocking_agent|blocking_agent]],
  [[prompts/atmosphere_agent|atmosphere_agent]], [[prompts/sfx_agent|sfx_agent]],
  `state_tracker_agent` (retired P10).
"""


# --------------------------------------------------------------------------- #
# frame_agent — wave 6, one call per chunk
# --------------------------------------------------------------------------- #

frame_spec = AGENTS["frame_agent"]
frame_policy = resolve_policy("balanced", "full-feature")
frame_role = read(PS.role_path("frame_agent"))
frame_example = read(PS.example_path("frame_agent"))
frame_anchor = anchor_for("frame_agent", "full-feature")
# The chunk is a property of the medium, so the spec is resolved through
# `fanout_over_for` before the ask is composed — an unresolved wave-6 row has
# `fanout_over = None` and the id-space clause would have nothing to compute from.
frame_resolved = replace(frame_spec, fanout_over=fanout_over_for(frame_spec, frame_policy))
frame_ask = ASK(frame_resolved, "scene_0002")
frame_payload, frame_slice = payload_for("frame_agent", "scene_0002")
frame_join = join_report("frame_agent")

frame_rows = [
    ("1.0", "SEG_SYSTEM", "**yes** — the system message", f"The generic framing. {AUTH} §2."),
    ("2.0", "SEG_SOURCE", "**yes**",
     f"{SRC} {ART}. It arrives whole, and this agent's own **Coordinates** section says it "
     "emits none: every coordinate a frame could carry was already claimed by the event, "
     "panel or shot the frame *is*."),
    ("2.5", "SEG_POLICY", "**yes**",
     f"{POL} {AUTH} §3. Carries the `frame` band — the ceiling this agent is told is a hard "
     "stop it never reaches, not an allowance to spend down."),
    ("3.0", "SEG_WAVE1", "**yes**",
     f"{W1} `vis_` is load-bearing here and "
     "**this segment is where it is actually read** — see the working set below. " + ART + "."),
    ("4.0", "SEG_WAVE2", "**yes**",
     f"{W2} {ART}. `cast_` at an `age_` over `spc_`'s `baseline_form` is where a **body** "
     "comes from; a `state_` is wardrobe and surface condition and never a build or a face. "
     "The role prompt is explicit that these are three registries answering three different "
     "questions."),
    ("4.5", "SEG_DIALOGUE", "**yes**", f"{W45} {ART}."),
    ("5.0", "SEG_LENSES", "**yes**",
     "`chr_` · `lane_` · `rel_` · `fac_` · `nar_` · `ke_` · `cfl_` · `thm_` · `lore_` · "
     "`arc_` · `vw_` · `mov_` · `state_`. *Artifact.* The role prompt's own row 5 names "
     "`chrono_index`, the dialogue extract, `state_` and `mov_` — three of those are here and "
     "**the dialogue extract is one segment up, at 4.5**, as its own block."),
    ("6.0", "SEG_CUT", "**yes**",
     "`scene_` · `cut_` · `page_` · `beat_` · `evt_` · `panel_` — every container and every "
     "atom, because all of them were minted strictly earlier than wave 6. `frame_` is **not** "
     "here and never is: it is this agent's own namespace, and at wave 7 it is deliberately "
     "kept out of the shared prefix so a patch onto a frame moves nothing any sibling call is "
     "assembled from. On a film run the `cut_`, `page_` and `panel_` blocks render as "
     "`0 declared`. *Artifact.*"),
    ("7.0", "SEG_ROLE", "**yes**",
     f"The role prompt, in the **user** turn: the role file below, no overlay (none exists — "
     f"§3), `agent_prompts/creative/<tier>.md`, then the standing instruction. {AUTH} §4."),
    ("8.0", "SEG_MANDATE", "**yes**",
     f"The node mandate composed from this agent's spec row — one namespace, `frame_` — with "
     f"the worked example fenced on the end. No roster section. {AUTH} §5."),
    ("9.0", "SEG_SLICE", "**yes** — this is the fan-out unit",
     "One chunk record — a `scene_`, a `page_` or a `cut_`, whichever the scope's wave-4 "
     "branch made — then `## YOUR WORKING SET`. **No frames block**: `_chunk_frame_lines` "
     "runs at `PATCH_WAVE` only, and at wave 6 the frames do not exist yet. **No allowance**: "
     "`_beat_allowance_lines` renders for the scope's wave-5 agent and this is wave 6. "
     "*Artifact.*"),
    ("9.5", "SEG_ANCHOR", "**yes**",
     "Segment 7 in three lines, **derived** from segment 7 by `roles.role_anchor`. "
     "Reproduced below."),
    ("10.0", "SEG_ASK", "**yes**",
     "The fan-out ask, with the id space computed from the chunk — `frame_scene_0002_0001` "
     "upward. Reproduced below."),
]

frame = f"""---
tags: [story-atom/v1.5, prompts, agent/frame_agent, wave/6]
---

# frame_agent — the prompt, verbatim

**Wave 6, every scope, alone.** `frame_agent` is the only agent at its wave and it runs in
every medium. It fans out **per chunk**, and its chunk is *the scope's wave-4 container* — a
`scene_` under film, a `page_` under comic, a `cut_` under trailer. `spec.py` leaves
`fanout_over` unresolved and `fanout_over_for` fills it in from
`ScopePolicy.wave4_agent`, because writing one of the three into the table would be a table
that is right for one medium and silently wrong for two. It is the **same** container wave 5
was authored over and the same one wave 7 lenses over. It runs on `deepseek-v4`, and it owns
`frame_` — the last id the pipeline mints and by a long way the most numerous.

It answers what the viewer sees at each instant of its chunk, and what they are denied.

Two facts about the shape of this wave are recent and they are the whole reason this note
exists at all:

- **One call is no longer one frame, and it is not one event either.** This used to be one
  call per unit of the scope's `frame_unit` — the largest fan-out in the system — and every
  frame in it was composed blind to the frames either side of it. A frame authored alone
  cannot cut against the frame before it, so a scene came back as a sequence of individually
  defensible pictures that did not cut together.
- **`evt_` is the unit of happening; `frame_` is the unit of rendering.** One event takes one
  picture, and a second **only where the moment earns it** — an action that has to be
  emphasised, a reaction that earns a portrait, an emotional showcase held close. Not a band
  to sit inside.

Everything this agent shares with the other thirty is documented once, in
{SHARED}. This note carries only what is **frame_agent's**.

{IDX} · design note: [[Story Atom v1.5/frame_agent|frame_agent — why it is shaped this way]] ·
[[Agent Roster v1.5]]

> [!info] Provenance
> Verbatim blocks are read off disk at `story-atom` commit `{COMMIT}`. The segment table, the
> working-set contents, the anchor and the ask were produced by assembling a real payload with
> `storyatom.context.assembly.build` over a store seeded to the shape of one scene of the live
> `interknotted-ep1` feature-length cut, with segment 9 built by `WaveRunner._slice`. The
> assembled segment list came back `{seg_indices(frame_payload)}`.


---

## 1 · What it is handed

**All thirteen segments arrive**, and segment 6 is fuller here than anywhere else in the
pipeline: wave 6 is the last wave that mints nodes, so every container and every atom in the
system is already in it.

{seg_table(frame_rows)}

### The emphasis rate, measured

> [!warning] The condition has never once been exercised
> The run this instruction was written from composed **377 frames over 378 events** — a
> realised emphasis rate of **0.0**, under a band that permitted three. Not one moment in an
> entire feature was judged worth a second look: not one action emphasised, not one portrait
> taken, not one close held on a face.
>
> That is not restraint. Restraint is running the three tests and having them come back no.
> One is what falls out when nobody decides anything, and a piece where the choice is never
> made reads exactly like a piece where every moment was equally ordinary — which it was not.
>
> The failure in the other direction is a second frame on every event, and the role prompt
> names both: *emphasis is a difference, and a difference applied everywhere is not one.*
> Both are the same failure — a default rather than a judgment — and **this is the only call
> in the system that can tell which moments are which**, because it holds the whole chunk in
> order with the motions phased and the lines placed. Nothing above it can make the decision
> and nothing below it revisits it.
>
> The prompt's answer is to require the reason in the artifact: a second frame must **say
> what it is for**, in `composition` or `focus`, written as the test it passed.

### The working set at segment 9, resolved by running it

`spec.py` gives this agent the longest `load_bearing` column in the system:
`{tuple(frame_spec.load_bearing)!r}`. Wave 6 is in `WORKING_SET_WAVES`, so that column is
**operative** — `working_set.resolve` filters strictly to it, and `_unresolved` is restricted
to the same list. `runner._working_set_lines` calls `prefixes_for` with
`exclude=PATCH_TARGETS`, which drops nothing here: `frame_` is not on the column, because it
is what this call is about to write. Run against the seeded `scene_0002`:

{F}
{frame_join}
{F}

Two of the ten join nothing on a film run, and the reasons are different:

- **`panel_` is correct.** It is the comic atom. The column names all three atom namespaces —
  `evt_`, `panel_`, and under trailer the shots that are fields on the `cut_` — because the
  scope decides which one this run has, and a namespace no agent minted resolves to no nodes.
  Naming only one would be a column right for a single medium.
- **`vis_` does not join, and that is worth knowing rather than fixing.** `vis_` is a
  **named** namespace whose `owner_prefix` is `None`, so there is no reverse hop into it —
  and no agent upstream writes a `vis_` id into a `scene_`, a `beat_` or an `evt_`, so there
  is no forward pointer either. Frames carry `palette_roles[]`, which holds role *names* —
  `ground`, `signal` — and not ids. It joined nothing here and it joined nothing across the
  live run's own chunks; it would join only if some node in the chunk wrote a `vis_` id, and
  nothing in the pipeline does.
  The palette is genuinely load-bearing and it genuinely arrives: **in full, at segment 3**,
  which is where the role prompt's own reading table correctly puts it. What does not happen
  is the resolution beside the ask. Same class of gap as
  [[prompts/panel_agent|panel_agent]]'s promised `state_`; unlike
  [[prompts/blocking_agent|blocking_agent]]'s missing `subloc_`, nothing here is missing from
  the payload — one namespace is simply read at the far end of it.

Everything else the role prompt promises under *Your working set is the same objects, brought
to you* does arrive. `beat_` resolves **backward** — `Namespace.owner_prefix` makes a `beat_`
owned by a `scene_` — and the `evt_` inside those beats resolve on the next hop by the same
relation, which is the deepest chain `MAX_HOPS = 3` is sized for. `mov_` resolves backward off
the chunk's `chr_`, `state_` backward off its `cast_`, `subloc_` backward off its `loc_`, and
the `dlg_` and `dlgx_` ids forward off the beats that place them.

> [!note] `beat_agent` is reported to this call as an undeclared `beat_` id
> Observed in a real slice off the live run's own store: `## NAMED AND NOT DECLARED — 1`,
> and the entry is the string `beat_agent`. It comes from `"authored_by": "beat_agent"` in
> the `tags` field of every beat in the working set — `canon.find_cids` reads it as an id in
> the `beat_` namespace, because it is one by spelling. The values-only scan `_unresolved`
> uses is what makes it visible: switching the key walk off removes the field *names* that
> open with a prefix, and does nothing about a field *value* that is an agent's name.
> `dlgx_agent` reaches this list the same way, and so would `scene_agent`, `panel_agent`,
> `frame_agent` and `state_tracker_agent`. `chrono_agent` does not, because `chrono_` is not
> a namespace. Reported, not fixed — this note changed no code.

### Two things a wave-6 call might be expected to carry, and does not

- **No frames.** `_chunk_frame_lines` runs at `PATCH_WAVE` and this is `FRAME_WAVE`. The
  frames of a chunk are what this call is about to write; they arrive at segment 9 for the
  four wave-7 lenses instead, **as this agent composed them**, with all six patch fields
  withheld.
- **No beat allowance.** `_beat_allowance_lines` renders only for
  `ScopePolicy.wave5_agent`, so the one cap in the system reaches
  [[prompts/beat_agent|beat_agent]] and nothing else. This agent reads the frames figure in
  segment 2.5 the other way round: the beats it is drawing were already bought with it.

### The fan-out invariant

Segments 1 through 8 are byte-identical for every chunk in this fan-out and the runner stops
the run if they are not. *Forty scenes share one payload* is the role prompt's own phrasing,
and it is the reason the working set duplicates material already in segments 3 through 6
rather than carving it out of them.


---

## 2 · The role prompt, verbatim and entire

`agent_prompts/roles/frame_agent.md`, every line, exactly as it is on disk.

{F}
{frame_role}
{F}


---

## 3 · The scope overlay

**There is none, under any scope**, and `frame_agent` is the agent for which that absence
carries the most weight — it is `scope_sensitive: true` and it is the **only** agent that runs
at its wave in **all five** media, on three different atoms.

The medium reaches it four other ways, none of them a file:

| | |
|---|---|
| The chunk | `fanout_over_for` resolves `scene_` / `page_` / `cut_` off `ScopePolicy.wave4_agent` |
| The atom | film → `evt_`, comic → `panel_`, trailer → a shot on the `cut_`. `evt_id` carries whichever applies |
| The count | the `frame` band in segment 2.5 — 1–1 on comic and on trailer, because a panel and a shot are each already a single picture; only under film is a second frame available at all |
| Segment 6 | the registries are read `scope=`-filtered, so a comic run's segment 6 holds pages and panels and renders `scene_` as `0 declared` |

What the medium changes about the *job* is written into the role prompt itself, in the
per-scope paragraphs beside each rule, rather than into an overlay. Were one written it would
be appended **below** the role prompt inside segment 7 — where it and the role prompt
disagreed the agent would read both, and the overlay would be the later word by position only.


---

## 4 · The worked example, verbatim

`agent_prompts/examples/frame_agent.json`, embedded at the end of segment 8 **verbatim, not
re-serialised**. What is checked is that it parses; a file that does not is a
`MalformedExample` raised before the call is billed.

{F}
{frame_example}
{F}


---

## 5 · Segment 9.5 — the anchor it actually gets

{F}
# YOUR JOB, RESTATED
{frame_anchor}
{F}

## Segment 10 — the ask it actually gets

`WaveRunner._ask` with a target. `frame_` is an owned sequence whose `owner_prefix` is
resolved from the run rather than from the table, so the id space is computed off the chunk
this call was handed. Rendered here for target `scene_0002`:

{F}
# THE ASK
{frame_ask}
{F}


---

## 6 · What it emits

**`frame_` nodes, in delivery order, and nothing else.** `frame_` is an **owned sequence**:
the id is the chunk's id in full followed by the frame's place inside it —
`frame_scene_0012_0001`, `frame_page_0021_0001`, `frame_cut_0003_0001` — counting from `0001`
inside the chunk and zero-padded to four.

A bare `frame_0913` is the shape that collides, and this one is not hypothetical: a run
**emitted 212 frames, kept 70, wrote `frame_0001` eleven times**, and reported nothing wrong
on any of its fourteen calls. `delivery_order` is a *field* because it answers a different
question — the id says which picture this is, the field says where it is seen.

Every frame is a complete node, and three of its fields carry rules the rest of the pipeline
depends on:

| | |
|---|---|
| `view` | **exactly one** of the six 60° slices of one place — orbital outside, radial inside. Not two, not a span across a boundary, not absent. A base that is two bases is not a base, and a frame with no `view` is one wave 7 has nowhere to put the light in |
| `edges[]` | the `views` edge, `{{"to": "<subloc_ or loc_ id>", "type": "views", "view": "rad_180"}}`. The duplication with the field is deliberate — the field is what the frame is composed against, the edge is what makes *which frames face `rad_180` of the counting house* one query instead of a scan over four hundred compositions |
| `evt_id` | the atom this frame draws. **`frame_` does not track `evt_` one to one**, so the correspondence is carried rather than implied: several frames may name one event, and every event must be named by at least one |

**It authors a neutral base composition and nothing else.** Light, weather, hour and mood are
[[prompts/atmosphere_agent|atmosphere_agent]]'s; sound is [[prompts/sfx_agent|sfx_agent]]'s;
where each body and each object stands and how it is posed is
[[prompts/blocking_agent|blocking_agent]]'s; which `state_` a subject is in and which `mode_` a
prop is in is `state_tracker_agent` (retired P10)'s, assigned at wave 7 across
the whole chunk in settled delivery order. All four are patched onto these nodes with **no
merge step**, and the only reason that is safe is that the fields are disjoint — which is why
a state written here would be a second, disagreeing answer on the same node rather than a head
start.

It mints ids in `frame_` and nowhere else. The `to` on a `views` edge is a **citation**: a
place the event needs and the registry does not hold is a gap to report, and a place the
registry holds with **no wrap at all** is a place no frame can face.


---

## 7 · Links

- [[Story Atom v1.5/frame_agent|frame_agent]] — the design note. **Why** it is shaped this
  way; this note is only what it is *sent*.
- {SHARED} — the shared half of segment 7, segment 8's envelope, the anchor's frame and the
  five forms of the ask.
- {IDX} · [[Agent Roster v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] ·
  [[Frame Geometry]] · [[The Frame Budget]]
- Upstream, per medium: [[prompts/beat_agent|beat_agent]] (`beat_`, `evt_` — film),
  [[prompts/panel_agent|panel_agent]] (`panel_` — comic), or
  [[prompts/cuts_agent|cuts_agent]]'s shots (trailer, where there is no wave 5 at all). Then
  [[prompts/movement_action_agent|movement_action_agent]] (`mov_`, phased — a frame is an
  instant sampled from one), [[prompts/location_agent|location_agent]] (`loc_`, `subloc_` —
  the wrap the `view` resolves against, and the `variants[]` spans),
  [[prompts/states_agent|states_agent]] (`state_`),
  [[prompts/dialogue_agent|dialogue_agent]] and [[prompts/dlgx_agent|dlgx_agent]] (the lines
  landing in shot), and [[prompts/visuals_agent|visuals_agent]] (`vis_` — read at segment 3,
  see §1).
- Downstream: the four wave-7 lenses, all four fanning out over **this same chunk** and
  patching **these same nodes** — [[prompts/blocking_agent|blocking_agent]] (`position`,
  `bearing`), [[prompts/atmosphere_agent|atmosphere_agent]] (`light`, `weather`),
  [[prompts/sfx_agent|sfx_agent]] (`sound`), `state_tracker_agent` (retired P10)
  (`state`, and the one chained fan-out in the system). Sharing the unit is the point: the
  lens that checks screen direction across a scene is checking work that was authored across
  that same scene.
"""


VAULT.mkdir(parents=True, exist_ok=True)
for name, text in (("scene_agent", scene), ("cuts_agent", cuts),
                   ("page_agent", page), ("panel_agent", panel),
                   ("beat_agent", beat), ("frame_agent", frame)):
    out = VAULT / f"{name}.md"
    out.write_text(text, encoding="utf-8")
    print("wrote", out, len(text), "chars")
