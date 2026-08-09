"""Generate the five prompt notes: dlgx_agent + the four wave-3.5 agents.

Everything verbatim is READ OFF DISK and fenced, never retyped. Everything
structural is READ OFF THE CODE (`spec.py`, `assembly.py`, `roles.py`,
`registries.py`, `runner.py`) or off a real assembled payload, never assumed.

Re-run to refresh the notes against whatever the repo says at that moment.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(r"C:\Users\thriv\Documents\Project Box\0.creation engine\story-atom")
OUT = Path(
    r"C:\Users\thriv\Documents\Project Box\0.creation engine\Creation Engine"
    r"\06_planning\Story Atom v1.5\prompts"
)
sys.path.insert(0, str(REPO))

from storyatom.agents import roles
from storyatom.context.assembly import build
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import SCOPES, resolve_policy
from storyatom.store.db import Store
from storyatom.waves import runner as R
from storyatom.waves.spec import AGENTS

COMMIT = "8c30b5d"
PROMPTS = REPO / "agent_prompts"
PS = roles.default_prompts()

# --------------------------------------------------------------------------- #
# A real store + grid, so the segment table below is observed and not asserted.
# --------------------------------------------------------------------------- #

grid = Grid(rows=reflow("\n".join(f"Row {i}: the dock." for i in range(1, 400)),
                        "harbour.txt"), files=["harbour.txt"])
store = Store(Path(":memory:"), "harbour")
policy = resolve_policy("balanced", "full-feature", project="harbour", run="run1")
for cid, typ, wave, agent in [
    ("aes_a", "aes", "1", "aesthetic_agent"), ("vis_a", "vis", "1", "visuals_agent"),
    ("cul_a", "cul", "1", "cultures_agent"), ("spc_a", "spc", "1", "species_agent"),
    ("cast_ren", "cast", "2", "cast_agent"), ("age_ren_a", "age", "2", "cast_agent"),
    ("xtr_a", "xtr", "2", "cast_agent"), ("crd_a", "crd", "2", "cast_agent"),
    ("loc_a", "loc", "2", "location_agent"), ("subloc_a", "subloc", "2", "location_agent"),
    ("prop_a", "prop", "2", "prop_agent"), ("mode_a", "mode", "2", "prop_agent"),
    ("dlg_0001", "dlg", "2.5", "dialogue_agent"),
    ("chr_0001", "chr", "3", "chrono_agent"), ("lane_a", "lane", "3", "chrono_agent"),
    ("rel_0001", "rel", "3", "relation_agent"), ("fac_a", "fac", "3", "faction_agent"),
    ("nar_a", "nar", "3", "narrative_agent"), ("ke_a", "ke", "3", "narrative_agent"),
    ("cfl_a", "cfl", "3", "narrative_agent"), ("thm_a", "thm", "3", "thematic_agent"),
    ("lore_a", "lore", "3", "lore_agent"),
    ("dlgx_chr_0001_0001", "dlgx", "3.2", "dlgx_agent"),
    ("arc_ren", "arc", "3.5", "arc_agent"), ("vw_0001", "vw", "3.5", "viewer_agent"),
    ("mov_chr_0001_0001", "mov", "3.5", "movement_action_agent"),
    ("state_ren_x", "state", "3.5", "states_agent"),
    ("scene_0001", "scene", "4", "scene_agent"),
]:
    store.write_node(cid=cid, type=typ, wave=wave, authored_by=agent, run="run1", fields={})


class _FR:
    _ask = R.WaveRunner._ask


FR = _FR()

SEG_TITLE = {
    1.0: "SEG_SYSTEM", 2.0: "SEG_SOURCE", 2.5: "SEG_POLICY", 3.0: "SEG_WAVE1",
    4.0: "SEG_WAVE2", 4.5: "SEG_DIALOGUE", 5.0: "SEG_LENSES", 6.0: "SEG_CUT",
    7.0: "SEG_ROLE", 8.0: "SEG_MANDATE", 9.0: "SEG_SLICE", 9.5: "SEG_ANCHOR",
    10.0: "SEG_ASK",
}
ORDER = [1.0, 2.0, 2.5, 3.0, 4.0, 4.5, 5.0, 6.0, 7.0, 8.0, 9.0, 9.5, 10.0]
AUTHORED = {1.0, 2.5, 7.0, 8.0, 9.5, 10.0}


def observe(agent, slice_text="", ask="x"):
    p = build(store=store, grid=grid, agent=AGENTS[agent], policy=policy,
              slice_text=slice_text, ask=ask)
    present = {seg.index: seg for seg in p.segments}
    ns = {}
    for idx in (3.0, 4.0, 4.5, 5.0, 6.0):
        seg = present.get(idx)
        ns[idx] = ([ln.split()[1] for ln in seg.text.splitlines()
                    if ln.startswith("## ")] if seg else [])
    return p, present, ns


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8").rstrip("\n")


def fence(text: str, lang: str = "text") -> str:
    """Fence, widening the fence past any run of backticks inside the text."""
    longest = 0
    run = 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        longest = max(longest, run)
    bar = "`" * max(3, longest + 1)
    return f"{bar}{lang}\n{text}\n{bar}"


def link_design(agent: str) -> str:
    return f"[[Story Atom v1.5/{agent}|{agent}]]"


# A concurrent workflow owns these three; their prompt notes do not exist yet, so
# linking at `prompts/<agent>` would be a broken link in every note that names
# them. They are linked to their design notes instead until the prompt notes land.
OWED = ("chrono_agent", "beat_agent", "frame_agent")


def link_prompt(agent: str) -> str:
    if agent in OWED:
        return f"[[Story Atom v1.5/{agent}|{agent}]]"
    return f"[[prompts/{agent}|{agent}]]"


# --------------------------------------------------------------------------- #
# Per-agent copy
# --------------------------------------------------------------------------- #

INTRO = {
    "dlgx_agent": """`dlgx_agent` runs alone at **wave 3.2**, the one wave in the system a freedom tier
gates outright. It is the only agent that writes words a character says: `dialogue_agent`
extracted every line the source put on the page at wave 2.5, and this wave writes the lines the
source narrated away. Its unit is an **exchange** — a contiguous run of `chr_` events with the
same people in it — and an exchange is a fan-out unit, not a node, so it mints nothing and
appears in no namespace. It owns `dlgx_`, and every id in it hangs off the `chr_` its line is
spoken inside.""",
    "arc_agent": """`arc_agent` is one of the four **wave-3.5** cross-reading lenses, running blind beside
`viewer_agent`, `movement_action_agent` and `states_agent`. Its unit is **one `cast_`** — it fans
out one call per declared character — and it answers what is different about that person by the
end and exactly where it turned. It owns `arc_`, one arc per person, and it authors no event, no
relation and no appearance: the whole output is a reading laid over anchors wave 3 already
minted.""",
    "viewer_agent": """`viewer_agent` is one of the four **wave-3.5** cross-reading lenses, running blind beside
`arc_agent`, `movement_action_agent` and `states_agent`. It has **no fan-out** — one call, the
whole event set — and it answers what the audience has been given and when, one entry per chrono
event, in story order. It owns `vw_`, an ordinal namespace that does not set its own sequence: it
borrows chrono's, so `vw_0117` annotates `chr_0117` and nothing else.""",
    "movement_action_agent": """`movement_action_agent` is one of the four **wave-3.5** cross-reading lenses, running blind
beside `arc_agent`, `viewer_agent` and `states_agent`. Its unit is **one `chr_` event** — it fans
out one call per indexed event — and it answers who does what, where they move, how, and in what
manner. It owns `mov_`, minted under the event the call was handed, and it authors motion *before*
the medium decides, so every scope samples one authored motion rather than deriving its own.""",
    "states_agent": """`states_agent` is one of the four **wave-3.5** cross-reading lenses, running blind beside
`arc_agent`, `viewer_agent` and `movement_action_agent`. It has **no fan-out** — one call over the
whole cast — and it answers what each person is wearing at each moment the story visibly changes
them. It owns `state_`, one entry per appearance, each owned by a `cast_` and nested under an
`age_`. The list of state names is fixed by `cast_agent` at wave 2; this agent writes them out and
declares none of its own.""",
}

EMITS = {
    "dlgx_agent": """`dlgx_agent` mints in **`dlgx_` and nowhere else**, and `dlgx_` is an owned sequence: its
owner is the `chr_` the line is spoken inside, so the only legal id shape is
`dlgx_chr_0031_0001` — the event id in full, then the line's four-digit place inside that event,
counting from `0001` and restarting in the next event. A bare `dlgx_0004` is refused, because
every exchange in the piece is being written at the same instant by a call that cannot see this
one, and all of them would count to `0001`.

Its **roster call mints nothing at all.** That call answers under `roster[]`, `nodes[]` is empty,
and each row numbers itself with an **integer** under `exchange` — never `"exchange_03"`, never
`"ex_0001"`, because that is the shape of an ordinal id and something sweeping for ids would go
hunting for the node behind it. `spec.py` carries this as `roster_emits = ROSTER_PLAN` and
`roster_unit = "exchange"`; the alternative, `roster_emits = NODES`, is what `location_agent` has.
Leaving the column unstated is what once put twelve `dlgx_ex_0001`-shaped ids into a live graph.

Under **STRICT the wave is not called** — `agents_for("3.2", policy)` returns an empty list, no
payload is assembled and no call is billed. The emptiness of `dlgx_` is how a STRICT run is
verified, which is why the tier gates the dispatch rather than the answer: an agent that ran and
chose to emit nothing would be indistinguishable from one that ran and drifted.

Downstream, `dlgx_` is load-bearing for `arc_agent`, `viewer_agent` and `states_agent` at 3.5,
`beat_agent` and `panel_agent` at 5, `frame_agent` at 6 and `sfx_agent` at 7.""",
    "arc_agent": """`arc_agent` mints in **`arc_` and nowhere else**. It is a *named* namespace, not an owned
sequence and not an ordinal, so the ask carries no id-space sentence for it — there is no
`0001` for two parallel calls to collide on. One arc per `cast_`, and the slug is **copied off
the cast `cid`, never re-derived** from the person's name: `arc_ren` for `cast_ren`,
`arc_ren_smith` for `cast_ren_smith`. A second arc for a later phase of the same person is not a
second id; it is more turns on the one arc.

It points at other agents' ids and mints none of them — `state_` ids in `states_crossed[]`,
`rel_` ids in `relations_moved[]` and `standing_moved[]`, `chr_` ids in `turns[]`, `fac_` ids it
resolved itself by matching a membership edge's `statement` against the `fac_` registry.

**Nothing in the v1.5 roster reads `arc_`.** No `AgentSpec.load_bearing` in `waves/spec.py` names
it, so the arcs land in the graph and the package rather than in another agent's payload. That is
a fact about the table as it stands at `""" + COMMIT + """`, worth knowing before assuming a
downstream consumer exists.""",
    "viewer_agent": """`viewer_agent` mints in **`vw_` and nowhere else**. `vw_` is ordinal but it does **not set its
own sequence** — it borrows chrono's, so the number *is* the event's number: `vw_0117` annotates
`chr_0117`, and where `chr_0118` does not exist, `vw_0118` must not exist either. Because
`canon.NAMESPACES["vw_"].owned_sequence` is `False` and this agent has no fan-out, the ask carries
no id-space sentence at all; the binding on the numbering is the role prompt's, not the runner's.

A re-trace after a cut does **not** re-emit an id: it takes the next free ordinals past the last
one the story-order trace minted and carries `retrace_of` naming the `vw_` it re-reads.

Downstream, `vw_` is load-bearing for all three wave-4 branches — `scene_agent`, `cuts_agent` and
`page_agent` — which is the whole reason this lens runs *before* segmentation rather than
reporting on it.""",
    "movement_action_agent": """`movement_action_agent` mints in **`mov_` and nowhere else**. `mov_` is an owned sequence whose
owner is `chr_`, and because this agent's fan-out target *is* a `chr_` id, the runner computes the
first legal id and puts it in the ask: `mint mov_chr_0002_0001 upward`. That sentence is
`runner._id_space` resolving `canon.mint_owned_ordinal("mov_", <target>, 1)`, and it exists
because a run once emitted 104 motions, landed 57, and wrote `mov_0001` fifteen times with nothing
reported.

A motion that spans two events is minted **under the event the call was handed** and names both in
`chr_events[]`. The owner in the id is the call that authored the motion; `chr_events[]` is what
the motion covers.

Downstream, `mov_` is the most widely read namespace this note-set covers: `scene_agent`,
`cuts_agent` and `page_agent` at wave 4, `beat_agent` and `panel_agent` at 5, `frame_agent` at 6,
and `blocking_agent`, `sfx_agent` and `state_tracker_agent` at 7.""",
    "states_agent": """`states_agent` mints in **`state_` and nowhere else**. `state_` is owned by `cast_` and named
for the **moment**, never the garment: `state_ren_comes_in_from_rain`, not `state_ren_oilskin` and
never `state_ren_2`. The owner segment is copied off the parent's declared `cid` exactly as
`cast_agent` wrote it — under `cast_ren_smith` the id is
`state_ren_smith_comes_in_from_rain`, and re-slugifying the person's name produces a
well-formed id that resolves to a different person or to nobody.

`canon.NAMESPACES["state_"].owned_sequence` is `False` and this agent has no fan-out, so the ask
carries no id-space sentence: there is no counter for parallel calls to collide on, because there
are no parallel calls.

**No `state_` is ever minted for an `xtr_` or a `crd_`**, and **no state name this agent invents**
— the list is fixed by `cast_agent` at wave 2 and an appearance cast did not name is a gap to
report, not an id to mint.

Downstream, `state_` is load-bearing for `frame_agent` at 6 and `state_tracker_agent` at 7.
`arc_agent` points at `state_` ids in `states_crossed[]` from the call running beside this one,
constructing them from the names `cast_agent` declared rather than reading this registry.""",
}

# (upstream, downstream) prose per agent
NEIGHBOURS = {
    "dlgx_agent": (
        f"""**Upstream** — everything `dlgx_agent` composes against was written before it ran.
{link_prompt('cast_agent')} declares each speaker's four voice qualities and the `xtr_`/`crd_`
tiers an ambient line may be attributed to. {link_prompt('dialogue_agent')} (wave 2.5) produced
the `dlg_` extract, which is both the corpus this agent matches and the thing it may never edit.
The six wave-3 lenses complete the brief: {link_prompt('chrono_agent')} for the events an
exchange covers, {link_prompt('relation_agent')} for who is owed deference,
{link_prompt('faction_agent')} for what a person is inside, and {link_prompt('narrative_agent')}
for the `nar_` threads and the `cfl_` an exchange is really about.""",
        f"""**Downstream** — `dlgx_` is read as evidence by three of the four wave-3.5 lenses:
{link_prompt('arc_agent')}, {link_prompt('viewer_agent')} and {link_prompt('states_agent')}
(with the standing caution that a line authored here is *not* the page speaking, so a wardrobe
lifted off one may not be called `stated`). Past that it is load-bearing for `beat_agent` and
`panel_agent` at wave 5, `frame_agent` at wave 6 and `sfx_agent` at wave 7. Every one of those
places `dlgx_` ids exactly as it places a `dlg_`.""",
    ),
    "arc_agent": (
        f"""**Upstream** — {link_prompt('relation_agent')} is what this lens actually needs: every
`rel_` with this character as an endpoint, with its `span`. {link_prompt('cast_agent')} supplies
the personality the change is measured from and the state *names* the arc points at,
{link_prompt('chrono_agent')} the events the spans resolve against, {link_prompt('faction_agent')}
the standings a membership edge's `statement` is matched to, and
{link_prompt('dialogue_agent')} plus {link_prompt('dlgx_agent')} the lines relations move in.""",
        f"""**Downstream** — nothing in the v1.5 roster reads `arc_`; no `load_bearing` column names it.
Its **siblings** are the three lenses running blind beside it right now —
{link_prompt('viewer_agent')}, {link_prompt('movement_action_agent')} and
{link_prompt('states_agent')} — and the role prompt forbids reading any of them. The join happens
afterwards, on the `chr_` ids they all cite.""",
    ),
    "viewer_agent": (
        f"""**Upstream** — {link_prompt('chrono_agent')}'s index with its lanes is what the trace walks.
{link_prompt('narrative_agent')} says which thread a disclosure belongs to,
{link_prompt('lore_agent')} supplies the contested accounts that are the sharpest kind of
withholding, {link_prompt('relation_agent')} says who could plausibly know what, and
{link_prompt('dialogue_agent')} plus {link_prompt('dlgx_agent')} say what was actually said
aloud — an authored line discloses exactly as a quoted one does.""",
        f"""**Downstream** — all three wave-4 branches read `vw_`: {link_prompt('scene_agent')},
{link_prompt('cuts_agent')} and {link_prompt('page_agent')}. That is the point of running before
segmentation — the cut can reorder disclosure deliberately rather than discovering the
consequence afterwards. Its **siblings**, unreadable from here, are
{link_prompt('arc_agent')}, {link_prompt('movement_action_agent')} and
{link_prompt('states_agent')}.""",
    ),
    "movement_action_agent": (
        f"""**Upstream** — {link_prompt('chrono_agent')} supplies the events, the lanes and the gaps a
`required` motion fills. {link_prompt('cast_agent')} says who is capable of what,
{link_prompt('location_agent')} supplies the `loc_` wrap that says what a body can cross,
{link_prompt('prop_agent')} what is handled, and {link_prompt('relation_agent')} decides *how* a
handover is performed. {link_prompt('dialogue_agent')} and {link_prompt('dlgx_agent')} give the
lines that land inside an action.""",
        f"""**Downstream** — `mov_` reaches further than anything else at this wave.
{link_prompt('scene_agent')}, {link_prompt('cuts_agent')} and {link_prompt('page_agent')} read it
at wave 4; `beat_agent` and {link_prompt('panel_agent')} at 5; `frame_agent` at 6 **samples**
it rather than extending it; and {link_prompt('blocking_agent')}, {link_prompt('sfx_agent')} and
{link_prompt('state_tracker_agent')} read it at 7 — `sfx_agent` is bound to point every effect at
a `mov_` id, so a contact left out of `description` is either a sound invented downstream or a
motion fabricated to license one. Its **siblings** are {link_prompt('arc_agent')},
{link_prompt('viewer_agent')} and {link_prompt('states_agent')}.""",
    ),
    "states_agent": (
        f"""**Upstream** — {link_prompt('cast_agent')} fixes the state *names*, their causes in a phrase
and the `age_` each hangs under; nothing new is declared here.
{link_prompt('cultures_agent')} and {link_prompt('faction_agent')} supply the two four-slot
registers a wardrobe is lifted from where the page is silent — the same four slots, so a register
reads into a state without translation. {link_prompt('chrono_agent')} supplies the events a
`cause` points at, {link_prompt('species_agent')} the `baseline_form` this lens must *not* write
again, and {link_prompt('prop_agent')} the `carried[]` ids. It is the one lens at this wave that
reads the source, and it reads it for one thing: what is described on the page.""",
        f"""**Downstream** — {link_prompt('frame_agent')} composes from `state_`, which is why the
body-boundary rule matters so much here: a third description of a body written by this lens is
the one that reaches the picture. {link_prompt('state_tracker_agent')} at wave 7 decides which
state each person is in across a chunk's frames, which is why `cause` has to name `chr_` ids and
not just read well. {link_prompt('arc_agent')} points at these entries through
`states_crossed[]` — from the call running blind beside this one, constructing the ids off the
names cast declared. Its **siblings** are {link_prompt('arc_agent')},
{link_prompt('viewer_agent')} and {link_prompt('movement_action_agent')}.""",
    ),
}


def slice_note(agent: str) -> str:
    """What segment 9 actually is for this agent, in one paragraph, from the code."""
    spec = AGENTS[agent]
    if agent == "dlgx_agent":
        return (
            "**Two shapes, and the roster call has no segment 9 at all.** "
            "`runner._targets` returns `[None]` for a `roster_then_each` agent, `_slice` "
            "returns `\"\"` for a `None` target, and `assembly.build` omits an empty "
            "segment rather than emitting a bare heading — so the roster call's payload "
            "runs 1, 2, 2.5, 3, 4, 4.5, 5, 7, 8, 9.5, 10 with nothing at 9. Every call "
            "behind it carries a segment 9 rendered by `runner._render_plan`: **the whole "
            "roster with this row arrowed**, then this row's fields. The whole roster and "
            "not just the row, because where this exchange ends is the same question as "
            "where the next one starts."
        )
    if agent == "arc_agent":
        return (
            "Segment 9 is **the one `cast_` node this call is about**, as the store holds "
            "it — `runner._node_lines`: the cid, every non-audit field in the order "
            "`cast_agent` wrote them, the body, then its outbound edges. Nothing is "
            "resolved beside it: `runner.WORKING_SET_WAVES` is `(\"5\", \"6\", \"7\")`, so "
            "wave 3.5 gets no working-set join, and the role prompt is right that segment "
            "9 holds *one `cast_` id* and no more."
        )
    if agent == "movement_action_agent":
        return (
            "Segment 9 is **the one `chr_` node this call is about**, as the store holds it "
            "— `runner._node_lines`: the cid, every non-audit field (so `chrono_agent`'s "
            "`grain_check` is not forwarded), the body, then its outbound edges. No "
            "working-set join: `runner.WORKING_SET_WAVES` is `(\"5\", \"6\", \"7\")`."
        )
    return (
        "**There is no segment 9.** This agent's `fanout` is `none`, so `runner._targets` "
        "returns `[None]`, `runner._slice` returns `\"\"` for a `None` target, and "
        "`assembly.build` omits an empty segment rather than emitting a bare heading — "
        "\"a call with nothing in its slice is a call about the whole payload, and "
        "`# YOUR SLICE` with nothing under it reads as material that went missing\". The "
        "payload runs 1, 2, 2.5, 3, 4, 4.5, 5, 7, 8, 9.5, 10."
    )


# Places the role prompt's own \"what you are reading\" table disagrees with the
# payload. Verified against an assembled payload, one entry per real difference.
DISCREPANCY = {
    "dlgx_agent": [
        "The table lists segments 1, 2, 3, 4, 4b, 5, 7, 8, 9, 10 and **does not mention "
        "segment 2.5 or segment 9.5**. Both arrive. 2.5 is the resolved run policy, read "
        "once as run framing before the registries; 9.5 is this agent's own job restated, "
        "derived from segment 7, immediately before the ask.",
        "Row 4b promises \"every `dlg_`, in full\", and that is exactly right — **`dlgx_` "
        "is excluded from this agent's segment 4.5**. `registries._available` admits a "
        "prefix only where its wave is *strictly* earlier, and `dlgx_` carries wave 3.2, "
        "so this agent does not read its own registry. From 3.5 on, segment 4.5 carries "
        "both blocks.",
        "Row 9 reads \"the exchange roster, then this one exchange\" — true of every call "
        "except the roster call itself, which has no segment 9.",
    ],
    "arc_agent": [
        "The table lists 1, 2, 3, 4, 4b, 5, 7, 8, 9, 10 and **does not mention segment "
        "2.5 or segment 9.5**. Both arrive.",
        "Row 5 names `rel_`, `chr_`/lanes, `thm_`, `fac_`, `nar_`. Segment 5 is not "
        "filtered per agent: it carries **every** wave-3 namespace — `chr_`, `lane_`, "
        "`rel_`, `fac_`, `nar_`, `ke_`, `cfl_`, `thm_`, `lore_` — complete. The row names "
        "what this lens *needs*, not what arrives.",
    ],
    "movement_action_agent": [
        "The table lists 1, 2, 3, 4, 4b, 5, 7, 8, 9, 10 and **does not mention segment "
        "2.5 or segment 9.5**. Both arrive.",
        "The opening line and row 9 both say \"one call per chrono event, **or per short "
        "run of events sharing a location**\". The roster has no such shape: `fanout` is "
        "`per_entity` over `chr_`, `runner._targets` returns one target per `chr_` node in "
        "registry order, and one target is exactly one call. **Every call is one event.** "
        "There is no mechanism anywhere in `waves/` that groups events into a run.",
        "Row 5 names `chrono_index` and `rel_`. Segment 5 carries every wave-3 namespace, "
        "complete — `chr_`, `lane_`, `rel_`, `fac_`, `nar_`, `ke_`, `cfl_`, `thm_`, "
        "`lore_`.",
        "The prompt says `dlg_` and `dlgx_` \"give you the lines that land inside an "
        "action\", and both registries do arrive at segment 4.5 — but **neither prefix is "
        "in this agent's `load_bearing`** in `waves/spec.py` (`('chr_', 'loc_', 'cast_', "
        "'rel_')`). Nothing breaks today, because segment 4.5 is delivered by wave and not "
        "by that column; it would matter if this agent ever moved to a wave that builds a "
        "working set, which filters strictly on `load_bearing`. It is the same class of "
        "gap the `subloc_` note in `spec.py` records for `blocking_agent`.",
    ],
    "viewer_agent": [
        "The table lists 1, 2, 3, 4, 4b, 5, 7, 8, 9, 10 and **does not mention segment "
        "2.5 or segment 9.5**. Both arrive.",
        "Row 9 promises \"your slice — a run of `chr_` events, with the `holds[]` carried "
        "in from the previous run\", and the prompt repeats it: *\"Where it is a run, the "
        "previous run's `holds[]` arrives with the slice.\"* **No segment 9 arrives at "
        "all.** `fanout` is `none`, so there is one call, its target is `None`, and "
        "`_slice` returns the empty string. There is no chunked mode for this agent in the "
        "roster and no code path that would carry a `holds[]` between calls — the "
        "instruction to *continue that list, do not restart it* describes a fan-out that "
        "does not exist. In practice the agent has the whole `chr_` registry at segment 5 "
        "and one call over all of it, which is the shape the ask states.",
        "Row 5 names `chrono_index`, `nar_`, `lore_`, `rel_`, `thm_`. Segment 5 carries "
        "every wave-3 namespace, complete.",
    ],
    "states_agent": [
        "The table lists 1, 2, 3, 4, 4b, 5, 7, 8, 9, 10 and **does not mention segment "
        "2.5 or segment 9.5**. Both arrive.",
        "Row 9 promises \"your slice — the cast list this call covers\", and the opening "
        "line calls the agent \"Grouped\". **No segment 9 arrives.** `fanout` is `none`: "
        "one call, target `None`, `_slice` returns the empty string. The cast list this "
        "call covers is the whole `cast_` registry, which is at segment 4 in full — so "
        "nothing is missing, but nothing arrives at 9 either, and the ask says *this is "
        "your only call*.",
        "Row 5 names `fac_`, `rel_`, `chrono_index`. Segment 5 carries every wave-3 "
        "namespace, complete.",
        "`load_bearing` for this agent names `source` alongside five prefixes. `source` is "
        "not a namespace — `working_set.prefixes_for` drops it — and it is the honest entry "
        "here, because this is the one wave-3.5 lens whose role prompt tells it to read "
        "segment 2 for what is described on the page.",
    ],
}


def build_note(agent: str) -> str:
    spec = AGENTS[agent]
    is_dlgx = agent == "dlgx_agent"

    # observed payloads
    if is_dlgx:
        p_no, present_no, ns_no = observe(agent, "", FR._ask(spec, None))
        p_yes, present_yes, ns_yes = observe(agent, "roster...", FR._ask(spec, "exchange 2"))
        present = present_yes
        ns = ns_yes
        slice_arrives = "on every call **except the roster call**"
    elif spec.fanout == "per_entity":
        tgt = "cast_ren" if agent == "arc_agent" else "chr_0001"
        p_yes, present, ns = observe(agent, f"{tgt}\n  ...", FR._ask(spec, tgt))
        slice_arrives = "yes"
    else:
        p_yes, present, ns = observe(agent, "", FR._ask(spec, None))
        slice_arrives = "**no**"

    what = {
        1.0: "The generic system framing. Identical for every agent in the system, and the "
             "whole of the system message — it appears nowhere in the user turn.",
        2.0: f"The coordinate-normalised source, **whole**, at full width. Segment 2 is never "
             f"trimmed for anybody: an agent with a shortened source would be an agent with its "
             f"own prefix, paying full price to see less."
             + (" This lens reads it — the one at this wave that does — for what is described "
                "on the page." if agent == "states_agent" else
                "  This lens does not work from it; it is here because segments 1–6 are shared."
                if agent in ("arc_agent", "viewer_agent") else
                " Read for coordinates to point into, not as working material."
                if agent == "movement_action_agent" else ""),
        2.5: "The resolved run policy — scope, freedom tier, bands, budget, invention "
             "permissions. Byte-identical for every agent in the run: it is composed from the "
             "policy and the source size and from nothing about the agent.",
        3.0: "Wave-1 registries, complete: " + ", ".join(f"`{x}`" for x in ns[3.0]) + ".",
        4.0: "Wave-2 registries, complete: " + ", ".join(f"`{x}`" for x in ns[4.0]) + ".",
        4.5: "The dialogue segment, as " + ("**one** block" if len(ns[4.5]) == 1 else "**two** blocks")
             + ", never merged: " + ", ".join(f"`{x}`" for x in ns[4.5]) + ".",
        5.0: "Wave-3 registries, complete: " + ", ".join(f"`{x}`" for x in ns[5.0]) + ".",
        6.0: "",
        7.0: "This agent's role prompt — §3 below, verbatim — plus any scope overlay, the "
             "freedom tier's own directive file, and the standing instruction, in that order.",
        8.0: "The output mandate, composed from this agent's row in `waves/spec.py`, with the "
             "worked example at §5 fenced onto the end of it.",
        9.5: "This agent's job restated in the recency slot, **derived mechanically from the "
             "assembled segment 7** — its opening line, its first named failure, and its "
             "namespace read off the spec.",
        10.0: "The ask, one line. §6 below carries the exact text.",
    }
    # per-agent 4.5 nuance
    if is_dlgx:
        what[4.5] += (" `dlgx_` is **absent** — `registries._available` admits a prefix only "
                      "where its wave is strictly earlier than this one, and `dlgx_` is wave "
                      "3.2. This agent does not read its own registry.")
    else:
        what[4.5] += (" `dlg_` is what the source said; `dlgx_` is what `dlgx_agent` authored at "
                      "wave 3.2, and it is empty under STRICT because the wave was never called. "
                      "Collapsing them would let a coverage read count invented lines as source "
                      "coverage.")
    what[6.0] = ("**Absent.** `registries.wave_registries` emits a segment only past the wave it "
                 "names, and the cut so far is `after=\"4\"`. Nothing has been segmented yet.")

    rows = []
    for idx in ORDER:
        seg = present.get(idx)
        title = SEG_TITLE[idx]
        kind = "authored" if idx in AUTHORED else "artifact"
        if idx == 9.0:
            arrives = slice_arrives
            body = slice_note(agent)
        elif seg is None:
            arrives = "**no**"
            body = what[idx]
        else:
            arrives = "yes"
            body = what[idx]
        rows.append(f"| `{idx:g}` | `{title}` | {arrives} | {kind} | {body} |")

    lb = ", ".join(f"`{x}`" for x in spec.load_bearing)
    from storyatom.context import working_set as _ws
    pf = ", ".join(f"`{x}`" for x in _ws.prefixes_for(spec.load_bearing)) or "—"

    # ---- overlays -------------------------------------------------------
    overlays = []
    for scope_name in SCOPES:
        pol = resolve_policy("balanced", scope_name, project="p", run="r")
        path = PS.overlay_path(agent, pol)
        if path.is_file():
            overlays.append((scope_name, path))

    if overlays:
        ov_lines = [
            "An overlay is appended **below** the role prompt inside segment 7 — "
            "`PromptSet.role_prompt` joins `[role, overlay, freedom, standing]` in that order — "
            "so the agent reads both, and where they disagree the overlay is the later word "
            "without the role prompt being contradicted or removed. Every overlay below opens "
            "by saying so itself.",
            "",
            "Which one loads is decided by `policy.scope.overlay_dir()`. There is **no overlay "
            "for `full-feature` or `feature-length`**: under those scopes segment 7 is the role "
            "prompt, the freedom file and the standing instruction, and nothing else.",
            "",
        ]
        for scope_name, path in overlays:
            ov_lines += [
                f"### `{scope_name}` — `agent_prompts/scope/{path.parent.name}/{path.name}`",
                "",
                fence(read(path), "markdown"),
                "",
            ]
        overlay_block = "\n".join(ov_lines).rstrip()
    else:
        overlay_block = (
            "**There is no scope overlay for this agent, under any scope.** "
            "`agent_prompts/scope/` holds overlay directories for `short-film`, `comic` and "
            "`trailer`, and none of them contains a `" + agent + ".md`, so "
            "`PromptSet.overlay_path` finds no file and `role_prompt` appends nothing. "
            "Segment 7 is the role prompt above, then the freedom tier's own file, then the "
            "standing instruction — see [[The Payload — What Every Agent Is Handed]] for both "
            "of those, verbatim and identical for every agent.\n\n"
            "This agent **is** `scope_sensitive` (`" + str(spec.scope_sensitive) + "` in "
            "`waves/spec.py`), and that is a different thing: it means its artifacts are filed "
            "per medium and its registry reads are filtered by scope, not that it is re-briefed "
            "per medium. The scope reaches it through segment 2.5 and through the `chr_` index "
            "it reads, which `chrono_agent` cut to the medium's own event grain."
        )

    # ---- asks -----------------------------------------------------------
    if is_dlgx:
        ask_block = (
            "Two asks, because this agent runs in two shapes. Both are built by "
            "`runner.WaveRunner._ask`.\n\n"
            "**The roster call** (`target` is `None`):\n\n"
            + fence(FR._ask(spec, None)) +
            "\n\n**Every call behind it** (`target` is the plan label, e.g. `exchange 2`). The "
            "tail from `runner._id_space` is on it because `dlgx_` is an owned sequence whose "
            "owner — the `chr_` — is *not* the fan-out unit, so what the call owns is a **shape** "
            "rather than one computable id:\n\n"
            + fence(FR._ask(spec, "exchange 2"))
        )
    elif spec.fanout == "per_entity":
        tgt = "cast_ren" if agent == "arc_agent" else "chr_0002"
        extra = (
            "\n\nNo id-space sentence: `runner._id_space` emits one only for a namespace with "
            "`owned_sequence` set, and `arc_` is a *named* namespace. There is no counter two "
            "parallel calls could collide on."
            if agent == "arc_agent" else
            "\n\nThe id-space sentence is computed, not written: `runner._id_space` reads "
            "`canon.NAMESPACES[\"mov_\"].owner_prefix` (`chr_`), sees that the target starts "
            "with it, and calls `canon.mint_owned_ordinal(\"mov_\", target, 1)`."
        )
        ask_block = (
            f"One ask, once per target. `runner.WaveRunner._ask` with `target={tgt!r}`:\n\n"
            + fence(FR._ask(spec, tgt)) + extra
        )
    else:
        ask_block = (
            "One ask, and this is the branch `runner.WaveRunner._ask` falls through to for an "
            "agent with no fan-out. It is the sentence that replaced the continuation loop:\n\n"
            + fence(FR._ask(spec, None)) +
            "\n\nNo id-space sentence — `runner._id_space` returns `\"\"` when there is no "
            "target, because there are no siblings to be told apart from."
        )

    anchor = roles.role_anchor(agent, roles.role_prompt(agent, policy))

    example_path = PS.example_path(agent)
    example = read(example_path)

    disc = "\n".join(f"- {d}" for d in DISCREPANCY[agent])
    up, down = NEIGHBOURS[agent]

    fanout_desc = {
        "none": "`none` — one call, and the ask says so",
        "per_entity": f"`per_entity` over `{spec.fanout_over}` — one call per node in that registry",
        "roster_then_each": "`roster_then_each` — one roster call, then one call per unit the roster declared",
    }[spec.fanout]

    return f"""---
tags: [story-atom/v1.5, prompts, agent/{agent}, wave/{spec.wave}]
aliases: ["{agent} prompt"]
---

# `{agent}` — the prompt, verbatim

> [!abstract] What this note is
> The **operational** note for `{agent}`: everything a person wrote that reaches this agent, and
> exactly which run-produced registries arrive in which segment. It reproduces no artifact,
> because an artifact changes every run.
> The **design** note — why the agent is shaped this way — is {link_design(agent)}.
> Everything shared with the other twenty-nine agents is
> [[The Payload — What Every Agent Is Handed]].

> [!info] Provenance
> Verbatim text read off `agent_prompts/` at commit `{COMMIT}`. Structure read off
> `storyatom/waves/spec.py`, `storyatom/context/assembly.py`, `storyatom/context/registries.py`,
> `storyatom/agents/roles.py` and `storyatom/waves/runner.py`, and **checked against a real
> payload** assembled with `assembly.build`.

---

## 1 · What this agent is for

{INTRO[agent]}

| | |
|---|---|
| Wave | `{spec.wave}` |
| Kind | `{spec.kind}` |
| Model | `{spec.model}` — derived from the wave in `_spec`, never chosen per agent |
| Fan-out | {fanout_desc} |
| Emits | `{spec.emits}` |
| Mints | {", ".join(f"`{n}`" for n in spec.namespaces) or "nothing"} |
| Scope-sensitive | `{spec.scope_sensitive}` |
| Freedom-gated | `{spec.freedom_gated}`{" — **under STRICT no call is made at all**" if spec.freedom_gated else ""} |
| Reads images | `{spec.reads_images}` — passing one to this agent raises in `assembly.build` |
| `load_bearing` | {lb} |
| Scope overlay files | {", ".join(f"`{s}`" for s, _ in overlays) if overlays else "none"} |
| Worked example | `agent_prompts/examples/{agent}.json` |

---

## 2 · What it is handed

The thirteen segments, in the order `assembly.SEGMENT_ORDER` emits them. **Authored** segments are
the same on every run and are reproduced in this folder — the shared ones in
[[The Payload — What Every Agent Is Handed]], this agent's own in §3–§6 below. **Artifact**
segments are produced by this run and are named, never reproduced.

| # | Name | Arrives | Kind | What is in it for `{agent}` |
|---|---|---|---|---|
{chr(10).join(rows)}

### The registries arrive by wave, not by `load_bearing`

`load_bearing` for this agent is {lb}, which resolves through
`working_set.prefixes_for` to {pf}. **For this agent that column filters nothing.**
`runner.WORKING_SET_WAVES` is `("5", "6", "7")`, so the working-set join at segment 9 does not run
at wave {spec.wave}; segments 3, 4, 4.5 and 5 are supplied by
`registries.wave_registries` on one rule — *a registry carries only namespaces minted by waves
strictly earlier than this one* — and every one of them arrives **complete**. `load_bearing` here
is `Context Assembly §2` transcribed — documentation of what this agent depends on. It is not a
gate anything applies at this wave.

Each registry block also carries this sentence verbatim, which is what makes an empty namespace
a claim rather than a silence:

{fence('These registries are complete. Nothing has been summarised, ranked, shortened or left out — if an entity is not here, no agent declared it.')}

The one omission is at the field layer and is declared beside the namespace it happened in:
a field `canon.is_audit_field` recognises — `chrono_agent`'s `grain_check`, anything named
`audit_…` — is not forwarded, and `registries._block` prints the withheld names.

### Where the role prompt's own table disagrees with the payload

The role prompt below carries a *What you are reading* table. It is the agent's own account and it
is not exactly what arrives. Verified against an assembled payload:

{disc}

None of these is a fault in the prompt's substance; they are what a payload note is for.

---

## 3 · The role prompt, verbatim and entire

`agent_prompts/roles/{agent}.md`. This is the file, whole, every line — the first of the four
pieces `PromptSet.role_prompt` joins into segment 7.

{fence(read(PS.role_path(agent)), "markdown")}

---

## 4 · The scope overlay

{overlay_block}

---

## 5 · The worked example, verbatim

`agent_prompts/examples/{agent}.json`, embedded verbatim — never re-serialised — at the **end** of
segment 8, under the heading `## A worked answer — \\`{agent}\\``. What is checked is that it parses;
a file that does not raises `MalformedExample` before the call is billed.

{fence(example, "json")}

---

## 6 · Segment 9.5 and segment 10

### The role anchor, as it is actually rendered

Segment 9.5 is **not authored** — `roles.role_anchor` derives it from the assembled segment 7 that
this same call is carrying, so it cannot summarise a prompt the call does not hold. Rendered under
the heading `# YOUR JOB, RESTATED`, this is what `{agent}` gets:

{fence(anchor, "markdown")}

### The ask

{ask_block}

---

## 7 · What it emits

{EMITS[agent]}

---

## 8 · Links

{up}

{down}

**Shared and structural** — [[The Payload — What Every Agent Is Handed]] ·
[[Prompts Index]] · [[Agent Roster v1.5]] · [[Context Assembly v1.5]] ·
[[Canon and Naming v1.5]] · [[Architecture v1.5]]

**This agent's design note** — {link_design(agent)}, which says *why* it is shaped this way.
"""


for agent in ("dlgx_agent", "arc_agent", "movement_action_agent", "states_agent",
              "viewer_agent"):
    text = build_note(agent)
    path = OUT / f"{agent}.md"
    path.write_text(text, encoding="utf-8")
    print(f"wrote {path}  {len(text)} chars  {len(text.splitlines())} lines")
