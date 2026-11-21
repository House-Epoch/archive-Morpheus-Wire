# blocking_analysis — does the geometry of frames blocking hold together?

## Verdict

**No — and it fails at the representation, not at the agent: `blocking_agent` is asked to verify
the 180° axis and eyeline matching using a frame that records no camera pose, against placements the
prompt requires to be expressed relative to the frame edge, so the one check the wave exists to
perform is the one thing the schema cannot state.**

Everything downstream of that follows. The lens produced 524 well-formed `position` patches, 412 of
them asserting screen direction held, across a run in which 440 of 540 frames (81%) face a wrap
block their location's own scale table forbids — and reported not one reversal as a fault. The
output is competent, continuous and unfalsifiable, which is the exact signature the prompt's own
"smoothing invented blocking into consistent invented blocking" section predicts.

---

## Method, and a note on the reports I was given

Every figure below was re-measured directly from
`C:/Users/thriv/Downloads/story-atom-runs/interknotted-ep1-201389d835/store.db` and from the 33
prompt files under `agents/wave_7/blocking_agent/`, against the code at
`storyatom/waves/spec.py`, `storyatom/context/working_set.py` and `storyatom/wiki/model.py`. I did
not take any analyst's number on trust; where mine differs I say so.

**I was handed one blocking analyst's report, and it was truncated mid-sentence.** The assignment
refers to three. I cannot report where three analysts disagree, because I received one. What I can
do — and have done — is verify that report's load-bearing claims independently and record where I
depart from it (§5). Treat §5 as "where my reading differs from the one report I have", not as a
reconciliation of three.

---

## 1 · What is genuinely well reasoned

This is not a bad wave. Several of its decisions are the best-argued in the system and should
survive any rework.

**One frame, one view.** `frame_agent.md:45-55`. *"A base that is two bases is not a base"*, and
*"Two slices needed is a reason for a second frame. Two slices available is not."* All 540 frames
carry exactly one `view`. The rule is sound and it was honoured without exception.

**The view duplicated as an edge.** `frame_agent.md:57-67`. 519 of 540 frames carry the `views`
edge, so *which frames face `rad_180` of the food terrace* is one edge walk rather than a scan over
540 compositions. The stated justification — one query instead of a scan — is accurate rather than
decorative.

**Disjoint field ownership at wave 7.** `position` was written by exactly one lens across the whole
run, with no merge step and no collisions. `blocking_agent.md:100-103` is precise about the
distinction that makes it work: a patch naming `positions`, `facing`, `eyelines` or
`continuity_notes` as its `field` is refused, because those are keys inside the value. Encoding it
in `spec.py` via `patches_field` rather than leaving it to prose is right.

**The boundary-frame handoff.** `HANDOFF_BOUNDARY_FRAME` at `spec.py:683`. Wave 6 finishes every
frame before wave 7 opens, so handing a chunk the previous chunk's last frame costs no
serialisation at all and buys the one pair a per-chunk lens structurally cannot check. The comment
block above it shows the team found a real causal impossibility in `atmosphere_agent`'s
`continuity_from` and deleted the field rather than leaving a lens to fill it by guessing. That is
the right instinct, applied properly.

**`blocking_agent.md:91` locates the problem correctly.** *"A change of view between two consecutive
frames is exactly where a reversal hides."* That is true, and it is the sentence the rest of this
document is about — the prompt names the hard case precisely and then supplies a procedure only for
the easy one.

**`location_agent.md:149-153`** — every wrap slice must stand alone, so restate what it shares with
its neighbours. Non-obvious, correct, and the run's slices genuinely do read stateless.

**`movement_action_agent` correctly declines the geometry** and hands it forward, and its `from`/`to`
field (`loc_`/`subloc_` ids, or a spatial relation within one place) is the one place in the whole
chain where a stage-relative handle actually exists. Nothing uses it for that.

---

## 2 · The breaks, ranked by severity

Severity is "how much of the wave's purpose this destroys". The order to *fix* them in is different
and is given in §4.

---

### BREAK 1 — FATAL · A 180° reversal is not decidable from what the frame records
**Fix locus: DATA MODEL.** No prompt change reaches this.

**The fault.** Deciding whether image-right in view A is image-right in view B requires two inputs:
the rotation between the two cameras, and the reference object's position on the stage.
`blocking_agent.md:49` forbids the second — *"Relative, never absolute"* — and defines every
placement against the frame edge (`:109`: *frame-left, upstage, behind the counter*). A frame-edge
statement is a claim about an image, not about a stage. Stacking image-space statements from
different cameras with no transform between them does not compose into a geometry.

The first input is not available either, which the analyst under-stated. The `frame_` node's full
key set is `view, shot, angle, subjects, props, motion_phase, composition, dialogue, focus,
palette_roles` (+ the four wave-7 lens fields). `view` is a 60° **content wedge** — which way the
camera is pointed, quantised — and `angle` carries only a **vertical** term (`level` 479, `low` 27,
`high` 27, `over-shoulder` 5, plus two "slight"). **There is no lateral camera position and no
handedness anywhere in the frame node.** Two cameras can share a `view` and be on opposite sides of
the action.

`blocking_agent.md:117` calls both checks *"one-frame-invisible and one-chunk-obvious"*. The
one-chunk-obvious half is false for exactly the case `:91` names.

**Evidence.**

- *Worked case, short-film `scene_0004`, `subloc_landing_shelf`.* `frame_..._0001`, view `orb_000`,
  `screen_direction`: *"frame-right leads toward the ramp and shuttle"*. `frame_..._0003`, view
  `orb_180`, `screen_direction`: *"held frame-right toward the ramp"*, `positions`: *"the open
  shuttle hatch and ramp behind cast_lyra at frame-right"*. Two cameras 180° apart on one orbit; a
  fixed ramp cannot hold the same side of frame in both.
- *Aggregate.* 503 consecutive-frame pairs; **222 change view**; on **162 of those (73%)** the
  second frame's `screen_direction` asserts held / remains / unchanged / still / carried. Across the
  whole run, **412 of 521** `screen_direction` values (79%) are continuity claims that never restate
  the axis they claim continuity of.
- *The sharper case the analyst missed.* `view` under-determines pose **even within one wedge**.
  `frame_scene_0022_0001` and `_0002` are both `orb_000`; the second's `continuity_notes` reads
  *"Reverse of frame_scene_0022_0001"* while its `screen_direction` reads *"held from previous
  frame"*. There are 8 such same-view pairs. A shot and its reverse can share a `view`, because a
  60° wedge names what is in front of the camera, not where the camera stands. So grouping the chunk
  by `view` before checking screen direction — `blocking_agent.md:91`'s own procedure — does not
  even isolate the same-stage case.

**What would fix it.** A stage-relative handle already exists and is unused: the wrap gives every
place six named bearings, so *"cast_kirya stands toward `orb_240` of the shelf"* is relative,
coordinate-free, composable across views, and does not violate the no-coordinates rule. Nothing in
the schema invites it. The alternative is a handedness/pose term on the frame. Either is a data
model change; neither is a wording change.

---

### BREAK 2 — FATAL · `orb_N` and `rad_N` name the same wedge under opposite camera axes, and nothing records or validates which
**Fix locus: DATA MODEL, plus a validator in `storyatom/diagnose/`.** The prompt has already tried and lost.

**The fault.** An orbital camera stands outside and looks in (axis B→centre). A radial camera stands
at the centre and looks out (axis centre→B). Antiparallel — so handedness inverts: what is
frame-left in `orb_180` is frame-right in `rad_180` of the same place. Both conventions name the
same surface (`location_agent.md:61-68`: `orb_000` *"the face itself, as approached"* / `rad_000`
*"the entrance wall"*), which is why the content is indistinguishable and the error invisible. The
frame carries the string `rad_180` and nothing else. `model.py:272-273` knows the sense
(`WRAP_SENSE = {"orbital": "from outside", "radial": "from inside"}`) — but only as display text.
`_wrap_slice` (`model.py:1181-1195`) does `fields.get(wrap_key)`, then `if degrees not in wrap`, and
returns well-formed prose either way. **A mis-blocked wrap silently mirrors the axis of every frame
that resolves it — which is the input Break 1's check runs on.**

**Evidence.** Measured across all 12 declared places and all 540 frames:

| Place scale | Frames | View family used | Declared block? | Permitted by the scale table? |
|---|---|---|---|---|
| open ground | **295** | `orb_*` | yes | **no** — the row says radial only |
| building | **137** | `rad_*` | yes | **no** — the row says "its rooms carry it" |
| settlement | 31 | `orb_*` | yes | yes |
| building | 24 | `orb_*` | yes | yes |
| open ground | **24** | `rad_*` | **no** | yes — the block is simply missing |
| vehicle | 21 | `rad_*` | yes | yes |
| region | **8** | `orb_*` | yes | **no** — the row says neither wrap |

**440 of 540 frames (81%) face a wrap block the scale table forbids. Only the 24 fail loudly** —
and they fail because the *key* is missing, never because the geometry is wrong. **10 of 12 declared
places violate their own scale row**, which means the diagnosis "the agent confused *inside* with
*enclosed*" is only two thirds of the story: `region` and `building` rows were violated too. The
actual failure is that no field is constrained by any other field.

`subloc_food_terrace` is the clean illustration: scale `open ground`, declares `orbital` only, and
its six slices are unambiguously radial content — *"The cook's station and skewer line"*, *"The path
back to the dance circle"*, *"The rail overlooking lower platforms"*. Six zones you see standing in
the middle and turning, written under a key asserting the camera stands outside the clearing looking
in.

**Note on the prompt's own numbers.** `location_agent.md` already documents this failure and cites
*"290 more resolved against an orbital slice"* and *"twenty-three frames"*. The store says 295 and
24. Minor, but the prompt's figures should be corrected to match the artifact they are drawn from,
or the discrepancy will be read as evidence the analysis was not re-run.

**Why the fix is not prompt.** `location_agent.md:70-91` is already the most strenuous warning in the
system — it names the row, says *"the row is right"*, bolds *"Open ground is radial, and it is the
row you will get backwards"*, and quotes the exact eight places that got it wrong. It still went
10-for-12 wrong. A rule stated three ways and violated anyway is a rule that needs an assertion, not
a fourth sentence. `storyatom/diagnose/checks.py` already carries eight check families
(`envelope`, `identity`, `instance_collision`, `pointers`, `coordinates`, `tags`, `patches`,
`coverage`) and none of them look at geometry. `scale` → permitted wrap blocks, and frame `view`
family → the blocks its place declares, are both two-line assertions.

---

### BREAK 3 — FATAL IN EFFECT, TRIVIAL IN CAUSE · `blocking_agent` is never handed a `subloc_` wrap
**Fix locus: PLUMBING — one line at `spec.py:683`.**

**The fault.** `_spec("blocking_agent", "7", "render", (), ("frame_", "mov_", "loc_", SOURCE), …)`.
`subloc_` is not in the load-bearing list. `working_set.prefixes_for`
(`working_set.py:155-171`) filters strictly to the declared namespaces, so a `subloc_` id on a
frame's `location` resolves to nothing and is dropped without a report.

`blocking_agent.md:73` states that *"your chunk's `mov_` entries and the `loc_` **and `subloc_`**
wraps of the places it happens in arrive resolved"*, and `:71` says the wrap *"says what a body can
stand behind or in front of"*. The runner cannot keep that promise.

**Evidence.** Across the 33 blocking prompts, resolved working-set nodes by prefix: `mov_` in 33,
`loc_` in 22, **`subloc_` in 0**. **262 of 540 frames (48.5%) are set in a `subloc_`** —
`subloc_lyra_home` 161, `subloc_food_terrace` 38, `subloc_dance_terrace` 32,
`subloc_landing_shelf` 30, `subloc_sunroot_shelf` 1. `agents/wave_7/blocking_agent/scene_0007.prompt.md`
opens its working set with "3 nodes" and all three are `mov_`, while every frame in that chunk is
set in `subloc_food_terrace`.

The asymmetry is the tell: `frame_agent` at `spec.py:653`, which *composes* the geometry, is handed
`("beat_", "evt_", "panel_", "mov_", "loc_", "subloc_", …)`. The lens that authors geometry gets the
room; the lens that audits it does not. Handed nothing, blocking then does the thing
`blocking_agent.md:179` forbids — *"Invent architecture to stand behind"* — and wrote *"the table
runs along the right edge of frame"* into `frame_scene_0007_0001` for a place whose radial wrap does
not exist.

This is the same class of contract failure the `spec.py` comment block says was found and fixed for
the other three wave-7 lenses, still live in the fourth.

---

### BREAK 4 — SERIOUS · The wrap assumes every place is a point; routes are extents
**Fix locus: DATA MODEL.** Two instructions in `location_agent.md` are individually right and jointly incoherent.

**The fault.** `location_agent.md:24-32` insists on rostering *"every place the story ENTERS or
MOVES THROUGH"* — the walk, the bridge, the stair, the crossing. `:54-91` then gives every place a
six-wedge angular neighbourhood around a centre. A linear route has no centre, so the six keys
become an ordered list of stations. Nothing errors: a six-key dict was asked for and a six-key dict
came back.

Downstream, `view` silently stops meaning *which way the camera faces* and starts meaning *which
part of the route we are at* — and `blocking_agent.md:91`, told to group by view before checking
reversals, is then grouping by **location**, not by camera angle.

**Evidence.** `loc_forest_trail`, scale `open ground`, orbital: `000` *"The east bridge and bakery
window"*, `060` *"The split root chamber"*, `120` *"The fallen trunk bridge over the green ravine"*,
`180` *"The lightning-split gap and rope crossing"*, `240` *"The crystal descent arch"*, `300` *"The
cliff trail with red fruit grove"*. Six different places, not six sides of one. 80 frames resolve
against it. Feature-length `scene_0011` then alternates `orb_060` / `orb_240` across nine frames as
a walk-and-talk, and blocking wrote *"held — frame-right remains forward"* on all eight transitions.
There is no reversal to check because there is no single stage; the answer is defensible and is
right for the wrong reason.

---

### BREAK 5 — SERIOUS · The eyeline rule is inert on 79% of the eyelines it governs, and the field holds two incompatible predicate types
**Fix locus: PROMPT (narrow the claim) + DATA MODEL (type the entry).**

**The fault.** `blocking_agent.md:117`: *"If Sett looks camera-left at the counter and Ren, at the
counter, also looks camera-left, they are not looking at each other."* Sound only when: (a) it is
one frame — across two frames it inherits Break 1 entire; (b) the two subjects have appreciable
lateral separation, since the sign of a screen direction is the sign of a projection, and on
face-on two-shots, shots down a counter, over-shoulders and POVs the lateral component approaches
zero and the sign flips on a few degrees of head turn; (c) the relation is lateral — there is no
vertical term anywhere.

And `eyelines[]` is an untyped prose list carrying **two incompatible predicates**: a graph relation
(*"cast_kirya looks at cast_lyra"*) and a screen vector (*"cast_lyra looks camera-left"*). Only the
second can be evaluated, and the first is strictly more useful — so the schema rewards writing the
form the rule cannot fire on.

**Evidence.** 491 eyeline entries across 540 frames; **102 (21%) carry any left/right term** — the
rule is inert on the other 389. **149 frames have no `eyelines` at all**, including `scene_0018`
frames 0001-0014, where 12 of 14 are empty while two people sit and talk. Mixed types inside one
entry: `frame_scene_0004_0004` — *"cast_lyra looks up and frame-right; cast_kirya looks at
cast_lyra"*. No vertical handling: `frame_scene_0003_0001..0007` run entirely on *"cast_kirya looks
frame-down at cast_lyra"* down a stair, with `screen_direction` *"frame-down leads to the terrace
below"* — a value the field is not defined for (`:112`, *"which way travel runs across the cut"*).
`angle: over-shoulder` appears on 5 frames, where the foreground subject's gaze has no readable
left/right at all.

---

### BREAK 6 — SERIOUS · The rule fails inside a single patch written by a single call
**Fix locus: PROMPT.** This is the one break a prompt change genuinely fixes.

**The fault.** `frame_scene_0007_0004` (feature-length), one `position` value, three keys
contradicting each other:

- `screen_direction`: *"held — frame-left remains toward cast_kirya and the dance circle"*
- `positions[1]`: *"cast_kirya's shoulder is a blur at the **right** edge of frame"*
- `eyelines[0]`: *"cast_lyra looks camera-**left** at cast_kirya"*

`frame_agent` had written the shoulder **unsided** — *"Kirya's shoulder is a blur at the edge of
frame"*. So blocking introduced the side itself and then contradicted it twice, in one emission,
with all three strings in view. This is not the subtle cross-view case; it is exactly the break
`:117` calls *"one-chunk-obvious"*, and it demonstrates the rule is not merely hard to apply — it is
not being applied at all, even where it is trivially applicable.

The frame's view is `rad_180` of `subloc_food_terrace`, which declares no radial wrap, so there was
nothing to check the invented side against (Break 3).

**What would fix it.** A stated self-check in the same spirit as `chrono_agent`'s `grain_check`:
before closing the patch, name which frame edge each subject is on and read the eyeline terms back
against that list. It costs one sentence and it catches the intra-patch class outright. It does not
touch Break 1.

---

### BREAK 7 — MODERATE · 16 frames received no blocking at all, in interior positions, and nothing reports it
**Fix locus: CODE — a `diagnose` completeness check.** Not previously named by any report I received.

524 of 540 frames carry a `position`. The 16 that do not are **not** a tail truncation: they sit in
interior runs — feature-length `scene_0015` frames 0007-0010 of 20, `scene_0018` frames 0007-0009
and 0039-0043 of 43, short-film `scene_0002` frames 0010-0013 of 32. Meanwhile the largest chunk in
the run, `scene_0023` at 64 frames, was patched complete — so this is not output exhaustion, it is
frames simply skipped.

`scene_0018` is the *"six years"* scene, the pivot of the episode, and 8 of its 43 frames have no
blocking. Nothing in the run report says so. The wave has no completeness assertion: `patches_field`
tells the runner which field this lens owns, and nothing checks that every frame in a chunk received
one.

---

### BREAK 8 — MINOR (audit only) · The patch ledger cannot tell two scopes' frames apart
**Fix locus: DATA MODEL (a scope column on `patches`).**

The `patches` table is `(id, project, node_cid, field, before, after, author, kind, run, at)` — no
scope column. 549 `position` patches cover **499 distinct `node_cid`s** and **524 (scope, cid)
frames**, because **25 frame cids exist under more than one scope** (362 cids do, run-wide: `dlgx_`
96, `mov_` 62, `chr_` 56, `vw_` 56, `frame_` 25, `evt_` 24…). The node writes are correctly
scope-keyed — feature-length `frame_scene_0004_0003` holds dance-terrace blocking and short-film
`frame_scene_0004_0003` holds landing-shelf blocking, and neither overwrote the other — so this is a
provenance defect in the audit trail, not graph corruption. It matters here only because the audit
trail is what you would use to investigate Breaks 1 and 6.

---

### The mark that has nowhere to go

`blocking_agent.md:187` requires every placement to carry a mark — **attested** where the source
stated it, **placed** where the lens supplied it — and calls it *"what you owe in place of a
coordinate"*. It is the only mechanism that would make invented blocking findable later, and it is
the same insight as `movement_action_agent.md:119`'s stated/implied/required, which **is** a real
field (`attested`, populated on 266 `mov_` nodes).

It is emitted **0 times**. Across 524 `position` values, `attested` appears in none and `placed` in
one, incidentally. The reason is visible in the prompt itself: the value table at `:107-115` has no
key for it. The instruction asks for a mark the schema gives it nowhere to sit. **Fix locus: DATA
MODEL** — add the key to the table, or drop the instruction.

---

## 3 · What does not hold in the reasoning, as opposed to in the data

Three claims in the prompt are wrong as arguments, independent of any run:

1. **`:117` "Both are one-frame-invisible and one-chunk-obvious."** The same-frame reading of the
   eyeline example is one-frame-*visible* (Break 6 is exactly that case). The cross-frame reading is
   one-chunk-*invisible* (Break 1). The sentence is true of neither reading; it is true of a third
   case that does not exist.
2. **`:91` supplies a procedure for the case it does not need one for.** *"A frame that faces the
   same slice as the one before it and reads as facing the other way"* — same view, so already
   visible; and Break 1's 8 same-view reverse pairs show that even this case is not decidable from
   `view`.
3. **`:49` "Relative, never absolute" conflates two different things.** *Behind the counter* and
   *upstage of the door* are **stage-relative** and compose across views. *Frame-left* is
   **image-relative** and does not. The prompt lists them in one breath as the same discipline, and
   the run overwhelmingly chose the image-relative form, because that is the form the
   `screen_direction` field asks for. The no-coordinates rule is right; the collapse of two
   coordinate frames into one category is what makes the wave unfalsifiable.

---

## 4 · What to fix, in order

Severity order is §2. Repair order is not the same, because Break 3 is the cheapest fix in the set
and it changes the input to everything else.

| # | Fix | Locus | Cost |
|---|---|---|---|
| 1 | Add `"subloc_"` to `blocking_agent`'s load-bearing tuple, `spec.py:683` | plumbing | one line |
| 2 | Assert `scale` → permitted wrap blocks, and frame `view` family → blocks the place declares, in `storyatom/diagnose/checks.py` | code | one new check family |
| 3 | Add the stated edge-list self-check to `blocking_agent.md` (Break 6) | prompt | one paragraph |
| 4 | Give `positions[]` a stage-relative form — a wrap bearing, not just a frame edge (Break 1) | data model | schema + prompt |
| 5 | Type `eyelines[]` so relation and screen-vector are separate keys (Break 5) | data model | schema + prompt |
| 6 | Add the attested/placed key to the `position` value table, or delete the instruction | data model | small |
| 7 | Assert every frame in a chunk received its lens's owned field (Break 7) | code | one check |
| 8 | Decide what a wrap means for a route (Break 4) | data model | design decision |
| 9 | Scope column on `patches` (Break 8) | data model | migration |

**Do not** attempt Break 1 by rewording `blocking_agent.md`. Break 2's history is the argument:
`location_agent.md` states its rule three times, bolds the trap, and names the eight places that
fell into it — and the next run went 10-for-12 wrong anyway.

---

## 5 · Where I depart from the report I was given

Only one blocking analyst's report reached me, truncated. Verification of its load-bearing claims,
and my departures:

| Claim | Verified? | Note |
|---|---|---|
| 0 of 33 blocking prompts carry a `subloc_` node; 22 carry `loc_` | **exact match** | mine: `mov_` 33 / `loc_` 22 / `subloc_` 0 |
| 262 of 540 frames set in a `subloc_` | **exact match** | |
| 440 of 540 frames face a forbidden wrap block; 24 fail loudly | **exact match** | 295 / 137 / 8 breakdown confirmed |
| 10 of 12 places violate their scale row | **exact match** | |
| 222 consecutive pairs change view | **exact match** | |
| 156 of 222 (70%) assert "held" | **73% (162)** | different keyword set; same conclusion |
| 401 of 521 `screen_direction` are pure continuity claims | **412 of 521 (79%)** | as above |
| 101 of 491 eyelines carry L/R | **102 (21%)** | |
| the attested/placed mark is never emitted | **confirmed** — 0 / 524 | and I add the reason: the value table has no key for it |
| **"not one reversal is reported anywhere in 540 frames"** | **I disagree in detail** | see below |

**On reversals.** The word "reverse" appears in 75 frames' `position`. 53 of those are negations
(*"without reversal"*, *"the stumble does not reverse direction"*). The remaining 22 are **not** the
inertness the analyst describes — they are craft usage: *"Reverse of frame_scene_0022_0001; eyelines
match across the cut"*, *"reverses to face Bok; ramp now frame-right"*,
`frame_scene_0017_0009`'s *"reversed — camera-right is now away from the room and into the night"*.
The lens does notice and describe deliberate reverses. **The accurate statement is narrower and
worse:** the lens never once records a reversal as a **fault** — no `continuity_notes` in 540 frames
reports a break it could not patch, which `blocking_agent.md:164` explicitly requires. So it is not
that the lens is blind to reversal as a concept. It is that it has no way to distinguish a reverse
that is the edit from a reverse that is a break, which is Break 1 restated from the output side.

**Where I go further than the report.** Four findings are mine and are not in it: the same-view
reverse pairs (Break 1, the sharper form of the argument — `view` under-determines pose even within
one wedge); `angle` carrying only a vertical term, which closes off the last place a pose could have
hidden; the 16 unpatched frames (Break 7); and the patch-ledger scope ambiguity (Break 8).

**Where I soften it.** The report calls the wave's design instinct sound in several places and I
agree more strongly than it does. The boundary-frame handoff and the disjoint-field encoding are
genuinely good engineering, and the `atmosphere_agent` `continuity_from` deletion shows the team
already knows how to recognise a field a lens can only fill by guessing. Breaks 1, 5 and the
attested mark are three more instances of exactly that pattern, and they should be resolved the same
way — by changing the field, not by asking harder.

---

## 6 · What I could not establish

- **Whether three analysts disagree.** I received one report, truncated mid-sentence. §5 compares my
  measurements to that one report only.
- **Whether the trailer path works at all.** No trailer branch ran in this store — no `cut_` nodes.
  `blocking_agent.md:17,21` defines a trailer chunk as one `cut_` and forbids enforcing geometry
  across movement seams. That rule is unexercised and untested.
- **Whether Break 1 is fixable by wrap bearings in practice.** The bearing handle exists and is
  coordinate-free, so it satisfies `:49`. Whether a model reliably places bodies against a named
  bearing rather than the frame edge is an empirical question no run answers.
- **Why 16 frames were skipped.** I established that it is not chunk size and not tail truncation.
  The raw responses under `agents/wave_7/blocking_agent/` would settle it; I did not read all 33.
- **Whether the 25 cross-scope `frame_` cid collisions ever caused a wrong write.** The two cases I
  sampled were correct and scope-distinct. I did not check all 25.
