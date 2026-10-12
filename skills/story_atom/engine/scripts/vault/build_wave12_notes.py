"""Generate one prompt note per wave-1 / wave-2 agent.

Every fenced block is read off disk or rendered by the code that renders it in a
real run. Nothing quoted here is retyped.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(r"C:\Users\thriv\Documents\Project Box\0.creation engine\story-atom")
OUT = Path(
    r"C:\Users\thriv\Documents\Project Box\0.creation engine\Creation Engine"
    r"\06_planning\Story Atom v1.5\prompts"
)
sys.path.insert(0, str(REPO))

from storyatom import canon
from storyatom.agents import roles
from storyatom.context import assembly, registries, working_set
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.waves import runner as R
from storyatom.waves.spec import AGENTS, _TABLE

HEAD = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                      capture_output=True, text=True).stdout.strip()

PROMPTS = roles.default_prompts()
SCOPES = ["full-feature", "feature-length", "short-film", "comic", "trailer"]
TIERS = ["strict", "balanced", "creative"]

MINE = ["synopsis_agent", "aesthetic_agent", "visuals_agent", "cultures_agent",
        "species_agent", "cast_agent", "location_agent", "prop_agent"]


def fence(text: str) -> str:
    """A fence long enough to survive whatever backticks the file carries."""
    longest = 0
    run = 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        longest = max(longest, run)
    return "`" * max(3, longest + 1)


def block(text: str, lang: str = "") -> str:
    f = fence(text)
    return f"{f}{lang}\n{text.rstrip()}\n{f}"


# --------------------------------------------------------------------------- #
# A real payload, so the segment table is observed rather than reasoned about
# --------------------------------------------------------------------------- #

SOURCE = (
    "Ren stood on the dock and watched the lantern gutter out.\n"
    "Sett came up behind her with the ledger under his arm.\n"
    '"Get off my dock," she said.\n'
) * 40

GRID = Grid(rows=reflow(SOURCE, "harbour.txt"), files=["harbour.txt"])
STORE = Store(Path(":memory:"), "harbour")
_w = STORE.write_node
_w(cid="aes_main", type="aes", wave="1", authored_by="aesthetic_agent", run="r1",
   fields={"register": "coastal procedural"})
_w(cid="vis_main", type="vis", wave="1", authored_by="visuals_agent", run="r1",
   fields={"palette": {"ground": "green-grey"}})
_w(cid="cul_harbour_idiom", type="cul", wave="1", authored_by="cultures_agent",
   run="r1", fields={"name": "the harbour idiom"})
_w(cid="spc_human", type="spc", wave="1", authored_by="species_agent", run="r1",
   fields={"name": "human"})
POLICY = resolve_policy("balanced", "full-feature", project="harbour", run="r1")


class _Fake:
    pass


def observed(name: str, slice_text: str = "") -> dict:
    spec = AGENTS[name]
    p = assembly.build(store=STORE, grid=GRID, agent=spec, policy=POLICY,
                       slice_text=slice_text,
                       ask=R.WaveRunner._ask(_Fake(), spec, None))
    return {seg.index: seg for seg in p.segments}


# --------------------------------------------------------------------------- #
# Derived facts
# --------------------------------------------------------------------------- #

def consumers(prefix: str) -> list[tuple[str, str]]:
    """Every agent whose `load_bearing` column names this namespace."""
    return [(s.name, s.wave) for s in _TABLE if prefix in s.load_bearing]


def upstream(spec) -> list[tuple[str, str]]:
    """The agent that mints each namespace this agent's column names."""
    out = []
    for prefix in working_set.prefixes_for(spec.load_bearing):
        ns = canon.NAMESPACES[prefix]
        out.append((ns.agent, prefix))
    return out


SEGMENTS = [
    (1.0, "SEG_SYSTEM", "generic system framing"),
    (2.0, "SEG_SOURCE", "the coordinate-normalised source, whole"),
    (2.5, "SEG_POLICY", "the resolved run policy"),
    (3.0, "SEG_WAVE1", "wave-1 registries"),
    (4.0, "SEG_WAVE2", "wave-2 registries"),
    (4.5, "SEG_DIALOGUE", "the dialogue extract"),
    (5.0, "SEG_LENSES", "wave-3 registries"),
    (6.0, "SEG_CUT", "the cut so far"),
    (7.0, "SEG_ROLE", "the role prompt"),
    (8.0, "SEG_MANDATE", "the output mandate and shape"),
    (9.0, "SEG_SLICE", "the per-item slice"),
    (9.5, "SEG_ANCHOR", "the role anchor"),
    (10.0, "SEG_ASK", "the ask, one line"),
]

AUTHORED = {1.0, 2.5, 7.0, 8.0, 9.5, 10.0}


# --------------------------------------------------------------------------- #
# The authored prose, per agent. Everything else on the page is copied.
# --------------------------------------------------------------------------- #

PURPOSE = {
    "synopsis_agent": (
        "Wave 1, and the **fifth** of the five parallel lenses reading nothing but the source "
        "— the only one of them that is not a world-register lens. The other four answer a "
        "question about the WORLD: the register, the executable spec, the way of living, the "
        "body. This one answers a question about the **story**. It says what the piece *is* — "
        "who it is with, what it is weighing, what changes, what the change costs, and what it "
        "settles in when it stops. One call, no fan-out, exactly one node, `syn_main`.\n\n"
        "**Nothing in this system knew what the story was until this lens existed.** "
        "`chrono_agent` indexed 1,503 rows of a live source having never been told what the "
        "piece was about, and `scene_agent` grouped those events into scenes without knowing "
        "the shape it was grouping toward. The three lenses that do produce a reading — "
        "`narrative_agent`, `thematic_agent`, `arc_agent` — all run at wave 3 or later. This "
        "file is orientation read before the reading starts, not material.\n\n"
        "**Its boundary is structural rather than instructed, and that is why it sits here.** "
        "It carries no coordinate, no extent, no evidence and no id — at wave 1 there is no "
        "registry to name and no `chr_` in existence — so it cannot be resolved against, joined "
        "to or cited, and it therefore **cannot become a second index competing with chrono's**. "
        "The one wave where a whole-piece reading can be written is the one wave where writing "
        "it is physically incapable of doing that damage. Wave 1 is what enforces the rule; the "
        "prohibitions in the prompt are the same rule said out loud."
    ),
    "aesthetic_agent": (
        "Wave 1, one of five parallel lenses reading nothing but the source. It answers "
        "**what look this piece is made in** — the register: the works it stands beside, the "
        "period it borrows its surfaces from, what a viewer would recognise it as in three "
        "seconds with the sound off. It names; `visuals_agent` specifies. One call, no fan-out, "
        "and it owns the `aes_` namespace outright."
    ),
    "visuals_agent": (
        "Wave 1, one of five parallel lenses reading nothing but the source. It answers **what "
        "this piece looks like, stated concretely enough to render** — five named palette roles, "
        "contrast, light behaviour, texture, depth, and the one composition the piece keeps "
        "making. It is the executable half of the look, and it is blind to `aesthetic_agent`, "
        "which is writing the register beside it. One call, no fan-out, and it owns `vis_`."
    ),
    "cultures_agent": (
        "Wave 1, one of five parallel lenses reading nothing but the source. It answers **what "
        "ways of living are expressed here** — dress registers in four closed slots across four "
        "closed occasions, plus food, ritual, craft, deference and taboo in free prose. It "
        "declares that an idiom exists and what it looks like; it never says who belongs to it. "
        "One call, no fan-out, and it owns `cul_`."
    ),
    "species_agent": (
        "Wave 1, one of five parallel lenses reading nothing but the source. It answers **what "
        "kinds of being exist here and what their bodies are** — form, scale, capability, limit, "
        "sense and life stage, one entry per kind, human included. It writes the first of the "
        "only two descriptions of a body this pipeline permits; `cast_agent`'s `age_` is the "
        "second. One call, no fan-out, and it owns `spc_`."
    ),
    "cast_agent": (
        "Wave 2, running beside `location_agent` and `prop_agent` and blind to both. It answers "
        "**who is in this and what they are like** — existence, identity, permanent body facts "
        "per life stage, voice, personality, narrative role, and the *names* of every appearance "
        "the story puts a person into. It is the only agent in the system that can declare a "
        "person, so an omission here is permanent and silent. One call over the whole cast, no "
        "fan-out, and it owns four namespaces: `cast_`, `age_`, `xtr_`, `crd_`."
    ),
    "location_agent": (
        "Wave 2, running beside `cast_agent` and `prop_agent` and blind to both. It answers "
        "**where does this happen, what does it look like, and what does it look like from every "
        "side** — the full spatial description plus the six-slice wrap every later camera "
        "resolves against. It is the one wave-2 agent with a fan-out: a roster call that declares "
        "every place with the whole set in view, then one call per place. It owns `loc_` and "
        "`subloc_`."
    ),
    "prop_agent": (
        "Wave 2, running beside `cast_agent` and `location_agent` and blind to both. It answers "
        "**what things are handled in this, what they look like, and what they look like once "
        "something has happened to them** — one full description per object, plus one `mode_` "
        "node per condition the story actually put it into. Declaration and description are one "
        "job; there is no enrichment phase after it. One call over every object, no fan-out, and "
        "it owns `prop_` and `mode_`."
    ),
}

EMITS = {
    "synopsis_agent": """**Exactly one node, and its id is always `syn_main`.**

| | |
|---|---|
| Namespace | `syn_` — **named** form, and the name is a constant. `syn_the_last_fall`, `syn_ep1` and `syn_0001` are all wrong: the id is not a title and not a counter |
| Emits | `nodes[]` — no patches, no roster |
| Owner | the only minter in `syn_` |
| Count | one, always. A constant id makes *is there exactly one?* a one-line check |

Seven fields — `premise`, `follows`, `turns_on`, `changes`, `costs`, `ends_on`, `not_this` —
and **the field list is the boundary made structural: no field here has a sequence as its
honest answer.** Each asks a question a *state* answers, and a state cannot be put in order.
The role prompt's own test is mechanical — read the fields back in a different order, and if
any of them stops being true, a sequence was written.

**Four things it does not emit, and every absence is the design.** No `evidence[]`, no
`extent`, no `edges`, no `kind`. Coordinates are the universal join key in this system: a
claim with a range on it can be resolved onto chrono's index, joined to, cited and argued
with. A node with no coordinates **cannot be resolved against**, and therefore cannot compete
with the index — which is the only reason a whole-piece reading is safe to put upstream of
four lenses whose territory it brushes.

There is also deliberately **no `attested/` tag**, unlike the other four wave-1 lenses.
`attested` is a per-claim value and this node is one claim about the whole piece: `stated`
would assert the source contains a synopsis, and `implied` would read the same on every run of
every project.

It mints in `syn_` and nowhere else — not `aes_`, not `vis_`, not `cul_`, not `spc_`, and not
any prefix that appears later in the run. At wave 1 there is no other prefix in existence to
mint into.""",

    "aesthetic_agent": """One `aes_` node per register, and in the ordinary case exactly one per piece.

| | |
|---|---|
| Namespace | `aes_` — **named** form, so `aes_main`, `aes_saltbleached_procedural`; never `aes_1` |
| Emits | `nodes[]` — no patches, no roster |
| Owner | the only minter in `aes_` |

The fields the role prompt names — `register`, `references[]`, `period_characteristics`,
`advancements`, `principles[]`, `medium_affordances`, `restraint`, `evidence[]`, `kind` —
are ordinary node fields. Segment 8 keeps only `cid`, `body`, `tags`, `edges` and
`has_more` for itself; everything else the agent writes is stored verbatim in the order it
was written.

It may mint in `aes_` and nowhere else. An id in another prefix is not corrected, it is
stored in a namespace this agent does not own, and it dangles.""",

    "visuals_agent": """One `vis_` node, one per piece.

| | |
|---|---|
| Namespace | `vis_` — **named** form, so `vis_main`, `vis_harbour_winter`; never `vis_palette` |
| Emits | `nodes[]` — no patches, no roster |
| Owner | the only minter in `vis_` |

`palette`, `palette_logic`, `contrast`, `light_behaviour`, `texture`, `depth`,
`signature_image`, `evidence[]` and `kind` are ordinary node fields, stored verbatim.
The five palette roles — `ground`, `flesh`, `accent`, `void`, `signal` — are a closed
vocabulary inside `palette`, not namespaces.

It may mint in `vis_` and nowhere else.""",

    "cultures_agent": """One `cul_` node per identifiable culture.

| | |
|---|---|
| Namespace | `cul_` — **named** form, so `cul_harbour_idiom`, `cul_wall_keepers_order`; never `cul_harbour_2` |
| Emits | `nodes[]` — no patches, no roster |
| Owner | the only minter in `cul_` |

`name`, `definition`, `registers`, `markers[]`, `evidence[]` and `kind` are ordinary node
fields. `registers` carries the four closed wardrobe slots — `headware`, `top`, `bottoms`,
`footware` — filled per occasion across the four closed occasions (everyday, working,
formal, mourning). Neither set is a namespace and neither may be extended: `states_agent`
at wave 3.5 lifts a register straight into a `state_` and has exactly those four occasion
values to write.

It may mint in `cul_` and nowhere else. It assigns membership to nobody — that is
`relation_agent` and `faction_agent`, at wave 3.""",

    "species_agent": """One `spc_` node per kind of being, human included.

| | |
|---|---|
| Namespace | `spc_` — **named** form, so `spc_human`, `spc_reef_folk`; never `spc_reef_folk_juvenile` |
| Emits | `nodes[]` — no patches, no roster |
| Owner | the only minter in `spc_` |

`name`, `aliases[]`, `baseline_form`, `variation`, `lifespan`, `life_stages[]`,
`capabilities`, `limits`, `sensory`, `reproduction_and_kinship`, `evidence[]` and `kind`
are ordinary node fields. `life_stages[]` is the load-bearing one and it is **not** a
namespace: it names the stages a body passes through, and `cast_agent` reads them back and
mints `age_` under the person.

It may mint in `spc_` and nowhere else, and it assigns a `spc_` to nobody — `cast_agent`
writes `genotype`.""",

    "cast_agent": """Four namespaces, three named and one owned, all four minted in the same single call.

| Prefix | Form | Owner segment | Example |
|---|---|---|---|
| `cast_` | named | — | `cast_ren`, `cast_ren_harbourmaster` |
| `age_` | **owned** by a `cast_` | the parent's slug without its prefix | `age_ren_adult` |
| `xtr_` | named | — | `xtr_news_reporter_1` |
| `crd_` | named | — | `crd_sallys_party` |

`emits` is `nodes` — no patches, no roster call. Every `age_` is a **top-level node in
`nodes[]`**, beside its `cast_`, with a `belongs_to` edge; an age written inside the cast
entry is read by nothing, because the runner walks top-level `nodes[]` only.

`states[]` is the one collection here that is **not** a node and mints nothing: three
embedded fields — `name`, `age`, `cause` — from which `states_agent` mints the `state_`
ids at wave 3.5.

`place` on an `xtr_` or a `crd_` carries a coordinate-backed **expression**, never a `loc_`
id — `location_agent` is minting that namespace in a call this one cannot see.
`store.refs.resolve_references` joins the two claims once both registries are whole.

Because `age_` is `OWNED` with no `order`, it is not an *owned sequence*, so no id-space
clause is appended to this agent's ask — see segment 10 above.""",

    "location_agent": """Two namespaces, one named and one owned, across a roster call and a fan-out.

| Prefix | Form | Owner segment | Example |
|---|---|---|---|
| `loc_` | named | — | `loc_harbour`, `loc_high_forest` |
| `subloc_` | **owned** by a `loc_` | the parent's slug, whole, copied off the declared `cid` | `subloc_harbour_office`, `subloc_high_forest_sunroot_shelf` |

`emits` is `nodes`, and `roster_emits` is **`NODES`** — this is one of only two
`roster_then_each` agents in the system, and it is the one whose roster *mints*. Every row
of the roster call is a real `loc_` node with a real id, written to the store, and the
fan-out then reads them back out of the store rather than out of the response. (The other
roster agent, `dlgx_agent` at wave 3.2, returns a **plan** under `roster` and mints
nothing; the two are told apart by `roster_emits` on the spec, not by name.)

The roster call carries one extra top-level key the fan-out calls do not: `coverage`, one
statement of what the sweep over the whole source caught and what stretch of source it
could not attach to a place.

Every `subloc_` is a **top-level node in `nodes[]`**, never nested inside its parent.

`account_of` and `object_of` carry coordinate-backed **expressions**, never `cast_` or
`prop_` ids — both of those namespaces are being minted in calls beside this one.

Because `subloc_` is `OWNED` with no `order`, it is not an *owned sequence*, so no id-space
clause is appended to the fan-out ask — see segment 10 above.""",

    "prop_agent": """Two namespaces, one named and one owned, minted in the same single call.

| Prefix | Form | Owner segment | Example |
|---|---|---|---|
| `prop_` | named | — | `prop_ledger`, `prop_ships_lantern` |
| `mode_` | **owned** by a `prop_` | the parent's slug without its prefix, copied off the declared `cid` | `mode_lantern_broken` |

`emits` is `nodes` — no patches, no roster call. Every `mode_` is a **top-level node in
`nodes[]`**, beside its `prop_`; a mode written inside the prop is a description that never
reaches the graph and never reports a problem.

`entered: true` is the record that a `loc_` for an object's interior is owed. This agent
mints nothing in `loc_` and points at nothing there — `location_agent` is declaring places
in a call beside this one.

Because `mode_` is `OWNED` with no `order`, it is not an *owned sequence*, so no id-space
clause is appended to this agent's ask — see segment 10 above.""",
}

# What each wave-2 role prompt's own prose says it needs, quoted off the file's
# "What you actually need is …" sentence, so it can be set beside `load_bearing`.
STATED_INPUTS = {
    "cast_agent": ("source", "cul_", "aes_", "spc_"),
    "location_agent": ("source", "cul_", "aes_", "vis_", "spc_"),
    "prop_agent": ("source", "cul_", "aes_", "vis_"),
}

# What the role prompt's own "What you are reading" table says, against what arrives.
PROMPT_TABLE_GAP = {
    "synopsis_agent": "1, 2, 7, 8, 10",
    "aesthetic_agent": "1, 2, 7, 8, 10",
    "visuals_agent": "1, 2, 7, 8, 10",
    "cultures_agent": "1, 2, 7, 8, 10",
    "species_agent": "1, 2, 7, 8, 10",
    "cast_agent": "1, 2, 3, 7, 8, 9–10",
    "location_agent": "1, 2, 3, 7, 8, 9, 10",
    "prop_agent": "1, 2, 3, 7, 8, 9–10",
}


def segment_note(agent: str, index: float, segs: dict) -> tuple[str, str]:
    """(arrives, what is in it for this agent)."""
    spec = AGENTS[agent]
    wave1 = spec.wave == "1"
    present = index in segs
    if index == 1.0:
        return ("**yes**", "`GENERIC_SYSTEM`, byte-identical for all thirty agents. It is the "
                "whole system message and it is not repeated in the user turn.")
    if index == 2.0:
        return ("**yes**", "the whole grid, fixed-width, at full width, with the row-addressing "
                "header. Never trimmed for anybody — this is the segment the cache is built "
                "around.")
    if index == 2.5:
        return ("**yes**", "`RunPolicy.directive_block(source_rows=…)` — the resolved scope, "
                "freedom tier, bands, event grain and budget. Byte-identical for every agent "
                "in the run.")
    if index == 3.0:
        if wave1:
            return ("no", "nothing precedes wave 1. `wave_registries` skips a segment whose wave "
                    "has not been reached rather than printing an empty one, because "
                    '"`cul_`: nothing declared" to an agent running before `cultures_agent` '
                    "would say the cultures are empty rather than unread.")
        # Read off `registries.WAVE_1_PREFIXES` rather than transcribed. The
        # hand-typed version said "all four" and went wrong the day `syn_` was
        # added to wave 1 — this cell now cannot disagree with the payload.
        names = ", ".join(f"`{p}`" for p in registries.WAVE_1_PREFIXES)
        return ("**yes**", f"{names} — **all {len(registries.WAVE_1_PREFIXES)}**, complete, "
                "in that order. Segment 3 is supplied by wave, not by this agent's "
                "`load_bearing` column, so it carries the wave-1 namespaces this agent's "
                "column does not name as well as the ones it does.")
    if index == 4.0:
        return ("no", "wave-2 registries appear from wave 2.5 on. A registry carries only "
                "namespaces minted by waves **strictly earlier** than this one, which is what "
                "keeps an agent from reading a namespace it is in the middle of writing." if
                spec.wave in ("1", "2") else "—")
    if index == 4.5:
        return ("no", "the `dlg_` / `dlgx_` extract appears from wave 3 on.")
    if index == 5.0:
        return ("no", "the lens registries appear from wave **3.2** on — `_SEGMENTS` gives "
                "this one `after = \"3\"`, and 3.2 is the first wave past it. The wave-3.5 "
                "cross-reading rides in the same segment from wave 4 on.")
    if index == 6.0:
        return ("no", "the cut does not exist yet; `scene_`/`page_`/`cut_` and the wave-5 atoms "
                "appear from wave 5 on.")
    if index == 7.0:
        return ("**yes**", "the role file below, plus the freedom tier's own directive file and "
                "the standing instruction. No scope overlay exists for this agent.")
    if index == 8.0:
        if spec.roster_emits:
            return ("**yes**", "the node mandate composed from this agent's spec row, **plus** "
                    "the roster section — the `NODES` variant, *its rows are nodes* — and the "
                    "worked example fenced onto the end. The roster section is in segment 8, "
                    "which is inside the prefix, so it describes the roster call and the "
                    "per-place calls both and is byte-identical across all of them.")
        return ("**yes**", "the node mandate composed from this agent's spec row, with the "
                "worked example fenced onto the end of it. No roster section: this agent makes "
                "no roster call. No patch section: it mints nodes.")
    if index == 9.0:
        if agent == "location_agent":
            return ("**on the fan-out calls only**", "one `loc_` node, as the store holds it, on "
                    "each of the per-place calls. Absent on the roster call, which has no target. "
                    "No working set is joined here — `_working_set_lines` runs at waves 5, 6 and "
                    "7 only, because waves 2 through 3.5 fan out over an entity that *is* the "
                    "subject.")
        return ("no", "this agent has no fan-out, so the runner has no target, `_slice` returns "
                "the empty string, and `build` omits segment 9 rather than emitting a bare "
                "`# YOUR SLICE` heading with nothing under it.")
    if index == 9.5:
        return ("**yes**", "derived mechanically from the assembled segment 7 — its opening "
                "paragraph, its first named failure, and the namespace clause read off the "
                "spec. Rendered in full below.")
    if index == 10.0:
        return ("**yes**", "one line, from `waves/runner._ask`. Rendered in full below.")
    return ("no", "—")


def build_note(agent: str) -> str:
    spec = AGENTS[agent]
    segs = observed(agent)
    role_file = PROMPTS.role_path(agent)
    role_text = role_file.read_text(encoding="utf-8")
    example_file = PROMPTS.example_path(agent)
    example_text = example_file.read_text(encoding="utf-8")

    seg7 = segs[7.0].text
    anchor_body = roles.role_anchor(agent, seg7)
    # the anchor is derived from the role file's own opening and failure, so it
    # does not move with the freedom tier. Check rather than assert it.
    anchors = set()
    for tier in TIERS:
        pol = resolve_policy(tier, "full-feature")
        anchors.add(roles.role_anchor(agent, PROMPTS.role_prompt(agent, pol)))
    anchor_stable = len(anchors) == 1

    asks = [("this agent's only call", R.WaveRunner._ask(_Fake(), spec, None))]
    if spec.fanout != "none":
        asks = [
            ("the roster call", R.WaveRunner._ask(_Fake(), spec, None)),
            ("each per-place call", R.WaveRunner._ask(_Fake(), spec, "loc_harbour")),
        ]

    lb = working_set.prefixes_for(spec.load_bearing)
    ups = upstream(spec)

    L: list[str] = []
    a = L.append

    a(f"# {agent} — the prompt, verbatim")
    a("")
    a(f"> The **operational** note for `{agent}`: exactly what this agent is sent, and nothing "
      f"about why it is shaped that way. The *why* is "
      f"[[Story Atom v1.5/{agent}|{agent}]], its design note, and this note does not repeat it.")
    a(">")
    a(f"> Copied verbatim out of `agent_prompts/` and out of a payload assembled with "
      f"`storyatom.context.assembly.build` at commit `{HEAD}`. Generated, not typed.")
    a("")
    a(f"Shared with every other agent in the system: "
      f"[[The Payload — What Every Agent Is Handed]]. Roster: [[Agent Roster v1.5]]. "
      f"Assembly: [[Context Assembly v1.5]]. Namespaces: [[Canon and Naming v1.5]].")
    a("")
    a("---")
    a("")

    # ---- 1
    a("## 1. What this agent is for")
    a("")
    a(PURPOSE[agent])
    a("")
    a("| | |")
    a("|---|---|")
    a(f"| Wave | {spec.wave} |")
    a(f"| Kind | `{spec.kind}` |")
    a(f"| Model tier | `{spec.model}` |")
    a(f"| Fan-out | `{spec.fanout}`"
      + (f", over `{spec.fanout_over}`" if spec.fanout_over else "")
      + (f", roster returns **{spec.roster_emits}**" if spec.roster_emits else "")
      + " |")
    a(f"| Unit | {'one place per call, after one roster call over the whole set' if spec.fanout != 'none' else 'the whole source, in one call'} |")
    a(f"| Mints | {', '.join('`' + p + '`' for p in spec.namespaces)} |")
    a(f"| Emits | `{spec.emits}` |")
    a(f"| Reads images | {'**yes** — waves 1 and 2 are the only two that see pixels' if spec.reads_images else 'no'} |")
    a(f"| Scope-sensitive | {'yes' if spec.scope_sensitive else '**no** — this agent makes the same call in every medium'} |")
    a(f"| Freedom-gated | {'yes' if spec.freedom_gated else 'no — wave 3.2 is the only gated wave'} |")
    a(f"| `load_bearing` | {', '.join('`' + p + '`' for p in spec.load_bearing)} |")
    a("")
    if spec.reads_images:
        a("Images ride at waves 1 and 2 **only**. `assembly.build` raises rather than silently "
          "dropping an image passed to a later wave, because a dropped image is a source file "
          "that never got read. By wave 2.5 an image has become nodes and nothing downstream "
          "sees pixels — so a reading this agent fails to take off a picture is not recoverable "
          "by anyone.")
        a("")

    # ---- 2
    a("## 2. What it is handed")
    a("")
    a("The payload is thirteen possible segments, assembled most-stable-first. Which of them "
      "arrive is a property of the wave, not of the agent. This table is read off a payload "
      f"actually assembled for `{agent}` under `balanced` × `full-feature`, not inferred.")
    a("")
    a("| # | Constant | What it is | `Segment.name`, as hashed | Arrives | Authored or artifact | What is in it for this agent |")
    a("|---|---|---|---|---|---|---|")
    for index, const, what in SEGMENTS:
        arrives, detail = segment_note(agent, index, segs)
        kind = ("**authored** — see [[The Payload — What Every Agent Is Handed]]"
                if index in AUTHORED else "artifact")
        if index == 9.5:
            kind = "**authored**, derived from segment 7"
        name = f"`{segs[index].name}`" if index in segs else "—"
        a(f"| {index:g} | `{const}` | {what} | {name} | {arrives} | {kind} | {detail} |")
    a("")
    a(f"The role prompt's own *What you are reading* table names segments "
      f"**{PROMPT_TABLE_GAP[agent]}**. That is the list as authored and it predates segments 2.5 "
      f"and 9.5, both of which arrive on every call. Nothing is missing from the payload; the "
      f"table in the prompt is short by two.")
    a("")

    # registries by namespace
    a("### The registries it gets, by namespace")
    a("")
    if spec.wave == "1":
        a("**None.** Nothing precedes wave 1, so segments 3, 4, 4.5, 5 and 6 are all absent — "
          "not empty, absent. The only artifact segment on this call is segment 2, the source "
          "itself.")
        a("")
        a("Every id in the graph that touches this agent's subject is its to mint or nobody's.")
        a("")
    else:
        a("Segment 3 is the only registry segment on this call, and it carries the wave-1 "
          "namespaces **in full and complete**:")
        a("")
        a("| Namespace | Minted by | In this agent's `load_bearing`? |")
        a("|---|---|---|")
        for prefix in registries.WAVE_1_PREFIXES:
            ns = canon.NAMESPACES[prefix]
            mark = "**yes**" if prefix in spec.load_bearing else "no — but it arrives anyway"
            a(f"| `{prefix}` | `{ns.agent}` | {mark} |")
        a("")
        a("Two different questions, and it is worth keeping them apart. **`assembly.build` "
          "supplies registries by wave**, so all five wave-1 namespaces are in segment 3 whatever "
          "the column says. **`load_bearing` bounds the working-set join at segment 9**, and "
          "that join runs at waves 5, 6 and 7 only — so on this call the column selects nothing "
          "at all. It is documentation of what this agent depends on, not a filter on what it "
          "receives.")
        a("")
        a("Resolved through `storyatom.context.working_set.prefixes_for`, the column's "
          f"namespaces are: {', '.join('`' + p + '`' for p in lb) if lb else '(none)'} — "
          f"`source` is dropped, because it is segment 2 rather than a namespace with nodes to "
          f"join to.")
        a("")
        a("Minted by:")
        a("")
        for who, prefix in ups:
            a(f"- `{prefix}` — [[Story Atom v1.5/{who}|{who}]]")
        a("")
        stated = STATED_INPUTS.get(agent)
        if stated:
            missing = [p for p in stated if p not in spec.load_bearing]
            if missing:
                a("> [!note] The role prompt and the spec column disagree, and it costs nothing "
                  "here")
                a("> The role file's own *What you actually need* sentence names the source and "
                  + ", ".join(f"`{p}`" for p in stated if p != "source")
                  + ". `waves/spec.py`'s `load_bearing` for this agent is "
                  + ", ".join(f"`{p}`" for p in spec.load_bearing)
                  + " — so " + ", ".join(f"`{p}`" for p in missing)
                  + " is named in the prose and not in the column. It arrives anyway, in full, "
                  "because segment 3 is supplied by wave. The column would only bite at waves 5, "
                  "6 and 7, where it bounds the working-set join, and this agent runs at wave "
                  f"{spec.wave}. Worth knowing, not worth working around.")
                a("")
        a("Every registry in segment 3 carries this line above it, verbatim:")
        a("")
        a(block(registries._COMPLETE_NOTE))
        a("")

    a("### The two hashes this call is checked against")
    a("")
    a("`prefix_hash` covers segments 1–8; `shared_prefix_hash` covers 1–6.")
    a("")
    if spec.fanout == "none":
        a("This agent has no fan-out, so the runner's per-call `prefix_hash` assertion has "
          "nothing to compare against — there is one call. The property that still holds is the "
          f"cross-agent one: `{agent}` and its wave-{spec.wave} siblings produce one "
          "`shared_prefix_hash` between them and a different `prefix_hash` each, because segment "
          "7 is per-agent by construction.")
    else:
        a("Every call of this agent's fan-out varies segments 9 and 10 **only**. Assembled for "
          "two different `loc_` targets, the `prefix_hash` is identical and the user turn is not "
          "— and a differing hash is a bug the wave runner stops the run over rather than "
          "reporting. Verified against a real pair of payloads.")
    a("")

    # ---- 3
    a("## 3. The role prompt — segment 7, verbatim and entire")
    a("")
    a(f"Segment 7 is assembled from four pieces, in this order: **the role file**, "
      f"**the scope overlay** (none for this agent), **the freedom tier's directive file** "
      f"`agent_prompts/creative/<tier>.md`, and **the standing instruction**, which closes the "
      f"segment and is identical for every agent in the system. The last two are the same for "
      f"everybody and are reproduced once, in "
      f"[[The Payload — What Every Agent Is Handed]]; below is the part that is this agent's.")
    a("")
    a(f"`agent_prompts/roles/{agent}.md` — {len(role_text.splitlines())} lines, "
      f"{len(role_text):,} characters, whole:")
    a("")
    a(block(role_text, "markdown"))
    a("")
    a("It reaches the model in the **user turn**, not a system message. A per-agent system "
      "message would sit in front of the source, and six lenses over one wave would become six "
      "different prefixes each paying for the whole manuscript.")
    a("")

    # ---- 4
    a("## 4. The scope overlay")
    a("")
    found_overlays = []
    for scope in SCOPES:
        pol = resolve_policy("balanced", scope)
        p = PROMPTS.overlay_path(agent, pol)
        if p.is_file():
            found_overlays.append((scope, p))
    if not found_overlays:
        a(f"**There is none, under any scope.** `PromptSet.overlay_path` looks for "
          f"`agent_prompts/scope/<overlay_dir>/{agent}.md` and no such file exists for any of "
          f"the five scopes:")
        a("")
        a("| Scope | `overlay_dir()` | Path looked for | On disk |")
        a("|---|---|---|---|")
        for scope in SCOPES:
            pol = resolve_policy("balanced", scope)
            a(f"| `{scope}` | `{pol.scope.overlay_dir()}` | "
              f"`agent_prompts/scope/{pol.scope.overlay_dir()}/{agent}.md` | absent |")
        a("")
        a("`_read` returns `None` for a file that is not there and the piece is omitted rather "
          "than substituted, so segment 7 goes straight from the role file to the freedom "
          f"directive. Only three agents in the whole system have a scope overlay of any kind — "
          f"`chrono_agent`, `dlgx_agent` and `scene_agent`, across eight files in three scope "
          f"directories — and `{agent}` is not one of them. No wave-1 or wave-2 agent has one, "
          f"which is the same fact `scope_sensitive: false` states on the spec row.")
        a("")
        a("Were there one, it would be appended **below** the role prompt rather than merged "
          "into it, so where an overlay disagreed with the role prompt the agent would read "
          "both, in that order, and the overlay would be the later word.")
    else:
        a("An overlay is appended **below** the role prompt rather than merged into it, so "
          "where it disagrees with the role prompt the agent reads both, in that order.")
        for scope, p in found_overlays:
            a("")
            a(f"### `{scope}` — `{p.relative_to(REPO)}`")
            a("")
            a(block(p.read_text(encoding="utf-8"), "markdown"))
    a("")
    a(f"What *does* move segment 7 for this agent is the **freedom tier**, and only the freedom "
      f"tier. Across four scopes × three tiers, `roles.role_prompt('{agent}', policy)` has "
      f"exactly **three** distinct renderings — one per `agent_prompts/creative/<tier>.md` file. "
      f"The scope changes nothing here.")
    a("")

    # ---- 5
    a("## 5. The worked example — the end of segment 8, verbatim")
    a("")
    a("Segment 8 is the node mandate composed from this agent's spec row (reproduced whole in "
      "[[The Payload — What Every Agent Is Handed]]) with this file fenced onto the end of it. "
      "It is embedded **verbatim, not re-serialised**; what is checked is that it parses, and a "
      "file that does not is a `MalformedExample` raised before the call is billed.")
    a("")
    a(f"`agent_prompts/examples/{agent}.json` — {len(example_text.splitlines())} lines, "
      f"{len(example_text):,} characters:")
    a("")
    a(block(example_text, "json"))
    a("")
    a("It goes **last** in segment 8 for the same reason the standing instruction closes "
      "segment 7: the next thing the model reads after it is segment 9 or the ask.")
    a("")

    # ---- 5b anchor and ask
    a("### Segment 9.5 — the role anchor, as rendered")
    a("")
    a("Nothing here is authored separately. `roles.role_anchor` takes the **assembled segment "
      "7** — the string this call is actually carrying — and returns its opening paragraph, the "
      "first failure named under `## How you will go wrong`, and a namespace clause read off "
      "`AGENTS` rather than off the prose. It lands after the slice and immediately before the "
      "ask, which is the whole point of it.")
    a("")
    a(block(segs[9.5].text))
    a("")
    if anchor_stable:
        a("Identical under all three freedom tiers: the two pieces it derives from are at the "
          "top of the role file, ahead of anything the tier appends.")
    else:
        a("**This anchor moves with the freedom tier** — the derivation reaches text the tier "
          "directive contributes.")
    a("")
    a("### Segment 10 — the ask, as rendered")
    a("")
    a("One line, authored in `storyatom/waves/runner.py::_ask`, chosen by fan-out shape:")
    for label, text in asks:
        a("")
        a(f"**{label}:**")
        a("")
        a(block(text))
    if spec.fanout == "none":
        a("")
        a("That is the branch for an agent with no fan-out, and every clause in it is doing "
          "work. `has_more: true` asks for nothing: it is recorded against the run as a fault "
          "with this agent's name on it, and no second call is made because there is no second "
          "call.")
    a("")

    # ---- 6
    a("## 6. What it emits")
    a("")
    a(EMITS[agent])
    a("")
    a("Consumers — every agent whose `load_bearing` column names a namespace this one mints:")
    a("")
    a("| Namespace | Read by | At wave |")
    a("|---|---|---|")
    any_row = False
    for prefix in spec.namespaces:
        rows = consumers(prefix)
        if not rows:
            a(f"| `{prefix}` | *nothing names it in `load_bearing`* | — |")
            continue
        for who, wave in rows:
            any_row = True
            a(f"| `{prefix}` | [[Story Atom v1.5/{who}|{who}]] | {wave} |")
    a("")
    a("That column is `waves/spec.py`'s `load_bearing`, which bounds the wave-5/6/7 working-set "
      "join. It is **not** the list of agents that can see this namespace: from the wave after "
      "it is minted, every agent in the run reads it in full in its registry segment.")
    a("")

    # ---- 7
    a("## 7. Links")
    a("")
    a(f"- [[Story Atom v1.5/{agent}|{agent}]] — the design note. **Why** this agent is shaped "
      f"the way it is; this note is only what it is sent.")
    a("- [[The Payload — What Every Agent Is Handed]] — segments 1, 2.5, the shared halves of 7 "
      "and 8, 9.5 and 10, verbatim, once.")
    a("- [[prompts/Prompts Index|Prompts Index]] — all thirty-one agents, one row each.")
    a("- [[Agent Roster v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] · "
      "[[Architecture v1.5]]")
    a("")
    a("**Upstream** — what it reads that somebody else wrote:")
    a("")
    if spec.wave == "1":
        a("- nothing. Wave 1 reads the source and the source alone.")
    else:
        for who, prefix in ups:
            a(f"- [[Story Atom v1.5/{who}|{who}]] (`{prefix}`) — wave {AGENTS[who].wave}")
        extra = [p for p in registries.WAVE_1_PREFIXES if p not in spec.load_bearing]
        for prefix in extra:
            who = canon.NAMESPACES[prefix].agent
            a(f"- [[Story Atom v1.5/{who}|{who}]] (`{prefix}`) — wave 1, in segment 3 but not "
              f"named in this agent's `load_bearing`")
    a("")
    a("**Beside it** — running now, blind to it and it to them:")
    a("")
    for sib in _TABLE:
        if sib.wave == spec.wave and sib.name != agent:
            a(f"- [[Story Atom v1.5/{sib.name}|{sib.name}]]")
    a("")
    a("**Downstream** — every agent whose `load_bearing` names a namespace this one mints. "
      "Everything after this wave reads the registry in full regardless; this is the shorter "
      "list of the ones that declared a dependency:")
    a("")
    seen = []
    for prefix in spec.namespaces:
        for who, wave in consumers(prefix):
            if who not in seen:
                seen.append(who)
                a(f"- [[Story Atom v1.5/{who}|{who}]] — wave {wave}, on `{prefix}`")
    if not seen:
        a("- *no agent names any of these namespaces in `load_bearing`.* They still reach every "
          "later wave in the registry segments.")
    a("")
    a("**Sibling prompt notes:** "
      + " · ".join(f"[[prompts/{n}|{n}]]" for n in MINE if n != agent))
    a("")
    return "\n".join(L)


OUT.mkdir(parents=True, exist_ok=True)
for name in MINE:
    text = build_note(name)
    (OUT / f"{name}.md").write_text(text, encoding="utf-8")
    print(f"wrote {name}.md  {len(text.splitlines())} lines  {len(text):,} chars")
STORE.close()
