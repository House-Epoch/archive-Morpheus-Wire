# The cost of a graph

Where this pipeline spends, what the spend buys, and which of it is recoverable without
giving up a single field of the knowledge web.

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

## 1. The cache boundary is in the wrong message — *measured*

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
message*, not the middle of the first:

```python
# system: shared stack → role prompt → schema example.  Nothing per-call.
# user:   source grid → graph context → PER-CALL DIRECTIVE → output instruction.
```

Nothing about what the agent reads changes. The directive still binds, still names the
ids, still carries `remark_feedback`. It simply stops standing in front of forty kilobytes
of text that never varies.

> **One honest uncertainty.** xAI is sent `x-grok-conv-id`, and a conversation-scoped
> cache may not be strict prefix matching. The audit script does not have to guess: the
> usage calculator already records `cache_hit_tokens` and `cache_source` per call, so the
> first live run after the reorder either shows the hit rate move or it does not. That is
> the check to run before believing any of the numbers above.

---

## 2. The fan-out is a cache stampede — *measured shape, projected saving*

Frames and enrich issue their calls with `asyncio.gather` under a semaphore of
`STORYATOM_MAX_CONCURRENCY` (default 4). A prefix cache is *written* by the first request
that misses it. Four concurrent siblings all start before any of them has returned, so all
four miss, and the pattern repeats for every wave.

With a 4-wide semaphore the ceiling on hit rate is roughly `1 − 4/N`; the first wave is
pure loss. The repair is one line of sequencing:

```python
first = await one_event(*jobs[0])          # warms the prefix
rest  = await asyncio.gather(*[one_event(*j) for j in jobs[1:]])
```

One miss, then N−1 hits, instead of a miss per wave. This is worth doing *only after* §1 —
warming a prefix that nothing else can match is warming nothing.

---

## 3. Context is stratified but sent flat — *measured shape, projected saving*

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
| `REQUIRED IDS` | **event** | nothing |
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
prompt defeats a warm cache.

---

## 4. The model is paid to write fields the pipeline overwrites — *measured*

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

## 5. The repair call throws away the warm prefix — *measured shape*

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

| # | change | lever | risk |
|---|---|---|---|
| 1 | Move `extra_role_prompt` from mid-system to the user tail (§1) | input, every phase | none — same text, later |
| 2 | Split response shape from graph shape for `frames` (§4) | **output**, the expensive side | low — `normalize_frame` already fills absent fields |
| 3 | Same system message for `_repair` (§5) | input, on the calls that already failed | none |
| 4 | Warm one call, then fan out; dispatch beat-major (§2, §3) | input, frames + enrich | low — ordering only |
| 5 | Stratify the user message by scope of variance (§3) | input, frames + beats | low — reorder + a classifier |
| 6 | Hash-keyed response store behind `--reuse` (§6) | re-runs and iteration | low, opt-in |
| 7 | Fact projection at phase boundaries (§7) | input **and** precision | medium — new derived layer |
| 8 | Derived indexes beyond dialogue (§8) | quality first, tokens second | medium, per channel |
| 9 | Coverage manifests as pre-computed worklists (§9) | passes, and honesty | medium |

Run `python scripts/audit_prompt_cache.py sandboxes/<id>` before and after each of 1–5.
The script exists so that none of the above has to be taken on argument.
