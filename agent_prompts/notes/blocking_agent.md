---
aliases: [blocking agent, blocking_agent, staging lens, screen direction, eyelines]
tags: [type/agent, project/story-atom, plan/v1.5, wave/7]
created: 2026-08-08
updated: 2026-08-08
wave: 7
kind: render
namespace: none — patches `position` fields on `frame_`
model: grok-4.3
---
# blocking_agent

Wave 7. Fan-out — one call per chunk, in parallel with the other three lenses and with itself. Patches where bodies stand across a chunk's frames, and across the cut into the chunk. 🚶

> [!abstract] Continuity is only checkable across a span
> A frame cannot tell whether it contradicts the frame before it, because it never sees the frame before it. A whole-piece pass is unaffordable. The chunk has to be **the largest unit over which *nobody teleports and eyelines hold* is a statement you can check** — so that is the chunk, and that is the whole argument for wave 7's shape.

### What the chunk before this one hands it: the boundary frame

The chunk is a span and a **chunk boundary is a cut**, which left the one pair of frames this lens most needs and structurally could not have: the last picture of chunk N against the first of chunk N+1. The prompt claimed to check screen direction across a finished sequence and the sequence it was handed stopped at its own edges.

So the slice carries **the previous chunk's last frame**, at segment 9, under its own heading. Two properties make that cheap:

- It costs no ordering at all. [[frame_agent]] wrote every frame at wave 6, before wave 7 opened, so the boundary frame is already in the store and this fan-out stays fully parallel. Contrast [[state_tracker_agent]], whose handoff is a predecessor **call's** answer and whose fan-out is therefore chained.
- It arrives **as `frame_agent` composed it**. `position`, `light`, `weather`, `sound` and `state` are withheld, because the sibling calls writing them are in flight — which of them had landed when this payload was built would be an accident of scheduling rather than a fact about the piece. Geometry is inherited from the frame, from `mov_` and from the source rows, never from another call's patch.

The cut **out** of the chunk stays unowned here and is owned by the chunk after it, which is handed this chunk's last frame the same way. Every seam is checked exactly once, from its right-hand side.



### The chunk is the scope's container

| Scope | Chunk |
|---|---|
| film | one `scene_` |
| comic | one `page_` |
| trailer | one `cut_` — the trailer has no scenes, so a cut movement is the unit |

Same lens, same application, different unit. A film scene, a comic page and a trailer's cut movement are each the span inside which bodies are expected to hold their places relative to each other.

> [!note] The trailer case is the interesting one
> A cut movement deliberately juxtaposes non-contiguous material. Screen direction and eyeline matching are real *within* a movement — that is what makes it read as one gesture rather than a shuffle. **Across** movements they should usually not be enforced: a reversal between two movements is the cut working, not a break to patch. Where the piece is a trailer, hold geometry inside the chunk and leave the seams between chunks alone.

## Role

Answers **where bodies stand across this chunk's frames, and whether that stays coherent**. It patches existing `frame_` nodes and authors no frames of its own. Every field it writes is a placement, a facing, or a relation between the two.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries — `cast_`, `loc_` **with its wrap**, `prop_` |
| 5 | wave-3 registries — `chrono_index`, `dialogue_extract` **with the `dlgx_` lines authored at 3.2** |
| 6 | the cut so far — the authored frames and the `mov_` set they sample |
| 7 | **role prompt** — blocking, continuity, the failure modes |
| 8 | output mandate — a patch shape, not a node shape |
| 9 | **the chunk** — this `scene_` / `page_` / `cut_`'s frames in order, then **the working set** |
| 10 | the ask — one line |

**What it actually needs.** The chunk's frames · `mov_` · the `loc_` wrap · the source. The frames are what it patches, `mov_` says what travel the placements have to accommodate, the wrap says what a body can stand behind or in front of, and attested staging survives only in the source.

> [!info] The working set at segment 9, and the row range that is not there
> Row 9 used to promise a **source row range** for the chunk and nothing assembled one. It is gone from the claim rather than computed, because a chunk's extent is written two ways in the store — `chr_` carries `extent` as a pair of integers, `dlg_` writes it as a coordinate string — and reconciling those here would be the mechanical layer normalising an agent's output. The source is at segment 2, whole and at full width, on every call; nothing is cut out and nothing is withheld.
>
> What segment 9 does now append is a working set: the chunk's `mov_` entries and the `loc_` and `subloc_` wraps of the places it happens in, **resolved** from the ids the chunk and its frames already name. A join, never a selection, bounded by this lens's load-bearing column in the roster — which is what makes that column operative rather than advisory. It duplicates the registries above deliberately: the prefix has to stay byte-identical for the cache to hold, and segment 9 is per-call by construction.

### The view is an edge this lens can walk

[[frame_agent]] carries **exactly one** `view` per frame and emits it as an edge — `{"to": "<subloc_ or loc_ id>", "type": "views", "view": "rad_180"}` — as well as keeping it as a field. That edge exists largely for this lens: *which of this chunk's frames face `rad_180` of the counting house* becomes a query rather than a read of every composition in the chunk.

It changes how the continuity pass is run rather than what it decides. Group the chunk by the slice its frames face and the geometry falls out: frames on one view share a wall to measure against, and a **change of view between consecutive frames is where a reversal hides**. Nothing is spanned or ambiguous either — no frame straddles two slices, so a frame is on one side of the axis or the other and there is no third case to arbitrate.

### One lens owns one field

Blocking patches `position`. [[atmosphere_agent]] patches light and weather. [[sfx_agent]] patches sound. [[state_tracker_agent]] patches state assignment. The fields are disjoint, so four agents patch the same frame node simultaneously with no collision and no merge step — the namespace rule from [[Context Assembly v1.5]] applied one level down. Each lens emits JSON patches targeting individual frames by `frame_id`.

> [!danger] Field ownership answers who may write; data dependency answers when they may run
> Two axes, and wave 7 was designed as though the first had settled the second. Disjoint fields are why four lenses may patch one `frame_` at once; they say nothing whatsoever about one call needing another call's answer first. `chunk_handoff` in [[Agent Roster v1.5]] is the second axis, and it is per lens.


## It reads the source rows, not only the frames

Deliberate, and the reason this agent is more than a smoother. *He crossed to the window before answering* is staging the source **stated**. If nothing reads for it after wave 6, it is discarded and never recovered — [[frame_agent]] composed one instant and had no field to put it in. The chunk gives this agent a natural coordinate range over the source, so it does two jobs in one pass:

1. **Apply what the source stated.** Attested placement, recovered.
2. **Make the rest continuous.** Nobody crosses the room between two frames that are half a second apart.

> [!warning] The one thing it cannot do
> It cannot create a frame for staging that deserved one. If the source stages a slow approach across a hall and wave 6 gave it a single frame, this agent can note the approach but not draw it. Most staging is texture *inside* frames that already exist, so this is an acceptable loss — but it is a real one, and it is the reason the open question below exists.

## Emits

Patches, per frame:

| Field | Contents |
|---|---|
| `positions[]` | each subject's placement — **relative, not coordinates**: frame-left, upstage, behind the counter, three paces off |
| `facing` | which way each subject is turned |
| `eyelines[]` | who is looking at whom, or at what |
| `screen_direction` | which way travel runs across the cut |
| `entrances_exits[]` | who arrives or leaves in this frame, and by which side |
| `proximity[]` | distance relations that carry meaning — arm's length, across the table, the width of the yard |
| `continuity_notes` | what this frame inherits from the one before it |

### The two fields that justify the wave

**Screen direction** and **eyeline matching** are structurally impossible for a per-frame agent and straightforward for a chunk-scoped one. If Ren travels frame-left to frame-right in one frame and right to left in the next, the cut reverses him and nothing in wave 6 could have noticed. If Sett looks camera-left at the counter and Ren, at the counter, also looks camera-left, they are not looking at each other. Both are one-frame-invisible and one-chunk-obvious.

### Why this is not a cheap-model call

Waves 5 and 6 run on **DeepSeek V4** because they elaborate a supplied list under a band — tightly constrained, everything already decided upstream. Wave 7 is not that. This lens holds a chunk of frames in mind at once and makes a **continuity judgment** across it: whether these placements can all be true together, whether an eyeline pair actually meets, whether a reversal is a break or a decision. That is reading, not filling in, and it is why blocking runs on **grok 4.3** alongside the other three wave-7 lenses.

## Canon

It mints nothing. Every id in this file was declared by somebody else; what it writes are patches onto `frame_` nodes [[frame_agent]] has already composed.

| | |
|---|---|
| Namespace | none — patches fields on `frame_` |
| Owned fields | `positions` · `facing` · `eyelines` · `screen_direction` · `entrances_exits` · `proximity` |
| References | every namespace, and mints in none |
| Tags on a patch | `wave/7` `kind/render` `scope/` `authored_by/blocking_agent` `locked/` |

> [!important] The field set is this lens's namespace
> A wave-7 lens has no prefix, so its **field set** does the same job — and the rule is the one every other agent works under: one lens owns one field. Ren stops in the doorway of the harbour office, and this file says where he stands, which way he faces and who he is looking at. Writing what he has stepped into is `light`, and writing what it sounds like is `ambience`; a patch outside its own fields is invalid exactly as minting another agent's id would be. [[atmosphere_agent]] and [[sfx_agent]] hold the same chunk and are writing the rest.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Failure: smoothing invented blocking into consistent invented blocking

The characteristic failure, and it is the dangerous kind because the output reads as competent work. If wave 6 placed people arbitrarily, this agent will happily make those placements arbitrary **and continuous** — a scene where nobody teleports, everyone matches eyeline, and none of it came from anywhere. Coherent fiction is harder to spot than incoherent fiction.

Directive: *begin from the source rows and from `mov_`. Where neither states a position, place for legibility and mark it as placed, not as attested.*

### Failure: over-choreographing

The other direction. Given seven frames it patches seven full stagings, each with a facing, an eyeline and a proximity relation, most of them inherited from the frame before and none of them meaning anything. It patches the positions that **carry**, and inherits the rest.

A scene where two people talk across a table has one blocking fact in it: who sits where. Everything after that is `continuity_notes` saying *as before*.

### Blocking is geometry; movement is the verb

The line against [[movement_action_agent]]. Movement is **what happens**, at beat scope. Blocking is **where, in the space, across the chunk's frames**.

> *She crosses the yard and takes the ledger* — that is `mov_`.
> *She starts frame-left, ends frame-right; he faces camera-left throughout* — that is blocking.

One is a deed, the other is where it sits in the rectangle. An agent that starts describing what someone does has stopped blocking.

### Relative, never absolute

No coordinates, no grid, no metres. *Behind the counter*, *three paces off*, *upstage of the door*, *between the camera and the window*. Relative placement survives being reframed, rescaled and reinterpreted at render; a coordinate is a false precision that the next stage has to discard anyway. The same reasoning that put `facing` and `entrance` on locations instead of a compass.

## Must not

- ❌ author a frame — [[frame_agent]] at wave 6 owns the frame set; this patches it
- ❌ author motion, or extend a `mov_` — [[movement_action_agent]] at 3.5
- ❌ patch light, weather, hour or mood — [[atmosphere_agent]], same wave, other field
- ❌ patch sound — [[sfx_agent]], same wave, other field
- ❌ change `shot`, `angle`, `view` or `focus` — those are the frame's, and reframing to fix continuity is a frame-authoring decision
- ❌ invent architecture to stand behind — [[location_agent]] wrote the wrap
- ❌ silently resolve a break it cannot patch — record it

## Open

- **Does blocking run before atmosphere and sfx, or truly parallel?** Settled: **parallel**, and for a reason narrower than the disjoint fields. None of the three is handed another's output — the sibling patch fields are withheld from every wave-7 slice — so there is nothing to sequence for. The argument for sequencing was that light follows position, and atmosphere patches the chunk's light rather than each body's, so the dependency is weaker than it looks. The chunk boundary was the real dependency here and it is answered by the boundary frame, which costs no ordering.
- **What happens when it finds a break it cannot patch** — a frame that needs to exist and does not. Leaning: **report it**, the way [[assistant_agent]]'s gate report reports rather than resolves. A recorded gap is a signal about wave 6's density; a silently smoothed one is a lie about it.
- **Chunk size.** A forty-frame scene may exceed what one call can hold in order. Split by beat and lose the cross-beat continuity that is the point, or keep it whole and accept the length? A comic `page_` and a trailer `cut_` are naturally bounded and do not have this problem; only film scenes do.
- **Crowds.** A `crd_` has a place, not a position. Blocking a mass presumably means blocking its edge and its density, not its members.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[frame_agent]] · [[movement_action_agent]] · [[atmosphere_agent]] · [[sfx_agent]] · [[state_tracker_agent]] · [[location_agent]] · `staging_agent` (retired) · [[contradiction_agent]] · [[Frame Geometry]]
