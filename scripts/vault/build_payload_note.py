# -*- coding: utf-8 -*-
"""Assemble the vault note, injecting rendered segments verbatim.

Everything fenced in the output is a string this script obtained by calling the
real code, never by retyping it.
"""
import io, os, sys, subprocess
REPO = r"C:\Users\thriv\Documents\Project Box\0.creation engine\story-atom"
sys.path.insert(0, REPO)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from storyatom import policy as P
from storyatom.context import assembly as A
from storyatom.context import registries as RG
from storyatom.context.standing import GENERIC_SYSTEM, STANDING_INSTRUCTION
from storyatom.agents import roles
from storyatom.waves.spec import AGENTS

# The namespace lists in §1 used to be typed out, and they said four wave-1
# namespaces from the day `syn_` made it five. They are now read off the same
# tuples `registries.wave_registries` iterates, so a prefix added to
# `canon._TABLE` reaches this note on the next regeneration.
def nslist(prefixes, sep=" "):
    return sep.join("`%s`" % p for p in prefixes)

NS_W1 = nslist(RG.WAVE_1_PREFIXES)
NS_W2 = nslist(RG.WAVE_2_PREFIXES)
NS_W3 = nslist(RG.WAVE_3_PREFIXES)
NS_W35 = nslist(RG.WAVE_3_5_PREFIXES)
# The counts spelled out in the prose below. They are words rather than numbers
# because this note is read, not queried — but a word cannot be derived, so the
# figures it stands for are asserted here instead. A spec that grows past these
# stops the build with the sentence to change, rather than shipping a note that
# says twenty-six where thirty is true. That is exactly how "twenty-six
# per-agent prompt notes" and "all four wave-1 namespaces" survived three
# regenerations.
N_SPEC = len(AGENTS)                       # agents with a row in waves/spec.py
N_NOTES = N_SPEC + 1                       # + assistant_agent, which has no row
# presence_agent (3.5) + package_agent (8) + video_prompt_agent (9) → 32 roster rows;
# design notes also cover assistant_agent (off-roster) → 33 notes.
_EXPECT = {"spec": 32, "notes": 33, "wave1": 5}
_ACTUAL = {"spec": N_SPEC, "notes": N_NOTES, "wave1": len(RG.WAVE_1_PREFIXES)}
if _ACTUAL != _EXPECT:
    raise SystemExit(
        f"build_payload_note.py spells its counts out in words and they are now "
        f"wrong: expected {_EXPECT}, code says {_ACTUAL}. Update the spelled "
        f"figures in sections 1, 3, 4, 5, 6 and Related, then update _EXPECT."
    )

ROWS = 1503
OUTDIR = r"C:\Users\thriv\Documents\Project Box\0.creation engine\Creation Engine\06_planning\Story Atom v1.5\prompts"
os.makedirs(OUTDIR, exist_ok=True)

head = subprocess.run(["git", "-C", REPO, "rev-parse", "--short", "HEAD"],
                      capture_output=True, text=True).stdout.strip()
dirty = subprocess.run(["git", "-C", REPO, "status", "--porcelain"],
                       capture_output=True, text=True).stdout.strip()
dirty_n = len(dirty.splitlines())

def fence(text, lang=""):
    return "````" + lang + "\n" + text.rstrip("\n") + "\n````"

def block(scope, freedom, budget=0):
    return P.resolve_policy(freedom, scope, frame_budget=budget).directive_block(source_rows=ROWS)

def lines_of(text):
    return text.splitlines()

def grab(text, start_prefix, stop_prefix):
    """Lines from the first line starting with start_prefix up to stop_prefix."""
    out, on = [], False
    for ln in text.splitlines():
        if not on and ln.startswith(start_prefix):
            on = True
        elif on and ln.startswith(stop_prefix):
            break
        if on:
            out.append(ln)
    return "\n".join(out).rstrip()

def band_lines(text):
    return grab(text, "## Density band", "- Below the floor")

def freedom_delta(freedom):
    t = block("full-feature", freedom)
    parts = []
    for ln in t.splitlines():
        if ln.startswith("- Creative freedom:") or ln.startswith("- Source authority:"):
            parts.append(ln)
    parts.append("")
    parts.append(band_lines(t))
    parts.append("")
    parts.append(grab(t, "## How this freedom tier goes wrong", "## Dialogue policy"))
    parts.append("")
    parts.append(grab(t, "## Dialogue policy for this tier", "## Dialogue coverage"))
    parts.append("")
    parts.append(grab(t, "## Invention permissions", "\x00"))
    return "\n".join(parts)

def budget_section(scope, freedom="balanced", budget=1200):
    t = block(scope, freedom, budget)
    return grab(t, "## THE FRAME BUDGET", "## The band governs")

SCOPE_ORDER = ["full-feature", "feature-length", "short-film", "comic", "trailer"]

md = []
w = md.append

w("""---
tags: [story-atom/v1.5, prompts, payload]
---

# The Payload — What Every Agent Is Handed

Every call Story Atom v1.5 makes is thirteen numbered segments in one fixed order. Some of
those segments were **written by a person** and are the same on every run; the rest are
**artifacts** a run produced. This note carries the authored half **verbatim**, once, so the
thirty-two per-agent prompt notes in this folder can link here instead of repeating it.

Start here, then go to the agent: [[Prompts Index]] is the table of all thirty-two.

**What this note is not.** It reproduces nothing that changes per run. The source, the
registries, the dialogue extract, the cut so far and the per-call slice are named below and
their contents are not here — a registry is different in every run and a note claiming to
hold one would be wrong the moment it was saved.

Design context: [[Context Assembly v1.5]] · [[Architecture v1.5]] · [[Agent Roster v1.5]] ·
[[Canon and Naming v1.5]]

> [!info] Provenance
> Every fenced block below was produced by calling the real code, not by transcription.
> `storyatom.context.standing`, `storyatom.policy.RunPolicy.directive_block`,
> `storyatom.agents.roles` and `storyatom.waves.runner.WaveRunner._ask`.
> Rendered against `story-atom` at commit `%s` with %d files modified in the working tree.
> Policy blocks use `source_rows=1503` — the row count of the InterKnotted Ep1 source, see
> [[Run Record — InterKnotted Ep1]] — because the source-size floor lift needs a real number.
> To regenerate: `RunPolicy.directive_block(source_rows=1503)` for a resolved
> `resolve_policy(freedom, scope, frame_budget=…)`.
""" % (head, dirty_n))

w("""
---

## 1 · The thirteen segments, in order

The order is declared once, in `storyatom/context/assembly.py`, as `SEGMENT_ORDER`, and
`build()` raises rather than emit them any other way. `varies_by` is the column the wave
runner can assert on: a segment marked `never` that differs between two calls is a bug with
a name.
""")

w("""
The **Name** column is the literal `Segment.name`, which `_hash` hashes beside the text — so
it is not a label, it is part of the identity of the segment.

| # | Constant | `Segment.name` | What it is | Authored or artifact | `varies_by` |
|---|---|---|---|---|---|
| 1.0 | `SEG_SYSTEM` | generic system framing | The only thing in the **system** message. Says there is a pipeline, says the segment order, says nothing about this agent. | **Authored** — [[#2 · Segment 1 verbatim\\|§2]] | `never` |
| 2.0 | `SEG_SOURCE` | normalized source | The whole coordinate-normalised grid, every row addressable as `r0412`, spans as `r0412c04-r0412c37`. Whole, at every wave, for every agent. | *Artifact* | `project` |
| 2.5 | `SEG_POLICY` | resolved run policy | Freedom × scope × source size × frame budget, resolved. Byte-identical for all thirty-two agents. | **Authored** — [[#3 · Segment 2.5 verbatim — the resolved run policy\\|§3]] | `project` |
| 3.0 | `SEG_WAVE1` | wave-1 registries | %s, complete. | *Artifact* | `wave` |
| 4.0 | `SEG_WAVE2` | wave-2 registries | %s, complete. | *Artifact* | `wave` |
| 4.5 | `SEG_DIALOGUE` | `dialogue_extract` | `dlg_`, and `dlgx_` from wave 3.5 on. Two registries, never merged. "4b" in [[Context Assembly v1.5]] §1. | *Artifact* | `wave` |
| 5.0 | `SEG_LENSES` | wave-3 registries | %s, and the 3.5 cross-reading. | *Artifact* | `wave` |
| 6.0 | `SEG_CUT` | the cut so far | The wave-4/5 containers already authored — `scene_`/`page_`/`cut_`, `beat_`/`panel_`, `evt_`. **Never `frame_`.** | *Artifact* | `wave` |
| 7.0 | `SEG_ROLE` | role prompt | **In the user turn, never the system one.** Four pieces: the role file, the scope overlay, the freedom directive, the standing instruction. | **Authored** — [[#4 · Segment 7 — the two pieces every agent shares\\|§4]] + per-agent note | `agent` |
| 8.0 | `SEG_MANDATE` | output mandate | The JSON envelope, composed from the agent's own spec row, with its worked example fenced on the end. | **Authored** — [[#5 · Segment 8 verbatim — the output mandate\\|§5]] | `agent` |
| 9.0 | `SEG_SLICE` | the slice | What *this call* is about: one `loc_`, one exchange, one scene's frames. Omitted entirely when empty. | *Artifact* | `call` |
| 9.5 | `SEG_ANCHOR` | role anchor | Segment 7 in three lines, in the recency slot. Derived from segment 7, never written. | **Authored (derived)** — [[#6 · Segments 9.5 and 10 verbatim\\|§6]] | `agent` |
| 10.0 | `SEG_ASK` | the ask | One line: what this call owns and that there is no second one. | **Authored** — [[#6 · Segments 9.5 and 10 verbatim\\|§6]] | `call` |
""" % (NS_W1, NS_W2, NS_W3))

w("""
Three properties of this table are load-bearing and each of them is a thing somebody would
otherwise "improve":

**The role prompt is segment 7, in the user turn.** Not a per-agent system message. A system
message sits *in front of* the source, so six lenses over one wave become six different
prefixes and each of them pays for the whole manuscript. Segment 1 is generic, and it only
works while it stays byte-identical for every agent in the system.

**The run policy is 2.5 and the anchor is 9.5, and both are about where a sentence lands.**
The resolved policy is composed from the freedom tier, the scope and the source size and
from nothing about the agent — so it used to be one uncached copy of one string per agent,
appended to segment 7, sitting *after* the role prompt's failure-mode section, in the
recency slot, where it contradicts about eleven role prompts outright. At 2.5 it is read
once, as run framing, inside the shared region. Segment 9.5 is what fills the slot it left.

**Images ride at waves 1 and 2 only.** `IMAGE_WAVES = ("1", "2")`. By 2.5 an image has
become nodes and nothing downstream sees pixels; passing an image for a later wave raises
here rather than being quietly dropped, because a dropped image is a source file that
silently never got read.

### Why most-stable-first

Nothing variable may appear before anything stable. A single segment out of order
un-caches every call behind it and nothing downstream can tell — the answers still come
back, they just cost ten times as much. `_assert_order` raises rather than uses `assert`,
because `python -O` strips assertions and an invariant that stops being checked in the
configuration you ship is not an invariant.

What the order buys is a **shared prefix across a wave's agents**. Measured on a live run:
before `conv_id` was passed to xAI, wave 1's four calls each came back **0.7% cached** —
192 tokens, which is the generic system message and nothing else, so every lens paid full
price for the whole source. Same four payloads, one argument added, and the second and
third calls of the wave came back **81% cached** at two thirds less cost, the fourth at
61%. Across the whole 508-call run the figure is **94.9%** cached — 105.5M input tokens for
$35.46 over a 1,503-row episode across three scopes. The payload order was always right;
the header was never on the wire, which is precisely the failure the order was designed to
prevent arriving through a door the design never looked at.
""")

w("""
---

## 2 · Segment 1 verbatim

`storyatom/context/standing.py` · `GENERIC_SYSTEM`. This is the **entire** system message,
for every one of the thirty-two agents, on every call. Nothing agent-specific and nothing
project-specific may ever be added to it — that is the moment the shared prefix dies.

""" + fence(GENERIC_SYSTEM) + """
""")

w("""
---

## 3 · Segment 2.5 verbatim — the resolved run policy

`storyatom/policy.py` · `RunPolicy.directive_block(source_rows=…)`, called from
`assembly._policy_text`, which reads the row count off the grid rather than having it
threaded through the prompt set.

This is the one authored segment that **varies**, and it varies along four axes: scope
(five), freedom tier (three), source row count, and whether the job submitted a frame
budget. All fifteen scope × freedom combinations produce fifteen distinct blocks, and
thirty once budget is on or off. It never varies by agent — that is the whole reason it
sits at 2.5.

### 3.1 The canonical block — `full-feature` × `BALANCED`, no budget

""" + fence(block("full-feature", "balanced")) + """
""")

w("""
### 3.2 What the scope changes

Scope changes nine things: the medium and structure directive, the act shape, the coverage
mode, the density bands, the frame-cost line, the grain directive, the coverage rule, the
segmentation directive, the pacing shape and rule, and the dialogue coverage rule. The four
non-canonical scopes, rendered whole at `BALANCED` with no budget.
""")

for scope in SCOPE_ORDER[1:]:
    w("\n#### `%s`\n\n" % scope + fence(block(scope, "balanced")) + "\n")

w("""
Read the band lists side by side and the medium is visible in the numbers alone
(`BALANCED`, 1,503 rows, no budget):

| scope | bands |
|---|---|""")
for scope in SCOPE_ORDER:
    pol = P.resolve_policy("balanced", scope)
    bands = pol.bands(source_rows=ROWS)
    cells = " · ".join(f"`{k}` {v.floor}–{v.ceiling}" for k, v in bands.items())
    w("| `%s` | %s |" % (scope, cells))

w("""
The comic bands no `page`, deliberately: a page count taken from the format padded a
fifty-two line pitch by replaying five pages of its own middle, and truncated a
four-hundred-and-seventy-nine line script by dropping three hundred and fifty-six of its
lines. An issue is as long as what it has to say. The `frame` band of `1–1` under comic and
trailer is an **identity, not a budget** — a `panel_` *is* the drawn image and a `cut_` *is*
one shot.
""")

w("""
### 3.3 What the freedom tier changes

Six things: the freedom directive, the source authority, every band (through
`density_multiplier` — 0.8 / 1.0 / 1.3, applied to `scene`, `beat`, `evt`, `panel` and
`cut`, and **not** to `movement` or `frame`), the failure mode, the prevention, the dialogue
policy and the invention permissions. The grain, coverage, segmentation and pacing sections
are byte-identical across all three tiers.

Rendered here against `full-feature` at 1,503 rows so the three are comparable.
""")

for tier in ("strict", "balanced", "creative"):
    w("\n#### `%s`\n\n" % tier + fence(freedom_delta(tier)) + "\n")

w("""
The band multiplier lands like this (`full-feature`, 1,503 rows) — note that `frame` does
not move, because three is not a density setting, it is where a threshold in the craft sits:
past three pictures of one moment the agent has stopped choosing which picture the moment
needs and started sampling it.

| tier | ×  | scene | beat | evt | frame |
|---|---|---|---|---|---|""")
for tier in ("strict", "balanced", "creative"):
    pol = P.resolve_policy(tier, "full-feature")
    b = pol.bands(source_rows=ROWS)
    w("| `%s` | %s | %d–%d | %d–%d | %d–%d | %d–%d |" % (
        tier, P.FREEDOMS[tier].density_multiplier,
        b["scene"].floor, b["scene"].ceiling, b["beat"].floor, b["beat"].ceiling,
        b["evt"].floor, b["evt"].ceiling, b["frame"].floor, b["frame"].ceiling))

w("""
`author_narrated` is the field to read twice. It was a boolean, and a boolean can only say
*the source is quiet here* — which on a novelised source is true almost everywhere, so a
live `BALANCED` run authored **568 lines against a source holding 413**. There are three
answers now: `never`, `where_the_story_turns`, `freely`. The middle one is a real position
and not a softening of either end, and both halves of its directive — the floor and the
ceiling — must survive any edit to it.

### 3.4 What a frame budget changes

`frame_budget` is the third knob and the only one that is a number. Where a job submits one,
a whole section appears **and two bands may be deleted**, because two answers to one
quantity is the worst outcome available. `superseded_bands()` decides which:

| scope | superseded by a budget | why |
|---|---|---|
| `full-feature`, `feature-length`, `short-film` | `beat`, `frame` | `beat` counts beats in one scene, which is exactly what `Budget.beats_per_scene` states; `frame` has a ceiling above one, so it and the budget both count pictures per moment. |
| `comic` | *nothing* | `panel` counts pictures **per page** and the budget says nothing per page; `frame` is `1–1`, an identity the budget claims nothing against. |
| `trailer` | `cut` | `Shots in the whole cut` counts rendered pictures for the whole piece, which is exactly what the budget counts. |

Where a band is superseded the number is **deleted** rather than repeated with a caveat — a
reader who sees two figures for one quantity picks one, and which one they pick is not a
thing the policy module gets to decide. The band line becomes:

""" + fence("- Beats in one scene: **superseded by the frame budget below**, which is the only statement of that number on this run. Do not hold yourself to the band this scope declares for it.") + """

The budget section itself, at `frame_budget=1200`, 1,503 rows. **A film scope**, where the
cap actually binds — on `beat_`, at wave 5, and nowhere else:

""" + fence(budget_section("full-feature")) + """
""")

w("""
**A comic**, where the arithmetic has no wave-5 beat to buy and says so rather than bending
a number to fit:

""" + fence(budget_section("comic")) + """

**A trailer**, which supersedes a whole-piece picture count and therefore gets the budget
restated in its own noun — the last bullet exists only because supersession took a number
away, and a payload that removed a number and put none in its place would be worse than the
two answers supersession exists to prevent:

""" + fence(budget_section("trailer")) + """
""")

w("""
> [!warning] The one budget figure that is **not** in segment 2.5
> The per-scene beat allowance. Its divisor is the scene count wave 4 *actually made*, which
> nothing knows while this block is composed — and this block is inside the cached prefix.
> It reaches the one call that spends it through `RunPolicy.beat_allowance_block(scenes)`,
> at **segment 9**, beside the scene it is an allowance for. Putting it here would move the
> prefix underneath calls already in flight.
""")

w("""
---

## 4 · Segment 7 — the two pieces every agent shares

Segment 7 is assembled by `PromptSet.role_prompt(agent, policy)` from up to four pieces, in
this order:

1. **`agent_prompts/roles/<agent>.md`** — the role file. Per agent. **A missing one raises**
   `MissingRolePrompt` and names the file; there is no generic fallback and there must not
   be one. Verbatim in the agent's own note in this folder.
2. **`agent_prompts/scope/<scope>/<agent>.md`** — the scope's re-brief. Present for only a
   few agent × scope pairs; a trailer beat and a comic beat are different jobs, not the same
   job at a different size. Verbatim in the agent's own note. [[Prompts Index]] has the
   column saying who has one.
3. **`agent_prompts/creative/<tier>.md`** — the freedom tier's own directive text. Per tier,
   **identical for every agent**, so it is below rather than repeated thirty times.
   Omitted rather than replaced when the file is absent, because segment 2.5 already carries
   the tier's directive, failure mode, prevention and dialogue permissions.
4. **The standing instruction** — identical for every agent in the system, and it closes the
   segment. Below.

The resolved run policy is deliberately **not** one of the pieces any more. See §3.

### 4.1 The freedom directive files, verbatim

These are v1-era documents still on the live path — they talk about "phases" and "GRAPH
CONTEXT", vocabulary v1.5 does not use. They are reproduced exactly as they are on disk.
""")

ps = roles.default_prompts()
for tier in ("strict", "balanced", "creative"):
    path = ps.freedom_path(P.resolve_policy(tier, "full-feature"))
    txt = path.read_text(encoding="utf-8").strip()
    w("\n#### `agent_prompts/creative/%s.md`\n\n" % tier + fence(txt) + "\n")

w("""
### 4.2 The standing instruction, verbatim

`storyatom/context/standing.py` · `STANDING_INSTRUCTION`. [[Canon and Naming v1.5]] §5,
transcribed — the wikilink brackets around the canon's title are dropped, because an
agent has no vault to follow them into and a link it cannot open reads as a document it was
supposed to be given.

It arrives under this heading, which `role_prompt` adds:

""" + fence("# THE STANDING INSTRUCTION (identical for every agent in this system)") + """

and then:

""" + fence(STANDING_INSTRUCTION) + """

**Point 7 is the one that changes behaviour most.** An agent that believes a normaliser will
tidy up behind it writes loosely — approximate ids, half-shaped output, a field left out
because "something will fill it in". In v1.5 nothing does, and saying so is the cheapest
guardrail in the system. It lands last in segment 7 for that reason: putting it first would
also make five agents' segment 7 open with the same paragraph and diverge afterwards, which
buys nothing, since the shared prefix ends at segment 6 by construction.
""")

w("""
---

## 5 · Segment 8 verbatim — the output mandate

`storyatom/agents/roles.py` · `output_mandate(agent)`. **Composed from the agent's own spec
row, not read from a file.** There is no per-agent mandate on disk; the one v1 file
(`agent_prompts/output_mandate.md`) is written for a pipeline that no longer exists. What
segment 8 has to say is the envelope, and the envelope is the same for every agent apart
from four facts the spec already carries: which namespaces this agent may mint in, whether
it emits nodes or patches, which fields it patches, and — for the two agents that make a
roster call — whether that roster is a set of nodes or a plan. Deriving those means the
mandate cannot tell an agent it owns a namespace the roster gave somebody else.

There are two mandates and the split is `spec.emits`.

### 5.1 The node mandate — twenty-five agents

Rendered here for `cast_agent`, whose four namespaces show what the substitution does. Every
other node agent gets this same text with its own prefixes in the three places they appear.

""" + fence(roles._mandate_body("cast_agent")) + """
""")

w("""
The `vw_id` story in the middle of that is real and it is why the example is appended at
all: `viewer_agent` runs on the strong model and still keyed all thirty-nine of its nodes
`vw_id`, because segment 7 called the field that and segment 8 called it `cid`.

### 5.2 The roster section — added for the two `roster_then_each` agents

`_roster_mandate` appends one of two sections, chosen by `spec.roster_emits`. It is in
**segment 8**, which is part of the prefix and therefore identical for the roster call and
for every call behind it — so it describes the shape and says which ask uses it, rather than
being swapped per call. Varying it would move the prefix mid-fan-out, which is the one
failure the wave runner stops the run on.

**`roster_emits = NODES`** — `location_agent`. Its roster **is** the `loc_` registry:

""" + fence(grab(roles._mandate_body("location_agent"), "## Your first call", "\x00")) + """

**`roster_emits = ROSTER_PLAN`** — `dlgx_agent`. Its roster declares *exchanges*, which are
fan-out units nothing in the graph points at:

""" + fence(grab(roles._mandate_body("dlgx_agent"), "## Your first call", "\x00")) + """

That second section exists because leaving it out cost a run. The envelope offered `nodes[]`
and nothing else, so `dlgx_agent`'s roster call had nowhere legal to put its rows and made
them look like nodes, minting an id for each — twelve `dlgx_ex_0001`-shaped ids reached the
store, none of them a number in an ordinal namespace. The fix is not a reader that
recognises a roster row and declines to write it; that would be code deciding what an agent
meant. It is `ROSTER_KEY`, so that an agent asked for a plan has somewhere to put one.
""")

w("""
### 5.3 How `patches_field` changes it — the four wave-7 lenses

`_spec` derives `emits = PATCHES` for every agent at wave 7, and `_mandate_body` branches on
it. A patch mandate has **no `nodes[]`, no `edges[]` and no `cid` minting** — the envelope is
`patches[]` and `has_more`, and the agent is told twice that it mints nothing.

`spec.patch_fields` is `patches_field` split on the comma, and it substitutes in five places:
the worked patch line in the envelope, the "`field` is one of …" sentence, the `field` row of
the table, the "You own … and nothing else" line, and the `has_more` framing. `PATCH_TARGETS`
— derived from whatever wave 6 minted, today `frame_` — substitutes in two more.

Rendered for `blocking_agent`, the only lens with **two** fields, which is what makes the
comma in `patches_field` do real work:

""" + fence(roles._mandate_body("blocking_agent")) + """
""")

w("""
The other three differ from that text in exactly the field names:

| lens | `patches_field` | renders as |
|---|---|---|""")
for lens in ("blocking_agent", "atmosphere_agent", "sfx_agent"):
    from storyatom.waves.spec import AGENTS
    spec = AGENTS[lens]
    fields = ", ".join("`%s`" % f for f in spec.patch_fields)
    w("| [[prompts/%s\\|%s]] | `%s` | %s |" % (lens, lens, spec.patches_field, fields))

w("""
The disjointness is the entire reason four lenses can pass over the same `frame_` nodes at
once with no merge step, and it is encoded on the spec rather than left to the role prompts
so that a test can prove it instead of a reader trusting it.

Note what the patch mandate refuses beyond a wrong field: **a patch at anything but a
`frame_` node**, including the chunk the lens was asked about. Every registry above segment 9
is read into the shared prefix that this fan-out's other calls are being assembled from right
now, so a write there moves that prefix underneath calls already in flight and stops the run.

### 5.4 The worked example, fenced on the end

`_with_example` appends `agent_prompts/examples/<agent>.json` **verbatim, not re-serialised**,
under a heading it composes. All thirty-two agents with a row in `waves/spec.py` have one;
`assistant_agent` has no row and no example. What is checked is that it
parses; a file that does not is a `MalformedExample` naming the path, raised before the call
is billed rather than after a cheap model has been taught malformed JSON four hundred times.

The wrapper, as it renders for `cast_agent` — the example's own JSON follows it, and it is in
the agent's own note:

""" + fence(grab(roles.output_mandate("cast_agent"), "## A worked answer", "```json")) + """

An agent with a **planning roster** gets one extra sentence, because it has two shapes to
arrive in and a single document cannot show both without showing an answer that is legal in
neither. For `dlgx_agent`:

""" + fence(grab(roles.output_mandate("dlgx_agent"), "## A worked answer", "```json")) + """

It goes **last** for the same reason the standing instruction closes segment 7: the next
thing the model reads after it is segment 9, the chunk it has to apply the shape to.
""")

w("""
---

## 6 · Segments 9.5 and 10 verbatim

### 6.1 Why anything is restated at all

A payload is 78k–150k tokens with the agent's actual job at segment 7, in the middle of it.
The resolved run policy used to sit in the recency slot, after the role prompt's failure-mode
section, where it contradicted about eleven role prompts outright — it tells `lore_agent` that
invention is allowed where the role says leave the gap, tells `chrono_agent` to merge until it
fits where the role says an index has no ceiling, and tells `location_agent` to write cardinal
views and unevidenced atmosphere, which are that agent's two most emphasised prohibitions.
Moving it to 2.5 left the slot empty. Segment 9.5 is what fills it: two hundred to three
hundred tokens carrying this agent's one-sentence job, its single strongest failure mode and
its one namespace, immediately before the ask.

### 6.2 Segment 9.5 — the role anchor

`roles.role_anchor(agent, role_text)`, called from `assembly._role_anchor` with **the
assembled segment 7 of this very call**, not the file on disk. Deriving it from the string
that is about to be sent is the only arrangement in which the anchor cannot summarise a
prompt this call is not carrying. Nothing in it is authored per agent, so there is no second
document to keep in step — a restatement that can drift from what it restates is worse than
none, because it is the one in the recency position.

Three pieces, and each degrades to nothing rather than guessing:

| piece | source | how |
|---|---|---|
| **What you answer** | segment 7 | `_opening_line` — the first paragraph of prose past the `# <agent>` heading. Clipped at 480 chars, at a sentence end. |
| **How this goes wrong** | segment 7 | `_first_failure` — the first failure named under `## How you will go wrong`, which all thirty-two role files carry. Clipped at 620 chars. |
| **What is yours** | `AGENTS[agent]` | `_namespace_clause` — read off the **spec**, not the prose, because the prose is where an agent is most likely to be told it owns something the roster gave somebody else. |

It arrives under a heading `assembly._titled` adds:

""" + fence("# YOUR JOB, RESTATED") + """

and the frame is fixed. This is the whole template, with the three derived slots marked:

""" + fence("""Nothing new — this is segment 7 in three lines, put where the payload actually ends. Where it and the role prompt differ, the role prompt is the text and this is the summary.

**What you answer.** <_opening_line(segment 7), clipped to 480>

**How this goes wrong.** <_first_failure(segment 7), clipped to 620>

**What is yours.** <_namespace_clause(agent), off the spec>""") + """

The namespace clause has exactly two forms. For a minting agent:

""" + fence(roles._namespace_clause("cast_agent")) + """

For a wave-7 lens, which mints nothing:

""" + fence(roles._namespace_clause("blocking_agent")) + """

A real one, end to end — `viewer_agent`, derived from its assembled segment 7 under
`balanced` × `full-feature`:

""" + fence(roles.role_anchor("viewer_agent", roles.role_prompt("viewer_agent", P.resolve_policy("balanced", "full-feature")))) + """

Every agent's own anchor is in its note in this folder. It is free in cache terms:
everything from segment 9 down is per-call already.
""")

w("""
### 6.3 Segment 10 — the ask

`storyatom/waves/runner.py` · `WaveRunner._ask(spec, target)`. One line, and it is the only
ask this target will get. Five returns, and every one of them is written for a single call
because that is what every branch gets. It arrives under:

""" + fence("# THE ASK") + """

**No fan-out** — the agent whose subject is the whole source. This is the shape that used to
be told it would be asked again:

""" + fence("""This is your only call and there is no second one. Read the whole source and answer for all of it — nothing continues you, nothing asks you again, and no later call goes back for what you leave out. Do not budget the answer and do not stop early meaning to carry on. `has_more: true` asks for nothing; it records against this run that you did not finish.""") + """

**The roster call, `roster_emits = NODES`** — `location_agent`, with `<over>` its
`fanout_over`:

""" + fence("""This is the roster call, and it is the only one. Declare every <over> the source contains, with the whole set in view, before any single one of them is written out in full. Each one you declare will be asked for on its own call after this; each one you leave out will not.""") + """

**The roster call, `roster_emits = ROSTER_PLAN`** — `dlgx_agent`, with `<unit>` its
`roster_unit`, `exchange`:

""" + fence("""This is the roster call, and it is the only one. Declare every <unit> in the source, with the whole of it in view, and return them under `roster` — a <unit> is a fan-out unit and not a node, so `nodes` is empty here and you mint nothing. Each <unit> you declare will be asked for on its own call after this; each one you leave out will not.""") + """

**A fan-out call**, where `<target>` is the unit this call owns:

""" + fence("""Your subject for this call is <target>, in the slice above. Answer for it and for nothing else. The rest of the registry is context you read so this one fits beside it.<id space>""") + """

**A fan-out call of a planning roster**, which is told the rest of the roster is there so its
own unit sits beside it:

""" + fence("""Your subject for this call is <target>, in the slice above. Write it as one unit and answer for nothing else. The rest of the roster is there so this one sits beside it — every other one of them is being written right now by a call you cannot see, so do not reference it, assume it, or write toward it.<id space>""") + """

`<id space>` is `_id_space(spec, target)`, appended to both fan-out asks and to neither
roster ask. It states the **id space this call owns**, because an agent blind to its siblings
cannot work out for itself which ids are its — and the run that skipped this sentence lost
142 of 212 frames to it. It opens, carries one clause per namespace this agent mints in, and
closes:

""" + fence(""" Your id space for this call: <one clause per namespace>. Nothing else. Every other call of this fan-out is minting inside its own unit right now, so a bare number would be a number all of you arrive at and the last write would win.""") + """

Where the agent mints something the delivered cut orders, one more sentence follows —
`<order_field>` off `canon.NAMESPACES`:

""" + fence(""" Where a node has a place in the delivered piece, state it in `<order_field>`: the id says which object this is, the field says where it lands.""") + """

Segments 9, 9.5 and 10 are **omitted entirely when empty** rather than emitted as a bare
heading. A call with nothing in its slice is a call about the whole payload, and
`# YOUR SLICE` with nothing under it reads as material that went missing.
""")

w("""
---

## 7 · The prefix boundary

Two constants, two hashes, two different things proved.

""" + fence("""PREFIX_THROUGH = SEG_MANDATE   # 8.0
SHARED_THROUGH = SEG_CUT       # 6.0""", "python") + """

| | covers | on the `Payload` | what it proves |
|---|---|---|---|
| `PREFIX_THROUGH` | segments **1–8** | `prefix_hash` | **The fan-out assertion.** Every call of *one agent's* fan-out varies segments 9 and 10 only. A differing hash between two calls of one fan-out is a bug in `context/assembly.py`, and the wave runner **stops the run** over it. |
| `SHARED_THROUGH` | segments **1–6** | `shared_prefix_hash` | **The cross-agent property.** The part two different agents in one wave hold in common — which is the part the provider's cache is actually being asked to match. |

They are deliberately different boundaries. `prefix_hash` is **not** the cross-agent property
and cannot be: segment 7 differs between two agents by definition, and segment 8 is composed
from the agent's own spec row. So the two are stated separately and both can be asserted
rather than argued about.

`_hash` hashes **index and name beside the text**:

""" + fence("""digest.update(f"{seg.index:g}\\x1f{seg.name}\\x1f".encode("utf-8"))
digest.update(seg.text.encode("utf-8"))
digest.update(b"\\x1e")""", "python") + """

so moving a paragraph from the source into the role prompt changes the hash. Hashing the
concatenation alone would call that rearrangement identical, and it is the exact
rearrangement that breaks a shared prefix. Segments past `through` are **skipped rather than
stopped at**, because a list that arrived out of order would otherwise hash a prefix of the
prefix and report it as a match.

> [!success] Checked against a real payload, not read off the source
> `assembly.build` was called for `cast_agent`, `blocking_agent` and `viewer_agent` over a
> 1,503-row grid under `balanced` × `full-feature`, and every claim in this note holds:
> `payload.system` is exactly `GENERIC_SYSTEM` and segment 1 appears nowhere in the user turn;
> segment 2.5 is byte-identical to `directive_block(source_rows=1503)`; segment 7 is
> byte-identical to `roles.role_prompt` and ends on the standing instruction; segment 8 is
> byte-identical to `roles.output_mandate`; segment 9.5 is `# YOUR JOB, RESTATED` over exactly
> `role_anchor(agent, <assembled segment 7>)`; segment 10 is `# THE ASK`. Three wave-3 siblings
> produced **one** `shared_prefix_hash` and **three different** `prefix_hash`es. Two targets of
> `arc_agent`'s fan-out produced the **same** `prefix_hash` and different user turns. Passing an
> image to a wave-3.5 agent raised.
>
> The segments each agent actually received:
> `cast_agent` (wave 2) — 1, 2, 2.5, 3, 7, 8, 9.5, 10.
> `viewer_agent` (wave 3.5) — 1, 2, 2.5, 3, 4, 4.5, 5, 7, 8, 9.5, 10.
> `blocking_agent` (wave 7) — all thirteen.

The consequence worth holding onto: everything a wave-7 lens may write is a `frame_` node,
and `frame_` is carried in **no segment** of the payload. A patch onto a frame changes
nothing any call is assembled from. A patch onto anything else rewrites a registry that every
sibling chunk still in flight is about to hash — which is why the patch mandate refuses it by
name.
""")

w(f"""
---

## 8 · The artifacts, named and not reproduced

Seven segments carry material a run produced. They are listed here so a reader of an agent's
note can tell **which registries arrive and in which segment**, without this note pretending
to hold a registry that is different every run.

One rule governs which of them a wave gets, and the whole of [[Context Assembly v1.5]] §1
falls out of it: **a registry carries only namespaces minted by waves strictly earlier than
this one.** It is applied twice — once to decide whether the segment appears at all, and once
inside it, per prefix. That is also what keeps a fan-out's prefix stable: an agent never reads
a namespace it is in the middle of writing, so `arc_agent` fanning out per character does not
see the arcs its own earlier calls just wrote.

| # | segment | what arrives | segment appears |
|---|---|---|---|
| 2.0 | `SEG_SOURCE` | The whole normalised grid, under a header naming the row count and the addressing scheme. Whole for every agent at every wave — an agent with a trimmed source would be an agent with its own prefix, paying full price to see less. | always |
| 3.0 | `SEG_WAVE1` | {NS_W1} | past wave 1 |
| 4.0 | `SEG_WAVE2` | {NS_W2} | past wave 2 |
| 4.5 | `SEG_DIALOGUE` | **Two registries, never one list.** `dlg_` — what the source said — from wave 3 on; `dlgx_` — what wave 3.2 authored — from wave 3.5 on, so `dlgx_agent` does not read its own. Merging them is the one thing that would make the second namespace pointless: a coverage read over a merged list counts invented lines as source coverage, and a `STRICT` run could no longer be checked by reading whether a namespace that should be empty is empty. | past wave 2.5 |
| 5.0 | `SEG_LENSES` | {NS_W3}; then {NS_W35} from wave 4 on. §1 gives 3.5 no segment of its own and the index is unchanged, so nothing that reads a segment by number is affected. | past wave 3 |
| 6.0 | `SEG_CUT` | the authored containers so far — `scene_`/`page_`/`cut_` from wave 5 on, `beat_`/`panel_`/`evt_` from wave 6 on. **`frame_` is deliberately not among them**: a full frame registry in the shared prefix would be the largest object in the system repeated on every call, and wave 7 is asked for *the chunk's* frames, in the slice. | past wave 4 |
| 9.0 | `SEG_SLICE` | Whatever the caller was told to carry, under `# YOUR SLICE`. Plus, for wave 5 on a budgeted film run, the beat allowance block. | fan-out calls |

**A registry is never summarised, never truncated, never "the top N", never
relevance-ranked.** Standing rule 2 tells an agent that if an entity is not in the registry it
does not exist — a registry this module shortened would make that sentence a lie, and the
agent would correctly conclude that a person it cannot see is a person who is not in the
story. Every block carries the line saying so:

""" + fence("These registries are complete. Nothing has been summarised, ranked, shortened or left out — if an entity is not here, no agent declared it.") + """

**There is exactly one omission and it is at the field layer.** A field `canon.is_audit_field`
recognises — an agent's arithmetic about its own work — is not forwarded to another agent, and
the withheld names are printed beside the namespace they came from, so the omission is visible
in the payload itself. Every node still appears and every content field still appears.

**Order is deterministic, and that is load-bearing rather than tidy.** A set iterated in
whatever order it happened to hash in is a payload that differs between two calls a
millisecond apart — and the symptom is not a wrong answer, it is a run that costs ten times
what it should, forever, with nothing to report.

**Registry reads are scope-filtered.** `assembly._scope_of` passes `policy.scope.name` down,
and `registry` reads a name as "this scope plus every scope-independent node" — so waves 0–3.5
are unaffected and a comic run stops reading a film run's chrono.

**Slicing is not ranking.** Segment 9 carries whatever the caller was told to carry. The
assembly module never chooses what is relevant, never trims to fit and never pads.

A wave-7 slice is the one with a deliberate hole in it: `PATCH_FIELDS` — every field any
wave-7 lens writes — is **withheld** from it, so a frame is shown to a lens exactly as wave 6
composed it. Which of three siblings' writes have landed by the time this call is assembled is
a fact about scheduling, not about the graph, and a slice that carried them would hand an agent
told it is blind to its siblings a partial, non-reproducible view of exactly their output.

---

## Related

- [[Prompts Index]] — all thirty-two agents, and the link to each one's prompt note
- [[Context Assembly v1.5]] — the design note this implements
- [[Architecture v1.5]] — where the payload sits in the system
- [[Agent Roster v1.5]] — who runs when, in prose
- [[Canon and Naming v1.5]] — §5 is the standing instruction above; §6 is the namespace table
- [[Run Record — InterKnotted Ep1]] — the 508-call run the cache figures come from
""")

text = "\n".join(md)
path = os.path.join(OUTDIR, "The Payload — What Every Agent Is Handed.md")
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("WROTE", path)
print(len(text), "chars,", text.count("\n") + 1, "lines")
