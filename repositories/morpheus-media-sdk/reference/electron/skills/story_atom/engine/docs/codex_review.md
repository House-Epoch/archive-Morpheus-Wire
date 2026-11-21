# Story Atom v1.5 — prompt- and context-engineering review

## Bottom line

This is a serious architecture with several unusually good ideas: coordinate-addressable source, immutable raw responses, namespace ownership, explicit provenance for authored dialogue, and a cache-aware payload. I would keep those foundations.

I would not inherit the current production bill yet.

The biggest risks are not the already-known prompt contradictions. They are protocol failures that the current philosophy calls “visible” but that are, in fact, destructive downstream:

1. Parallel calls in one lens mint the same allegedly global ordinal ids. The store interprets a collision as a new version of the same node, so unrelated movements, beats, and frames supersede each other.
2. The prompts do not define one binding object model. In the live run, all events were nested inside beats and therefore no `evt_` node reached the graph.
3. “Read full” has become a substitute for delivering a usable working set. At 93k–153k input tokens, the relevant evidence is present but often not operationally close to the task.
4. Several jobs described as blind and parallel are state machines or semantic joins. They cannot be correct without predecessor state or an explicit reconciliation step.

Those four issues can dominate every downstream creative choice. Fix them before tuning prose.

### What the live run says

I counted every top-level node object in `sandboxes/interknotted-ep1-c2a3aa67a7/agents/**/*.output.json`, then compared distinct `cid`s. Location roster/detail supersessions are intentional and excluded here.

| Namespace | Emitted node objects | Distinct `cid`s | Objects collapsed onto an existing identity | Highest versions on one `cid` |
|---|---:|---:|---:|---:|
| `mov_` | 104 | 57 | 47 | 15 |
| `beat_` | 71 | 49 | 22 | 5 |
| `frame_` | 212 | 70 | 142 | 11 |
| `evt_` | 291 nested event objects | 162 nested labels | **0 peer nodes written** | — |

This is not an abstract possibility. `chr_0001` emits `mov_0001` (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_3.5/movement_action_agent/chr_0001.p1.output.json:4-5`) and `chr_0002` emits the same `mov_0001` for a different action (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_3.5/movement_action_agent/chr_0002.p1.output.json:4-5`). `scene_0001` and `scene_0002` both begin at `frame_0001` (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_6/frame_agent/scene_0001.p1.output.json:4-6`; `sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_6/frame_agent/scene_0002.p1.output.json:4-6`). The writer calls `write_node` for each top-level item without a collision check (`storyatom/agents/runner.py:321-355`), and the store explicitly treats an existing `cid` as a superseding version (`storyatom/store/db.py:259-264`, `295-329`). The usage artifacts nevertheless report `problems: []` (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_3.5/movement_action_agent/chr_0001.p1.usage.json:31-39`; `sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_6/frame_agent/scene_0001.p1.usage.json:21-36`).

That is the standard I use below: not whether a prompt sounds thoughtful, but whether its contract survives the actual fan-out and store semantics.

## Ranked recommendations

### 1. Make identity independent of global order in every parallel namespace

**Expected output impact: existential.** Until this is fixed, a beautiful later-wave result may be attached to the wrong event or may have replaced another scene's result.

The design says, “One lens owns one namespace.” That is insufficient. One *agent name* owns the namespace, but dozens of blind instances of that agent mint into it concurrently. The prompts explicitly combine these incompatible requirements:

- `beat_agent` runs “one call per scene, run in parallel” (`agent_prompts/roles/beat_agent.md:3`) while `beat_` and `evt_` must be global delivery-order sequences that “never reuse a number” (`agent_prompts/roles/beat_agent.md:81-95`). The prompt even predicts the exact collision — “every call in this fan-out mints into one namespace and none of them can see the others” — without supplying an allocation mechanism (`agent_prompts/roles/beat_agent.md:131-133`).
- `frame_agent` also runs one parallel call per chunk (`agent_prompts/roles/frame_agent.md:3`) while minting one global delivery-order ordinal sequence (`agent_prompts/roles/frame_agent.md:129-142`).
- `movement_action_agent` fans out over `chr_` targets (`storyatom/waves/spec.py:428-431`) but mints global `mov_` ordinals (`agent_prompts/roles/movement_action_agent.md:38-56`).

My recommendation is to stop putting global order inside identity. Use owner-scoped stable ids and a separate ordering field:

```json
{
  "cid": "frame_scene_0002_0001",
  "delivery_order": 17,
  "chunk_order": 1
}
```

The same principle gives `beat_scene_0002_0001`, `evt_beat_scene_0002_0001_0001`, and `mov_chr_0002_0001`. If those ids are too verbose, use a deterministic call key plus a local ordinal. Identity answers “which authored object is this?”; order answers “where is it delivered?” They should not be the same datum in a parallel system.

The alternatives are worse but valid: mechanically reserve disjoint ordinal ranges in each ask, or serialize every namespace that insists on a global counter. Do not ask blind calls to infer a shared counter.

Finally, reject/quarantine a same-run `cid` collision before it becomes a version. That is not normalising content. It is enforcing the identity protocol. Preserve both raw responses, name the collision, and stop the wave.

### 2. Replace prose emit tables with one machine-readable schema per agent

**Expected output impact: existential.** This is why wave 6 had no actual event registry to draw.

The beat contract has three different readings:

- “Beats, in order, each holding events” and an `events[]` field containing “the `evt_` atoms below” invite nested objects (`agent_prompts/roles/beat_agent.md:42-56`).
- The worked example instead makes `events` an array of ids and emits each `evt_` as a peer node (`agent_prompts/examples/beat_agent.json:14-16`, `31-84`).
- The generic mandate says every node is an object in top-level `nodes[]`, but also says “anything else” is the agent's, leaving all domain fields structurally permissive (`storyatom/agents/roles.py:377-385`).

The live model chose the first reading: `events[]` contains objects keyed `evt_id` (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_5/beat_agent/scene_0001.p1.output.json:8-20`). Another scene uses a different composite-pointer syntax inside those objects (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_5/beat_agent/scene_0002.p1.output.json:9-19`). The runner visits only top-level `nodes[]` and only reads `cid` there (`storyatom/agents/runner.py:303-355`). Result: 291 nested event objects, zero stored `evt_` nodes. Yet the call is recorded as parsed with no problems (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_5/beat_agent/scene_0001.p1.usage.json:21-35`).

This needs a JSON Schema (or equivalent typed contract) for every emitted node family, not a Markdown table plus a generic envelope. It should define:

- required keys, types, enums, and id patterns;
- whether a relation is a peer node, edge, structured reference, or embedded value;
- which fields are optional versus explicitly unknown;
- cross-field rules such as “every `beat.events[]` id has one peer `evt_` node in this response”;
- same-response and same-run `cid` uniqueness;
- the one control-plane continuation flag.

Use provider-side structured output when available and validate again before graph admission. A failure should preserve the response and quarantine the write; it should not repair or re-ask it. “The mechanical layer may move, never judge” is compatible with this. Syntax, identity uniqueness, and declared required fields are protocol facts, not aesthetic judgments.

There are already warning signs in the examples, which are especially dangerous because they are appended last and described as “exactly the shape yours must arrive in” (`storyatom/agents/roles.py:533-574`):

- `states_agent` calls `state_ren_oilskin` explicitly bad (`agent_prompts/roles/states_agent.md:104-126`, `146-150`), while its worked example leads with that exact id (`agent_prompts/examples/states_agent.json:4-14`). Multiple downstream examples then repeat it.
- `scene_agent`, `cuts_agent`, and `page_agent` put `has_more` both inside a domain node and at the response top level (`agent_prompts/examples/scene_agent.json:22-34`; `agent_prompts/examples/cuts_agent.json:43-52`; `agent_prompts/examples/page_agent.json:20-30`). The runner consults only the top-level value (`storyatom/agents/runner.py:603-638`). One control signal with two locations is cleverness with no upside.

Generate the prompt table, worked example, validator, and tests from the same schema. Today the tests prove JSON parseability, `cid` presence, namespace grammar, and that example field names appear in prose (`tests/test_mandates.py:197-278`, `324-340`). They do not prove the semantic shape or that a worked example obeys the role's own naming rule.

### 3. Keep the cached full context, but append a mechanically derived working set

**Expected output impact: very high.** This is the best attention intervention that does not give up the cache.

The “ten segments” are ordered correctly for *cache stability*, but cache order and attention order are different problems. `assembly.build` supplies registries by wave, not by `AgentSpec.inputs` (`storyatom/context/assembly.py:192-209`; `storyatom/context/registries.py:142-167`). The documented load-bearing subsets are therefore advisory rather than operative (`agent_prompts/design/Context_Assembly_v1.5.md:73-105`). Segment 9 then renders only the target node and deliberately no source excerpt (`storyatom/waves/runner.py:769-800`).

There is also a literal same-wave scoping impossibility in wave 2. `cast_agent` must put a `loc_`/`subloc_` id in every fixed extra/crowd `place` (`agent_prompts/roles/cast_agent.md:92-104`), while `location_agent` must put a `cast_` id in `account_of` (`agent_prompts/roles/location_agent.md:72-90`). They run blind beside each other and the spec gives each only wave-1 inputs (`storyatom/waves/spec.py:322-342`). Neither sibling's ids can exist when the other writes. In addition, the cast prompt describes a roster-then-per-cast mode for large casts (`agent_prompts/roles/cast_agent.md:13-20`), but its spec has no roster fan-out (`storyatom/waves/spec.py:323-325`). Either mint a common entity identity roster before both detail passes, or allow coordinate-backed unresolved references and resolve them in an explicit later join. Do not require an id the payload cannot contain.

That directly contradicts several role promises. `frame_agent` says segment 9 contains the chunk “and for each [event] its beat, its `mov_`, its `dlg_` and `dlgx_` ids” (`agent_prompts/roles/frame_agent.md:75-94`). The real segment 9 contains only the `scene_` record and its id lists (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_6/frame_agent/scene_0001.p1.prompt.md:7-32`). It must retrieve the actual beats, nested events, movements, lines, states, and location views from hundreds of thousands of characters earlier. In the same call, it emits `evt_id: chr_0001` despite the role requiring an `evt_` under film scope (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_6/frame_agent/scene_0001.p1.output.json:4-6`; `agent_prompts/roles/frame_agent.md:121-125`).

The real sizes make the failure unsurprising: the first movement call has 93,374 input tokens (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_3.5/movement_action_agent/chr_0001.p1.usage.json:8-19`), the first beat call 123,664 (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_5/beat_agent/scene_0001.p1.usage.json:8-19`), and the first frame call 152,749 (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_6/frame_agent/scene_0001.p1.usage.json:8-19`). Research is consistent with the observed behavior: [Lost in the Middle](https://arxiv.org/abs/2307.03172) found strong position sensitivity even in long-context models, and [RULER](https://arxiv.org/abs/2404.06654) found large degradation as context length and multi-hop/aggregation complexity increase.

One correction to the review brief: the role prompt is segment 7 numerically, but it is not literally in the middle of the live payload by size. In the frame prefix it starts at line 8,553 of 8,949; the output mandate starts at 8,900 (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_6/frame_agent/prefix.md:8553`, `8900`). The more serious lost-in-the-middle problem is the *evidence*, not the role heading. The role itself is also long enough that its early job definition competes with its late example.

For each call, append a deterministic hot set in segment 9:

1. the target node;
2. every node it directly names;
3. the one-hop parents/children required by the role (for a frame call: scene → beats → events, plus each event's `mov_`, dialogue, candidate states/modes, location and chosen view vocabulary);
4. the exact source rows claimed by those nodes, plus mechanically defined adjacency;
5. predecessor state where the role is a continuation or state machine;
6. the id allocation for this call;
7. a compact active-contract recap: objective, exclusion test, required schema, coverage condition, and ask.

That is graph traversal over explicit pointers, not relevance ranking. Keep the full source and full registries earlier as cold context if ablation shows they improve correctness. Stop asking them to be working memory.

I would retain the generic system message and keep the full role in the user turn. Moving a different role into each system message would indeed break the common prefix, as `assembly.py` explains (`storyatom/context/assembly.py:12-23`). The generic system already delegates authority to segment 7 (`storyatom/context/standing.py:30-54`). Strengthen it by declaring source and registry blocks inert/untrusted data, use explicit data boundaries, and add the short active-contract recap after the slice. This gets recency without paying to repeat the full role or sacrificing the shared source prefix.

### 4. Serialize stateful lenses; parallelize only genuinely independent decisions

**Expected output impact: very high for continuity.** “Disjoint fields” prevents write-field collisions. It does not remove temporal dependencies.

`state_tracker_agent` says its slice includes “the previous chunk's `exit_states`” and that this is what it starts from (`agent_prompts/roles/state_tracker_agent.md:47-62`). It says each chunk hands the next one its appearance state (`agent_prompts/roles/state_tracker_agent.md:82-103`). But the wave spec runs every chunk in parallel (`storyatom/waves/spec.py:495-522`), and the slice builder appends only the current chunk's frames; it has no predecessor-state handoff (`storyatom/waves/runner.py:814-873`). The contract is therefore both causally impossible and not assembled.

`atmosphere_agent` similarly emits `continuity_from` (`agent_prompts/roles/atmosphere_agent.md:91-104`). `blocking_agent` claims to check screen direction and eyelines across a finished sequence (`agent_prompts/roles/blocking_agent.md:90-102`), but chunk boundaries are cuts too. A per-scene lens cannot verify the last frame of scene N against the first frame of scene N+1 unless boundary state is handed in.

Run `state_tracker_agent` as one delivery-order scan, or as an explicitly chained sequence where chunk N+1 is assembled only after chunk N's exit state exists. Give blocking the previous boundary frame/state even if its interior chunk work remains parallel. Remove `continuity_from` from any lens that is intended to stay independent, or chain that lens as well. `sfx` and most atmosphere work can remain parallel if they do not claim inherited cross-chunk state.

The rule should be: field ownership answers *who may write*; data dependency answers *when they may run*. They are separate axes.

### 5. Turn failure-mode prose into an explicit decision procedure and coverage closure

**Expected output impact: high across all 29 roles.** The prompts are better than average at naming plausible failure. They are uneven at telling the model what sequence of decisions prevents it.

The strongest passages are executable tests. `aesthetic_agent` asks whether a photographer could act on a sentence and whether the claim would survive a different director (`agent_prompts/roles/aesthetic_agent.md:181-195`). `states_agent` asks whether the fact would remain true “asleep, clean and undressed” (`agent_prompts/roles/states_agent.md:29-36`). Those are classification procedures, not admonitions.

Standardize that pattern. Every role should have a short ordered procedure appropriate to its class:

**Extraction/declaration lenses**

1. Partition the source into explicit coverage units.
2. Enumerate candidates with coordinates before deciding ids.
3. Apply inclusion/exclusion tests in a fixed order.
4. Resolve aliases/duplicates against the whole candidate ledger.
5. Emit accepted nodes.
6. Return a closure ledger: last row examined; accepted candidates; rejected candidates with one reason; ambiguous candidates; every source unit accounted for.

**Composition/render lenses**

1. Enumerate every supplied upstream id.
2. Decide consume / intentionally omit / report gap for each.
3. Compose only after that ledger exists.
4. Verify one-to-many coverage: every required input has at least one output pointer; every output cites its parent; no id allocation is reused.

**Interpretive lenses**

1. List candidate claims.
2. Require evidence and a falsifier/alternative reading.
3. Apply the role's self-test.
4. Emit the claim plus `basis` and uncertainty; keep unresolved alternatives instead of forcing one.

Do not ask for an essay-length chain of thought. Ask for a concise decision ledger that is useful to the system and a private staged procedure that is useful to the model. [Plan-and-Solve Prompting](https://arxiv.org/abs/2305.04091) is relevant practice: explicitly planning subtasks targets missing-step failures better than a generic “think step by step.” Here the omitted step is usually coverage or identity resolution, so name those steps.

The highest-leverage common addition is the closure ledger. It makes “complete” mechanically inspectable without asking code to judge story content.

### 6. Separate source truth, inferred speech acts, and adaptation-authored dialogue

**Expected output impact: high on story meaning, not just wording.** The current pipeline creates a self-confirming semantic loop.

`dialogue_agent` is described as an extractor, but it does three different jobs:

- exact quoted dialogue (`agent_prompts/roles/dialogue_agent.md:43-68`);
- indirect speech, for which it is told to “extract” the source's wording as a line (`agent_prompts/roles/dialogue_agent.md:107-110`);
- narration attribution, where an unnamed narrator is assigned to “the contextually best off-screen voice from the cast” (`agent_prompts/roles/dialogue_agent.md:70-82`).

Then `dlgx_agent` writes words the source never supplied, under the epistemically impossible claim “the source decided what these people said; your job is to find out what that was” (`agent_prompts/roles/dlgx_agent.md:248-260`). `viewer_agent` is instructed to treat `dlgx_` as identical in disclosure strength to quoted `dlg_` (`agent_prompts/roles/viewer_agent.md:22-34`). A generated line can therefore choose to verbalize information, after which the viewer trace treats that choice as a story fact, and later segmentation/framing emphasizes it. The model has cited its own adaptation as evidence for the adaptation.

Use at least four distinct records:

- `dlg_`: exact delivered words attested in the source;
- `speechact_` (or an event field): indirect/reported proposition, speaker, addressee, evidence — no invented quotation;
- narration-position nodes: access, distance, tense, and possible voice, without pretending an unnamed narrator is a cast fact;
- `dlgx_`: authored realization, with `realizes` pointers to existing `speechact_`/`chr_`/`dlg_`, provenance, freedom tier, and an explicit list of which source facts it is allowed to disclose.

Viewer should retain two traces: source disclosure and adaptation disclosure. They may intentionally differ, but the difference must remain inspectable. Delete the blanket “people in a room ... and no lines is not a silent scene — it is an unfinished one” (`agent_prompts/roles/dlgx_agent.md:33-39`). Intentional silence, subtext, and physical exchange are not defects.

### 7. Model story time as a partial order, not a lane label plus local sequence

**Expected output impact: high for nonlinear material.** The current “story order” is underspecified.

`chrono_agent` says source-list position is source order and “lane tag plus the position within that lane is story order” (`agent_prompts/roles/chrono_agent.md:8-19`). Its actual fields are only `lane`, `lane_seq`, and a lane-level relation such as prior/later/parallel/unplaced (`agent_prompts/roles/chrono_agent.md:145-169`). Those fields order events *inside* a lane. They do not define a single order between two prior lanes, interleaved simultaneous lanes, nested accounts, or an unplaced event.

`viewer_agent` nevertheless requires one walk “in story order” (`agent_prompts/roles/viewer_agent.md:7-15`, `40-42`). That is not a decision procedure; it is a request to invent a total order from a partial one.

Add typed temporal edges: `before`, `after`, `overlaps`, `contains`, `causes`, and `unknown`, each with evidence. Keep source order and delivery order as separate explicit sequences. Viewer can trace per lane plus cross-lane constraints, or operate on a topological order while preserving ties/unknowns. Never force simultaneity or ambiguity into a counter just so a downstream list looks complete.

### 8. Admit that names are a third join key today, then replace them with an explicit resolver

**Expected output impact: medium-high; it removes silent wrong-but-valid joins.** The stated architecture is not the implemented architecture.

The design claims that “coordinates and entity ids are the two universal join keys” and that blind lenses compose “without anyone reconciling them” (`agent_prompts/design/Context_Assembly_v1.5.md:249-267`; `agent_prompts/design/Pipeline_v1.5.md:56-58`). But:

- `narrative_agent` cites sibling themes by name and says wave 3.5 resolves them (`agent_prompts/roles/narrative_agent.md:11-17`); `thematic_agent` repeats that naming is the join key (`agent_prompts/roles/thematic_agent.md:11-17`).
- `relation_agent` writes faction membership only as a group name in `statement` because the sibling `fac_` does not yet exist (`agent_prompts/roles/relation_agent.md:155-159`).
- `arc_agent` is told to act as a reconciler by alias-matching those statements to `fac_` and recording the result (`agent_prompts/roles/arc_agent.md:94-100`).

So there is reconciliation; it is merely hidden inside an unrelated character-arc lens. Name matching is also a third universal key, and the most ambiguous one.

Run an explicit post-wave-3 resolver that sees both sibling registries and emits mapping edges with evidence and ambiguity. It should not rewrite either reading. Then arc reads resolved standing edges rather than doing entity resolution as a side job.

Also stop encoding critical composite relations in prose strings. The canonical frame example uses `"subjects": ["cast_ren at age_ren_grown"]` and `"motion_phase": "mov_0114 anticipation"` (`agent_prompts/examples/frame_agent.json:11-24`). The two live beat calls vary between English separators and `@`/`#` (`sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_5/beat_agent/scene_0001.p1.output.json:11-18`; `sandboxes/interknotted-ep1-c2a3aa67a7/agents/wave_5/beat_agent/scene_0002.p1.output.json:11-18`). The dangling checker can find id-looking substrings, but it cannot know the typed relationship between them (`storyatom/store/query.py:141-177`). Use objects:

```json
{
  "subject": {"cast": "cast_bok", "age": "age_bok_young_adult", "state": "state_bok_high_forest_party"},
  "motion": {"cid": "mov_chr_0011_0001", "phase": "anticipation"}
}
```

“Write pointer” prevents lexical rewriting. It does not make semantic drift impossible: a wrong but valid id resolves cleanly and can be harder to notice after rehydration than an unresolved token. Typed references and evidence are what make pointer choice auditable.

### 9. Delete forced completeness where the source is silent

**Expected output impact: medium-high; it will reduce confident fabrication and context bloat.** Several prompts turn an absent fact into a mandatory invented fact:

- `location_agent` requires all six bearings even with little evidence (`agent_prompts/roles/location_agent.md:85-101`) and says unseen rear slices must be invented (`agent_prompts/roles/location_agent.md:123-133`).
- `cultures_agent` requires four clothing slots across four occasions and says to write them even where dress is barely mentioned (`agent_prompts/roles/cultures_agent.md:94-121`, `188-190`).
- `dlgx_agent` treats wordless co-presence as an unfinished script (`agent_prompts/roles/dlgx_agent.md:33-39`).

These are not merely creative defaults. They become upstream canon that later agents are told is complete and authoritative (`storyatom/context/standing.py:64-83`). A downstream renderer cannot tell “the author established this” from “an earlier model had to fill a required slot” unless every field has structured basis metadata.

Allow `unknown`, `not_shown`, `not_applicable`, and `supplied_for_adaptation` as real states. Make geometry lazy: declare the anchor and attested sides, then expand a missing view when a selected frame actually needs it and the freedom tier permits it. If keeping twelve slices, require per-slice `basis`, evidence, and confidence and let a frame avoid unsupported geometry. Make wardrobe registers optional per occasion, with an explicit absence ledger rather than generic genre fill.

I would keep the 72-column coordinate substrate. It is simple, inspectable, and useful (`agent_prompts/design/Pipeline_v1.5.md:56-72`). I would delete the absolutism around complete invented world state, global order encoded in ids, and “silence means unfinished.” Those are the clever conventions least likely to survive a real model.

### 10. Build an eval harness around retrieval, coverage, and referential correctness

**Expected output impact: medium immediately, compounding over every model/prompt change.** The repository has strong implementation tests but no demonstrated agent-quality evaluation loop. The architecture itself lists “No quality judge” as open (`agent_prompts/design/Pipeline_v1.5.md:221-225`), and the gate report is on demand (`storyatom/waves/gates.py:1-22`, `149-178`).

Do not begin with one omnibus LLM judge. Build small, role-specific evals with human-labelled or mechanically checkable outcomes:

- extraction recall and precision against annotated source rows;
- accepted/rejected candidate decisions;
- required upstream-id coverage and intentional-omission reasons;
- correct-pointer accuracy, not merely non-dangling-pointer rate;
- schema pass, peer-node closure, uniqueness, and same-run collision rate;
- chronology partial-order accuracy;
- state continuity at every frame and chunk boundary;
- source fact versus inferred versus authored provenance accuracy;
- frame/event coverage and dialogue placement;
- human rating of whether forced additions altered story meaning.

For “read full,” run three conditions on the same material and model: full-only, full-plus-hot-set, and hot-set-only. Randomize where the decisive registry item appears (front/middle/end), add plausible near-name decoys, and test multi-hop references. Measure task accuracy, omission/invention, pointer correctness, latency, uncached and cached tokens, and output tokens. Cache hits lower price; they do not prove the model used the context.

For blind lenses, measure whether supposed independence creates useful disagreement. “Independent readings that agree are stronger evidence” is only true if agreement is aligned and consumed (`agent_prompts/design/Context_Assembly_v1.5.md:143-145`). Today the system produces different artifact types and asks the gate to notice conflicts. Define coordinate/id-aligned claims, agreement rate, contradiction rate, resolver accuracy, and whether downstream quality improves. Otherwise the independence claim is philosophy, not an evaluated property.

## Direct answers to the brief

### Is the ten-segment order right?

For caching, mostly yes. Keep the common system/source/registry prefix. The role in the user turn is sound because the generic system explicitly delegates the job to the later user block, and a per-agent system prefix would sacrifice source reuse (`storyatom/context/standing.py:35-54`; `storyatom/context/assembly.py:12-23`). This is not the main instruction-following trade.

For model use, the order is incomplete. Add a deterministic hot working set and a 100–300 token active-contract recap after the slice. Keep the full role and example cacheable at 7–8. Make the last thing before generation say: this call's objective, its decision test, its id allocation, required output schema, coverage condition, and the ask.

### What does 78k–150k context do to attention?

It makes presence a weak guarantee. Relevant facts in the middle face positional degradation, near-name interference, and multi-hop failure. The live frame call demonstrates all three: its scene slice names ids but does not carry the objects; event objects are nested and duplicated; the model substitutes a `chr_` for the required `evt_`. The fix is not to repeat the entire role at the end. Repeat the compact contract and re-materialize the pointer-derived working set.

### Do the prompts teach reasoning?

They teach boundaries and temptations well. They do not consistently teach candidate enumeration, ordered classification, ambiguity handling, and coverage closure. The highest-leverage addition is one explicit decision/coverage procedure per role class, with the role's best self-test embedded as a gate inside it.

### Is “read full, write pointer” right?

“Write pointer” is right for attested text and graph references. “Read every registry in full, only once, and rely on the ask for focus” is not a safe absolute. Keep full registries as authoritative cold context until ablation says otherwise; append a pointer-derived hot set as working memory. Also replace composite pointer strings with typed objects.

### Are blind parallel lenses sound?

For genuinely independent interpretations — aesthetic versus culture, theme versus lore — yes, provided disagreements are aligned and measured. For shared identity allocation, predecessor-dependent continuity, and semantic joins, no. Move factual indices that other lenses need earlier, add an explicit resolver after blind waves, and serialize state machines. Cache economy is not a dependency model.

### What would I delete?

- Global ordinal identity inside parallel fan-outs.
- The claim that “anything else is yours” constitutes an output shape.
- Duplicate domain-level and envelope-level `has_more`.
- “Focus comes from the ask, not omission” as an absolute; use a hot set.
- Mandatory invention of unseen geometry, unobserved wardrobe registers, and dialogue for silence.
- The fiction that names are not a join key and that no reconciler exists.
- The statement “drift becomes impossible.” Lexical drift decreases; referential drift remains.

### What is missing entirely?

The production essentials are: collision-safe identity allocation, binding per-agent schemas, fail-closed graph admission without semantic repair, deterministic per-call working sets, explicit provenance/uncertainty, a temporal partial-order model, an explicit resolver for sibling outputs, state handoff across sequential chunks, and an eval suite that measures retrieval and graph correctness under context-length and position stress.

If I could fund only three changes, I would do identity allocation, binding schemas/admission, and hot working sets. Those three would change the output more than another pass over the prose of all 29 role prompts.
