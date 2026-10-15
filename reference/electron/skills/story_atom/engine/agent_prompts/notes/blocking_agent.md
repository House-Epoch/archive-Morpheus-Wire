---
aliases: [blocking agent, blocking_agent, staging lens, bearing, stage geometry]
tags: [type/agent, project/story-atom, plan/v1.5, wave/7]
created: 2026-08-08
updated: 2026-08-13
wave: 7
kind: render
namespace: none — patches `position` and `bearing` fields on `frame_`
model: grok-4.3
---
# blocking_agent

> **The prompt itself:** [[prompts/blocking_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 7. Fan-out — one call per chunk, in parallel with the other three lenses and with itself. Says where every body and every object in a chunk's frames stands, how it is posed, and how it sits relative to the others and to the place. 🚶

> [!abstract] The job is descriptive, and that is a change
> This lens used to **audit** — screen direction across the cut, eyeline matching across a reverse. It now **describes**: per frame, in free prose, the arrangement of bodies and objects, reasoned from the camera frame as composed, from `mov_`, from the wrap and from the source. Plus one **bearing** per place the chunk visits, chosen with the whole chunk in view.
>
> The reason is not taste. The audit was not decidable from what a frame records, and the run proves it was never being done.
>
> The descriptive job is not captioning. Frames are blind pictures. This lens is the solver: declared shots are the camera path, `mov_.from`/`to` is the body path, the wrap is the room. **See the whole environment** so what this camera sees is grounded — the true cut of a true room. **Write only who this camera sees** — frame level is the camera's truth, not the roster. `screen-left`/`screen-right` name this picture only. You reason with the whole chunk; you write as if each picture is the only one that will be read. No *as before*. No off-screen company in the prose. No generic door when the wrap named this one.

## Why the job changed

### The verification the schema cannot state

A `frame_` records `view` — a **60° content wedge**, which way the camera is pointed, quantised — and `angle`, which carries height and tilt (`level` 479, `low` 27, `high` 27, `over-shoulder` 5) and **nothing lateral**. There is no camera station and no handedness anywhere on the node.

Deciding whether image-right in view A is image-right in view B needs two inputs: the rotation between the two cameras, and the reference object's position on the stage. The first is absent from the schema. The second is exactly what the old prompt's *relative, never absolute* forbade stating. So the check the wave existed to perform was not difficult — it was **unstatable**, and the old prompt nonetheless called a reversal *"one-chunk-obvious"*.

The output is what an unstatable check produces:

| Measure | Live run |
|---|---|
| `screen_direction` values that are bare continuity claims never restating the axis | 412 of 521 (79%) |
| consecutive pairs changing view on the **same place and same wrap** | 203 of 465 |
| of those, asserting held / remains / unchanged | 147 |
| of those, across a turn of ≥120° | 73 — across a full 180°, 20 |
| reversals recorded as a **fault**, which `:164` required | **0 in 540 frames** |
| the attested/placed mark, required at `:187` | **0 emitted in 524 values** |

`frame_page_0002_0001..0006` is the clean case: six frames, `orb_000 → 060 → 120 → 180 → 240 → 300`, one dance circle, and every transition says *frame-left remains stair side, frame-right rail side*. A camera carried a full orbit around a fixed pair cannot hold a fixed landmark on a fixed side of frame. The claim is not merely unverifiable — it is **false, six times, inside one chunk, on the one span the lens can see whole**.

### What is dropped, and what of it survives

| Dropped key | Why | What survives, and where |
|---|---|---|
| `screen_direction` | Never held what it was defined as — only 77 of 499 values describe travel at all, 183 are three words or fewer, 148 are the literal string `held` | The part that carried was a **placement** with a fixed referent (*frame-right toward the ramp*). Placements go in the prose, against a bearing that composes |
| `eyelines[]` | The rule fired only on the screen-vector form — the less useful one, and the one the wedge cannot validate. 84% of entries (391 of 466) already carried a graph relation; only 20% a vector | The **relation** survives into the prose. `frame_scene_0016_0021`/`_0022` are a genuinely correct reverse pair, and what made them correct was holding eight frames at once and keeping one arrangement — which prose preserves. The vector goes |
| `facing` | 499 of 499 are a single string covering all subjects and restating `positions` near-verbatim. Eight consecutive frames of *"Lyron faces frame-left; Lyra faces frame-right"* beside *"Lyron explains from frame-right; Lyra listens from frame-left"* | Facing is **pose**, and pose is now half the prose's job |
| `proximity[]` | Mean 47 characters, overwhelmingly a third restatement of the same fact — *"the table width between them"* five frames running. Its existence violated the prompt's own *say it once, then "as before"* rule | Distance that carries is one clause of staging |
| `entrances_exits[]` | 10 entries in 499 frames. Six of the ten describe an entrance **between** frames, which is a `mov_` restated and is [[movement_action_agent]]'s field | The four real ones are one clause of staging |
| `continuity_notes` | Its one required job — record a break you cannot patch — was done **zero** times. What it did carry was re-derived input: 85 of 499 name a prior frame id, 23 say *"opens the chunk"*, both facts the runner already supplies | The **boundary-frame inheritance** survives, in the prose, as the thing the first frame's paragraph opens on. That is the one thing the field was genuinely good for |
| `positions[]` | Already prose — 899 strings across 499 frames, every one a `str`, each a full clause or more. The list never did work a paragraph would not | It **is** the prose |

> [!danger] The loss nobody has named: the break report
> It is already lost — 0 of 499 — and free prose will not revive it. A prose paragraph has nowhere for *"I could not patch this"* to be **found** by a reader who is not reading all 499 values. The sentence-only version has a 0% hit rate over a full run.
>
> This is flagged rather than assumed. Reviving it needs a fourth key plus a `diagnose` check, and that is a design decision, not a wording one. What the prompt does ask for instead is the one break in this lens's reach that **is** decidable from the payload: a frame whose `view` names a block its place declares nothing for. That is a referential fact about two objects the agent holds, not a claim about an axis.

## The bearing

### Why it is a field of its own and not `view`

The obvious alternative was to move `view` to wave 7 and let blocking own it. Five arguments against, in force order.

1. **Three siblings read `view` at the instant blocking would be writing it.** All four wave-7 prompt files for `page_0001` carry `view: <token>` once per frame. `runner._chunk_lines` withholds only `PATCH_FIELDS`, derived from every wave-7 `patches_field`. Making `view` blocking's patch field withholds it from [[atmosphere_agent]], [[sfx_agent]] and [[state_tracker_agent]] — and atmosphere is the one that structurally needs it, because a detail close carries a view precisely so wave 7 has *"a side of that place to put the light on"*. Atmosphere would then read a superseded proposal with no way to know it was superseded. Silent degradation, on the lens that most depends on the field.
2. **`view` is also an edge, and blocking cannot write edges.** [[frame_agent]] emits `{"to": <place>, "type": "views", "view": "rad_180"}` — present on 494 of 515 frames, carrying the degree token verbatim. The patch mandate is `{cid, field, value}` and nothing else. Two copies, one stale, and the stale one is what the store persists.
3. **`view` is one of four terms of one composition.** Three wave-7 role prompts forbid changing `shot, angle, view, focus` **as a set**, on the stated ground that reframing is a frame-authoring decision. Moving one of the four splits a composition across two waves.
4. **The author's own words do not ask for it.** *"which degree best fits **the shot** from context"* — the shot already exists. That is a second-order judgment about a first-order decision, which is what a separate field records.
5. **The 81% forbidden-block fault is not caused by ownership.** It is caused upstream by [[location_agent]] writing wraps its own scale row forbids (10 of 12 places), plus nothing asserting that a frame's view head resolves to a wrap the place declares. Moving `view` one wave later constrains nothing.

And the premise of the alternative is false on its face: *blocking is the only lens that sees a whole chunk plus the wrap* — [[frame_agent]] is handed `beat_ evt_ panel_ mov_ loc_ subloc_ state_ dlg_ dlgx_ vis_` over the same chunk. It sees strictly more.

> [!info] Non-overlapping, so no precedence rule is needed
> `view` says what is in front of the camera, **per frame**. The bearing says which side of the place the staging is measured from, **for the run**. They are different questions and neither can contradict the other, which is why (b) needs no rule for who wins — only one sentence telling the reader the difference.

### Chunk-scoped, and qualified by a place

The bearing is `{place, wrap, degrees}` and all three already exist.

- **`place` is required.** 23 of 465 consecutive pairs change `location`, so a chunk spans places and `view` is bound to one only via the separate `location` field.
- **`wrap` is the axis, spelled out.** `orb_N` and `rad_N` do not leave the axis unrecorded — the head **is** the axis, and `wiki/model.py:273` `VIEW_WRAP = {"orb": "orbital", "rad": "radial"}` reads it. What is missing is that nothing binds the token to a place that **declares** that wrap, so an unresolvable token is indistinguishable from a resolvable one at the point of use. `_wrap_slice` computes exactly that binding and throws it away as display text: it returns well-formed prose for *"declares no radial wrap"* and for a real slice alike.
- **`degrees` must be a key that wrap actually holds.**

> [!warning] The two heads are not mirror-images of one grammar
> Orbital anchors on `facing`; its `000` is *"the face itself, as approached"* — a **camera station**. Radial anchors on `entrance`; its `180` is *"what you face on walking in"* — a **look direction from an assumed station**. Orbital fixes handedness because it says where the camera is. Radial fixes it only if you grant the camera is at the centre, which is a fiction for a thirty-metre terrace and is the real reason the same degree under two heads inverts. Any fix here is asymmetrical, not a mirror patch.

**Chunk, not frame**, because camera stability is a property of a run of shots and 12 of 34 chunks touch four or more distinct views — a real decision no per-frame field can hold. And because which blocks legally exist is a property of the **place**: 440 of 540 frames faced a block their place's own scale row forbids; 24 faced a block their place declares nothing at all for (`subloc_food_terrace` radial ×15, `subloc_dance_terrace` radial ×9).

### Will a model actually place against a bearing?

Empirically, and honestly: **19 bearing tokens already appear spontaneously inside `position` prose** with nothing in the old prompt inviting them — `frame_scene_0020_0003` writes *"cast_kirya faces orb_060 (bakery window)"*; `frame_scene_0020_0015` writes *"cast_lyra lies on her back on the far side of the gap at orb_180"*. The reach is natural.

Caveat that has to be stated: most of the 19 are on `loc_forest_trail`, where the six slices are six different places along a route rather than six sides of one. That is the degenerate case working, not the general one.

## What is kept

Nothing sound was thrown out with the audit.

- **The chunk plus one preceding frame** as the unit, and the **boundary-frame handoff** at segment 9. [[frame_agent]] wrote every frame before wave 7 opened, so it costs no ordering and the fan-out stays fully parallel. It arrives as `frame_agent` composed it: `position`, `bearing`, `light`, `weather`, `sound` and `state` withheld, because which sibling had landed when the payload was built would be an accident of scheduling. The prose now opens on what it inherits — 23 values already did this well, and `frame_page_0002_0001` carried *"Inherits screen direction from frame_page_0001_0006"* across a real chunk seam.
- **Disjoint field ownership at wave 7.** Held across all 41,112 patch rows; no lens ever wrote a sibling's field. It is encoded in `spec.py` via `patches_field` rather than left to prose so a test can prove it.
- **The attested / placed mark**, now with a key to sit in. Same shape as [[movement_action_agent]]'s stated / implied / required, which **is** a real field, populated on 266 `mov_` nodes — so the precedent exists and works.
- **`crd_` is blocked by its edge and its density, never by its members.**
- **The trailer rule**: geometry holds inside a movement and not across movements. Still unexercised — no `cut_` nodes have run.

### Relative, never absolute — re-cut

The old rule collapsed two coordinate frames into one category, and that collapse is what made the wave unfalsifiable.

*Behind the counter* is **stage-relative**: it survives a reframe and composes across views. *Frame-left* is **image-relative**: a claim about one rectangle, with no transform to the next. The prompt listed them in one breath and the run chose the image form overwhelmingly — frame-left 264, frame-right 420, camera-left 103, camera-right 97, **upstage 0, downstage 0** — because that is the form `screen_direction` asked for.

The no-coordinates rule survives intact. The bearing is what finally makes it survivable: *"toward `orb_240` of the shelf, three paces off the rail"* is stage-relative, coordinate-free, and composes, which *frame-left* never did.

One narrower rule is added and it kills the worst single patch of the run. `frame_scene_0007_0004` took a shoulder [[frame_agent]] had deliberately written **unsided**, gave it a side, and then contradicted that side twice inside the same value with all three strings in view. So: you may **carry** a side the frame's own `composition` fixed; you may not **introduce** one.

## Emits

Two fields, and nothing else.

| Field | Shape | Scope |
|---|---|---|
| `position` | `{staging, mark}` | one patch per frame |
| `bearing` | `{bearings: [{place, wrap, degrees, why}]}` | one patch per chunk, on the chunk's **first** frame |

`staging` is the prose — every body and every object, posed, relative. `mark` is one short entry per placement: `subject`, `placement` in a few words, `mark` reading `attested` or `placed`, and `from` naming the handle. The entries are an **index into** the prose, never a second telling of it — the old schema's three keys restating one placement three times is the failure being designed against.

> [!important] The mark is now load-bearing rather than advisory
> `positions[]` was already free prose, so the move costs less structure than it sounds. What it removes is the last cue that lets a reader spot invention, and the prompt already names that failure: *"smoothing invented blocking into consistent invented blocking… Coherent fiction is harder to spot than incoherent fiction."* Free prose makes that failure **easier**, not harder. The mark is the only remaining defence, and it was emitted 0 times in 524 values because the old value table gave it nowhere to sit.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries — `cast_`, `loc_` **with its wrap**, `prop_` |
| 5 | wave-3 and 3.5 registries — `chrono_index`, `dialogue_extract`, `mov_` |
| 6 | the cut so far — the `scene_`s and `beat_`s the chunk sits among. **Not the frames** |
| 7 | **role prompt** — the staging, the bearing, the failure modes |
| 8 | output mandate — a patch shape, not a node shape |
| 9 | **the chunk** — the **SHOT TOUR**, then its frames in order, then **the working set**, then **the previous chunk's last frame** |
| 9.5 | the role restated in a paragraph |
| 10 | the ask — one line |

**What it actually needs.** The chunk's frames · `mov_` · the `loc_` **and `subloc_`** wraps · the source.

> [!bug] `subloc_` was a silent contract failure and is now fixed
> `spec.py` declared this lens load-bearing on `("frame_", "mov_", "loc_", SOURCE)`, and `working_set.prefixes_for` filters strictly to the declared namespaces — so a `subloc_` id on a frame's `location` resolved to nothing and was dropped with no report. **0 of 33 blocking prompts carried a `subloc_`** while **262 of 540 frames** sit in one, and the role prompt promised they *"arrive resolved"*. The tuple is now `("frame_", "mov_", "loc_", "subloc_", SOURCE)`. Without it the bearing has nothing to resolve against on half the frames.

## Canon

Mints nothing. No prefix.

| | |
|---|---|
| Namespace | none — patches fields on `frame_` |
| Owned fields | `position` · `bearing`. `staging`, `mark` and `bearings` are keys **inside** the values |
| References | every namespace, and mints in none |
| Tags on a patch | `wave/7` `kind/render` `scope/` `authored_by/blocking_agent` `locked/` |

Full grammar: [[Canon and Naming v1.5]].

## Why this is not a cheap-model call

Waves 5 and 6 run on **DeepSeek V4** because they elaborate a supplied list under a band. Wave 7 is not that. This lens holds a chunk of frames at once, reads a wrap against a scale, deduces poses from motion phases, and decides one bearing for a whole run of shots. That is reading, not filling in, and it is why blocking runs on **grok 4.3** alongside the other three wave-7 lenses. The descriptive redefinition does not make it cheaper: covering every body and prop with a pose is more judgment per frame than a continuity claim was, not less.

## Failure modes

| Failure | Shape |
|---|---|
| **Smoothing invented staging into coherent invented staging** | The characteristic one, restated for prose. Arbitrary placements arranged into a room that could exist, everyone posed, none of it from anywhere. Free prose makes coherent fiction cheaper to write than it has ever been, because nothing in a paragraph looks wrong |
| **Describing the shot instead of the stage** | Retelling shot scale, focus and composition in longer words. Restating `view` in one clause is required, not this failure |
| **The roll call** | A paragraph per body that says nothing — the prose form of *"seven full stagings, none of them meaning anything"* |
| **Choosing a bearing the place does not declare** | `rad_180` is a well-formed string for a place with no radial wrap and resolves to prose about nothing without erroring. 24 frames did exactly this |
| **Describing the deed instead of the geometry** | The line against [[movement_action_agent]]. The deed is a `mov_`; the arrangement at the instant sampled is this lens |
| **Enforcing geometry across a trailer's seams** | A body standing elsewhere after a movement seam is the edit |
| **Writing presence instead of visibility** | Staging the person the lens cannot see. Frame level is the camera's truth |
| **Treating a cut as a walk** | A `view` change moves the body with the camera. The body stays; the camera moved |
| **Writing the delta** | `as before` / `unchanged` on a **visible** body. Honest inside the chunk, empty downstream — each frame/panel prompt is stateless |
| **Reuse below 75%, or the wrong earlier frame** | Piggyback is only the **nearest earlier** frame that still is this picture (last known moment). A first-match or a later id is a miss |

## Open

- **The break report.** Reviving *"I could not patch this"* as a findable signal needs a fourth key and a `diagnose` check. Flagged, not assumed — see the danger callout above.
- **Chunk size.** A forty-frame scene may exceed what one call can hold in order, and the prose job is heavier per frame than the old one. A comic `page_` and a trailer `cut_` are naturally bounded; only film scenes have this.
- **Whether the trailer path works at all.** No `cut_` nodes have ever run. The rule is unexercised.
- **Routes.** `loc_forest_trail`'s six slices are six places along a walk, not six sides of one. A bearing on a route names the block the staging opens from, which is defensible and is not the same thing a bearing means on a room. That is a wrap-model question, not a blocking one.

## What the redefinition moved elsewhere

Disjointness at wave 7 is stated in four role prompts, not one, and three of them named this lens's old field set. Re-synced with the rewrite:

- [[atmosphere_agent]], [[sfx_agent]], [[state_tracker_agent]] — *"blocking_agent patches position"* now reads **position and bearing**, and the *"patch position, facing or eyeline"* prohibition now names **position or bearing**, because `facing` and `eyelines` no longer exist to be prohibited. `state_tracker_agent`'s withheld-fields sentence gains `bearing`.
- [[frame_agent]] — three sentences said this lens **audits** its view choices afterwards. It does not, and the correction matters in that direction more than in this one: nothing after wave 6 re-checks a sequence of views, so frame_agent's choice is final and its prompt now says so.
- `docs/v1.5_contract.md` — the wave-7 field split, and a paragraph stating what `position` and `bearing` hold and that screen direction is checked nowhere.

The sibling **notes** still carry the old phrasing in their prohibition lists and in [[frame_agent]]'s open questions. Listed as follow-ups rather than edited here, because each has a vault twin another workflow may be holding.

**The payload promise was verified, not assumed.** A wave-7 blocking slice built from the live store for `page_0004` carries the six frames with `view`, `shot`, `angle`, `composition`, `subjects`, `props` and `motion_phase`; the `mov_` set resolved with its `phases` and its `attested`; `subloc_food_terrace` resolved with `scale`, `facing`, `entrance`, `orbital{}` and `radial: null`; and `page_0003`'s last frame under its own heading. Every instruction in the role prompt has an object in that payload to answer from. The `subloc_` follow-up has landed and segment 9's promise is now true.

## Follow-ups this file assumes

- `spec.py` — blocking's `patches_field` becomes `"position,bearing"`. This is what makes `check_patches` accept the second field (`checks.py` derives `owned` from `spec.patch_fields`) and what puts `bearing` in `PATCH_FIELDS` so the three siblings and the boundary frame are shown the frame **without** it. `view` must **not** be added to any `patches_field` — that is the whole of the ownership decision, expressed in one line of the table.
- `diagnose/checks.py` — a ninth check family, **geometry**. A1: a declared wrap has its anchor (`orbital` requires `facing`, `radial` requires `entrance` — this already holds perfectly today, on exactly the two places declaring a radial wrap). A2: a frame's `view` head resolves to a wrap its `location` declares and the degree is a key in it — 24 of 515 frames fail loudly. A3: the same, for blocking's bearing against its own named place. A4: `scale` versus declared wraps, reported as a **disagreement between two declared fields with no culprit named**, because the honest reading of `subloc_lyra_home` may be that the *scale* is wrong, not the wrap; `fix_class` is `FIX_PROMPT_WORDING` against [[location_agent]]'s scale section.
- `check_coverage` — assert every frame in a chunk received its lens's `patches_field`. 16 frames got no `position`, in interior positions, and nothing reported it.
- [[location_agent]] — make the wrap **derived** rather than chosen. The row is a function of `scale`, and the fan-out already gives the per-place call its own roster's scale, so the ask can hand it the permitted set for the scale just declared instead of restating the table and hoping. Stating the rule three ways has been tried and went 10-for-12 wrong. Also correct its figures: it cites *"290 more resolved against an orbital slice"* and *"twenty-three frames"*; this store gives **415** and **24** over the 515 **current** frames. (Every other count in this file is over the 540 `frame_` rows the store holds including superseded versions — 524 of which carry a `position` and 521 a `screen_direction`. Both populations are real and the same fault is 440 of 540 under the other one; the current-frame figure is the one to put in a prompt, because it is what `is_current=1` returns and what a reader can reproduce.)

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[frame_agent]] · [[movement_action_agent]] · [[atmosphere_agent]] · [[sfx_agent]] · [[state_tracker_agent]] · [[location_agent]] · `staging_agent` (retired) · [[contradiction_agent]] · [[Frame Geometry]]
