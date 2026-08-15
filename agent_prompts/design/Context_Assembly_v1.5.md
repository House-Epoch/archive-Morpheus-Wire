---
aliases: [context assembly, payload conventions, context contract, prompt stack v1.5, model assignment]
tags: [type/convention, project/story-atom, area/architecture, plan/v1.5, status/built]
created: 2026-08-08
updated: 2026-08-09
status: built — 866 tests passing · run live over a 1,503-row episode, 508 calls, three scopes, 2026-08-09
---
# Context Assembly v1.5

The spec every agent note is written against. Answers three questions once, so twenty notes don't answer them twenty times: **what is in the payload, what varies, and which model runs it.** 🧱

---

## 1 · The payload is built most-stable-first

Every call in the system is assembled in this order. The rule is absolute: **nothing variable may appear before anything stable.**

| # | Segment | Varies by |
|---|---|---|
| 1 | generic system framing | never |
| 2 | the normalized source | project |
| **2.5** | **the resolved run policy** — bands, tier, grain, invention permissions | **project** |
| 3 | wave-1 registries | wave |
| 4 | wave-2 registries | wave |
| 4b | `dialogue_extract` *(wave 3 and later)* · `authored_dialogue` *(wave 3.5 and later)* | wave |
| **4c** | **`cho_` — story-space** *(wave 3 and later)* | **wave** |
| 5 | wave-3 registries *(wave 3.2 and later)* | wave |
| 6 | the cut so far *(wave 5 and later)* | wave |
| 7 | **role prompt** — this agent's job, its failure modes, its directives | **agent** |
| 8 | output mandate and shape | agent |
| 9 | the per-item slice — this scene, this beat, this event, **and from wave 5 on its ids resolved into the objects behind them** | call |
| **9.5** | **the role anchor** — segment 7 in a paragraph, derived from it | **agent** |
| 10 | the ask — one line | call |

Segments 1–6 are byte-identical for every agent in a wave. They cache once and every later call in that wave reads them at a fraction of the price.

> [!important] Segment 5 carries wave 3.5's registries too, from wave 4 on
> The row above says *wave-3 registries*, and that was the whole of it while 3.5 was the last wave before the branch. It is not the whole of it now. `arc_`, `vw_`, `mov_` and `state_` are minted at 3.5 and have no segment of their own — and §2 below makes three of them load-bearing: `vw_` and `mov_` for wave 4, `mov_` and `state_` for wave 6, `state_` and `mov_` for wave 7. A reader who took this table literally would find those four namespaces named as required input and carried nowhere.
>
> They ride in segment 5, under the same rule that places everything else: **a registry carries only namespaces minted by waves strictly earlier than this one.** So segment 5 holds wave 3's nine prefixes from wave 3.2 on, and wave 3.5's four as well from wave 4 on. The index does not change, so nothing that reads a segment by number is affected, and the ordering property the whole section rests on is untouched — 3.5's namespaces appear at a later wave than 3's, which is exactly what most-stable-first requires. `storyatom/context/registries.py` derives both sets from `canon.NAMESPACES` rather than transcribing them, which is why a prefix added to the canon reaches the payload without anyone remembering this paragraph.

> [!important] 4c carries two readings and one idea
> Both exist so that [[chrono_agent]] can decide what an event **is** while holding what the story physically requires and what it turns on. `cho_` is the physical half; `nar_` / `ke_` / `cfl_` / `thm_` the semantic one. They are blind siblings at 2.7 — neither reads the other, and chrono reads both.
>
> The semantic half used to be **two** lenses running beside chrono at wave 3. `narrative_agent` owned threads, key events and conflicts; `thematic_agent` owned themes. Two halves of one question, read blind over the same moments, with no mechanism to reconcile them — and running *beside* the index meant the agent deciding what an event is could not see which turns were indispensable. An index blind to that swallows a key turn inside an oversized event or splits one into fragments, and nothing downstream can tell, because the index is the only account of what the events are.
>
> The merge also deletes a join that only existed because of the split: a thread cited its themes **by name**, resolved to `thm_` ids at 3.5, because the lens writing threads could not see the lens writing themes. One call means direct ids.

> [!important] 4c is where the pipeline stopped reconstructing and started reading
> Story-space — where every body is, what connects one position to the next, and the bridge the story needs where the prose skipped one — used to be [[movement_action_agent]]'s at wave 3.5. It was in the wrong place, and the wrongness was structural rather than a matter of quality: at 3.5 the index is already minted, so a lens that discovers a conversation continuing down a hallway, or an exit that has to land somewhere, records the finding and cannot act on it. What the events *are* had been decided by [[chrono_agent]] running without any of it.
>
> `choreography_agent` is that reading at **wave 2.7**, and `cho_` rides in a segment of its own for a reason about readability rather than tidiness: [[chrono_agent]] is the first consumer and runs at wave 3, so a prefix filed under *wave-3 registries* would reach chrono one wave after the agent that needs it most.
>
> **The acyclicity is the wave number, not a promise.** A registry carries only namespaces minted by waves strictly earlier than the one reading it, so choreography cannot read `chr_` because there is no `chr_` in its payload to read. Nothing has to remember the rule. `storyatom/store/query.py::choreography_problems` reports a `cho_` that names one anyway, on the principle that the invariant a wave number makes impossible is exactly the one worth a gate.
>
> And a `required` bridge carries **no extent**, deliberately. It is the claim that continuity cannot work unless this happened *and the source never mentions it*, so a row range on one would attest it to text that does not say it. A false citation reads as evidence in a way an absent one never does.

> [!important] 4b carries two registries and never merges them
> `dialogue_extract` is every `dlg_` — what the source said. `authored_dialogue` is every `dlgx_` — what [[dlgx_agent]] wrote at wave 3.2 where the source only narrated. They sit **beside** each other in segment 4b from wave 3.5 on, and no consumer may read them as one list: collapsing them is what would let a coverage read count invented lines as source coverage, and it is the only thing the second namespace buys. Under STRICT `authored_dialogue` is empty and 4b is exactly what it was before.

> [!important] The role prompt goes late, not first
> This is counterintuitive and it is the whole trick. A per-agent system prompt at position 1 breaks the shared prefix and every agent in the wave pays full price for the source. Use **one generic system prompt for all agents** and put the role in the user turn at position 7. Then six lenses over the same wave cost one cache write and five cheap reads instead of six full reads — and at wave 3 the write is already paid for, because `dialogue_agent` ran alone at 2.5 over the same prefix.

> [!important] 2.5 and 9.5 — where a sentence lands is a decision, and both of these were being made by accident
> The **resolved run policy** — the bands, the freedom tier, the event grain, the invention permissions — is composed from [[Scope]], [[Creative Freedom]] and the source size, and from nothing about the agent. It is byte-identical for all twenty-nine of them, and it used to be appended to segment 7. That cost twice over. It was twenty-nine uncached copies of one string in the one segment the cache cannot share; and being appended made it the **last thing in segment 7**, in the recency position, ahead of the role prompt's own prohibitions — which it contradicts for about eleven agents. It tells [[lore_agent]] invention is allowed where the role says leave the gap, [[chrono_agent]] to merge until it fits where the role says an index has no ceiling, and [[location_agent]] to write cardinal views and unevidenced atmosphere, which are that agent's two most emphasised prohibitions. Whatever a reader thinks of those tensions, last-word is the worst place to resolve them silently. It is segment 2.5 now: run framing, read once, inside the shared region.
>
> That leaves the recency slot empty, and a payload of 78k–150k tokens with the agent's job at segment 7 needs something in it. Segment 9.5 is the **role anchor** — two hundred to three hundred tokens carrying the agent's one-sentence job, its single strongest failure mode and its one namespace, immediately before the ask. It is **derived mechanically** from the role prompt's own opening line and its first named failure, so it cannot drift from what it summarises, and it says so in its own first sentence: where the two differ, segment 7 is the text. It is free in cache terms, because everything from segment 9 down is per-call already.

### Fan-out varies the ask, not the payload

Where an agent runs once per chunk — beats per scene, frames per scene, each wave-7 lens per scene — the shared prefix stays identical and only segments 9–10 change. Forty scenes is one cache write plus thirty-nine reads, not forty full payloads.

The first call of a fan-out **primes the cache for the rest**, so a declaration pass that precedes its own fan-out pays for itself twice.

> [!warning] Do not fire a fan-out cold
> Launch every call of a fan-out simultaneously and they can all miss, because the first write has not landed. One priming call, then open the parallelism.

### Two boundaries, and a hash for each

This section names one boundary; building it needed two, because the segment list has two different sharing properties and neither implies the other. The claim above — segments 1–6 are byte-identical for every agent in a wave — is confirmed rather than revised, and confirming *where* it stops is what forced the second hash into existence.

**`shared_prefix_hash`, over segments 1–6, is the cross-agent property.** It is what six lenses in one wave hold in common, and it is the number behind the claim that a wave costs one cache write and five cheap reads. It stops at 6 by construction: segment 7 is the role prompt, so two **different** agents in one wave necessarily diverge there, and a hash reaching 7 could never be equal between any two of them.

**`prefix_hash`, over segments 1–8, is the fan-out property.** It is what forty frames from **one** agent hold in common, since below segment 8 only the per-item slice and the ask vary. Segment 8 is that agent's output mandate, which is why an agent's own boundary sits two segments further down than its wave's.

> [!danger] A moving prefix stops the run, it does not warn
> The runner asserts the fan-out hash on every call and a mismatch **raises**. A warning would be indefensible here: a broken prefix changes nothing about the answers — they still come back, and they are still right — so the only symptom is the bill, on every call behind it, for the rest of the run, with nothing in any artifact to say what happened. Silent in the output and enormous in cost is exactly the profile that has to stop a run rather than annotate one, and a mismatch is always a bug in assembly, never a fact about the source. The cross-agent hash is written into every agent's artifacts and compared afterwards instead, because that comparison only becomes possible once more than one agent in the wave has run.
>
> Both hashes cover each segment's **index and name beside its text**, not the concatenation. Hashing the joined string alone would call a paragraph moved from the source into the role prompt identical — and that rearrangement is precisely the one that breaks a shared prefix.

### A shared prefix is not a cached prefix, and one header is the difference

Everything above is a property of the payload, and the payload was right on the first live run: `shared_prefix_hash` came back byte-identical across all four wave-1 agents. **The provider cached none of it.** 192 tokens hit on every call — 0.7% of a 27,000-token prefix — and 192 tokens is the generic system message. Every agent paid full price for the source, which is the exact failure the whole ordering exists to prevent, arriving through a door this document had never looked at.

The cause was that nothing was telling xAI which conversation the call belonged to. `x-grok-conv-id` had always been sent when a `conv_id` was supplied and the pool had always accepted one; the single call site never passed it, so the header was never on the wire. Same four payloads, one argument added, and the second and third calls of the wave came back **81% cached** at two thirds less cost, the fourth at 61%. Across the 508-call live run the figure is **94.9%**.

> [!danger] The conversation id is a required argument, and it is required because it was once optional
> A default of `None` made the most expensive mistake in the system the easiest one to make, and made it invisibly: identical answers, identical artifacts, matching hashes, every assertion passing. The only thing that differed was the invoice, and nothing was reading the invoice. `ClientPool` now refuses to construct without one. Making the failure inexpressible rather than discouraged is the same move as [[Comic Page Layout]]'s ten fixed tilings, one layer down.
>
> **The id is per project, not per run.** Every wave of every re-run shares one source segment, so a fresh id per run would throw away the largest cached block in the system on the first call of every wave.

The general lesson is worth more than the fix. A cache argument has two halves — *the bytes are identical* and *the provider was told they are* — and this document only ever argued the first. The hashes prove assembly did its job and they cannot prove the cache happened; only `usage.json` can, which is why `cache_hit_tokens` and `cache_source` are recorded per call and why `EFFICIENCY.md` opens with this and not with a prompt-shape measurement.

### This inverts v1's slicing rule

v1's northstar said: *give each model call only its node, ancestors, participating entities, adjacent continuity and source excerpt.* That was written when a slice was how you controlled cost. With prefix caching the arithmetic flipped — **N different slices cost N full reads; N identical payloads cost one.** A slightly oversized uniform payload is now cheaper than a perfectly tailored one.

Focus still argues for narrowing. But focus now comes from **the ask**, not from omission. See [[Context Engineering]] for the principle this replaces.

The dual model this note used to promise is now built rather than proposed. v1's slice rule survives as the **serving** pack shape once the graph exists; authoring keeps the uniform cold prefix and gets its working set as a **hot set at segment 9** — below both hashes, so attention has the objects in front of it and the prefix is untouched. What [[Agent Graph and Context Engine]] §3 and §6 called a prerequisite is the section below.

---

## 2 · What each agent needs to know

Every agent note states its **load-bearing subset** — the part of the uniform payload without which it cannot do its job. The payload is uniform for cache reasons; the subset is what you check when output is bad.

| Wave | Agent | Load-bearing input | Why |
|---|---|---|---|
| 1 | `aesthetic_agent` | source | names the register the whole piece is made in |
| 1 | `visuals_agent` | source | derives an executable spec from the same reading |
| 1 | `cultures_agent` | source | idiom is attested in behaviour, needs no ids |
| 1 | `species_agent` | source | bodies are ground; `age_` ids are life stages *of* a species |
| 2 | `cast_agent` | source · `cul_` · `aes_` · `spc_` | people described inside an idiom, a look and a body |
| 2 | `location_agent` | source · `cul_` · `aes_` · `vis_` | architecture is culture; the wrap is written in a palette |
| 2 | `prop_agent` | source · `cul_` · `aes_` | an object is made by someone before it is used |
| **2.5** | `dialogue_agent` | source · `cast_` | cannot attribute without a name tag — and everything after it points at `dlg_` |
| **2.7** | **`thematic_agent`** | **source · `cast_` · `loc_` · `prop_` · `dlg_`** | **merged from `narrative_agent` + `thematic_agent` and moved before the index. Threads, indispensable turns, pressures and arguments are one reading — what a moment argues depends on which thread it sits in — and chrono needs all four to know which turns it must not cut through** |
| **2.7** | **`choreography_agent`** | **source · `cast_` · `xtr_` · `crd_` · `loc_` wrap **· `subloc_`** · `prop_` · `dlg_`** | **where everybody is, and what physical continuity connects each position to the next — read before the index so the index can hold it** |

| 3 | `chrono_agent` | source · `cast_` `loc_` `prop_` `dlg_` **· `cho_` · `nar_` · `ke_` · `cfl_` · `thm_`** · **scope's `event_grain_directive`** | bullets are written in ids and claim the lines delivered in them |
| 3 | `relation_agent` | source · `cast_` · `dlg_` | vocatives are the best evidence in any source, and now citable by id |
| 3 | `faction_agent` | source · `cast_` `cul_` | a group's attire and its cultures reach its members |
| 3 | `lore_agent` | source · `loc_` `prop_` `cul_` `dlg_` | history is legible in residue; contested accounts are spoken |
| **3.2** | `dlgx_agent` | `cast_`'s **voice block** · the whole `dlg_` extract · `chr_` · `rel_` · `cfl_` | voice and the corpus are the difference between writing *a* line and writing *this person's* line |
| 3.5 | `arc_agent` | `rel_` · `chr_` · `cast_` · `dlg_` **· `dlgx_`** · `fac_` | an arc is relations that moved, and lines are where they move |
| 3.5 | `viewer_agent` | `chr_` · `nar_` · `dlg_` **· `dlgx_`** · `lore_` | disclosure is a trace over the event set, and an authored line discloses |
| 3.5 | `movement_action_agent` | `chr_` **· `cho_`** · `loc_` wrap **· `subloc_`** · `cast_` **· `xtr_` · `crd_` · `prop_`** · `rel_` | **narrowed to event-local performance.** Where the bodies are arrives from `cho_`; what is left is how this indexed happening is physically done, by these bodies, in a place already established |
| 3.5 | `states_agent` | `cast_` · `cul_` · `fac_` · `chr_` **· `dlgx_`** · source | wardrobe draws on three sources and all three must exist; an authored line is evidence but never `stated` |
| 4 | `scene_agent` · `cuts_agent` · `page_agent` | `chr_` · `nar_` · `vw_` · `mov_` · [[Scope]] | groups or selects events, per medium |
| 5 | `beat_agent` · `panel_agent` | its scene or page · `chr_` · `dlg_` **· `dlgx_`** · `mov_` | elaborates a given event list |
| 6 | `frame_agent` | its chunk's **`beat_` and `evt_`** · `mov_` · `loc_` wrap **· `subloc_`** · `state_` · `dlg_` **· `dlgx_`** **· `xtr_` · `crd_`** · `vis_` | everything the picture is *of* is supplied; what it decides is how to shoot it, and how many pictures — 1–3 per event — it takes to cover it |
| 7 | `blocking_agent` | the chunk's frames · `mov_` · `loc_` wrap · the source | continuity is only checkable across a scene |
| 7 | `atmosphere_agent` | the chunk's frames · `aes_` `vis_` · its `chr_` | the overlay the base slices exclude |
| 7 | `sfx_agent` | the chunk's frames · `mov_` · `dlg_` **· `dlgx_`** · `aes_` | sound follows action, and an authored line is heard exactly as a quoted one |
| 7 | `state_tracker_agent` | the chunk's frames in **delivery order** · `state_` · `mode_` · `mov_` **· `chr_`** | continuity of appearance is a property of the cut, not the story |

> [!important] This column is now operative, not advisory
> It described what an agent needs and nothing consulted it. `assembly.build` supplies registries **by wave**, so waves 5, 6 and 7 each received the same complete payload and the subset above existed only as documentation — which is why three of these rows could promise material the slice did not carry and no test could tell.
>
> `AgentSpec.load_bearing` is the transcription of this column, and from waves 5 on it is what the **working set** at segment 9 joins over. The rows changed above are the two that named less than their role prompt required: `frame_agent` was promising its chunk's beats and events in segment 9 and had neither prefix on its list, and `state_tracker_agent`'s prompt says `mov_` and `chr_` are the only two things that can license a change mid-chunk while `chr_` was not on its list. `blocking_agent` and `atmosphere_agent` lost *the chunk's source rows*: a chunk's extent is written two ways in the store — `chr_` carries `extent` as a pair of integers, `dlg_` as a coordinate string — and reconciling them to compute a range would be the mechanical layer normalising an agent's output. The source is at segment 2, whole, on every call.

### The working set at segment 9

Every fan-out call from wave 5 on has a slice full of **ids** and, until now, nothing behind them. A `scene_` names its `chr_`, its `dlg_`, its `mov_` and its `cast_`; the objects those ids point at sat in segments 5 and 6, tens or hundreds of thousands of characters earlier. The agent could reach them, and had to go and get them, on every call, while composing.

Segment 9 now appends the resolved objects under `## YOUR WORKING SET`. It is a **join, not a selection** — nothing ranked, shortened, summarised or scored for relevance — and it follows three relations the canon already states:

- **Forward.** An id names a node. Read the way `query.dangling` reads a pointer, because canon §3 has agents writing ids bare in running text as well as in list fields.
- **Reverse.** An owned id names its owner, per `Namespace.owner_prefix`. *The beats of this scene*, *the motions these events sample* and *the states of the cast present* are one relation read backwards rather than three special cases. It walks the ownership tree **down from the seeds**: a node the forward hop resolved never becomes a new owner to descend from, which is what keeps a chunk's working set the chunk's rather than a search that follows associations out of it.
- **Applicable.** A node names the events it is present across, per the `applies_over` rows of the pointer table. Neither hop above reaches an `xtr_` or a `crd_`: presence is `NAMED` and owned by nothing, so there is no ownership to read backwards, and the relation is written on the presence node pointing *at* the events, so there is no id on the chunk to read forwards. *The extras and the crowd in this scene* is the one thing row 6 needed and neither of the first two relations could express.

Three properties make it safe. It is **bounded by the load-bearing column above**, so it cannot grow into a second copy of the payload. A **routing field is read once, to arrive, and never again to travel** — one quay crowd applies to forty events across the piece, which is what a crowd is for, and re-reading `applies` on the way out would deliver the manuscript by way of a mass nobody in this scene is looking at. And it is **duplication on purpose** — everything in it is also in the prefix at segments 3 through 6, byte for byte unchanged, so the prefix still hashes to one value across a fan-out and the cache holds. Carving the material out of the prefix instead would have saved tokens and un-cached the run.

> [!important] Presence is resolved by the call that composes the picture and inherited by every call after it
> `applies` states that a body is **in the event**. Whether the camera reveals it is a composition decision — made against the slice the camera faces, the geometry, the shot scale, the staging, the depth and the occlusion — and only the composing call is in a position to make it. So the applicable hop runs for `frame_agent` and `panel_agent` (`AgentSpec.composes_pictures`) and for nobody else.
>
> Wave 7 and wave 9 inherit presence through `subjects[]` on the frames they are handed, which is the forward hop and needs nothing added. A wave-9 clip planner that walked `applies` again would be restaging a scene wave 6 has already staged, and the two would disagree exactly where a decision had been made: the crowd a close against an isolating wall does not reveal is still, factually, in the room, and it would walk back into the moving picture. `xtr_` and `crd_` are on `video_prompt_agent`'s list so the extras and the mass a frame *did* put in shot arrive as objects — a clip has to hold an extra's identity across a cut and a crowd's density across a primary-to-extension handoff, and neither is knowable from a bare id.
>
> The runtime resolves applicability and validates ids. It does not read visibility off a shot scale, count visible bodies, or decide foreground from background — there is deliberately no rule anywhere in the mechanical layer that maps `close` to *no crowd* or `wide` to *crowd*, because that is the judgment row 6 exists to make.

Ids the material names that no node declares are listed under `## NAMED AND NOT DECLARED`. Reported, never renamed and never invented: a live run wrote 291 `evt_` objects nested inside `beat_` nodes and no `evt_` node at all, so every event wave 6 was told to draw resolved to nothing on all fourteen calls, each of them reporting `problems: []`.

> [!warning] "In delivery order" needs a definition now that an event can carry several frames
> While one event was one frame, the frame order and the event order were the same list and the phrase in row 7 needed nothing added to it. With 1–3 frames per event they are different lists, and a lens checking continuity against an arbitrary order does not fail loudly — it reports clean.
>
> This note used to answer it by saying **`frame_` is ordinal in delivery order across the whole piece**. That answer is withdrawn, and what withdrew it is the thing that makes a parallel fan-out safe at all: a piece-wide ordinal is a number a blind call cannot mint. Fourteen `frame_agent` calls each counted `frame_0001, frame_0002…` off its own local counter, every collision was read by the store as a *new version* of the same node, and 212 emitted frames became 70 — with `frame_0001` written eleven times and every one of those calls reporting `problems: []`.
>
> **Identity and order are separate now.** A `frame_` is owner-scoped — `frame_scene_0002_0001`, minted by the call that was handed `scene_0002` and mintable by nothing else — and where it is delivered is a field on the node, `delivery_order`, not the number in its id. So the assembler's rule is a rule about the *field*: rows 6 and 7 hand a chunk's frames over in `delivery_order`, which is the order wave 6 authored them in and the order the viewer meets them, and the frames of one event are consecutive inside it. Anything that read the ordinal out of the id to recover the order would be reading a per-scene counter as a piece-wide position. See [[Canon and Naming v1.5]] §2.

> [!important] One frame is one view, and it says so in an edge
> A frame carries exactly one `view` — a bearing, `orb_000`–`orb_300` outside and `rad_000`–`rad_300` inside — and emits a `views` edge naming the `loc_` or `subloc_` whose wrap it faces. That is why `subloc_` is on row 6's load-bearing list and why row 7 has anywhere to put light: an overlay is applied to a slice of a place, and a frame facing nothing is a frame [[atmosphere_agent]] cannot reach.
>
> It is also where the 1–3 rule comes from rather than a limit sitting beside it. Where a moment genuinely needs both sides of a room, that is **two frames** — each with its own view, its own `views` edge, its own shot, both carrying the same `evt_id` — and not one frame with two views or a view spanning two slices. A picture faces one way; what is behind the camera is out of shot. The `to` on the edge is a **citation, not a mint**: a place the registry does not hold is a gap to report, and a place the registry holds with no wrap is a place no frame can face.

---

## 3 · Sequential versus grouped

| Wave | Shape | Fan-out | Why |
|---|---|---|---|
| 1 | **grouped** — 4 parallel | none | aesthetic · visuals · cultures · species. No dependencies between them |
| 2 | **grouped** — 3 parallel | `location_agent`: roster call, then one per wrappable place | cast fits one call once wardrobe left it |
| **2.5** | **alone** | none — one call over the whole source | `dlg_` is a vocabulary everything after it writes in — and this call primes wave 3's cache |
| 3 | **grouped** — 6 parallel | none | maximum cache benefit; they run blind and are joined by ids and coordinates |
| **3.2** | **alone** · *not called under STRICT* | roster call, then one per **exchange** | a line written blind to the line before it answers nobody |
| 3.5 | **grouped** — 4 parallel | `arc_agent` per `cast_` · `movement_action_agent` per event | arc · viewer · movement · states. **All four scope-sensitive** — every one reads `chr_` |
| 4 | **exclusive** — one branch | none — one call over the whole event index | scene (film) · cuts (trailer, ends here) · page (comic). Never siblings |
| 5 | **exclusive, then grouped** | beat per scene · panel per page | trailer skips this wave entirely |
| 6 | **grouped** | per `scene_` (film) · `page_` (comic) · `cut_` (trailer) — **the same chunk as 5 and 7** | a frame composed alone cannot cut against the frame before it — and cannot decide it wants two, because covering one moment in a wide and a detail is a decision about a *pair* |
| 7 | **grouped** — 4 lenses; three of them × N chunks in parallel, [[state_tracker_agent]] × N chunks **chained** | per `scene_` (film) · `page_` (comic) · `cut_` (trailer) | disjoint fields, so no merge step — but disjoint fields do not settle a schedule. See the third sequential thing below |

### The two things that must be sequential

**Motion before frames.** A frame is an instant sampled from a motion, which is why [[movement_action_agent]] sits at 3.5 and not beside [[frame_agent]]. Authoring it early also makes it scope-independent — a trailer that skips beats entirely still gets motion.

**The roster before its fan-out.** [[location_agent]] declares every place before describing any, because containment and scale need the whole set in view. Same reason [[cast_agent]] resolves identity in one call: aliases only collapse or split correctly when the whole cast is visible at once.

**And a third: appearance state, chunk after chunk.** [[state_tracker_agent]] is handed the previous chunk's `exit_states` and starts from them, and that is a predecessor **call's** answer rather than an earlier wave's material — so its fan-out runs in chunk order, one call at a time, with chunk N+1 assembled only once chunk N has returned. Its three siblings are unaffected and still fan out at full width, so the wave runs both schedules at once.

> [!danger] Field ownership answers WHO MAY WRITE. Data dependency answers WHEN THEY MAY RUN. They are separate axes
> Wave 7 was designed as though the first question had settled the second, and §6's disjoint-fields argument was doing both jobs. It cannot do the second one. Disjoint fields prevent two calls landing on one value; they say nothing whatsoever about one call needing another call's answer first — and three of the four lenses had contracts that required exactly that.
>
> [[state_tracker_agent]] said its slice held *the previous chunk's `exit_states`* and that each chunk hands the next one its appearance state. [[atmosphere_agent]] emitted `continuity_from`, *what this chunk inherits from the one before it*. [[blocking_agent]] claimed to check screen direction across a sequence whose boundaries are other chunks it cannot see. Every chunk ran in parallel and the slice carried only its own frames, so all three were causally impossible: the predecessor's answer did not exist yet, and nothing was reading for it.
>
> Resolved per lens, on a second column carried on the agent spec beside the field:
>
> | Lens | Handed by the chunk before it | Schedule |
> |---|---|---|
> | [[state_tracker_agent]] | the previous chunk's closing `state` — a predecessor call's answer | **chained**, one chunk at a time |
> | [[blocking_agent]] | the previous chunk's last frame, as [[frame_agent]] composed it at wave 6 | parallel — that frame existed before wave 7 opened |
> | [[atmosphere_agent]] | nothing. `continuity_from` is **removed** | parallel |
> | [[sfx_agent]] | nothing | parallel |
>
> Two rules fall out of it. **A lens that is handed nothing must not carry a field claiming it inherited something** — a guess in a continuity field is worse than a blank, because it reads as a handoff. And **every wave-7 slice shows a frame as wave 6 composed it**, with all four lenses' patch fields withheld: which of three sibling calls had landed by the time a payload was built is an accident of scheduling rather than a fact about the piece, and a lens told it is blind to its siblings must not be shown a partial view of exactly their output.

### Scope reaches wave 3, and the shared spine ends at 2.5

[[chrono_agent]] takes an `event_grain_directive` from [[Scope]] — a **logic, not a limit**. Scope does not cap the event count; it defines what counts as one event, so coverage stays complete at every grain and the count is a consequence rather than a target.

The cost is that chrono branches per scope, and everything reading it branches with it. Waves 1, 2 and 2.5 remain one run serving every medium, and five of wave 3's six lenses are still shared — chrono is one call, so re-running it per scope is cheap. This revises the seam claim in [[Architecture v1.5]].

**Everything reading `chr_` means wave 3.5 entire.** All four of its lenses take the event set as their subject — an arc is relations moving across it, a viewer trace is a walk over it, motion is authored per event, and wardrobe changes at events — so all four branch, and the table above now marks them. The line that used to sit in that row, *the last scope-independent wave*, was the shape before scope moved up to chrono; it survived here and in [[Agent Roster v1.5]] for a while after the move, saying of 3.5 what is now only true of 2.5. The wave that is genuinely last-and-shared is **2.5**, and the gate that pays for itself still sits after 3.5 for a different reason — call count, not scope independence.

### Everything else is grouped, on purpose

Wave 3's six lenses run **blind to each other**. That is not a compromise — independent readings that agree are stronger evidence than one reading everything inherits, and where they disagree [[assistant_agent]]'s gate report surfaces it instead of one silently winning.

---

## 4 · Model assignment

> [!abstract] Strong where it is irreversible · cheap where it is constrained
> The front of the pipeline makes few calls, each permanent and each requiring cultural and visual judgment. The back makes thousands, each tightly constrained by everything already supplied. Model tier should track **decision authority**, and cost happens to fall the same way.

| Wave | Agents | Model | Why |
|---|---|---|---|
| 1 | aesthetic · visuals · cultures · species | **strong** | irreversible ground, cultural nuance. v1's qipao failure lived exactly here |
| 2 | cast · location · prop | **strong** | declaration is permanent; an omission cannot be recovered downstream |
| 2.5 | dialogue | **strong** *(test cheaper)* | high volume, but indirect-speech detection is the subtlest instruction in the system |
| 3 | relation · faction · narrative · thematic · lore | **strong** | interpretation, and declaration that is still irreversible |

| 3 | chrono | **grok 4.3** *(was a cheap candidate)* | high volume, but the grain directive is a judgment and a mis-grained index is unrecoverable |
| **3.2** | dlgx | **grok 4.3** | a line is words that will be spoken on screen, invented where the source wrote none — the least constrained decision in the back half of the pipeline, not the most |
| 3.5 | arc · viewer · movement_action · states | **strong** | judgment, and manner is judgment — see [[movement_action_agent]] |
| 4 | scene · cuts · page | **strong** | scope adherence and act shape |
| 5 | beat · panel | **DeepSeek V4** | elaborates a supplied event list under a band. Tightly constrained |
| 6 | frame | **DeepSeek V4** | the most constrained call in the system, and the largest generation — a chunk call writes one to three frames for every event in its scene |
| 7 | blocking · atmosphere · sfx · state_tracker | **grok 4.3** | patches are small, but continuity across a chunk is judgment |

### Vision at waves 1 and 2

Images supplied with a project are **source material**, in the payload, read natively. Every wave-1 and wave-2 lens is multimodal and reads only its own kind — a face is [[cast_agent]]'s, a street is [[location_agent]]'s, a garment is [[cultures_agent]]'s, an object is [[prop_agent]]'s, grade and grain are [[aesthetic_agent]]'s and [[visuals_agent]]'s. **Nothing downstream of wave 2 sees pixels** — by 2.5 an image has become nodes.

This is what resolves v1's qipao case correctly. A prose source that once said "kimono" and a photograph showing a red crane-embroidered qipao is two inputs, and reading the picture rather than a paraphrase of it is the only way to reconcile them. Getting it wrong at wave 1 or 2 is permanent.

### Why the two cheap waves are cheap

Waves 5 and 6 are the whole of the DeepSeek V4 tier. By wave 6 an agent is handed the entities, the geometry, the palette, the motion with its phases, the wardrobe and the dialogue ids. Everything the picture is *of* has been decided upstream; what is left is how to shoot it. That is the shape a cheaper model handles well, and it is where cost compounds — a chunk call authors **one to three frames for every event in its scene**, so wave 6 remains the largest generation in the pipeline even now that a call carries a whole scene rather than a single moment. Under comic and trailer the multiplier is one, because a `panel_` and a `cut_` shot are each a single drawn image.

*Largest generation and largest bill turn out to be different things.* Wave 6 is still the first; it is nowhere near the second, and the two sections below say why.

### Why everything else is grok 4.3

Wave 3.2 is the sharpest case, because it is the one that looks cheap. [[dlgx_agent]] arrives with the speaker's four voice qualities and the whole `dlg_` extract as worked examples, which is a specification of *how a person sounds* — it is not a specification of *what they say*. The line itself is invented where the source wrote none, and this is the only place in the system where an agent writes words an audience will hear. Authoring dialogue is the least constrained decision in the back half of the pipeline rather than the most, and the tier tracks decision authority, so it runs on grok with everything outside 5 and 6.

Wave 7 looks like a cheap call and is not: a patch is small, but *continuity across a chunk* is judgment, and it is the last chance to catch a break. And v1 moved entity enrichment **off** DeepSeek after it returned a kimono with tabi socks and geta for a source with a photograph of a red crane-embroidered qipao. Internally consistent, faithful to one loose use of the word "kimono", contradicted by the picture. Wave 1 and wave 2 own exactly that class of decision now, and they are permanent.

### A tier is a ceiling as well as a price

The table above reads as though a tier were only a rate. It is also **how much an agent is allowed to say**, and the two providers do not agree on that number: grok takes 131,072 output tokens and DeepSeek 65,536. One constant serving both has to be the smaller of them, and that is how a 32,768-token wall ended up standing in front of a provider that has no wall there. [[dialogue_agent]] on a 1,503-row episode is the call that found it — it wants every spoken line in the episode, and 32,768 did not hold them.

The ceiling matters more than it used to, and the deletion of the continuation loop is why. While an agent could be asked again for the rest, a ceiling was an inconvenience and a second call collected the remainder. Every agent now gets **one call per target** and nothing continues a truncated one, so there is no remainder: an answer that reaches the ceiling comes back with `finish_reason: length`, is reported as a problem, carried on `has_more` — which now means *this call did not finish* rather than *ask me again* — and is never asked for again. **The ceiling has to sit above the largest answer an agent legitimately has**, and raising it is the only fix there is. See [[Pipeline v1.5]].

So it is resolved per tier, beside the model id and the key, in the one place that knows what a tier can actually do. Both directions of a wrong value are loud rather than silent — too high is a 400 naming the parameter, too low is a truncated answer nothing will finish — which is the opposite of the property that let `conv_id` survive six agents and 496 tests.

**Rates are per model id for the same reason.** A tier is a name a wave spec writes and a config resolves, so switching grok-4.3 for its successor is one environment variable — and a single set of "grok numbers" would then price the successor at its predecessor's rates, a 60% under-report on every line of an invoice that still balances against itself. An id with no published rate **refuses** rather than defaulting. A silently wrong invoice is the one artifact in this system whose wrongness never shows up in any output, which is exactly the class of fault this section now exists to describe.

### What the first live run measured, and where it argues with this table

> [!warning] The tier is not the whole bill. Payload size can move a call to a different rate card underneath it
> 508 calls · 105.5M input tokens · 94.9% cached · **$35.46**, over a 1,503-row episode across three scopes. The distribution does not match the argument this section opens with.
>
> | Wave | Calls | Average prompt | Model | Cost |
> |---|---:|---:|---|---:|
> | 5 · beat · panel | 37 | 237,926 | DeepSeek V4 | **$0.22** |
> | 6 · frame | 37 | 333,965 | DeepSeek V4 | **$0.21** |
> | 7 · blocking · atmosphere · sfx · state_tracker | 148 | 306,923 | grok 4.3 | **$24.34** |
>
> Wave 7 is **70% of the entire run**. Waves 5 and 6 carry payloads the same size and larger, and cost forty-three cents between them.
>
> Two things compound. Wave 7 is four lenses over every chunk, so it makes four times the calls waves 5 and 6 each do. And **every one of those 148 calls crosses grok's 200,000-token long-context threshold**, which doubles every rate in the request — not the tokens past the line, every token in it, cached ones included. At 95% cached the number that decides the bill is the *cached* long rate, and it is double, not the headline input price. Nothing in the run was a mistake and nothing was truncated; the payload simply grew past a boundary the model table does not have a column for.

**This partly contradicts the argument above, and the contradiction is the finding.** The tier is meant to track decision authority, and wave 7's row claims it: *patches are small, but continuity across a chunk is judgment.* That sentence is about the **patch**. The bill is about the **payload**, and wave 7's payload is 307k — the same size as [[frame_agent]]'s, which this very section calls the most constrained call in the system and the reason DeepSeek is right for it.

So one of two things is true, and this note does not have the evidence to say which. Either wave 7's judgment genuinely needs the strong tier, in which case 70% of the bill is what continuity costs and the honest move is to say so out loud instead of describing wave 6 as "where cost compounds" — it is not, and has not been since a chunk call replaced a per-event one. Or the four lenses are patching inside a specification tightly enough to sit with 5 and 6, in which case the run is paying grok's doubled long-context rate for work a cheap tier could do, and the way to find out is to move one lens and read `usage.json`.

What is settled either way: **a wave's cost is not predictable from its tier**, because a long-context threshold is a second rate card that no column in the table above mentions. [[atmosphere_agent]] is the cheapest test — its `continuity_from` was removed, so it is the lens with the least handed to it. The measurement lives in `EFFICIENCY.md`; the argument lives here.

### What shipped, where this table proposed and did not decide

Two rows above are written as candidates rather than assignments — chrono as a *cheap candidate*, dialogue as *strong (test cheaper)*. Building it required an answer, and the answer in both cases was **grok 4.3**, which is what runs.

The reason is the same one this section opens with, applied to volume rather than to cost. High call volume was the argument for going cheap on both, and volume is not what the tier tracks. [[chrono_agent]] takes a grain directive and decides *what one event is* across a whole manuscript; get it wrong and every container, beat and frame downstream is built on a mis-grained index, with complete coverage and nothing to report. [[dialogue_agent]] carries indirect-speech detection, the subtlest instruction in the system, and mints the vocabulary every later wave writes in. Neither is a decision made inside a specification, which is the property that puts an agent on DeepSeek — and the model tier is derived from the wave rather than declared per agent precisely so a high-volume agent cannot drift onto the cheap tier one column at a time.

The DeepSeek waves are therefore exactly two, and they are a property of **5 and 6** rather than of any agent: beats, panels and frames. Everything else — wave 3.2 and wave 7 included — is grok 4.3.

### The one to measure

`beat_agent` is the live question. Beats decide density and what gets dramatised, which is real judgment — but the event list, the band and the scene are all supplied, so the judgment is bounded. It ships on DeepSeek V4 with wave 5. Measure scope drift, promote it if it drifts.

---

## 5 · Read full, write pointer

Agents **read** registries in full and **write** in ids. The mechanical layer substitutes ids back to text at package time.

Comprehension stays intact — the agent reads the actual words, so it knows what a line weighs before it places it. Drift becomes impossible — output is a pointer, there is nothing to reword. Output collapses to a fraction of its prose size. And a dropped item is *visible*: an id that appears in no output was dropped, readable with no code.

**Reference versus delivery.** Writing *"she refuses him"* in a summary is referring, and prose is fine. Placing a spoken line is delivering, and that must be an id. Every role prompt states this or agents pointer-ify their own narration.

---

## 6 · One lens owns one namespace

| Prefix | Owner | Wave |
|---|---|---|
| `aes_` | [[aesthetic_agent]] | 1 |
| `vis_` | [[visuals_agent]] | 1 |
| `cul_` | [[cultures_agent]] | 1 |
| `spc_` | [[species_agent]] | 1 |
| `cast_` `age_` `xtr_` `crd_` | [[cast_agent]] | 2 |
| `loc_` `subloc_` | [[location_agent]] | 2 |
| `prop_` `mode_` | [[prop_agent]] | 2 |
| `dlg_` | [[dialogue_agent]] | 2.5 |
| `dlgx_` | [[dlgx_agent]] | 3.2 |
| `chr_` `lane_` | [[chrono_agent]] | 3 |
| `rel_` | [[relation_agent]] | 3 |
| `state_` | [[states_agent]] | 3.5 |
| `nar_` `ke_` `cfl_` | [[narrative_agent]] | 3 |
| `fac_` | [[faction_agent]] | 3 |
| `thm_` | [[thematic_agent]] | 3 |
| `lore_` | [[lore_agent]] | 3 |
| `arc_` | [[arc_agent]] | 3.5 |
| `vw_` | [[viewer_agent]] | 3.5 |
| `mov_` | [[movement_action_agent]] | 3.5 |
| `scene_` | [[scene_agent]] | 4 |
| `cut_` | [[cuts_agent]] | 4 |
| `page_` | [[page_agent]] | 4 |
| `beat_` `evt_` | [[beat_agent]] | 5 |
| `panel_` | [[panel_agent]] | 5 |
| `frame_` | [[frame_agent]] | 6 |

No two agents mint the same prefix. That is what makes a fully parallel wave safe, and it replaces v1's deleted id-normalisation code: **there is nothing to reconcile.**

### At wave 7, one lens owns one *field*

The same rule one level down. [[blocking_agent]] patches `position`, [[atmosphere_agent]] patches `light` and `weather`, [[sfx_agent]] patches `sound`, and [[state_tracker_agent]] patches `state`. Disjoint fields mean **four** agents patch the same frame node in parallel with no collision and no merge step.

The fourth was missing from this paragraph while the wave has always had four lenses, and the omission is the kind that matters: the disjointness argument is only as strong as the set it is made over, and a set with a member left out of it is an argument that has not been checked. The four fields are carried on the agent spec rather than left to the role prompts for exactly that reason — a test can prove they do not overlap, and a reader cannot.

**And this settles one question only.** Disjointness says four lenses may *write* at the same time. It does not say they may all *run* at the same time, and reading it as though it did is what left three of the four promising material nothing could hand them. The second axis is in §3.

---

## 7 · Coordinates

Fixed-width `.txt` — **72 characters per row** — so every claim points in and out by row and column. Rows are written `r%04d` and columns `c%02d`: 72 is narrow enough that two digits reach every column and wide enough that prose breaks between clauses rather than inside them, which is what makes the second form below a token an agent can write and the store can resolve back to the same characters every time.

Three properties of the substrate change what a coordinate *means*, and every lens should know them: a blank source line is a **real row** with nothing on it, because deciding it is a break is a reading and readings belong to agents rather than to intake; a word wider than the row is split across two rows rather than dropped, so a single word can straddle a boundary; and the indent of a wrapped line is carried onto every continuation row, so a column number means the same thing at the top of a paragraph and four rows into it. Rows also run continuously across concatenated files at stable offsets, so a coordinate never moves when another file is appended. What intake may and may not do to get there is [[Pipeline v1.5]]'s constraint 2.

```
(r0412–r0428)              a range
(r0412c04–r0412c37)        a span inside one row
(r0412–r0428, r0466)       several ranges, one claim
```

**Extent** — *the thing is here*. Dialogue, chrono, staging. The range **is** the item.
**Evidence** — *I read this from here*. Cultures, lore, themes, relations. The range is what the claim rests on.

Every agent states which it emits.

> [!warning] Authored dialogue is the one place "dialogue" does not mean extent
> [[dlgx_agent]] emits **evidence, never extent**. A `dlgx_` is not in the source, so it cannot claim to be; its coordinates are the stretch it was written *from* — the narration it replaces. An extent there would assert that the source contained a line it never contained, and at that point the separate namespace has bought nothing: the rehydrator can no longer tell an invented line from a real one by anything but the prefix, and a coverage read over extents counts invented lines as source coverage. A rewording carries evidence too; the `dlg_` it names in `rewords` still holds the extent, and it is not repeated. Coordinates and entity ids are the **two universal join keys** — they are what let blind parallel lenses compose without anyone reconciling them.

### The third form is a list, and it never collapses to a span

Building it settled something the three forms above left open. A claim carrying several ranges is **several ranges**, held as a list, and there is no representation in which it is one — which is a fact about the coordinate model rather than about a parser, and belongs here rather than in a note about intake.

`(r0412–r0428, r0466)` has two tempting readings and both are wrong. Merge them and the claim becomes `r0412–r0466`, which annexes thirty-seven rows nobody claimed — a lens that read two passages now appears to have read everything between them. Keep the first range and drop the tail and the claim silently shrinks, which is precisely the quiet correction [[Pipeline v1.5]]'s constraint 1 exists to forbid. So every range survives, in the order written, and a token with any unreadable part yields nothing at all rather than the parts that happened to scan — a half-read coordinate accepted is a claim quietly moved.

> [!important] A claim's extent may be discontinuous, so anything reading extents must iterate
> A consumer that takes only the range a claim opens with is not slightly imprecise; it under-counts what a lens covered. **The coverage read is where that bites.** Unclaimed rows are the complement of what extents claimed, so a tail nobody iterated to comes back reported as a stretch of story nobody indexed — when it was indexed, by the same claim, in the same field. The failure is doubly quiet: the report is wrong in the direction that looks like diligence, and the only thing that would have caught it is the discipline of never reducing a claim to its first range.

---

## 8 · Standing rules

- **Labels never filter.** `stated`/`implied`/`required`, `tagged`/`alternation` record how a claim was reached. Nothing is scored, ranked, thresholded or dropped.
- **No band on a lens.** [[Density Band]] governs authored containers. A ceiling on an index is a licence to drop.
- **Contradiction is recorded, not resolved.** Contested lore, disagreeing arcs, conflicting readings — all held, none overwritten.
- **Declare and describe together.** A lens finishes its own category. Handing description to a later phase is what made v1's enrichment lossy.
- **The mechanical layer may move, never judge.** Normalize, slice, call, store, rehydrate — and nothing else. See [[Pipeline v1.5]].

---

## 9 · Every agent note answers six questions

1. **Role** — the one question this agent answers, and what only it can do
2. **Reads** — the wave payload, then the load-bearing subset and why
3. **Emits** — the fields
4. **Prompt engineering** — framing, directives, and the failure mode named explicitly
5. **Must not** — the deliberate omissions
6. **Open** — unsettled

The failure-mode section is not optional. Naming *how this will go wrong while looking reasonable* is a stronger guardrail than a list of permissions — the single most transferable idea v1 produced. See [[Creative Freedom]].

## Related

[[Pipeline v1.5]] · [[Agent Roster v1.5]] · [[Canon and Naming v1.5]] · [[Architecture v1.5]] · [[Agent Graph and Context Engine]] · [[assistant_agent]] · [[Context Engineering]] · [[Prompt order is a price]] · [[Declare before you draw]] · [[Providers and Models]]
