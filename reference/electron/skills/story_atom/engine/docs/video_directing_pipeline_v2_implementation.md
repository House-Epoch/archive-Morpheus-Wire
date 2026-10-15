# Video Directing Pipeline v2 — Implementation Northstar

## Purpose

Replace the overloaded Wave 9 `video_prompt_agent` with a layered video-directing pipeline that converts approved Story Atom scene/frame truth into generation-ready logical clips without moving story inference into Morpheus.

The target behavior is:

1. approved frames are chronological visual anchors, not one-video-per-frame commands;
2. a clip planner decides the smallest cinematically rational set of continuous generation units;
3. an acting agent owns dialogue assignment, speaker, exact words, delivery, and timing across those units;
4. a motion/directing agent owns visible performance, blocking, camera/framing motion, and transitions between the approved anchors;
5. deterministic package compilation resolves canonical graph truth, validates ownership, and emits one self-contained generation contract per logical clip;
6. Morpheus executes that contract and does not re-plan the story.

This plan is intentionally strict about ownership. Do not collapse the layers back into one agent and do not move creative decisions into deterministic code.

---

## Architectural ownership

### Story Atom owns

- scene/cut/page and frame semantics;
- logical clip partitioning;
- dialogue ownership and performance timing;
- cinematic motion/directing intent;
- canonical entity/state bindings;
- generation package compilation and validation.

### Morpheus owns

- rendered media and read-only rendered-frame context supplied back to the Video stage;
- provider capability limits and provider-specific prompt prefix/preset syntax;
- reference-image packing and transport;
- submit/poll/download;
- dialogue verification, continuation execution, stitching, persistence, aliases, and export.

### Deterministic code may

- gather;
- dereference;
- union/intersect/compare canonical IDs;
- validate;
- order;
- serialize;
- calculate provider-neutral budgets and coverage;
- reject impossible/ambiguous packages.

### Deterministic code may not

- choose artistic clip boundaries;
- assign dialogue to clips;
- invent delivery or acting;
- choose camera language;
- restage approved frames;
- invent states, props, presence, or actions;
- rewrite dialogue.

---

## Pipeline

```text
approved container + graph truth + approved rendered anchors
                         |
                         v
              clip_planner_agent
                         |
                 logical clip plan
                         |
                         v
              video_acting_agent
                         |
          dialogue/performance ledger
                         |
                         v
              video_motion_agent
                         |
        cinematic motion/directing plan
                         |
                         v
       deterministic video package compiler
                         |
            storyatom.video_generation.v2
                         |
                         v
                    Morpheus
```

All three agents operate over the same complete container, not isolated sibling clips. They must be able to reason about scene-wide continuity while owning disjoint output fields.

---

# Slice A — Introduce layered Video agents

## A1. `clip_planner_agent`

### Job

The clip planner is the editor. It decides **what constitutes one continuous generated video unit**.

It must reason over:

- ordered approved frame nodes;
- rendered anchor images when available;
- events/Chrono truth;
- Movement;
- location and sublocation continuity;
- frame blocking/framing metadata;
- entity-state changes;
- dialogue inventory and minimum feasible speech-time information;
- active Arc/viewer context only insofar as it helps preserve already-authored performance intent.

### It owns

- clip IDs and sequence;
- ordered frame membership;
- frame role within a clip: `opening_anchor`, `intermediate_anchor`, `terminal_anchor`;
- primary duration budget;
- extension budget/need where required;
- event/movement coverage for the logical clip;
- tail/continuation boundary intent;
- a structural rationale/finding when a requested span cannot be represented coherently.

### It does not own

- exact dialogue assignment;
- speaker delivery;
- camera prose;
- final provider prompt;
- canonical entity-state truth.

### Required reasoning rules

The role prompt must explicitly tell the agent:

1. a frame is an approved visual anchor, not automatically a new clip;
2. use the smallest **cinematically rational** clip count, not merely the fewest clips mathematically;
3. decide whether adjacent anchors can be traversed through continuous motion without contradicting time, location, state, blocking, camera axis, or authored action;
4. a meaningful visual/camera discontinuity may require a new clip even when story time is continuous;
5. dialogue density affects feasibility. Do not create a primary/extension budget incapable of natural spoken delivery;
6. provider limits constrain the plan but never justify speeding speech, dropping an anchor, or inventing continuity;
7. every approved frame in the container belongs to exactly one primary logical clip;
8. extensions belong to the same logical clip and do not create a second semantic clip.

### Output shape

The implementation may refine field names, but the semantic contract must include:

```json
{
  "clip_id": "clip_scene_0003_0001",
  "sequence": 1,
  "container_id": "scene_0003",
  "frames": [
    {"frame_id": "frame_..._0001", "role": "opening_anchor"},
    {"frame_id": "frame_..._0002", "role": "intermediate_anchor"},
    {"frame_id": "frame_..._0003", "role": "terminal_anchor"}
  ],
  "event_ids": ["evt_..."],
  "movement_ids": ["mov_..."],
  "primary_duration_s": 9,
  "extension_budget_s": 0,
  "tail_state": {}
}
```

---

## A2. `video_acting_agent`

### Job

The Acting agent is the scene's dialogue/performance supervisor. It sees the complete logical clip plan and **assigns every canonical spoken line in the container exactly once**.

The Acting agent must plan natural performance across clip boundaries rather than treating each clip as an independent dialogue request.

### Inputs

- complete clip plan for the container;
- every relevant `dlg_` and `dlgx_` in authored order;
- canonical speaker;
- cast voice baseline and age where available;
- relationships and active character arcs;
- relevant events/Movement;
- clip duration/extension budgets;
- frame anchors and states for performance context.

### It owns

For every canonical spoken line:

- `dialogue_id`;
- `clip_id`;
- segment ownership: `primary` or `extension`;
- canonical speaker ID;
- exact canonical text by reference, never rewritten text as authority;
- `start_s` and `end_s` relative to that provider invocation;
- delivery direction;
- interruption/overlap/pause/reaction metadata where needed.

### Hard dialogue invariant

For a container with canonical dialogue set `D`:

- every `dlg_` / `dlgx_` in `D` must appear in exactly one ownership location;
- no line may be omitted;
- no line may be duplicated across sibling clips;
- no line may be assigned both to a primary and its extension;
- no line may be paraphrased or rewritten;
- no line may be reassigned to a different speaker;
- a sibling line may not be quoted in another clip's provider prose as contextual narration.

The deterministic validator must prove:

```text
union(all primary dialogue IDs, all extension dialogue IDs) == D
pairwise intersections == empty
canonical speaker == planned speaker
canonical exact text remains unchanged
```

### Acting prompt requirements

The role prompt must explicitly instruct the agent to preserve:

- natural speech cadence;
- pauses and silence;
- turn-taking;
- interruption/overlap where authored;
- reaction time after important lines;
- emotional delivery grounded in canonical character/arc/state context.

Duration constraints change clip/extension feasibility; they do not license compressed or machine-gun delivery.

### Output shape

```json
{
  "dialogue_ownership": [
    {
      "dialogue_id": "dlg_0041",
      "clip_id": "clip_scene_0003_0001",
      "segment": "primary",
      "speaker_id": "cast_lyron",
      "start_s": 1.2,
      "end_s": 3.7,
      "delivery": "quietly, concerned, without forcing her attention"
    }
  ]
}
```

The exact spoken text should be resolved deterministically from the canonical dialogue node during package compilation.

---

## A3. `video_motion_agent`

### Job

The Motion agent is the cinematic director. It converts the clip structure + acting timeline + approved visual anchors into **visible temporal performance**.

It should use theatrical/cinematic language for:

- blocking;
- gestures and reactions;
- physical action;
- camera movement;
- framing progression;
- focus/attention shifts;
- timing of movement around dialogue;
- progression from one approved anchor toward the next.

### Inputs

- complete clip plan;
- acting timeline with dialogue IDs/timestamps but not a need to repeat dialogue words;
- Movement/events;
- canonical entities and states;
- location/props/atmosphere/SFX;
- ordered rendered frame anchors when available.

### Rendered anchors are authoritative visual evidence

The role prompt must say clearly:

- rendered images are approved visual anchors;
- `opening_anchor` is the visual condition at the beginning of the logical clip;
- later anchors are chronological visual destinations;
- do not redesign their composition merely because another staging would be easier;
- do not move characters across the frame, change wardrobe/state, add visible entities, or alter props without canonical support;
- describe the plausible motion that connects approved anchors;
- use images to observe actual pose, spacing, framing, orientation, lighting, and composition that graph text alone may not fully encode.

### It owns

- `motion_direction` for each primary invocation;
- extension motion direction where needed;
- movement/camera timeline entries;
- ending/tail visual condition;
- anchor progression semantics.

### It does not own dialogue words

The Motion agent may reference dialogue IDs/timing, e.g. `during dlg_0041`, but its authoritative output must not reproduce exact sibling dialogue text. Exact words are inserted later by deterministic compilation.

### Example target style

```text
Begin directly from the opening anchor with Lyra already motionless before the observation glass. Hold the quiet profile composition while Lyron enters gradually through the rear-left depth of frame. During dlg_0041 he slows rather than stopping abruptly. After the line, preserve a full silent reaction beat; Lyra's eyes shift first, then her head follows. Begin a slow lateral drift toward the terminal anchor as Lyron closes the final step and lightly grounds her with a hand on her shoulder. Reach the terminal composition near the end and hold the emotional beat rather than cutting early.
```

This is directing prose, not graph serialization.

---

# Slice B — Allow late-bound rendered frame context at Video stage

Current context assembly intentionally allows pixels only in early image-reading waves. Video v2 needs a narrow exception.

## Required rule

Wave 9.x may receive **approved rendered frame images produced from Story Atom's own frame leaves** as read-only realization context.

These images are not new source evidence and must not mutate canonical story truth. They exist only to let the Video agents observe the actual visual anchors Morpheus will later condition on.

Do not broadly re-enable arbitrary source images for downstream waves.

## Image context contract

Replace anonymous `(Path, mime)` semantics for this use with a typed/contextual representation sufficient to preserve:

- `frame_id`;
- chronological order;
- clip/container relationship when known;
- role (`opening_anchor`, `intermediate_anchor`, `terminal_anchor`) once clip planning exists;
- path + mime.

Every image shown to a model must be unambiguously labeled to its canonical frame ID. The model must never infer image order from attachment position alone.

Story Atom should support a storyboard sheet as an optional additional context image, but individual frame identity remains canonical.

## No-media mode

Story Atom must still run without rendered images. When images are unavailable, the agents operate from graph/frame metadata. The presence of pixels improves directing judgment but must not be required to preserve graph validity.

---

# Slice C — Clip-level entity/state bindings

Every logical clip must expose the entities visually represented in it and the canonical states/modes that appear during it.

The agent does not invent canonical entity/state truth. Packaging may mechanically resolve these binding records from the clip's explicitly owned frames and their authored graph pointers.

The provider image-reference plan is different: Clip Planner explicitly authors `references.required[]` and `references.optional[]`, including membership, role, requiredness, and exact list order. Neither list is implied by frame ownership and either may be empty. The first owned frame remains the required semantic opening condition because packaging always carries its exact authored details in `opening_anchor_context`; that does not make its rendered image mandatory. Packaging validates selected reference ids against the mechanically resolved binding set but never derives or ranks the reference plan.

Minimum representation:

```json
{
  "entities": [
    {
      "entity_id": "cast_lyra",
      "kind": "cast",
      "age_id": "age_lyra_young",
      "state_ids": ["state_lyra_uniform"],
      "frame_ids": ["frame_001", "frame_002"]
    },
    {
      "entity_id": "prop_case",
      "kind": "prop",
      "mode_ids": ["mode_case_closed"],
      "frame_ids": ["frame_001"]
    }
  ]
}
```

If an entity changes state inside a clip, preserve the ordered state-to-anchor relationship. Do not flatten contradictory state bindings into one undifferentiated reference pool.

Manifested extras/crowds must be included when the approved frame actually revealed them. Do not re-run general presence applicability and restage bodies Wave 6 already chose to reveal or hide.

---

# Slice D — `storyatom.video_generation.v2` package

The v2 package must be self-contained enough that Morpheus does **not** need to reopen the Story Atom graph to reconstruct dropped clip-plan fields.

Recommended semantic shape:

```json
{
  "schema": "storyatom.video_generation.v2",
  "package_kind": "clip",
  "clip_id": "clip_scene_0003_0001",
  "container_id": "scene_0003",
  "sequence": 1,

  "frames": [
    {"frame_id": "frame_001", "role": "opening_anchor", "order": 1},
    {"frame_id": "frame_002", "role": "terminal_anchor", "order": 2}
  ],

  "duration_s": 9,
  "event_ids": [],
  "movement_ids": [],

  "entities": [],

  "acting": {
    "dialogue": [
      {
        "dialogue_id": "dlg_001",
        "speaker_id": "cast_lyron",
        "text": "resolved exact canonical text",
        "start_s": 1.2,
        "end_s": 3.7,
        "delivery": "quietly, concerned"
      }
    ]
  },

  "motion": {
    "direction": "...",
    "timeline": []
  },

  "extension": {
    "required": false,
    "budget_s": 0,
    "dialogue": [],
    "motion_direction": "",
    "timeline": []
  },

  "references": {
    "required": [],
    "optional": []
  },

  "tail_state": {},
  "provider_ready": true,
  "blocking_findings": []
}
```

Field names may evolve, but these semantics must survive.

## Important package rules

- dialogue ownership derives from the structured Acting ledger, never by scanning prompt prose for speaker lines or IDs;
- the package carries primary and extension dialogue separately;
- exact text is resolved from canonical dialogue IDs during deterministic compilation;
- the package carries motion direction separately from exact dialogue;
- frame roles are explicit;
- entity/state bindings are explicit;
- timeline/voice/acting data needed by Morpheus must not be dropped;
- one invalid clip should not automatically poison unrelated sibling clip packages unless the container-level invariant truly makes the entire container unsafe;
- `provider_ready=false` must carry specific blocking findings.

---

# Slice E — Extension semantics

Preserve a distinction between a **logical extension budget** and provider transport segmentation.

Story Atom may authorize an extension budget larger than one provider call can execute. Story Atom should not silently clamp creative timing to a provider's current transport maximum.

Example:

```text
logical extension budget: 14s
provider transport max: 10s
Morpheus execution segments: 10s + 4s
```

Story Atom owns the logical need/timing and continuation content. Morpheus owns provider-specific segmentation.

Primary vs extension dialogue ownership remains exact and non-overlapping.

---

# Slice F — Deterministic validation

Add validators that fail loudly on:

## Clip partition

- missing frame ownership;
- duplicate frame ownership;
- non-consecutive ordering where scope requires chronological order;
- duplicate clip IDs/sequence;
- invalid opening/intermediate/terminal anchor roles;
- impossible duration values.

## Dialogue

- missing canonical dialogue;
- duplicate ownership;
- wrong canonical speaker;
- primary/extension overlap;
- unknown dialogue ID;
- rewritten authoritative dialogue text;
- sibling dialogue appearing in compiled provider prose outside its owner invocation.

## Entities/states

- reference to undeclared canonical state/mode;
- state bindings not traceable to an owned frame or canonical transition;
- missing required entity references for visible authored subjects;
- contradictory state flattening.

## Package self-containment

Build a test that executes a v2 package using only its serialized contents + external media references. Morpheus must not need a graph overlay to recover timeline, voices, dialogue, frames, or state bindings.

---

# Slice G — Prompt files and role disclosure

Create explicit role prompts for all three agents. Each role must fully disclose:

- what the job is;
- what inputs are authoritative;
- what fields the agent owns;
- what fields it may read but not rewrite;
- the required reasoning order;
- its strongest failure modes;
- exact output shape;
- completion/audit requirements.

The prompts must not rely on vague language like "make a good video prompt".

## Clip Planner completion audit

Before returning, it must verify:

- every frame belongs to exactly one logical clip;
- clip order covers the whole container;
- durations are feasible for the dialogue density and action;
- every clip has a clear opening anchor;
- later anchors are represented as intermediate/terminal destinations;
- extension use is intentional.

## Acting completion audit

Before returning, it must verify:

- every canonical line is owned exactly once;
- no sibling duplication;
- exact speakers are preserved;
- primary vs extension ownership is explicit;
- delivery/timing is natural and fits the allocated budget.

## Motion completion audit

Before returning, it must verify:

- every clip has visible motion/directing intent;
- motion connects the approved anchors rather than redesigning them;
- all actions are supported by Movement/events/state truth;
- acting timestamps have corresponding visual/reaction space;
- no exact dialogue is independently rewritten;
- ending condition supports continuation when an extension exists.

---

# Slice H — Migration from current Wave 9

The current `video_prompt_agent` and `video_prompt`, `video_extension_prompts`, `video_prompt_plan` fields may remain as compatibility input during migration, but they must not remain the permanent authority.

Recommended migration:

1. add the new schemas/agents beside the current contract;
2. compile v2 packages when all three v2 layers are present;
3. preserve current clip-local validators as compatibility defense;
4. update Morpheus to prefer v2;
5. prove first-run/retry behavior uses the same package path;
6. retire graph-overlay reconstruction for v2;
7. deprecate/remove legacy Wave 9 fields only after compatibility tests pass.

Do not remove the recent sibling-dialogue leakage defenses until v2 has equivalent or stronger structural invariants.

---

# Expected code areas

At minimum review/update:

- `storyatom/waves/spec.py`
- `storyatom/waves/runner.py`
- `storyatom/context/assembly.py`
- `storyatom/agents/roles.py` and role prompt loading
- `agent_prompts/roles/`
- `storyatom/package/video_prompt.py` or replacement v2 planning modules
- `storyatom/package/clip.py`
- `storyatom/package/compiler.py`
- `storyatom/package/contracts.py`
- `storyatom/package/handoff.py`
- generation package docs/contracts
- tests covering waves, prompts, package compilation, dialogue ownership, and multimodal routing.

Prefer new focused modules over growing one monolithic `video_prompt.py` into three agents plus compilation.

---

# Required test matrix

## Agent/prompt tests

- role ownership fields cannot overlap incorrectly;
- each agent receives the expected working set;
- rendered frame context is allowed only for the explicit Video-stage path;
- arbitrary downstream source images still fail;
- no-media Video run still works.

## Clip planning fixtures

- three frames that should form one clip;
- three frames with a true visual/camera discontinuity requiring two clips;
- state change inside one coherent clip;
- clip requiring extension because of natural dialogue timing.

## Dialogue fixtures

- two clips with alternating speakers;
- dialogue split primary/extension;
- deliberate duplicate ownership is rejected;
- omitted line is rejected;
- wrong speaker is rejected;
- sibling contextual quotation is rejected from compiled provider text.

## Package fixtures

- v2 package contains timeline, exact resolved dialogue, voices/delivery, frame roles, entity states, refs, extension, and tail state;
- v2 package can be consumed without graph overlay;
- one clip-local fault does not suppress safe siblings unless a container invariant is broken.

---

# Implementation order

- [ ] Define v2 schemas and ownership invariants first.
- [ ] Add `clip_planner_agent` spec + role + output handling.
- [ ] Add `video_acting_agent` spec + role + exact dialogue ledger validation.
- [ ] Add `video_motion_agent` spec + role + motion output validation.
- [ ] Add narrow Wave 9.x rendered-frame multimodal context path.
- [ ] Add deterministic clip entity/state resolution.
- [ ] Implement self-contained `storyatom.video_generation.v2` compilation.
- [ ] Separate primary and extension dialogue/motion/timeline in package output.
- [ ] Add logical extension budgets without provider-specific clamping.
- [ ] Add compatibility adapter from current Wave 9 output where needed.
- [ ] Add comprehensive unit/contract/regression tests.
- [ ] Update architecture/docs so v2 is the northstar and current one-agent Wave 9 is explicitly legacy.

---

# Definition of done

This PR is complete only when all of the following are true:

1. Story Atom can author a complete scene into logical clips through three non-overlapping agent layers.
2. Rendered frame images can be supplied to the Video directing layers without turning late-wave pixels into canonical story evidence.
3. Every logical clip exposes ordered frame anchors and canonical entity/state bindings.
4. Every canonical dialogue line is assigned exactly once across all primary/extension invocations in the container.
5. Motion/directing prose is authored separately from exact dialogue text.
6. The deterministic package compiler, not an agent, fuses acting + motion + canonical graph truth.
7. `storyatom.video_generation.v2` is self-contained for Morpheus execution.
8. No v2 consumer must recover missing timeline/dialogue/state data by reopening the Story Atom graph.
9. Provider-specific prompt syntax and provider transport segmentation remain outside Story Atom.
10. Tests prove multi-frame clips, dialogue uniqueness, state continuity, rendered-anchor context, and extension behavior.

The northstar is not "better prompts." It is a stable directing contract: **clips define generated units, Acting defines spoken performance, Motion defines visible performance, deterministic packaging preserves canonical truth, and Morpheus executes it.**
