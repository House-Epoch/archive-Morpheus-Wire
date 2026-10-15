# The cost of a graph

Where this pipeline spends, what the spend buys, and which of it is recoverable without
giving up a single field of the knowledge web.

> [!important] v1.5 · the caching design was inert until 2026-08-08, and nothing said so
> **Measured**, on wave 1 of a 1,503-row source, live against xAI. See
> "The conversation id" below. Everything after §0 describes v1's phase pipeline and is
> retained as the record of how these measurements are made; the pipeline it measures has
> been replaced by waves.

---

## §0 · The conversation id — measured

v1.5's entire cost argument is that a wave is one cached payload: segments 1–6 are
byte-identical for every agent in the wave, so six lenses cost one cache write and five
cheap reads instead of six full reads. Assembly delivered that correctly — the
`shared_prefix_hash` over segments 1–6 was byte-identical across all four wave-1 agents on
the first live run.

The provider cached none of it.

| wave 1 · 27k-token prefix | cached in | cached % | cost |
|---|---|---|---|
| `aesthetic_agent` (priming call) | 192 | 0.7% | $0.0353 |
| `visuals_agent` | 192 | 0.7% | $0.0357 |
| `cultures_agent` | 192 | 0.7% | $0.0359 |
| `species_agent` | 192 | 0.7% | $0.0360 |

192 tokens is the generic system message. xAI was caching that and nothing else, so every
agent paid full price for the source — which is precisely the failure the payload order was
designed to prevent, arriving through a door the design never looked at.

`OpenAICompatClient` has always sent `x-grok-conv-id` when given a `conv_id`, and
`ClientPool` accepted one. Nothing passed it. The single call site built `ClientPool(cfg)`,
so the id was `None` and the header was never sent.

Same four calls, same payloads, one line changed:

| wave 1 · with `conv_id` | cached in | cached % | cost | change |
|---|---|---|---|---|
| `aesthetic_agent` (priming call) | 192 | 0.7% | $0.0356 | — |
| `visuals_agent` | 22,144 | **81%** | **$0.0122** | **−66%** |
| `species_agent` | 22,144 | **81%** | **$0.0124** | **−66%** |
| `cultures_agent` | 16,576 | **61%** | **$0.0187** | −48% |

The priming call is correctly uncached: it is the call that *writes* the cache. That is the
whole reason the runner primes before opening a fan-out.

**Why it survived six agents, a contract and 496 tests.** The failure is invisible
everywhere except the invoice. The answers are identical, the artifacts are identical, the
prefix hashes match and every assertion about them passes — the only difference is what it
cost, and nothing was reading that. It is the exact shape this document was written to
catch, which is why it is at the top of it.

**Why `conv_id` is now a required argument.** A default of `None` made the most expensive
mistake in the system the easiest one to make, and made it silently. `ClientPool` raises
without one, and `tests/test_llm_client.py::ConvIdIsRequiredTests` holds the line. Making
the failure inexpressible rather than discouraged is the same move as the comic's ten fixed
tilings, one layer down.

**The id is per project, not per run.** Every wave of every re-run shares one source
segment, so a fresh id per run would discard the largest cached block in the system on the
first call of every wave.

### Still on the table

61% on the third call versus 81% on the second is not yet explained — eviction, ordering, or
a genuine payload difference. And 81% is not the ceiling: the theoretical maximum is
everything above segment 7, which is ~95% of a wave-1 payload. v1 put run-stable text in the
**system** message and only per-call directives in the user turn; v1.5 puts segment 1 in
system and 2–10 in user. Moving segments 2–6 into the system message would keep the design's
ordering intact while matching how the provider appears to key its cache. **Projected**, not
measured — and worth measuring, because it is the difference between 81% and ~95% on every
call in the system.

Everything marked **measured** was produced by a script in this repo against files in this
repo. Everything marked **projected** is a design argument that has not been run yet, and
says so. The distinction is the point: a cost claim nobody can check is a cost claim
nobody should act on.

```powershell
python scripts/audit_prompt_cache.py                  # static — the floor every call pays
python scripts/audit_prompt_cache.py sandboxes/<id>   # measured — a real run's prompt bundles
```

Static mode needs no run and no key. Sandbox mode reads the `prompt_bundle.*.md` artifacts
`run_json` already writes, reconstructs what went on the wire, and reports per phase: the
real common prefix, which `##` block first diverges, and how many stable bytes sit behind
that break.

A measuring tool gets the same scrutiny as the thing it measures, so three faults in this
one are worth naming rather than quietly patching. It globbed one level under `agents/`,
which is where every phase writes except enrichment (`phase_03_enrich/cast`, `/locations`,
`/props`) — so the enrichment phase was absent from the call count, the prompt total and
the recoverable figure, and nothing in the output said a phase was missing. It keyed blocks
by `##` heading alone, so a heading that repeats — which the embedded source excerpts
readily produce — merged distinct blocks and could report a stable one as varying. And it
counted the phase's cache-warming call among the calls that could have been hits. All three
are fixed and covered in `tests/test_prompt_cache_audit.py`, which now calls the
aggregation instead of restating it: the previous tests reimplemented the logic inline,
which is how they agreed with it about all three.

---

## What changed, and what it did

§1–§5 are **applied**. §6–§9 are still design. Measured on eight frames-shaped calls driven
through the real `run_json` on both revisions — same blocks, same sizes, same fake provider:

| | before | after |
|---|---:|---:|
| prompt sent | 397,384 chars | 379,832 chars |
| cacheable prefix | 34,648 chars — **70%** of the phase | 41,167 chars — **87%** |
| first divergence | `## Parent linkage (mandatory)` — inside the *system* message | `## excerpt_01` — the per-call slice, in the user message |
| stable bytes behind the break | 93,002 (~23,250 tok) | **31,829 (~7,957 tok)** |

Recoverable waste fell **66%**, and the break moved out of the system message and into the
one block that genuinely cannot be shared. The "before" divergence landing inside
`## Parent linkage (mandatory)` — the closing section of `frame_agent.md`, which is exactly
where `extra_role_prompt` was spliced — is the diagnosis confirming itself.

The last row counts calls 2..8, not all eight. A cache is written by the first request that
misses it, so no ordering can make the first call of a phase a hit — it is what populates
the prefix. Counting it among the savings is the same error the staged frames dispatch
exists to avoid, and the audit made it in print while the pipeline avoided it in code. Both
columns were computed the same way, so the 66% is unaffected; the absolute figures are
7/8 of what an earlier draft of this table reported.

Reproduce with `python scripts/audit_prompt_cache.py sandboxes/<id>` before and after.

> **The bench found something the reading missed.** With the ordering fixed, the frames
> prompt *still* diverged on its first user line, because `source_grid` was emitted first
> unconditionally — right for world/story/scenes/cut/pages, which read the whole grid, and
> wrong for enrich/beats/frames, which resolve a coordinate slice per call. Those three are
> most of the calls in a run. `source_is_call_scoped=True` moves the slice back behind the
> shared context. It is in the table above, and it was not in the original analysis.

---

## The shape of the bill

Two rate cards, and they push in opposite directions.

| | input | cached input | output |
|---|---|---|---|
| grok-4.3 (short) | $1.25 / 1M | **$0.20 / 1M** (6.2×) | $2.50 / 1M |
| deepseek-v4-flash | $0.14 / 1M | **$0.0028 / 1M** (50×) | $0.28 / 1M |

On grok, a cache hit is worth 6× and output is twice input — input volume and cache
discipline dominate. On DeepSeek a cache hit is worth **fifty times**, which makes output
the entire bill: one output token costs as much as a hundred cached input tokens. Frames
runs on DeepSeek, one call per event, and is the largest generation in the pipeline.

So there are exactly two levers, and they are not the same lever:

- **grok phases** — stop re-sending stable text uncached.
- **the frames phase** — stop paying for output the pipeline throws away.

Both are below.

---

## 1. The cache boundary is in the wrong message — *measured · **fixed***

`run_json` already reorders the **user** message for the prompt cache, and the comment
explaining why is correct:

> Providers cache on a matching *prefix*. […] With the slice in front, the first token of
> the user message differed on every call, so nothing after it could ever match a cached
> prefix.

That reasoning is right and it is applied one message too late. On the wire the request is
`[system, user]`, so the **system message is the prefix**. Whatever the user message does,
the cache has already broken if the system message differs — and it does, by construction:

```python
role_prompt = self.read_role_prompt(role_prompt_file, effective_policy.scope.key)
if extra_role_prompt:
    role_prompt = role_prompt + "\n\n" + extra_role_prompt      # <- per-call text
if schema_example:
    role_prompt = role_prompt + "\n\n## SCHEMA EXAMPLE …"       # <- stable, multi-KB
system = self.build_system(role_prompt, freedom, scope, effective_policy)
```

`extra_role_prompt` is where every phase puts its per-call instruction — `event_id={eid}`,
`parent_scene_id MUST be {sid}`, the committed-beat count, `remark_feedback()`. It is
different on every call of the phase, and it is inserted **in the middle of the system
message**, ahead of the schema example.

Measured against the actual prompt files (`agent_prompts/`, `schemas/`, freedom=balanced,
scope=full-feature):

| role | shared stack | role prompt | schema block **behind the break** |
|---|---:|---:|---:|
| world | 25,220 | 17,075 | 7,618 |
| story | 25,220 | 3,436 | 1,999 |
| enrich:cast | 25,220 | 15,448 | 2,368 |
| enrich:location | 25,220 | 6,853 | 3,127 |
| enrich:prop | 25,220 | 2,880 | 995 |
| scenes | 25,220 | 14,668 | 6,169 |
| cut | 25,220 | 13,407 | 8,672 |
| beats | 25,220 | 19,117 | 5,148 |
| pages | 25,220 | 21,358 | 8,048 |
| frames | 25,220 | 9,379 | **5,771** |

The last column is only the *system* side of the loss. Behind the same break sits the
entire user message — the source excerpt, `DIRECT TARGET`, `ANCESTORS` (a whole scene JSON
plus a whole beat JSON), `PARTICIPATING ENTITIES`, the reference block. For a frames call
that is comfortably ten to forty thousand characters, and it is billed at full rate on
every event in the piece.

The user-side reordering can only pay off for calls whose system messages are
byte-identical. In the three phases that make the most calls — frames, beats, enrich —
they never are.

**The fix is a reorder, not a redesign.** Per-call text belongs at the *end of the last
message*, not the middle of the first. As applied, the whole prompt is now ordered by how
often each block changes:

```text
system : shared stack → role prompt → schema example              run-stable
user   : source grid, when whole                                  run-stable
         GRAPH / AGENT CONTEXT                                    scene/beat-stable
         source grid, when a per-call slice                       call-unique
         THIS CALL                                                call-unique
         CALL DIRECTIVE                                           call-unique
         OUTPUT INSTRUCTION                                       run-stable, tiny
```

Nothing about what the agent reads changes. The directive still binds, still names the
ids, still carries `remark_feedback`. It simply stops standing in front of forty kilobytes
of text that never varies.

**Authority does not depend on which message carries it**, but it does depend on saying
so. `context_contract.md` — which lives in the stable prefix, so it costs nothing to state
— now declares `CALL DIRECTIVE` a binding slice label alongside `DIRECT TARGET` and
`ANCESTORS`, and the output instruction repeats it. Moving text without that declaration
would have traded input cost for instruction-following, which is not a trade worth making.

*Applied in `AgentBase.run_json` / `agent_prompts/context_contract.md`. Locked by
`tests/test_prompt_cache_order.py::PromptOrderTests` — six assertions, including that two
calls of one role now produce a byte-identical system message.*

> **One honest uncertainty.** xAI is sent `x-grok-conv-id`, and a conversation-scoped
> cache may not be strict prefix matching. The audit script does not have to guess: the
> usage calculator already records `cache_hit_tokens` and `cache_source` per call, so the
> first live run after the reorder either shows the hit rate move or it does not. That is
> the check to run before believing any of the numbers above.

---

## 2. The fan-out is a cache stampede — *measured shape · **fixed***

Frames and enrich issue their calls with `asyncio.gather` under a semaphore of
`STORYATOM_MAX_CONCURRENCY` (default 4). A prefix cache is *written* by the first request
that misses it. Four concurrent siblings all start before any of them has returned, so all
four miss, and the pattern repeats for every wave.

With a 4-wide semaphore the ceiling on hit rate is roughly `1 − 4/N`; the first wave is
pure loss. The repair is sequencing, and there are **two** prefixes to warm because §3
gives the prompt two stable tiers: the run-stable head every frame call shares, and the
beat-stable block only a beat's own events share. So frames now dispatches in three stages:

```python
results.append(await one_event(*leads[0]))   # one call — warms the run-stable head
results.extend(await _wave(leads[1:]))       # one per beat — warms each beat's block
results.extend(await _wave(followers))       # everything else, now behind a warm prefix
```

Jobs were already collected beat-major, so a beat's lead event is simply its first, and
`frames.sort(...)` runs immediately after collection — dispatch order is invisible
downstream. A lead that raises is caught and recorded rather than cancelling the phase.

This was worth doing *only after* §1: warming a prefix that nothing else can match is
warming nothing.

*Applied in `PipelineOrchestrator.frames`.*

---

## 3. Context is stratified but sent flat — *measured shape · **fixed for frames***

The frames context is assembled per event, and almost none of it is per-event. Classified
by how often each block actually changes:

| block | varies per | identical across |
|---|---|---|
| `atmosphere_prompt_block(world, scene, beat)` | beat | every event in the beat |
| `ANCESTORS` — scene JSON | scene | every event in the scene |
| `ANCESTORS` — beat JSON (minus events) | beat | every event in the beat |
| `PARTICIPATING ENTITIES` — world nodes + enrichments | cast/loc/prop set | most events in a scene |
| `ASSIGNED SUBLOCATION / STAGE SPACE` | event's sub_location | events sharing a space |
| `BEAT STAGING` | beat | every event in the beat |
| reference block | entity set | most events in a scene |
| `DIRECT TARGET` | **event** | nothing |
| `ADJACENT CONTINUITY` | **event** | nothing |
| `narratives` (resolved from the event's own edges) | **event** | nothing |
| `REQUIRED IDS` (since removed — `normalize_frame` stamps them) | **event** | nothing |
| source excerpt | **event** | nothing |

Three of eleven blocks are genuinely per-event, and they are among the smallest. The rest
is scene- or beat-stable text re-sent at full price once per event because it is
interleaved with the parts that move.

Ordering the user message **run-stable → scene-stable → beat-stable → event-unique** puts
the boundary as deep as the data allows, and the natural consequence is that a beat's
context is paid for once and then reused by every event under it. That is the same
argument as §1, applied one level down.

It also implies an ordering constraint on the *work*: events should be dispatched
beat-major, so consecutive calls share the longest possible prefix. Scattering the fan-out
across beats defeats a correctly ordered prompt just as thoroughly as a badly ordered
prompt defeats a warm cache. Jobs were already collected beat-major; §2 now dispatches in
that order rather than flattening it.

**As applied**, `run_json` takes `call_context` beside `context_block`, and frames splits
its eleven blocks across the two: the atmosphere block and `ANCESTORS` (the scene and beat
JSON — the largest thing in the prompt) go in the stable half, and the direct target,
participating entities, adjacent continuity, stage space, beat staging, references and page
position go in the call half. Same blocks, same bytes, regrouped — a frames call reads
exactly what it read before.

Two things this does **not** yet do, both visible in the audit output and both left alone
deliberately:

- `PARTICIPATING ENTITIES` is stable across a beat whenever its events share an entity set,
  which is common but not guaranteed — it keys off the event's cast/prop ids. The audit
  flags it as *recoverable* when a run makes it so. Hoisting it requires computing the
  beat's union, which changes what a call reads, so it is a content decision rather than a
  reorder and is not being made silently.
- `enrich`, `cut` and `pages` still pass one undifferentiated `context_block`. They get §1
  and the `source_is_call_scoped` fix, not the split. Frames was done first because it is
  one call per event and therefore where the multiplier lives.

`beats` takes a narrow version of the split, for a reason worth stating: a scene's beats are
written over several **passes**, and only `COMMITTED BEAT IDS` changes between them. Left
inside `context_block` it sat in front of both the source excerpt and the rest of the
context, which are byte-identical on every pass of that scene — so with the source moved
behind the context by `source_is_call_scoped`, pass 2 paid full rate for an excerpt pass 1
had already cached. It travels as `call_context` now, which is the only per-pass block and
therefore the only thing that should sit that late.

The same trap caught frames from the other direction. `narratives` is resolved from the
**event's** own edges first, falling back to the scene's — so carrying it inside `ANCESTORS`
made that block beat-stable only when the data happened to agree, and when it did not, the
divergence landed inside the very block the staged dispatch of §2 exists to warm. It moved
to the call half. Neither change alters what a call reads; both make a claimed-stable block
stable by construction rather than by luck of the graph.

*Applied in `AgentBase.run_json` (`call_context`, `source_is_call_scoped`),
`PipelineOrchestrator.frames` and `PipelineOrchestrator.beats`.*

---

## 4. The model is paid to write fields the pipeline overwrites — *measured · **fixed for frames***

This is the output-token finding, and on DeepSeek output is the bill.

`schemas/frames_graph_example.json` goes into the system prompt of every frame call as the
shape contract. Measured against what `map_frame_from_parents`,
`resolve_frame_camera_sublocation_view`, `resolve_frame_atmosphere` and
`apply_staging_to_visible` do with the response:

| | chars | share |
|---|---:|---:|
| unconditionally pipeline-authored — `event_id`, `parent_*_id`, `camera_facing_direction`, `edges`, `assigned_by_beat`, `dialogue_block`, `description_edges`, `atmosphere`, `_comment_atmosphere` | 1,828 | 43% |
| `camera.sublocation_view` — mirrored by the pipeline | 203 | 5% |
| `entities_visible` — a second copy of `visible.cast_age_state` | 518 | 12% |
| `id` — minted when absent | 46 | 1% |
| **shown but not the model's to author** | **2,595** | **61%** |
| the model's actual job — `shot_description`, `camera`, `visible`, `props_visible` | 1,648 | 39% |

The example is doing exactly what an example does: teaching a shape. A model handed 4,243
characters of demonstration will return that shape, including the 61% the pipeline is
about to overwrite. The prompt even argues with its own example — `extra_role_prompt` says
*"Do NOT author atmosphere"* and *"Do not invent dialogue"* while the example shows a
ten-field atmosphere block, an `inherited_from` map and a fully written `dialogue_block`.
The example carries `_comment_atmosphere: "RESOLVED BY THE PIPELINE … Do not"` — a field
whose entire content is an instruction not to fill in the field next to it, paid for on
input, every call.

**The fix is to separate the response shape from the graph shape.** They have been the
same file, and they are not the same thing. The graph holds `atmosphere`,
`camera_facing_direction`, `assigned_by_beat` and a resolved `dialogue_block` — that is
what the wiki and the checkers read. The *response* needs four keys:

```json
{"shot_description": "…", "camera": {"angle": "…", "focus": "…", "facing_direction": "north"},
 "visible": {"cast_age_state": [...], "prop_state": [...]}}
```

Everything else the pipeline already builds, and builds better, because it builds it from
the graph rather than from a model's recollection of the graph. A `schemas/*_response_example.json`
beside each `*_graph_example.json` is the whole change; the graph example stays as the
contract for `normalize_*` and the wiki.

**As applied**, `schemas/frames_response_example.json` carries four keys —
`shot_description`, `camera`, `visible`, and a `_comment` naming what the pipeline owns —
and is 2,615 chars against the graph example's 5,560, a **53% cut** to what every frame
call is shown. The freed room went back into the one field that earns it: the example's
`shot_description` is now a full multi-sentence previz paragraph over two characters and
two props, because that is the only field in the response no later pass can rebuild. The
`extra_role_prompt` stopped demanding the three ids (`normalize_frame` stamps them
unconditionally) and stopped listing the `entities_visible` / `props_visible` mirrors
(`normalize_frame` builds them from `visible`).

The trade is only free if the graph comes out identical, so that is asserted rather than
assumed: `test_normalize_frame_rebuilds_the_mirrors_the_response_drops` feeds the response
example through `normalize_frame` and checks the ids, the minted frame id, and both
mirrors come back populated.

*Applied in `schemas/frames_response_example.json` + the frames call site. Locked by
`tests/test_prompt_cache_order.py::FramesResponseShapeTests`.*

**The saving was only half-collected, because the role prompt still taught the shape.**
Trimming the schema example did nothing about `frame_agent.md`, which went on instructing
the agent to "**Also mirror into** `entities_visible` … `props_visible`", to "Echo exact
ids" under a heading marked *mandatory*, and — in a full `OUTPUT JSON shape` block — to
demonstrate both. Counted on the assembled frames system message, `entities_visible`
appeared four times and `parent_beat_id` four times, three of those as instructions to
emit. The call directive said *author only* `shot_description`, `camera` and `visible`,
so one system message carried both answers and the model was left to pick. The role
prompt now defers to the COMPOSITION CONTRACT's ownership table and names those fields
only to forbid them.

**The contract costs cached input to save output, which is a good trade at 100:1.**
`agent_prompts/composition_contract.md` adds ~5.2 KB to the shared stack — one cache
write per run, ~1,313 tokens at cached-input rates on each call thereafter. A single
suppressed mirror saves ~272 output tokens, and an output token is worth 100 cached input
tokens, so the contract pays for itself if the mirror would have been emitted on **one
call in twenty**. It also grounds two checkers that were previously ungrounded: `axis_flags`
graded frames against a 180-degree rule, and `eyeline_flags` against an eyeline rule, that
appeared in no prompt — and `cross_axis`, the field that declares a deliberate crossing,
existed only inside the checker, so no agent could ever set it. Both rules are now stated
in the same six-direction step arithmetic the checkers measure in, and `cross_axis` is in
the schema. Locked by `tests/test_composition_contract.py`, which asserts the contract's
direction enum, step table and focal-length figures against `DIRECTION_ENUM`,
`sector_offset` and `field_of_view` — a prompt that describes the code is a second copy of
the code, and the failure mode of a second copy is drift.

Two things follow, and the second is the one that matters:

- **Input** drops by ~2.6 KB per frame call (the demonstration nobody should copy).
- **Output** drops by whatever share of the response was those fields — the fields
  themselves, and the reasoning that produced them. On DeepSeek at $0.28/1M against
  $0.0028/1M cached input, output tokens are worth **100× cached input tokens**. This is
  the single largest recoverable line in the pipeline, and unlike §1 it does not depend on
  any assumption about how a provider's cache works.

The same audit applies to every other phase and has not been run: `cut`, `pages` and
`scenes` all ship graph examples of 6–9 KB, and all three have projection layers
(`graph/cut.py`, `graph/pages.py`, `graph/slice.py`) that mint ids and resolve edges after
the fact.

---

## 5. The repair call throws away the warm prefix — *measured shape · **fixed***

`_repair` builds a **new** system string:

```python
repair_system = f"You are a repair agent for {role}. Fix the JSON to be valid and complete…"
```

A new system message is a new prefix, so a repair is a guaranteed 0% hit on top of a call
that already failed — the most expensive possible response to the cheapest possible
failure. Sending the *same* system message and putting the repair instruction in the user
tail costs nothing in clarity and inherits the phase's warm prefix. It also stops the
repair agent from being briefed without the contracts the original call was held to, which
is its own quiet quality bug: a repair told only "fix the JSON" is free to fix it into a
shape `normalize_*` rejects.

**As applied**, `_repair` takes the phase's `system` verbatim and puts the error, the
broken content and a `## REPAIR` instruction in the user message. It also receives the
schema example's filename as a hint, so the re-ask names the shape it is repairing toward.

*Applied in `AgentBase._repair`. Locked by
`tests/test_prompt_cache_order.py::RepairPrefixTests` — a call that returns unparseable
content must produce two requests with the same system message.*

---

## 6. Nothing is content-addressed — *projected*

`--phases scenes beats frames package` re-runs a phase wholesale. The beat continuation
loop re-sends a scene's whole context on every pass. A revision loop on `pages` re-sends
an issue. In each case a large fraction of the calls are byte-identical to calls the
project already paid for.

A response store keyed on `sha256(system + "\0" + user + "\0" + model + "\0" + max_tokens)`
under `sandboxes/<id>/agents/_cache/` turns every re-run of an unchanged phase into a file
read. It is perhaps forty lines in `AgentBase.run_json`, it is opt-in (`--reuse`), and it
makes the difference between "iterate on the packager" costing dollars and costing
nothing. The keying must include the model and the token ceiling, or a cheap experiment
silently serves yesterday's answer from a different model.

This is also the honest way to run the experiments §1–§4 propose: hash-keyed replay makes
a before/after comparison reproducible instead of a story about two different runs.

---

# The other half: coverage, and what the web is made of

The sections above are about price. These are about what the price is buying — and they
converge, because the thing that makes context cheap is the same thing that makes it
legible.

## 7. The web wants edges, not documents — *projected*

The stated goal is a web of knowledge that reaches down to the visual description of an
atomized event, with cast, dialogue and location catalogued at that atom. The graph already
holds that. What the *pipeline* passes between phases is not a web — it is documents:

```python
f"## ANCESTORS\n{json.dumps({'scene': scene, 'beat': beat_parent, 'narratives': narratives})}"
```

A frame call receives an entire scene object to learn perhaps six facts: which location,
which sub-location, who is present in what state, what time it is, what was just said, what
happens next. The other three thousand characters are the scene's summary, its excerpt
coordinates, its unit list, its atmosphere overlay — read by a model that has been
instructed not to act on most of it.

Sending documents costs twice. It costs tokens, which §3 measures. And it costs
*precision*, because a model handed a document must re-derive the relation it needs, and a
re-derived relation is one that can come back different on the next event in the same beat.
This repo has already found that failure and named it in five different places: the
dialogue rollup printed across six shots, `state_night_walk` worn by the wrong character
for 31 frames, five panels of one page disagreeing about who was in the room. Each was
fixed by *declaring the relation* instead of letting it be inferred.

The generalisation is a **fact projection** at each phase boundary. Not a new store — the
graph is the store — but a materialised view of it, shaped for the call:

```json
{"subject": "cast_1", "predicate": "wears", "object": "state_soaked",
 "scope": "beat_scene_003_002", "since": "evt_…_004", "source": "beats#state_changes"}
```

Four properties make it worth building:

- **It is small.** A frame call needs tens of triples, not three documents.
- **It is stratified for free.** Every triple carries the scope it holds over — world,
  scene, beat, event — which is exactly the ordering §3 asks for. The prompt layout stops
  being a judgement call and becomes a `GROUP BY`.
- **It carries provenance.** `source` says which phase asserted it, so a contradiction is
  attributable rather than merely detectable. `continuity.py` currently reports that two
  things disagree; a triple with provenance reports *who said each one*.
- **It is diffable.** Two triples with the same subject and predicate and different objects
  are a state change or a continuity break, and telling those apart is one lookup in
  `state_changes` — which is what `cast_states.py` and `continuity.py` already do by
  walking documents.

The projection is derived, never authored. No agent emits triples; `graph/` builds them
from what the phases already return. That keeps the authoring contract exactly as it is —
which is the only reason this is a cost change and not a rewrite.

## 8. Derive it, don't ask for it — *measured precedent, projected extension*

This repo has already run this experiment once and reported the result:

> This phase was being asked to segment a long source *and* find several hundred spoken
> lines inside it while doing so; measured, the second job lost — a comic recorded 15 of
> 468 and another 39. Finding them is mechanical, so it is done here and the agent is left
> with the part that is not: deciding which scene each line belongs to.

That is the highest-value pattern in the codebase, and it is currently applied to exactly
one channel. The same shape is available wherever a fact is *findable* rather than
*decidable*:

| channel | mechanical part (derive) | judgement part (ask) |
|---|---|---|
| dialogue | locate every quoted line, attribute the speaker | which moment speaks it — **done** |
| cast presence | every named-entity mention with coordinates | who is present but unnamed |
| location | every place mention, resolved against `world.locations` | which sub-location the action occupies |
| props | every object mention with coordinates | which are load-bearing enough to catalogue |
| appearance state | every wardrobe/condition noun near a cast mention | which are changes and which are restatements |
| time | every temporal marker in the source | how the markers partition the piece |

Each row removes a needle-hunt from a call that is also doing structural work, and each one
turns a *silent* failure — a line nobody noticed was dropped — into a *countable* one. The
cost argument is secondary and still real: a mechanical pass over the source grid is a
regex, and the token it saves is a token the model was spending on recall rather than
judgement.

## 9. Coverage is measured after the fact; it should be issued as work — *projected*

`dialogue_coverage.py`, `adherence.py` and `continuity.py` all run at package time and
report what a finished graph is missing. That is an audit, and audits arrive too late to
change anything except a re-run.

Inverting it costs little, because the derived indexes of §8 *are* the worklist. Before a
phase runs, its manifest is known: these 468 lines must land somewhere, these 31 cast
mentions must resolve to a present roster, these 12 locations must each be assigned a
sub-location. After it runs, the same manifest is a diff. Three consequences:

- **The re-ask is targeted.** `remark_feedback` already returns errors to the next pass;
  a manifest tells it precisely which twelve items are outstanding instead of which
  twenty-five codes fired. Fewer passes, and each pass is smaller.
- **A partial run reports honestly.** "412 of 468 lines placed" is a number a caller can
  act on. `in_scope: true` on a trailer that lost 8 of 17 frames to a 503 is the failure
  this repo already caught once — a manifest makes that class of lie structurally
  impossible, because the denominator was computed before the calls were made.
- **Coverage stops competing with density.** The band says how *much*; the manifest says
  what must be *reached*. Conflating them is what makes a floor get padded, which is the
  same failure `page_band()` was clamped to avoid.

---

## What to do first

Ranked by dollars per line of diff. The first three are contained, checkable, and do not
touch a single authoring contract.

| # | change | lever | status |
|---|---|---|---|
| 1 | Move `extra_role_prompt` from mid-system to the user tail (§1) | input, every phase | **done** |
| 2 | Route a per-call source slice behind the shared context (§1) | input, enrich + beats + frames | **done** |
| 3 | Split response shape from graph shape for `frames` (§4) | **output**, the expensive side | **done** |
| 4 | Same system message for `_repair` (§5) | input, on the calls that already failed | **done** |
| 5 | Warm one call, then one per beat, then fan out (§2) | input, frames | **done** |
| 6 | Stratify the frames user message by scope of variance (§3) | input, frames | **done** |
| 7 | The same split for `beats`, `enrich`, `cut`, `pages` (§3) | input | open — same shape, five more call sites |
| 8 | Response shapes for `cut`, `pages`, `scenes` (§4) | **output** | open — needs the same overwrite audit run per phase |
| 9 | Hash-keyed response store behind `--reuse` (§6) | re-runs and iteration | open — low, opt-in |
| 10 | Fact projection at phase boundaries (§7) | input **and** precision | open — medium, new derived layer |
| 11 | Derived indexes beyond dialogue (§8) | quality first, tokens second | open — medium, per channel |
| 12 | Coverage manifests as pre-computed worklists (§9) | passes, and honesty | open — medium |

Run `python scripts/audit_prompt_cache.py sandboxes/<id>` before and after each one. The
script exists so that none of the above has to be taken on argument — and it has already
earned that once: item 2 is a finding the reading missed and the benchmark caught.

**What has not been proven yet.** Every number above is a *prompt-shape* measurement:
bytes, prefixes, and where a break falls. Whether a provider bills the way this assumes is
a separate question, and one live run answers it — `usage.json` records `cache_hit_tokens`
and `cache_source` per call. Until that run exists, §1–§3 and §5 are correct about the
prompts and unverified about the invoice. §4 is the exception: fewer demonstrated fields
means fewer generated fields, whatever any cache does.
