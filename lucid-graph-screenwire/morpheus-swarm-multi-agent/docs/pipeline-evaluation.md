# Pipeline Evaluation and Swarm Graph Implementation Plan

**Status:** Proposed  
**Created:** 2026-04-05  
**Last Updated:** 2026-04-05  
**Scope:** Documentation only. No runtime changes are described here as already implemented.

## Purpose

This document evaluates the current lucid graph pipeline, defines the recommended architectural shift, and lays out an implementation plan for restructuring graph construction around swarm waves with a monolithic Morpheus reviewer-orchestrator.

The intended outcome is:

- faster graph growth
- lower token cost per agent task
- better continuity and lower noise
- stronger graph authority
- better separation between extraction, review, and enrichment

This document also records an important architectural decision:

- semantic merge judgment should be reviewer-led, not fully deterministic
- deterministic systems should remain as guardrails, validators, and conflict surfacing tools
- Morpheus should remain in the system, but as governor, reviewer, and final arbiter rather than the first-pass extractor

## Non-Negotiable Compatibility Requirement

This restructure must preserve the current graph contract and the current downstream output contracts.

It should be treated as an operating-model migration, not a schema-reset project.

That means the first implementation passes must be additive:

- keep existing graph node types and fields
- keep current top-level graph registries
- keep current manifest keys and prompt payload shapes
- keep current prompt file locations
- keep current downstream expectations for `get_frame_context()`
- avoid deleting or renaming fields during the first migration

The goal is to change how the graph is built and reviewed, not to discard or recouple work that has already been invested in the graph model.

## Compatibility Baseline

The current architecture already has meaningful graph and output contracts that should be preserved through the restructure.

### Canonical graph shape that must remain stable

The current `NarrativeGraph` carries these top-level domains:

- `project`
- `cast`
- `locations`
- `props`
- `scenes`
- `frames`
- `dialogue`
- `cast_frame_states`
- `prop_frame_states`
- `location_frame_states`
- `edges`
- `frame_order`
- `scene_order`
- `dialogue_order`
- `seeded_domains`
- `frame_completeness`
- `total_tokens_used`
- `build_log`

The restructure should not remove or rename these in the initial migration.

### Graph field preservation requirement

Current node types already carry a broad set of useful fields for:

- identity
- state tracking
- continuity
- environment
- composition
- background detail
- dialogue timing
- generation tracking
- provenance

The restructure should preserve those fields even if internal authorship changes.

Examples of fields that should remain available:

- frame-level `cast_states`, `prop_states`, `location_id`, `location_state`, `time_of_day`, `dialogue_ids`, `environment`, `composition`, `background`, `visual_flow_element`, `suggested_duration`, `action_summary`, `previous_frame_id`, `next_frame_id`, `composed_image_path`, `video_path`, `status`
- dialogue-level `start_frame`, `end_frame`, `primary_visual_frame`, `reaction_frame_ids`, `performance_direction`, `env_distance`, `env_intensity`, `audio_path`, `audio_duration_seconds`
- cast voice fields including `voice_description`, `quality_prefix`, `tone`, `pitch`, `accent`, `delivery_style`, `tempo`, `emotional_range`, `vocal_style`

If ownership shifts between phases or writers, field availability should not.

### Current read contract that must remain stable

`get_frame_context()` is already acting as a downstream integration packet for prompt assembly and agent consumers. The restructure should preserve this packet shape during the first migration so downstream readers do not need to be rewritten while the build system changes.

### Current output contracts that must remain stable

The migration should preserve these payload shapes in the first implementation phase:

Image prompt payload:

- `frame_id`
- `prompt`
- `ref_images`
- `size`
- `out_path`
- `formula_tag`
- `style_prefix_used`

Video prompt payload:

- `frame_id`
- `scene_id`
- `sequence_index`
- `prompt`
- `duration`
- `target_api`
- `input_image_path`
- `dialogue_line`
- `voice_delivery`
- `voice_tempo`
- `action_summary`
- `formula_tag`
- `shot_type`
- `camera_motion`

Manifest projection fields:

- `cast`
- `locations`
- `props`
- `frames`
- `dialoguePath`
- `phases`
- `status`
- `version`

Prompt output locations:

- `frames/prompts/{frame_id}_image.json`
- `video/prompts/{frame_id}_video.json`
- `cast/prompts/{cast_id}_composite.json`
- `locations/prompts/{location_id}_location.json`
- `props/prompts/{prop_id}_prop.json`
- `frames/storyboard_prompts/{scene_id}_storyboard.json`

These existing outputs are part of the real contract and should be preserved while the graph-building strategy changes underneath them.

### Additive migration rule

New swarm and review data should be introduced as additive structures, not as replacements for current graph outputs.

Preferred approaches:

- store candidate operations separately from canonical graph nodes
- add wave metadata as sidecar structures or separate files
- add reviewer findings as diff artifacts, not as replacements for canonical payloads
- introduce compatibility adapters before changing any existing consumer contract

Avoid in the first migration:

- deleting fields
- renaming fields
- relocating existing outputs
- forcing prompt assemblers to consume a brand-new graph shape
- rewriting downstream consumers only to recover data that already exists

## Executive Evaluation

### Overall assessment

The pipeline is strategically pointed in the right direction. The graph-first design is stronger than a flat prompt chain because it creates reusable state, continuity memory, and a durable source for downstream prompt assembly.

The current weakness is not the graph model itself. The weakness is that too much semantic work is concentrated in one large reasoning surface. Morpheus is currently responsible for initial interpretation, extraction, continuity shaping, audit behavior, and downstream preparation. That creates a quality ceiling and a throughput ceiling at the same time.

### What is working

- The graph model is a strong foundation for continuity, prompt assembly, and projection.
- The pipeline already thinks in graph terms rather than prompt-by-prompt improvisation.
- The current architecture is close to supporting provenance, confidence scoring, and staged validation.
- The graph can act as a growing memory layer across phases.

### What is not working well enough

- A monolithic extractor is too expensive and too broad in scope.
- Too much structure, interpretation, cleanup, and enrichment happen in the same reasoning pass.
- Dense frame extraction is valuable for quality, but expensive and inconsistent when one agent does all of it.
- Current behavior still mixes canonical graph state and flat projected artifacts.
- The system does not yet cleanly separate recall-oriented extraction from review-oriented cleanup and detail-oriented enrichment.

### Broad-spectrum evaluation

| Area | Evaluation | Notes |
| --- | --- | --- |
| Graph-first direction | Strong | Correct strategic foundation |
| Continuity potential | Strong | The model supports state persistence and downstream coherence |
| Prompt assembly potential | Strong | A canonical graph can drive better prompt determinism |
| Extraction reliability | Moderate | Current single-agent surface is overloaded |
| Token efficiency | Weak to moderate | Too much context carried by one agent |
| Throughput | Weak to moderate | Work is not partitioned enough |
| Auditability | Moderate | Good foundation, not enough staged provenance yet |
| Scalability of current Morpheus model | Weak | Semantic load is too centralized |
| Scalability of a swarm-governed model | Strong | Good fit if merge control is handled correctly |

## Architectural Conclusion

### Decision

Do not replace semantic judgment with deterministic merge logic.

Instead:

- use deterministic systems for guardrails
- use swarm agents for localized extraction and review
- use Morpheus as the reviewer, conflict arbiter, graph governor, and final continuity corrector

### Why this is the right decision

A fully deterministic merge system is attractive because it is predictable, but it will tend to overfit to the cases it was coded for. It will be good at enforcing consistency and weak at resolving ambiguity, implied narrative state, overlapping entity identity, pacing, emotional continuity, and prose-to-visual interpretation.

That tradeoff is wrong for this pipeline.

This pipeline needs:

- structural safety from deterministic systems
- semantic flexibility from agents
- a single trusted reviewer to make final merge decisions

The monolithic Morpheus agent should therefore stay in the architecture, but its job should change.

## Target Architecture

### Core operating principle

The graph is the growing shared memory layer.

Agents should not repeatedly reconstruct the full story from prose if the graph already contains validated state. Each wave should read only:

- the relevant source chunk
- the relevant graph slice
- the current unresolved conflicts for that scope

### Role of Morpheus

Morpheus becomes the graph governor:

- orchestrates wave execution
- reads candidate operations from worker agents
- reads review findings from reviewer agents
- evaluates graph diffs and validation output
- makes semantic merge decisions
- commits or rejects candidate updates
- performs cross-scene continuity review
- authorizes the graph for prompt assembly and downstream use

Morpheus should not be the default first-pass extractor for the whole narrative.

### Role of deterministic systems

Deterministic systems remain critical, but their role is narrower and cleaner:

- schema validation
- ID allocation
- namespace enforcement
- provenance requirements
- write-scope enforcement
- graph diff generation
- duplicate detection heuristics
- contradiction surfacing
- continuity rule checks
- required-field checks
- phase gating

Deterministic systems should surface conflicts and invalid structure. They should not be the final semantic merger.

## Proposed Multi-Wave Model

### Wave 0: deterministic scaffold

Purpose:

- build a cheap and stable baseline before expensive agent work begins

Responsibilities:

- parse source file inventory
- segment coarse scenes or source chunks
- detect obvious dialogue blocks
- extract easy named entities and repeated terms
- create initial placeholders for project, scenes, and chunk ownership
- define work partitions for the swarm

This stage is not responsible for rich semantic interpretation. Its job is to establish equal ground for all later agents.

### Wave 1: initial graph swarm

Purpose:

- build the graph quickly through parallel, localized extraction

Worker focus:

- scene extraction
- entity mentions
- dialogue spans
- frame candidates
- coarse actions
- coarse relationships
- candidate state observations

Wave 1 should optimize for recall and speed, not polish.

Wave 1 output should not directly mutate the canonical graph. It should emit candidate operations.

### Wave 2: review and alignment swarm

Purpose:

- compare the fast extraction output against the evolving graph and remove noise

Reviewer focus:

- duplicate entities
- conflicting scene boundaries
- broken frame ordering
- missing frame links
- dialogue-to-speaker mismatches
- cast/prop/location inconsistencies
- unsupported low-confidence claims
- redundant or noisy nodes

Wave 2 should optimize for consistency and contradiction finding, not enrichment.

### Morpheus review pass

Purpose:

- perform reviewer-led semantic merging

Morpheus should evaluate:

- candidate operations from Wave 1
- conflict reports from Wave 2
- graph diffs
- validator output
- provenance strength
- confidence signals

Morpheus then:

- accepts operations
- rejects operations
- rewrites operations
- merges overlapping entities or states
- defers unresolved ambiguity explicitly
- commits the canonical result

This is the center of semantic graph judgment.

### Wave 3: detail and fluidity swarm

Purpose:

- enrich the now-stable graph with richer narrative, visual, and pacing detail

Worker focus:

- cast performance detail
- blocking and physical motion
- emotional gradients
- visual flow elements
- prop persistence detail
- location state nuance
- duration hints
- prompt-facing detail and clarity

Wave 3 should only operate on canonical graph slices, not on raw first-pass assumptions.

### Final Morpheus pass

Purpose:

- perform cross-scene coherence review and final graph shaping

Morpheus focus:

- continuity across scene boundaries
- unresolved identity conflicts
- timing and pacing coherence
- graph cleanliness
- prompt readiness
- final authorization for downstream prompt assembly

## Candidate Operation Model

The swarm model will work best if worker agents emit structured candidate operations instead of directly mutating canonical nodes.

### Candidate operation requirements

Each candidate operation should contain:

- operation type
- target scope
- proposed data
- source chunk reference
- provenance excerpt or rationale
- confidence estimate
- producing agent identity
- wave identity

### Example operation classes

- `create_scene`
- `create_frame`
- `create_entity`
- `link_frame_sequence`
- `assign_dialogue_span`
- `set_cast_state`
- `set_prop_state`
- `set_location_state`
- `merge_candidate`
- `reject_candidate`
- `flag_conflict`

### Why candidate ops are necessary

If many agents write directly into the live graph, throughput will increase but trust will fall. The system will become noisier through:

- duplicate entities
- overwritten state
- contradictory links
- unstable IDs
- silent semantic corruption

Candidate ops keep the graph governable while still allowing swarm parallelism.

## Better Approaches for Graph Building

### Better than pure monolithic extraction

A swarm is better than a single extractor when:

- chunking is natural
- local context is enough for first-pass extraction
- graph slices can be reused across waves
- a reviewer can arbitrate conflicts centrally

This fits the current pipeline.

### Better than pure deterministic merge

A deterministic merge engine is good for:

- hard validation
- conflict surfacing
- required structure
- safety rails

It is not good enough for:

- entity alias resolution with ambiguous evidence
- deciding whether two descriptions refer to the same thing
- interpreting implied emotional state
- choosing between competing frame splits
- reconciling prose ambiguity
- fluidity and pacing judgment

### Strong hybrid approach

The recommended model is a hybrid:

1. deterministic scaffold and validators
2. swarm extraction
3. swarm review
4. Morpheus semantic arbitration
5. swarm enrichment
6. final Morpheus coherence pass

This combines speed, cost control, and flexibility without handing too much semantic responsibility to code.

## Implementation Plan

### Phase 0: compatibility lock and migration boundary

Goal:

- guarantee that the restructure preserves current graph fields, graph packet shapes, and file outputs

Tasks:

- inventory the current canonical graph fields and top-level registries
- inventory current prompt payload keys and projection keys
- define a compatibility matrix for graph, prompts, and manifest outputs
- define which new swarm artifacts are additive sidecars versus canonical graph data
- prohibit field deletions and renames in the first migration
- define golden fixtures for one or more current projects

Deliverables:

- compatibility contract document
- golden graph fixture set
- golden prompt payload fixture set
- golden manifest fixture set
- migration rule stating that operating flow may change while canonical outputs remain stable

### Phase 1: establish architectural boundaries

Goal:

- define what is canonical, what is candidate, and what is projected

Tasks:

- declare the graph as the only canonical narrative state
- define candidate operation schema and lifecycle
- define validation boundaries and merge checkpoints
- identify current code paths that write directly into graph state
- identify current projections that are treated like operational state

Deliverables:

- architecture note
- candidate op schema draft
- canonical graph write policy
- additive migration policy

### Phase 2: convert first-pass extraction into localized worker tasks

Goal:

- break the current monolithic extraction surface into bounded worker responsibilities

Tasks:

- split extraction by scene or stable chunk unit
- define Wave 1 worker prompt contract
- define write-scope constraints for worker output
- define minimum provenance rules
- define confidence guidance for worker ops

Deliverables:

- Wave 1 worker spec
- chunk partitioning rules
- candidate op examples for extraction tasks

### Phase 3: build review and alignment layer

Goal:

- create a dedicated stage for contradiction finding and cleanup before enrichment

Tasks:

- define Wave 2 reviewer prompt contract
- define reviewer responsibilities for duplicate detection and contradiction surfacing
- define graph diff views for reviewer consumption
- define conflict classes and severity levels

Deliverables:

- Wave 2 reviewer spec
- conflict taxonomy
- graph diff review contract

### Phase 4: reposition Morpheus

Goal:

- keep Morpheus in the system, but as governor rather than first-pass extractor

Tasks:

- rewrite Morpheus prompt responsibilities around orchestration and arbitration
- define Morpheus inputs at each checkpoint
- define Morpheus decision outputs
- define merge acceptance, rejection, rewrite, and defer behaviors

Deliverables:

- Morpheus governor spec
- merge decision policy
- defer-and-escalate policy for unresolved ambiguity

### Phase 5: add enrichment wave

Goal:

- separate richness and fluidity work from structural extraction

Tasks:

- define Wave 3 enrichment contracts
- specify which graph fields are enrichment-only
- define when a graph slice is stable enough for enrichment
- define prompt-facing detail targets

Deliverables:

- Wave 3 enrichment spec
- stable-graph gate criteria
- field-level ownership table

### Phase 6: improve observability and quality control

Goal:

- make the new operating model measurable and auditable

Tasks:

- log candidate op counts by wave
- log conflict counts and resolution rates
- track acceptance, rejection, rewrite, and defer metrics
- track duplicate rate and continuity warning rate
- measure token cost by wave and by scene
- compare graph completeness before and after review

Deliverables:

- metrics plan
- quality dashboard requirements
- failure taxonomy and triage guidance

## Recommended Field Ownership Model

### Wave 1 owns

- coarse scene boundaries
- coarse frame candidates
- dialogue mapping candidates
- entity mention candidates
- coarse relationships

### Wave 2 owns

- duplicate and conflict findings
- merge recommendations
- rejection recommendations
- consistency warnings

### Morpheus owns

- semantic merge decisions
- canonical graph commit decisions
- unresolved ambiguity handling
- final continuity correction

### Wave 3 owns

- enrichment-only detail
- visual fluidity tuning
- emotional and performance detail
- richer prompt-facing structure

## Risks and Failure Modes

### Risk: worker noise overwhelms the graph

Cause:

- too many low-confidence candidate ops

Mitigation:

- strict provenance requirements
- bounded write scopes
- reviewer swarm before merge
- Morpheus arbitration before commit

### Risk: Morpheus becomes a bottleneck again

Cause:

- Morpheus is asked to re-read too much raw material

Mitigation:

- only send graph diffs, conflict summaries, and scoped evidence
- avoid sending full-source context when a graph slice is enough

### Risk: deterministic tools become too controlling

Cause:

- validation rules are allowed to resolve semantics instead of surfacing them

Mitigation:

- keep deterministic logic to structure and conflict surfacing
- reserve ambiguous merge judgment for Morpheus

### Risk: enrichment starts too early

Cause:

- detail agents operate before structure is stable

Mitigation:

- require canonical merge checkpoint before Wave 3
- explicitly mark fields that are enrichment-only

## Success Criteria

The restructure should be considered successful when:

- first-pass graph build time decreases
- token cost per narrative decreases
- duplicate entity rate decreases
- continuity warnings decrease
- reviewer-detected noise decreases over time
- prompt quality improves through richer, more stable graph context
- Morpheus spends less time extracting and more time arbitrating and correcting

## Immediate Recommended Next Steps

1. Write the compatibility contract for current graph, prompt, and manifest outputs.
2. Create golden fixtures from one or more current projects so output parity can be checked during the migration.
3. Write the candidate operation schema and lifecycle document.
4. Split the current Morpheus responsibilities into Wave 1, Wave 2, Wave 3, and Morpheus governor scopes.
5. Define the conflict taxonomy and reviewer output contract.
6. Define the Morpheus merge decision format.
7. Define the graph slice format that workers and reviewers consume.
8. Pilot the model on one short project before changing the whole pipeline.

## Final Position

The graph-first direction should remain the foundation.

The current monolithic Morpheus extraction model should not remain the long-term operating shape.

The correct restructure is not a fully deterministic merge engine. It is a reviewer-led swarm architecture in which:

- deterministic systems provide structure and safety
- swarm waves provide speed and scoped extraction
- Morpheus provides semantic arbitration and continuity judgment
- enrichment is delayed until the graph is structurally trustworthy

This preserves flexibility without turning semantic interpretation into brittle code.
