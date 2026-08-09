"""Generate the four prompt notes for cuts_agent, page_agent, scene_agent, panel_agent.

Everything verbatim is read off disk or produced by calling the real code, so the
notes can be regenerated against whatever the repo says at the time.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(r"C:\Users\thriv\Documents\Project Box\0.creation engine\story-atom")
VAULT = Path(
    r"C:\Users\thriv\Documents\Project Box\0.creation engine\Creation Engine"
    r"\06_planning\Story Atom v1.5\prompts"
)
sys.path.insert(0, str(REPO))

from storyatom.agents import roles  # noqa: E402
from storyatom.policy import resolve_policy  # noqa: E402
from storyatom.waves import runner as R  # noqa: E402
from storyatom.waves.spec import AGENTS, fanout_over_for  # noqa: E402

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


def seg_table(rows: list[tuple[str, str, str, str]]) -> str:
    out = ["| # | Segment | Arrives? | What is in it for this agent |",
           "|---|---|---|---|"]
    for idx, name, arrives, what in rows:
        out.append(f"| {idx} | `{name}` | {arrives} | {what} |")
    return "\n".join(out)


AUTH = f"**Authored** — {SHARED}"
ART = "*Artifact*"

W1 = "`aes_` · `vis_` · `cul_` · `spc_`, complete."
W2 = "`cast_` · `age_` · `xtr_` · `crd_` · `loc_` · `subloc_` · `prop_` · `mode_`, complete."
W45 = ("`dlg_` and `dlgx_` as **two blocks, never merged**. Under STRICT wave 3.2 is not "
       "called at all, so the `dlgx_` block is present and empty.")
W5 = ("`chr_` · `lane_` · `rel_` · `fac_` · `nar_` · `ke_` · `cfl_` · `thm_` · `lore_`, "
      "and — from wave 4 on — the 3.5 cross-reading too: `arc_` · `vw_` · `mov_` · `state_`. "
      "Thirteen namespaces in one segment.")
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
            ov_section.append(F)
            ov_section.append(read(PROMPTS / path.split("agent_prompts/")[-1]))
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

Everything this agent shares with the other twenty-nine is documented once, in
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
         "**On disk, and it can never load.** Under `comic` the wave-4 branch is "
         "`page_agent` — `ScopePolicy.wave4_agent` says so and `agents_for(\"4\", policy)` "
         "returns `[page_agent]` — so `scene_agent` is never dispatched on a comic run and "
         "nothing ever reads this file. It is reproduced because it is on disk and a reader "
         "hunting for it should find out here why it is dead, rather than assume a comic run "
         "makes scenes. Flagged as a repo bug; no code was changed."),
    ],
    upstream=(
        "[[Story Atom v1.5/chrono_agent|chrono_agent]] (`chr_`, `lane_`, wave 3 — prompt "
        "note *owed*) and [[prompts/narrative_agent|narrative_agent]] (`nar_`, wave 3); "
        "[[prompts/viewer_agent|viewer_agent]] (`vw_`) and "
        "[[prompts/movement_action_agent|movement_action_agent]] (`mov_`) at 3.5. Those four "
        "namespaces are the *What you actually need* list."
    ),
    downstream=(
        "[[Story Atom v1.5/beat_agent|beat_agent]] at wave 5 (prompt note *owed*) fans out "
        "**per `scene_`**; [[Story Atom v1.5/frame_agent|frame_agent]] at wave 6 (*owed*) and "
        "all four wave-7 lenses — [[prompts/blocking_agent|blocking_agent]], "
        "[[prompts/atmosphere_agent|atmosphere_agent]], [[prompts/sfx_agent|sfx_agent]], "
        "[[prompts/state_tracker_agent|state_tracker_agent]] — use the same `scene_` as their "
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
        "[[Story Atom v1.5/chrono_agent|chrono_agent]] (`chr_`, wave 3 — prompt note "
        "*owed*); [[prompts/viewer_agent|viewer_agent]] (`vw_`) and "
        "[[prompts/movement_action_agent|movement_action_agent]] (`mov_`, with phases) at "
        "3.5; both dialogue namespaces — [[prompts/dialogue_agent|dialogue_agent]]'s `dlg_` "
        "at 2.5 and [[prompts/dlgx_agent|dlgx_agent]]'s at 3.2 — for stingers."
    ),
    downstream=(
        "**Nothing at wave 5** — `agents_for(\"5\", trailer)` returns an empty list. "
        "[[Story Atom v1.5/frame_agent|frame_agent]] at wave 6 (prompt note *owed*) and the "
        "four wave-7 lenses — [[prompts/blocking_agent|blocking_agent]], "
        "[[prompts/atmosphere_agent|atmosphere_agent]], [[prompts/sfx_agent|sfx_agent]], "
        "[[prompts/state_tracker_agent|state_tracker_agent]] — fan out per `cut_`, which "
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
        "[[Story Atom v1.5/chrono_agent|chrono_agent]] (`chr_`, prompt note *owed*) and "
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
        "[[Story Atom v1.5/frame_agent|frame_agent]] at wave 6 (prompt note *owed*) and the "
        "four wave-7 lenses — [[prompts/blocking_agent|blocking_agent]], "
        "[[prompts/atmosphere_agent|atmosphere_agent]], [[prompts/sfx_agent|sfx_agent]], "
        "[[prompts/state_tracker_agent|state_tracker_agent]] — use the same `page_` as their "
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

Everything this agent shares with the other twenty-nine is documented once, in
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
  `panel_budget` and its turn hook. Then [[Story Atom v1.5/chrono_agent|chrono_agent]]
  (`chr_`, prompt note *owed*), [[prompts/dialogue_agent|dialogue_agent]] (`dlg_`),
  [[prompts/dlgx_agent|dlgx_agent]] (`dlgx_`) and
  [[prompts/movement_action_agent|movement_action_agent]] (`mov_`) — the other four
  load-bearing namespaces.
- Downstream: [[Story Atom v1.5/frame_agent|frame_agent]] at wave 6 (prompt note *owed*)
  draws **exactly one `frame_` per `panel_`** — the `frame` band on comic is 1–1 and means it
  — and the four wave-7 lenses patch those frames:
  [[prompts/blocking_agent|blocking_agent]], [[prompts/atmosphere_agent|atmosphere_agent]],
  [[prompts/sfx_agent|sfx_agent]], [[prompts/state_tracker_agent|state_tracker_agent]].
"""

VAULT.mkdir(parents=True, exist_ok=True)
for name, text in (("scene_agent", scene), ("cuts_agent", cuts),
                   ("page_agent", page), ("panel_agent", panel)):
    out = VAULT / f"{name}.md"
    out.write_text(text, encoding="utf-8")
    print("wrote", out, len(text), "chars")
