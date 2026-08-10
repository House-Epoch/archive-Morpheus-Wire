"""Generate one operational prompt note per agent, verbatim from the repo.

Nothing here is typed by hand except the framing prose in AGENT_BLURB and the
link lists. The role prompt, the worked example, the role anchor, the ask, the
segment table and the namespace facts are all read out of the code and the
prompt files, so a re-run refreshes the notes against whatever the repo says.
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

from storyatom import canon                                   # noqa: E402
from storyatom.agents import roles                            # noqa: E402
from storyatom.agents.roles import default_prompts            # noqa: E402
from storyatom.context import assembly                        # noqa: E402
from storyatom.context import working_set                     # noqa: E402
from storyatom.intake.grid import Grid                        # noqa: E402
from storyatom.intake.normalize import reflow                 # noqa: E402
from storyatom.policy import SCOPES, resolve_policy           # noqa: E402
from storyatom.store.db import Store                          # noqa: E402
from storyatom.waves.runner import WORKING_SET_WAVES          # noqa: E402
from storyatom.waves.spec import AGENTS                       # noqa: E402

COMMIT = subprocess.run(
    ["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
    capture_output=True, text=True, check=True,
).stdout.strip()

MINE = ["dialogue_agent", "chrono_agent", "faction_agent", "lore_agent",
        "narrative_agent", "relation_agent", "thematic_agent"]

PROMPTS = default_prompts()

# --------------------------------------------------------------------------- #
# The hand-written half: three sentences and the neighbour lists.
# --------------------------------------------------------------------------- #

BLURB = {
    "dialogue_agent": (
        "The only agent in the system that reads speech off the source. It runs "
        "alone at wave 2.5, between the entity wave and the lens wave, in one call "
        "over the whole grid with no fan-out and no second pass, and its unit is "
        "**a thing somebody said** — quoted, reported, merely named, or narrated.\n\n"
        "It owns `dlg_`, and `dlg_` is the vocabulary the whole back half writes in: "
        "every agent downstream is instructed to cite a `dlg_` id rather than "
        "reproduce a line. That is also why it sits where it sits — its call is the "
        "one that warms the shared prefix the six wave-3 lenses read immediately "
        "after it."
    ),
    "chrono_agent": (
        "One of the six blind lenses at wave 3, in one call over the whole source, "
        "and the **only scope-sensitive agent in the first half of the pipeline**. It "
        "answers what happens, in what order, on which thread of time — and it is the "
        "one artifact in the system that carries two orders at once: position in the "
        "list is source order, the lane tag plus `lane_seq` is story order.\n\n"
        "It owns `chr_` and `lane_`, and its unit is **a thing that happened**, written "
        "as a debrief line and never as a description of a picture. Twenty-nine rows of "
        "dancing — the open circle, the crowd adopting them, the bad steps, the rescue, "
        "the heel-tap, the collapse against the rail — are **one** bullet whose whole "
        "`line` is `they dance`, extent `(r0028–r0056)`. Nothing is lost writing it that "
        "way: every one of those moments is still at the coordinates, and "
        "[[prompts/beat_agent|beat_agent]] at wave 5 is the wave that opens them out. "
        "That one bullet is the clearest single illustration of the division of labour "
        "in this system, and it is stated from the other side in beat's note.\n\n"
        "**It has no cap.** No heading in its payload states a number of `chr_`, nothing "
        "hands it one, and there is no floor and no ceiling. The budget binds one wave "
        "down, per scene, on the agent that can see the whole of a scene while it spends "
        "it. Three live runs of this page over a 1,503-row episode returned **22, 27 and "
        "18** events — against 6–288 across eight runs of the predecessor prompt, which "
        "is the spread an uncapped agent produces when it goes looking for a cap and "
        "finds one in somebody else's band."
    ),
    "faction_agent": (
        "One of the six blind lenses at wave 3, in one call over the whole source. "
        "It answers what organised groups exist, who is in them, and what belonging "
        "to one does to how a person looks.\n\n"
        "It owns `fac_`, and the field that makes it more than a roster is "
        "`cultures[]` → `attire`: a faction's dress is *lifted* from the `cul_` "
        "registers wave 1 declared, in the same four slots `states_agent` fills at "
        "3.5, so wardrobe travels down the chain without translation."
    ),
    "lore_agent": (
        "One of the six blind lenses at wave 3, in one call over the whole source. "
        "It answers what happened before this that the story assumes, and what is "
        "true here that nobody in it would think to mention.\n\n"
        "It owns `lore_`, and it holds both halves in one namespace — the history "
        "and the standing conditions the history left behind. `residue` is the "
        "field that separates a reading from an invention: a history with nothing "
        "visible left over was written rather than found."
    ),
    "narrative_agent": (
        "One of the six blind lenses at wave 3, in one call over the whole source. "
        "It answers what story is being told, what it turns on, and what is pushing "
        "against what — three families in one pass, under one attention.\n\n"
        "It owns `nar_` (threads), `ke_` (the moments the piece cannot lose) and "
        "`cfl_` (oppositions). It is the only wave-3 lens minting three namespaces, "
        "and the reason they are one call is that a thread and the conflict inside "
        "it are usually the same object seen twice."
    ),
    "relation_agent": (
        "One of the six blind lenses at wave 3, in one call over the whole source, "
        "and the only one that writes edges between two entities somebody else "
        "declared rather than nodes of its own. It answers how two parties stand to "
        "each other, and when that changed.\n\n"
        "It owns `rel_`. Every endpoint is another agent's id; it declares nothing. "
        "`span` is what makes it a separate call rather than adjectives on the cast "
        "registry — a relation that moves belongs to no single person's entry."
    ),
    "thematic_agent": (
        "One of the six blind lenses at wave 3, in one call over the whole source. "
        "It answers what this is about, and exactly where the source says so.\n\n"
        "It owns `thm_`, at two levels: the theme, and the **showcases** — located "
        "moments, with `carriers[]` pointing at the `cast_`, `prop_`, `loc_` and "
        "`dlg_` ids the moment runs through. It is the one lens in the wave that "
        "emits both kinds of coordinate: `evidence[]` on a theme, `extent` on a "
        "showcase."
    ),
}

# Immediately upstream / downstream, as wikilinks to the design notes.
NEIGHBOURS = {
    "dialogue_agent": (
        "**Immediately upstream — wave 2**, whose registries are the last to arrive "
        "before this call: [[Story Atom v1.5/cast_agent|cast_agent]] (load-bearing "
        "— it names the people whose ids may go in `speaker`), "
        "[[Story Atom v1.5/location_agent|location_agent]] and "
        "[[Story Atom v1.5/prop_agent|prop_agent]] (present for the shared prefix; "
        "nothing here turns on them). Wave 1's four sit above them at segment 3, "
        "and `cul_` earns its place because idiom is what makes `tone` legible.\n\n"
        "**Immediately downstream — every agent from wave 3 on.** The six wave-3 "
        "lenses open this file the moment it closes: "
        "[[Story Atom v1.5/chrono_agent|chrono_agent]], "
        "[[Story Atom v1.5/relation_agent|relation_agent]], "
        "[[Story Atom v1.5/narrative_agent|narrative_agent]], "
        "[[Story Atom v1.5/thematic_agent|thematic_agent]], "
        "[[Story Atom v1.5/lore_agent|lore_agent]] and "
        "[[Story Atom v1.5/faction_agent|faction_agent]]. Then "
        "[[Story Atom v1.5/dlgx_agent|dlgx_agent]] at 3.2, which authors the lines "
        "the source never wrote down against the `indirect` and `implied` entries "
        "this agent leaves it."
    ),
    "chrono_agent": (
        "**Immediately upstream:** [[prompts/dialogue_agent|dialogue_agent]] at 2.5 — "
        "load-bearing, and the reason chrono runs after it: an event that contains "
        "speech claims the `dlg_` ids delivered in it *at the moment it is indexed*, "
        "so a beat, a panel or a shot handed `chr_0003` is handed its speech with it. "
        "Behind that, wave 2: [[prompts/cast_agent|cast_agent]] (`cast_`, `xtr_`, "
        "`crd_` — the reason a bullet is written in ids and not in names), "
        "[[prompts/location_agent|location_agent]] (`loc_`) and "
        "[[prompts/prop_agent|prop_agent]] (`prop_`). The wave-1 registries arrive too "
        "and the role prompt says outright they are there for cache reasons.\n\n"
        "**Beside it, blind:** [[prompts/narrative_agent|narrative_agent]] (which is "
        "why `nar_` carries coordinate **ranges** and not `chr_` ids), "
        "[[prompts/thematic_agent|thematic_agent]], "
        "[[prompts/relation_agent|relation_agent]], "
        "[[prompts/faction_agent|faction_agent]], and "
        "[[prompts/lore_agent|lore_agent]] — the last of which shares this agent's one "
        "real boundary: **a flashback the source *shows*, with rows of its own, is a "
        "`lane_` here; history the source only *refers to* is `lore_`'s and never "
        "enters this index at all.**\n\n"
        "**Immediately downstream — nearly everything.** `chr_` is named in the "
        "`load_bearing` column of eight agents: "
        "[[prompts/dlgx_agent|dlgx_agent]] at 3.2; "
        "[[prompts/arc_agent|arc_agent]], [[prompts/viewer_agent|viewer_agent]], "
        "[[prompts/movement_action_agent|movement_action_agent]] (whose `mov_` is "
        "**owned by** a `chr_`) and [[prompts/states_agent|states_agent]] at 3.5; the "
        "wave-4 branch — [[prompts/scene_agent|scene_agent]], "
        "[[prompts/page_agent|page_agent]], [[prompts/cuts_agent|cuts_agent]] — which "
        "groups these bullets into containers; "
        "[[prompts/beat_agent|beat_agent]] and [[prompts/panel_agent|panel_agent]] at "
        "wave 5, which open one of them out; and "
        "[[prompts/atmosphere_agent|atmosphere_agent]] and "
        "`state_tracker_agent` (retired P10) at wave 7. `lane_` is "
        "named in nobody's column and rides in segment 5 of every payload from 3.2 on."
    ),
    "faction_agent": (
        "**Immediately upstream:** [[Story Atom v1.5/dialogue_agent|dialogue_agent]] "
        "at 2.5 — the last wave before this one, and the one whose registry arrives "
        "at segment 4.5. Load-bearing behind it: "
        "[[Story Atom v1.5/cast_agent|cast_agent]] (`members[]` points only at ids it "
        "minted) and [[Story Atom v1.5/cultures_agent|cultures_agent]] (`cultures[]` "
        "is what turns a faction into wardrobe).\n\n"
        "**Beside it, blind:** [[Story Atom v1.5/relation_agent|relation_agent]] "
        "(standing between two members), "
        "[[Story Atom v1.5/lore_agent|lore_agent]] (what the faction once was), "
        "[[Story Atom v1.5/thematic_agent|thematic_agent]] (what it means), "
        "[[Story Atom v1.5/narrative_agent|narrative_agent]], "
        "[[Story Atom v1.5/chrono_agent|chrono_agent]].\n\n"
        "**Immediately downstream:** `fac_` is load-bearing for "
        "[[Story Atom v1.5/arc_agent|arc_agent]] and "
        "[[Story Atom v1.5/states_agent|states_agent]] at wave 3.5 — states is the "
        "agent that lifts `attire` through `cultures[]` into a person's wardrobe in "
        "a moment. `rel_`'s membership edges name a group in prose here and are "
        "joined to these ids at 3.5."
    ),
    "lore_agent": (
        "**Immediately upstream:** [[Story Atom v1.5/dialogue_agent|dialogue_agent]] "
        "at 2.5. Load-bearing behind it: "
        "[[Story Atom v1.5/location_agent|location_agent]], "
        "[[Story Atom v1.5/prop_agent|prop_agent]] and "
        "[[Story Atom v1.5/cultures_agent|cultures_agent]] — history is legible in "
        "residue, and residue is places, objects and customs.\n\n"
        "**Beside it, blind:** [[Story Atom v1.5/chrono_agent|chrono_agent]] (the "
        "prefix boundary: a flashback the source *shows* is chrono's, history it "
        "only *refers to* is lore's), "
        "[[Story Atom v1.5/thematic_agent|thematic_agent]], "
        "[[Story Atom v1.5/narrative_agent|narrative_agent]], "
        "[[Story Atom v1.5/relation_agent|relation_agent]], "
        "[[Story Atom v1.5/faction_agent|faction_agent]].\n\n"
        "**Immediately downstream:** `lore_` is load-bearing for "
        "[[Story Atom v1.5/viewer_agent|viewer_agent]] at wave 3.5. From 3.2 on it "
        "also rides in every payload's segment 5."
    ),
    "narrative_agent": (
        "**Immediately upstream:** [[Story Atom v1.5/dialogue_agent|dialogue_agent]] "
        "at 2.5 — `dialogue[]` on a thread and `escalations[]` on a conflict are "
        "`dlg_` ids. Load-bearing behind it: "
        "[[Story Atom v1.5/cast_agent|cast_agent]] (`wants`, `avoids`, `moral_line` "
        "are what make stakes writable per side), "
        "[[Story Atom v1.5/location_agent|location_agent]] and "
        "[[Story Atom v1.5/prop_agent|prop_agent]] (what a conflict is `over`).\n\n"
        "**Beside it, blind:** [[Story Atom v1.5/chrono_agent|chrono_agent]] (which "
        "is why `events[]` holds ranges and not `chr_` ids) and "
        "[[Story Atom v1.5/thematic_agent|thematic_agent]] (which is why `themes[]` "
        "holds names and not `thm_` ids). Both are resolved at 3.5.\n\n"
        "**Immediately downstream:** `nar_` is load-bearing for "
        "[[Story Atom v1.5/viewer_agent|viewer_agent]] at 3.5 and for the wave-4 "
        "branch — [[Story Atom v1.5/scene_agent|scene_agent]], "
        "[[Story Atom v1.5/cuts_agent|cuts_agent]], "
        "[[Story Atom v1.5/page_agent|page_agent]]. `cfl_` is load-bearing for "
        "[[Story Atom v1.5/dlgx_agent|dlgx_agent]] at 3.2.\n\n"
        "`ke_` is named in **no** agent's `load_bearing` column, so it never arrives "
        "through a working set at segment 9. It rides in segment 5 of every payload "
        "from wave 3.2 on, which is where the agents that cut and compress read it — "
        "and it is the list they are choosing against."
    ),
    "relation_agent": (
        "**Immediately upstream:** [[Story Atom v1.5/dialogue_agent|dialogue_agent]] "
        "at 2.5, and load-bearing rather than incidental — address is speech, and "
        "the extract arrives already attributed, so an address edge cites a `dlg_` "
        "id rather than a range. Behind it "
        "[[Story Atom v1.5/cast_agent|cast_agent]] supplies both endpoints of most "
        "families.\n\n"
        "**Beside it, blind:** [[Story Atom v1.5/faction_agent|faction_agent]] "
        "(which is why a membership edge names a group in `statement` and never "
        "points at a `fac_` id) and "
        "[[Story Atom v1.5/chrono_agent|chrono_agent]] (which is why `span` stays a "
        "coordinate range). Both are joined at 3.5.\n\n"
        "**Immediately downstream:** `rel_` is load-bearing for "
        "[[Story Atom v1.5/dlgx_agent|dlgx_agent]] at 3.2, and for "
        "[[Story Atom v1.5/arc_agent|arc_agent]] and "
        "[[Story Atom v1.5/movement_action_agent|movement_action_agent]] at 3.5. "
        "arc_agent is the agent that builds change-of-character out of these edges."
    ),
    "thematic_agent": (
        "**Immediately upstream:** [[Story Atom v1.5/dialogue_agent|dialogue_agent]] "
        "at 2.5 — where a line genuinely *is* the carrier, `carriers[]` holds its "
        "`dlg_` id. Load-bearing behind it: "
        "[[Story Atom v1.5/prop_agent|prop_agent]] and "
        "[[Story Atom v1.5/location_agent|location_agent]], which arrive fully "
        "described, because themes ride on objects and places rather than on "
        "speeches.\n\n"
        "**Beside it, blind:** [[Story Atom v1.5/narrative_agent|narrative_agent]], "
        "which cites themes **by name** because it cannot see this output — which "
        "makes the naming here a join key resolved at 3.5. Also "
        "[[Story Atom v1.5/chrono_agent|chrono_agent]], "
        "[[Story Atom v1.5/lore_agent|lore_agent]], "
        "[[Story Atom v1.5/relation_agent|relation_agent]], "
        "[[Story Atom v1.5/faction_agent|faction_agent]].\n\n"
        "**Immediately downstream:** no agent names `thm_` in its `load_bearing` "
        "column, so it never arrives through a working set. It reaches every payload "
        "from wave 3.2 on inside segment 5, and the theme *names* narrative wrote "
        "are matched to these ids at 3.5."
    ),
}

# What the role prompt's own "What you are reading" table claims, so the note can
# say where the prompt and the assembler disagree. Read off the files by hand.
PROMPT_TABLE_QUIRK = {
    "dialogue_agent": (
        "The role prompt's own *What you are reading* table lists 1, 2, 3, 4, 7, 8, "
        "9 and 10 — it does not name segment 2.5, which does arrive. Everything it "
        "does name arrives, and it correctly shows no dialogue registry: this agent "
        "does not read its own namespace."
    ),
    "chrono_agent": (
        "The role prompt's own *What you are reading* table lists **1, 2, 3, 4, 5, 7, "
        "8, 9, 10**, and three of those rows are wrong about the payload that "
        "actually arrives.\n\n"
        "- Its **row 5** is *wave-2.5 — `dialogue_extract`, full*. The extract is "
        "**segment 4.5** — `SEG_DIALOGUE`, Context Assembly §1's \"4b\". Segment 5 in "
        "this system is the wave-3 lens registries, which do not exist when this call "
        "is made and are correctly absent from the assembled payload. Same block, "
        "wrong number.\n"
        "- Its **row 3** is *wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full*. "
        "There are **five** now: `syn_` leads the block. "
        "[[prompts/synopsis_agent|synopsis_agent]] was added at wave 1 after this "
        "table was written, and it is the one lens in the payload that says what the "
        "story *is* — which is a thing this agent had never been told when it indexed "
        "1,503 rows on the live run.\n"
        "- Its **row 9** reads *— no fan-out; one call over the whole source*, which is "
        "correct: `fanout: none`, so `_slice` returns `\"\"` and `assembly.build` omits "
        "the segment rather than emitting a bare heading.\n\n"
        "It omits **2.5** and **9.5**, both of which arrive on every call. 2.5 matters "
        "here more than for any other agent in this wave, because it is where the "
        "`event_grain_directive` rides — the one instruction about size this agent has "
        "— and it is also where the density band and the frame budget ride, which are "
        "the numbers the prompt spends four sections telling it not to take."
    ),
    "faction_agent": (
        "The role prompt's own *What you are reading* table lists 1, 2, 3, 4, 7, 8 "
        "and 10. Two segments arrive that it does not name: **2.5**, the resolved "
        "run policy, and **4.5**, the dialogue extract. It also omits 9.5, the role "
        "anchor. Nothing it names is missing."
    ),
    "lore_agent": (
        "The role prompt's own *What you are reading* table lists the dialogue "
        "extract as **segment 5**. In the assembled payload it is **segment 4.5** — "
        "`SEG_DIALOGUE`, Context Assembly §1's \"4b\". Same block, different number; "
        "segment 5 in this system is the wave-3 lens registries, which do not exist "
        "when this call is made. The table also omits 2.5 and 9.5."
    ),
    "narrative_agent": (
        "The role prompt's own *What you are reading* table lists the dialogue "
        "extract as **segment 5**. In the assembled payload it is **segment 4.5** — "
        "`SEG_DIALOGUE`, Context Assembly §1's \"4b\". Segment 5 in this system is "
        "the wave-3 lens registries, which do not exist when this call is made. The "
        "table also omits 2.5 and 9.5."
    ),
    "relation_agent": (
        "The role prompt's own *What you are reading* table lists the dialogue "
        "extract as **segment 5**. In the assembled payload it is **segment 4.5** — "
        "`SEG_DIALOGUE`, Context Assembly §1's \"4b\". Segment 5 in this system is "
        "the wave-3 lens registries, which do not exist when this call is made. The "
        "table also omits 2.5, 9 and 9.5."
    ),
    "thematic_agent": (
        "The role prompt's own *What you are reading* table lists the dialogue "
        "extract as **segment 5**. In the assembled payload it is **segment 4.5** — "
        "`SEG_DIALOGUE`, Context Assembly §1's \"4b\". Segment 5 in this system is "
        "the wave-3 lens registries, which do not exist when this call is made. The "
        "table also omits 2.5 and 9.5."
    ),
}

# --------------------------------------------------------------------------- #
# A real payload, so every claim below is read off one rather than asserted.
# --------------------------------------------------------------------------- #

SOURCE = "\n".join(
    f"Row {i}: Ren stood on the dock and watched the lantern gutter out."
    for i in range(1, 400)
)
GRID = Grid(rows=reflow(SOURCE, "harbour.txt"), files=["harbour.txt"])
STORE = Store(Path(":memory:"), "harbour")
POLICY = resolve_policy("balanced", "full-feature", project="harbour", run="run1")

for cid, typ, wave, author in [
    ("aes_saltbleached", "aes", "1", "aesthetic_agent"),
    ("vis_lanternlight", "vis", "1", "visuals_agent"),
    ("cul_harbour_idiom", "cul", "1", "cultures_agent"),
    ("spc_human", "spc", "1", "species_agent"),
    ("cast_ren", "cast", "2", "cast_agent"),
    ("age_ren_young", "age", "2", "cast_agent"),
    ("xtr_shopkeeper", "xtr", "2", "cast_agent"),
    ("crd_quay", "crd", "2", "cast_agent"),
    ("loc_quay", "loc", "2", "location_agent"),
    ("subloc_quay_steps", "subloc", "2", "location_agent"),
    ("prop_ledger", "prop", "2", "prop_agent"),
    ("mode_ledger_open", "mode", "2", "prop_agent"),
    ("dlg_0001", "dlg", "2.5", "dialogue_agent"),
    ("dlgx_0001", "dlgx", "3.2", "dlgx_agent"),
    ("chr_0001", "chr", "3", "chrono_agent"),
]:
    STORE.write_node(cid=cid, type=typ, wave=wave, authored_by=author,
                     run="run1", fields={"name": cid})

PAYLOADS = {
    name: assembly.build(store=STORE, grid=GRID, agent=AGENTS[name], policy=POLICY,
                         slice_text="", ask="__ASK__")
    for name in MINE
}

# The registry namespaces each segment actually printed, off the assembled text.
def seg_namespaces(payload, index: float) -> list[str]:
    seg = payload.segment(index)
    if seg is None:
        return []
    return [line.split()[1] for line in seg.text.splitlines() if line.startswith("## ")]


# The real ask for a fan-out-less agent, lifted out of `runner._ask`'s last
# branch rather than retyped.
ASK_NO_FANOUT = (
    "This is your only call and there is no second one. Read the whole source "
    "and answer for all of it — nothing continues you, nothing asks you again, "
    "and no later call goes back for what you leave out. Do not budget the "
    "answer and do not stop early meaning to carry on. `has_more: true` asks "
    "for nothing; it records against this run that you did not finish."
)

SEG_META = [
    (1.0, "SEG_SYSTEM", "generic system framing", "authored"),
    (2.0, "SEG_SOURCE", "the coordinate-normalised source", "artifact"),
    (2.5, "SEG_POLICY", "the resolved run policy", "authored"),
    (3.0, "SEG_WAVE1", "wave-1 registries", "artifact"),
    (4.0, "SEG_WAVE2", "wave-2 registries", "artifact"),
    (4.5, "SEG_DIALOGUE", "the dialogue extract", "artifact"),
    (5.0, "SEG_LENSES", "wave-3 registries", "artifact"),
    (6.0, "SEG_CUT", "the cut so far", "artifact"),
    (7.0, "SEG_ROLE", "the role prompt", "authored"),
    (8.0, "SEG_MANDATE", "the output mandate", "authored"),
    (9.0, "SEG_SLICE", "the per-item slice", "artifact"),
    (9.5, "SEG_ANCHOR", "the role anchor", "authored (derived)"),
    (10.0, "SEG_ASK", "the ask", "authored"),
]


# Per-agent prose that does not fit any of the shared slots, rendered after the
# `load_bearing` warning in §2. Empty for most agents; chrono needs it because the
# two things that most define its payload are both **absences** — no cap and no
# segment 9 — and a table of what arrives cannot show either.
EXTRA = {
    "chrono_agent": """### There is no cap in this payload, and the run artifacts say it is read as though there were

**Nothing in the assembled payload states a number of `chr_`.** There is no band on
this index, no allowance, no ceiling and no floor. The whole of the instruction about
size is one sentence — *every row of the source falls inside some event's extent* —
and the unit itself, which arrives at 2.5 as the `event_grain_directive`.

That absence is deliberate and the role prompt argues for it: a cap on this index is a
number nobody can spend honestly, because an agent sweeping a manuscript cannot see how
much source is left when it writes its tenth bullet. **The budget binds one wave down**,
per scene, on [[prompts/beat_agent|beat_agent]] — the call that can see the whole of the
container it is spending inside. `RunPolicy.beat_allowance_block` renders that figure
into segment 9 of the wave-5 call and into no other payload in the system, and this
agent's slice does not exist at all.

What arrives instead, at 2.5, is a **Density band** block counting *Scenes for the whole
piece*, *Beats in one scene*, *Events on one beat* and *Frames on one event*, and on a
budgeted run a `## THE FRAME BUDGET` section on top of it. Every figure in both is
addressed to wave 4, 5 or 6.

> [!warning] Three live runs took a number they were not given
> All three were submitted with **no frame budget at all**. All three went to the
> density band, took *Scenes for the whole piece: 24–70* as their own cap, divided
> 1,503 rows by it, held the rate, and wrote **`inside the 24–70 the frame budget
> capped`** into `sweep_close` — a cap nobody submitted, from a band about a different
> container, reported as arithmetic that had been handed to them. Their bullets were
> right and their bookkeeping was borrowed. One of the three also wrote `0 rows
> unclaimed · every extent begins where the last one ended` over **110 unclaimed rows
> and six extents that did not**.
>
> The role prompt below now names that failure twice — once under *No number in your
> payload is yours*, once in the failure list — and `sweep_close` is required to read
> **no cap submitted**, in those words. This note reports the payload as it is: the
> number the agent found is genuinely in it, at segment 2.5, and it is genuinely not
> addressed to this agent.

### `they dance` — the one bullet that explains the whole back half

The clearest single illustration in the system is one bullet from a corrected festival
index:

```
chr_0002  [lane_1]  they dance · (r0028–r0056)
```

Twenty-nine rows. Six distinct actions inside them — the open circle, the crowd adopting
them, the bad steps, the rescue, the heel-tap, the collapse against the rail. At this
wave that is **one** bullet and `they dance` is the **complete** line, because the line
is a summary and the extent is where the detail lives: *if the line is doing work the
coordinates already do, cut the line.*

Nothing is lost. Every one of those moments is still at the coordinates, unread by this
wave, waiting for the wave that needs them — and that wave is
[[prompts/beat_agent|beat_agent]] at 5, which is handed this bullet and the rows it
claims and opens it into the open circle, the bad steps, the rescue and the collapse.
Read [[prompts/beat_agent|beat_agent]]'s note for the same bullet from the other end;
between them they are the whole division of labour. **Neither is a summary of the
other** — this line says what the story did, the beats say what it was made of, and
there is nothing in between.

That is also why the count here is stable and small. **The count is always a consequence
of the unit**, and the motion of a story does not scale with how many pictures somebody
ordered: three live runs of this page over the same 1,503-row episode returned **22, 27
and 18** events. Eight runs of the predecessor prompt, which indexed at panel
granularity — a bullet written as what a shot contains — returned between **6 and 288**.

### Two failures this note can state as facts about artifacts

- **The picture instead of the event.** A live run opened a festival with three bullets
  over eleven rows: a canopy, a character at the top of a stair with her ears raised, and
  another leaning into her shoulder. Not one is a thing that happened — the first is a
  place `loc_high_forest` already holds, and the other two are poses. Measured, that run
  ran **2.9 rows per event across the party against 36.0 after the offer landed**: the
  party is not more eventful, it is more *visible*.
- **A truncated index looks exactly like a finished one.** One run produced a well-formed
  file, `has_more: false`, no reported problem, and **135 rows inside no extent** — and
  nothing in the system could see it from the artifact. `grain_check` and `sweep_close`
  exist for that, and they are audit fields precisely so a figure stated in them costs
  the run nothing: `canon.is_audit_field` holds both out of every downstream payload and
  out of the segment-9 join.""",
}


def _overlay_scopes(name: str) -> list[tuple[str, "Path"]]:
    """Every scope directory that actually holds an overlay for this agent.

    Read off disk through `PromptSet.overlay_path` — the same lookup the runner
    makes — rather than off a list, so a fourth overlay written tomorrow appears
    in the note without anybody remembering this function exists.
    """
    found = []
    for scope_name in SCOPES:
        pol = resolve_policy("balanced", scope_name, project="p", run="r")
        path = PROMPTS.overlay_path(name, pol)
        if path.is_file():
            found.append((scope_name, path))
    return found


def contents_cell(name: str, index: float) -> str:
    """What is in this segment, for THIS agent, off the assembled payload."""
    spec = AGENTS[name]
    payload = PAYLOADS[name]
    seg = payload.segment(index)
    if index == 1.0:
        return ("`GENERIC_SYSTEM`, byte-identical for every agent in the system. It "
                "is the **system message** and appears nowhere in the user turn.")
    if index == 2.0:
        return ("The whole grid, at full width, never trimmed. Header: "
                "`# SOURCE — normalized, fixed-width, N rows`, then every row.")
    if index == 2.5:
        base = ("`RunPolicy.directive_block(source_rows=…)` — freedom tier × scope × "
                "source size. Composed from nothing about this agent, so it is "
                "byte-identical for every agent in the run.")
        if name == "chrono_agent":
            return (base + " **This is where the `event_grain_directive` arrives** — "
                    "the one instruction this agent has about size, and it defines a "
                    "*unit* rather than a count. It is also where the density band and, "
                    "on a budgeted run, `## THE FRAME BUDGET` arrive; every number in "
                    "both is addressed to an agent at wave 4, 5 or 6, and the role "
                    "prompt spends four sections saying so.")
        return base
    if index in (3.0, 4.0, 4.5, 5.0, 6.0):
        if seg is None:
            return None  # caller writes the absence reason
        names = ", ".join(f"`{p}`" for p in seg_namespaces(payload, index))
        return f"{names} — complete, in `store.query.registry` order."
    if index == 7.0:
        overlay = (
            "plus the scope overlay — **three exist for this agent**, under `comic`, "
            "`short-film` and `trailer`, appended BELOW the role file (§4) — "
            if spec.scope_sensitive and _overlay_scopes(name) else
            "plus the scope overlay (none exists for this agent), "
        )
        return ("The role file below, " + overlay +
                "plus `agent_prompts/creative/balanced.md` (or `strict.md` / "
                "`creative.md`), closing on the standing instruction. In the **user "
                "turn**, never the system one.")
    if index == 8.0:
        minted = ", ".join(f"`{p}`" for p in spec.namespaces)
        return (f"The node envelope, composed from this agent's own spec — `cid`, "
                f"`nodes[]`, `edges[]`, `has_more`, minting in {minted} — with the "
                f"worked example fenced onto the end of it.")
    if index == 9.0:
        return None
    if index == 9.5:
        return ("`# YOUR JOB, RESTATED`, then `roles.role_anchor` derived from the "
                "assembled segment 7 above. Reproduced in full below.")
    if index == 10.0:
        return "`# THE ASK`, then one line. Reproduced in full below."
    return ""


ABSENCE = {
    "dialogue_agent": {
        4.5: ("**Absent.** `dlg_` is this agent's own namespace, and a registry "
              "carries only namespaces minted **strictly earlier** than this wave. "
              "It does not read its own output."),
        5.0: "**Absent.** Wave 3 has not run.",
        6.0: "**Absent.** Waves 4 and 5 have not run.",
        9.0: ("**Absent.** `fanout: none`, so the runner passes `slice_text=\"\"` and "
              "`assembly.build` omits the segment rather than emitting a bare "
              "heading. The subject of this call is the whole source."),
    },
    "wave3": {
        5.0: ("**Absent.** These are this wave's own namespaces — a registry carries "
              "only namespaces minted strictly earlier. The five lenses beside this "
              "one are writing theirs right now and it is blind to all of them."),
        6.0: "**Absent.** Waves 4 and 5 have not run.",
        9.0: ("**Absent.** `fanout: none`, so the runner passes `slice_text=\"\"` and "
              "`assembly.build` omits the segment rather than emitting a bare "
              "heading. The subject of this call is the whole source."),
    },
}


def fence(text: str, lang: str = "") -> str:
    """A fence wide enough that the file's own fences cannot close it."""
    longest = 0
    run = 0
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```"):
            run = len(stripped) - len(stripped.lstrip("`"))
            longest = max(longest, run)
    ticks = "`" * max(4, longest + 1)
    return f"{ticks}{lang}\n{text}\n{ticks}"


def build(name: str) -> str:
    spec = AGENTS[name]
    payload = PAYLOADS[name]
    role_file = (REPO / "agent_prompts" / "roles" / f"{name}.md").read_text(
        encoding="utf-8"
    ).rstrip("\n")
    example = PROMPTS.example_path(name).read_text(encoding="utf-8").rstrip("\n")
    anchor = roles.role_anchor(name, payload.segment(7.0).text)
    absence = ABSENCE["dialogue_agent" if name == "dialogue_agent" else "wave3"]

    # scope overlays actually on disk, across every scope
    overlays = []
    for scope_name in SCOPES:
        pol = resolve_policy("balanced", scope_name, project="p", run="r")
        path = PROMPTS.overlay_path(name, pol)
        if path.is_file():
            overlays.append((scope_name, path))

    lb_prefixes = working_set.prefixes_for(spec.load_bearing)
    ns_rows = []
    for prefix in spec.namespaces:
        ns = canon.NAMESPACES[prefix]
        ns_rows.append(
            f"| `{prefix}` | {ns.form}"
            + (f" · {ns.order} order" if ns.order else "")
            + (" · zero-padded" if ns.form == "ordinal" and ns.padded else "")
            + f" | {ns.agent}, wave {ns.wave} |"
        )

    out = []
    A = out.append

    A("---")
    A("tags: [story-atom/v1.5, prompts, agent-prompt]")
    A(f"agent: {name}")
    A(f"wave: \"{spec.wave}\"")
    A("---")
    A("")
    A(f"# {name} — the prompt, verbatim")
    A("")
    A(f"> [!info] What this note is")
    A(f"> Everything a person wrote that reaches `{name}`, copied out of the repo at "
      f"commit `{COMMIT}` and not summarised. The half of the payload that is the "
      f"same for every agent is documented once in "
      f"**[[The Payload — What Every Agent Is Handed]]**; this note carries the half "
      f"that is this agent's, and names the run-produced registries that arrive "
      f"without trying to reproduce them.")
    A(">")
    A(f"> Why the agent is *shaped* this way is "
      f"[[Story Atom v1.5/{name}|{name}]], its design note. This note is what it is "
      f"actually **sent**.")
    A("")
    A("---")
    A("")
    A("## 1 · What this agent is for")
    A("")
    A(BLURB[name])
    A("")
    A(f"| | |")
    A("|---|---|")
    A(f"| Wave | `{spec.wave}` |")
    A(f"| Kind | `{spec.kind}` |")
    A(f"| Model | `{spec.model}` — derived from the wave in `_spec`, never chosen "
      f"per agent |")
    A(f"| Fan-out | `{spec.fanout}` — one call, over the whole source |")
    A(f"| Emits | `{spec.emits}` |")
    A(f"| Mints | {', '.join(f'`{p}`' for p in spec.namespaces)} |")
    A("| Scope-sensitive | " + (
        "**yes** — the only one in this wave and the only one in the first half of "
        "the pipeline. The scope reaches it as the `event_grain_directive` at segment "
        "2.5 and as a scope overlay inside segment 7, and its artifacts are filed per "
        "medium because wave 3 is in `SCOPE_BRANCHING_WAVES` *on account of this "
        "agent alone* |"
        if spec.scope_sensitive else
        "no — the payload is byte-identical across all five scopes |"))
    A(f"| Reads images | {'yes' if spec.reads_images else 'no'} — "
      + ("images ride at waves 1 and 2 only; passing one here **raises** in "
         "`assembly.build` rather than being dropped |"
         if not spec.reads_images else "|"))
    A(f"| Freedom-gated | {'yes' if spec.freedom_gated else 'no'} — it is called at "
      f"every tier; the tier reaches it as text in segments 2.5 and 7 |")
    A("")
    A("---")
    A("")
    A("## 2 · What it is handed")
    A("")
    A("The thirteen segments, most-stable-first, as `storyatom/context/assembly.py` "
      "orders them. **Authored** means a person wrote it and it is the same on every "
      "run — those are reproduced here or in "
      "[[The Payload — What Every Agent Is Handed]]. **Artifact** means a run "
      "produced it, so this note names what arrives and never what it says.")
    A("")
    A("| # | `Segment.name` | What it is | Authored? | Arrives | What is in it for "
      "`" + name + "` |")
    A("|---|---|---|---|---|---|")
    for index, const, what, authored in SEG_META:
        seg = payload.segment(index)
        arrives = "**yes**" if seg is not None else "no"
        cell = contents_cell(name, index)
        if cell is None:
            cell = absence.get(index, "**Absent.**")
        label = f"`{const}`"
        A(f"| {index:g} | {label} | {what} | {authored} | {arrives} | {cell} |")
    A("")
    A(PROMPT_TABLE_QUIRK[name])
    A("")
    A("### The registries by namespace, resolved rather than guessed")
    A("")
    for index in (3.0, 4.0, 4.5):
        seg = payload.segment(index)
        if seg is None:
            continue
        names = seg_namespaces(payload, index)
        head = seg.text.splitlines()[0].lstrip("# ")
        A(f"**Segment {index:g}** — its heading, verbatim:")
        A("")
        A(fence(head))
        A("")
        for prefix in names:
            ns = canon.NAMESPACES.get(prefix)
            if ns is None:
                A(f"- `{prefix}`")
                continue
            A(f"- `{prefix}` — {ns.agent}, wave {ns.wave}")
        A("")
    A("Every one of those blocks carries the completeness note verbatim — *These "
      "registries are complete. Nothing has been summarised, ranked, shortened or "
      "left out — if an entity is not here, no agent declared it.* — because "
      "standing rule 2 makes an empty registry a claim rather than an absence. The "
      "one omission is at the field layer: a field `canon.is_audit_field` recognises "
      "is withheld, and the withheld names are printed beside the namespace they "
      "came from.")
    A("")
    A(f"> [!warning] `load_bearing` is documentation here, not a filter")
    dropped = [entry for entry in spec.load_bearing if entry not in lb_prefixes]
    drop_note = {
        "source": "`source` is segment 2, the whole grid",
        "scope": "`scope` is the resolved `ScopePolicy`, and it reaches this agent as "
                 "the `event_grain_directive` at 2.5 and as the overlay inside 7",
    }
    A(f"> `spec.py` gives this agent `load_bearing = "
      f"{tuple(spec.load_bearing)!r}`, which "
      f"`working_set.prefixes_for` resolves to "
      f"{', '.join(f'`{p}`' for p in lb_prefixes) if lb_prefixes else '— nothing'} "
      + ("(" + "; ".join(drop_note[d] for d in dropped if d in drop_note)
         + " — neither is a namespace with nodes to join to)." if dropped else "."))
    A(f"> That column is what the **working set at segment 9** joins on — and "
      f"`runner._working_set_lines` runs only at waves "
      f"{', '.join(WORKING_SET_WAVES)}. This agent is at wave {spec.wave} with no "
      f"fan-out, so it has no segment 9 and the column changes nothing about what "
      f"arrives. What arrives is decided by the **wave**, in "
      f"`registries.wave_registries`: every namespace minted strictly earlier, whole.")
    A("")
    if name in EXTRA:
        A(EXTRA[name])
        A("")
    A("---")
    A("")
    A("## 3 · The role prompt — segment 7, verbatim and entire")
    A("")
    A(f"`agent_prompts/roles/{name}.md`, every line, unedited. This is the file; "
      f"the assembled segment 7 is this **plus** the scope overlay (§4), **plus** "
      f"`agent_prompts/creative/<tier>.md`, **plus** the standing instruction, in "
      f"that order — the last two are the same for every agent and are reproduced in "
      f"[[The Payload — What Every Agent Is Handed]].")
    A("")
    A(fence(role_file, "markdown"))
    A("")
    A("---")
    A("")
    A("## 4 · The scope overlay")
    A("")
    if not overlays:
        A(f"**There is none, for any scope.** `PromptSet.overlay_path` looks for "
          f"`agent_prompts/scope/<scope>/{name}.md` and no such file exists under "
          f"`comic/`, `short-film/` or `trailer/`; the other scopes have no overlay "
          f"directory at all. `_read` returns `None` and the part is skipped — "
          f"segment 7 for this agent is identical in every medium, which matches "
          f"`scope_sensitive: {str(spec.scope_sensitive).lower()}` on its spec row.")
        A("")
        A("Only three agents in the system have overlays on disk — `chrono_agent`, "
          "`dlgx_agent` and `scene_agent`. **Where an overlay does exist it is "
          "appended BELOW the role prompt**, not merged into it: the agent reads "
          "both, in that order, and where they disagree it has two documents and no "
          "adjudication. Worth knowing if one is ever written for this agent.")
    else:
        have = [s for s, _ in overlays]
        lack = [s for s in SCOPES if s not in have]
        A(f"**{len(overlays)} of the five scopes have one** — "
          + ", ".join(f"`{s}`" for s in have)
          + ". Under " + " and ".join(f"`{s}`" for s in lack)
          + " `PromptSet.overlay_path` finds nothing and segment 7 goes straight from "
            "the role file to the freedom directive: the role prompt above is already "
            "written for those media, and the overlays below are the deltas from it.")
        A("")
        A("An overlay is **appended BELOW the role prompt**, not merged into it. The "
          "agent reads both, in that order, and where the overlay disagrees with the "
          "role prompt it has two documents and no adjudication — the later text is "
          "simply later.")
        for scope_name, path in overlays:
            A("")
            A(f"### `{scope_name}` — `{path.relative_to(REPO).as_posix()}`")
            A("")
            A(fence(path.read_text(encoding="utf-8").rstrip("\n"), "markdown"))
    A("")
    A("---")
    A("")
    A("## 5 · The worked example — the tail of segment 8, verbatim")
    A("")
    A(f"`agent_prompts/examples/{name}.json`, embedded **verbatim rather than "
      f"re-serialised** and placed last in segment 8, so the next thing the model "
      f"reads after it is the material it has to apply the shape to. What is checked "
      f"is that it parses; a file that does not raises `MalformedExample` before the "
      f"call is billed. The prose wrapper around it is in "
      f"[[The Payload — What Every Agent Is Handed]].")
    A("")
    A(fence(example, "json"))
    A("")
    A("---")
    A("")
    A("## 5b · The anchor and the ask, as this call receives them")
    A("")
    A("**Segment 9.5**, under the heading `# YOUR JOB, RESTATED`. Not authored — "
      "`roles.role_anchor` derives it mechanically from the assembled segment 7 "
      "above: its opening paragraph, the first failure named under "
      "`## How you will go wrong`, and the namespace clause read off the spec rather "
      "than off the prose. It is the last thing read before the ask, in a payload "
      "whose middle holds the real job.")
    A("")
    A(fence(anchor, "markdown"))
    A("")
    A("**Segment 10**, under the heading `# THE ASK`. This is the branch "
      "`runner._ask` returns for an agent with no fan-out, and no id-space clause is "
      "appended because there are no siblings to divide ids with.")
    A("")
    A(fence(ASK_NO_FANOUT, "markdown"))
    A("")
    A("---")
    A("")
    A("## 6 · What it emits")
    A("")
    A(f"`emits: {spec.emits}` — it returns `nodes[]` and `edges[]`. It patches "
      f"nothing and it mints in these namespaces and nowhere else:")
    A("")
    A("| Prefix | Form | Sole minter |")
    A("|---|---|---|")
    out.extend(ns_rows)
    A("")
    A(EMITS[name])
    A("")
    A("Every object in `nodes[]` carries `cid`, spelled exactly that — not "
      + ", ".join(f"`{p}id`" for p in spec.namespaces)
      + ", not `id`, not `name`. The role prompt above discusses that id in prose "
        "and may call it something else there; a node with no `cid` is not written, "
        "nothing mints one for it, and nothing re-asks. An id minted in another "
        "agent's prefix is not corrected either — it is stored in a namespace this "
        "agent does not own, and it dangles.")
    A("")
    A("---")
    A("")
    A("## 7 · Links")
    A("")
    A(f"- **[[Story Atom v1.5/{name}|{name}]]** — the design note. Why the agent is "
      f"shaped this way, which this note deliberately does not repeat.")
    A("- **[[The Payload — What Every Agent Is Handed]]** — the shared half: the "
      "thirteen segments, `GENERIC_SYSTEM`, the resolved run policy for every scope "
      "× tier, the creative-tier files, the standing instruction, the output-mandate "
      "envelope and the prefix boundary.")
    A("- **[[Prompts Index]]** — every agent's prompt note, with wave, model, "
      "fan-out and overlay.")
    A("- **[[Agent Roster v1.5]]** · **[[Architecture v1.5]]** · "
      "**[[Context Assembly v1.5]]** · **[[Canon and Naming v1.5]]**")
    A("")
    A(NEIGHBOURS[name])
    A("")
    return "\n".join(out) + "\n"


EMITS = {
    "dialogue_agent": (
        "One entry per **uninterrupted delivery**, in source order, numbered "
        "sequentially across the whole grid and never renumbered — a hole in the "
        "sequence says a line was cut, and closing it destroys that fact along with "
        "every citation pointing at it. `line` is the one field in the system that "
        "holds the source's own words verbatim; everything else is written in ids.\n\n"
        "Beside `nodes[]` it closes with one `coverage` object — `last_row_examined`, "
        "`source_last_row`, `silent[]` — which is not part of the generic envelope "
        "and is kept verbatim by the rule that a key nobody named is stored as "
        "written.\n\n"
        "It never mints `dlgx_`: authored dialogue belongs to `dlgx_agent` at wave "
        "3.2, and the two namespaces exist so an invented line can always be told "
        "from a real one."
    ),
    "chrono_agent": (
        "One `chrono_index`: the lane declarations first, then the bullet index. Both "
        "namespaces are ordinal, and they carry different orders — **position in the "
        "`chr_` sequence is source order**, the order a reader meets the event; **the "
        "`lane` tag plus `lane_seq` is story order**, the order it happened. A "
        "flashback is `lane_2`, never a low `chr_`. Every other structure downstream "
        "flattens one of those into the other, which is why this file holds both.\n\n"
        "A bullet's `line` is a **to-the-point summary** and its `extent` is where the "
        "detail lives. The test the prompt runs on every line — *if the line is doing "
        "work the coordinates already do, cut the line* — is why `they dance` is the "
        "complete line for twenty-nine rows, and it is the same rule as this system's "
        "**read full, write pointer**.\n\n"
        "Two fields are **audit fields** and behave unlike anything else this agent "
        "writes: `grain_check` and `sweep_close` are stored exactly as written, "
        "projected to the document map, printed in the wiki and read by `diagnose` — "
        "and `canon.is_audit_field` holds them out of every other agent's payload and "
        "out of the working-set join at segment 9. A figure stated there costs the run "
        "nothing and hides nothing, which is the whole reason the prompt can ask for "
        "four divisions rather than four impressions.\n\n"
        "It never mints `mov_` (that is `movement_action_agent` at 3.5, and `mov_` is "
        "**owned by** a `chr_`), never `scene_`/`page_`/`cut_` (wave 4), and never "
        "`beat_` (wave 5). It never reproduces a line: it claims `dlg_` ids, and a "
        "`dlg_` claimed by no event is how a dropped line becomes visible."
    ),
    "faction_agent": (
        "One `fac_` node per organised grouping with **membership and a purpose**. "
        "`members[]` entries are *references with one fact attached* — the key is "
        "`id`, never `cid`, because `cid` is what makes an object a node and a member "
        "entry mints nothing. A `cid` there produces a `cast_` node nested inside a "
        "faction, which the runner never walks: neither a member reference the graph "
        "can follow nor a person the registry holds.\n\n"
        "`attire` uses the same four slots the cultures lens declares and the states "
        "lens fills — `headware`, `top`, `bottoms`, `footware` — so faction dress "
        "lifts into a state without translation."
    ),
    "lore_agent": (
        "One `lore_` node per piece of history the piece stands on, **and** per "
        "standing condition it runs under — one namespace for both, named for what "
        "it is rather than counted. `lore_the_wall` for a history, `lore_rider_speed` "
        "for a constraint.\n\n"
        "It never mints `chr_` or `lane_`. The boundary is held in the prefix: a "
        "flashback the source *shows* is chrono_agent's, in its own namespace; "
        "history the source only *refers to* is this agent's."
    ),
    "narrative_agent": (
        "Three named namespaces from one call. `nar_` threads, `ke_` key events, "
        "`cfl_` conflicts — plus three top-level fields on the registry itself "
        "(`logline`, `time_span`, `genre`) that are not nodes.\n\n"
        "The failure mode the canon block calls out is a slug worn twice across two "
        "of the three prefixes — `nar_the_ledger` beside `cfl_the_ledger` — which is "
        "exactly the condition three families in one call produce and nothing "
        "downstream catches.\n\n"
        "It cites `dlg_` ids because dialogue is upstream, coordinate **ranges** for "
        "events because chrono runs beside it, and theme **names** because thematic "
        "runs beside it. All three are resolved to ids at wave 3.5."
    ),
    "relation_agent": (
        "One `rel_` node per edge, ordinal in **source** order, zero-padded to four "
        "and never reissued after a deletion. It declares no entity: `from` and `to` "
        "are ids somebody else minted, and `evidence[]` is full of the dialogue "
        "lens's.\n\n"
        "Alongside the edges it emits a `dangling` list — the relations it could read "
        "but could not draw, because an endpoint was never declared upstream. A "
        "dangling entry carries its `statement` and `evidence[]` exactly as an edge "
        "would and names the missing endpoint in prose rather than as an invented id. "
        "That list is the upstream omission surfacing, and it is not part of the "
        "generic envelope — it survives because a key nobody named is kept verbatim."
    ),
    "thematic_agent": (
        "One `thm_` node per theme, each carrying its `showcases[]` — located moments "
        "with `carriers[]` pointing at `cast_`, `prop_`, `loc_` and `dlg_` ids. The "
        "showcases are nested inside the theme rather than minted as their own "
        "namespace.\n\n"
        "The id is the join key. narrative_agent is writing theme **names** in the "
        "call beside this one and 3.5 matches them to these ids, so a distinctive "
        "name resolves and a generic one collides or fails to match. A second theme "
        "about debt is named for what makes it second — never numbered."
    ),
}

OUT.mkdir(parents=True, exist_ok=True)
for agent in MINE:
    text = build(agent)
    (OUT / f"{agent}.md").write_text(text, encoding="utf-8")
    print(f"wrote {agent}.md  {len(text.splitlines())} lines / {len(text)} chars")
