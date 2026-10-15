# Director input and assembly contract — ms.directors/1.0.0

This release decides the actual frame and video director prompts. These are integration artifacts for Morpheus, not evidence that either repository already runs them. The authored prompt wording is normative for the first implementation; model quality still requires the evaluation gate below. Other Story Atom prompt migrations remain assigned to their existing work packages.

## Install and assemble exactly once

Install the two directories under `agent_prompts/agents/` without renaming them to Story Atom's `frame_agent`. Use envelope roles `image_director` and `video_director`; adapters may translate the transport while preserving these logical owners.

Assemble trusted instruction content in this order:

1. [SHARED-CONTRACT.md](SHARED-CONTRACT.md).
2. The selected agent's `1_role.md`.
3. Its `3_thinking.md` in full.
4. Its generated `2_emit.md` in full, including its single valid reference example.
5. The current task payload, with the section names below, as clearly bounded task data and actual multimodal attachments.

`3_thinking.md` is ordinary instruction text that guides internal deliberation. Do not map it to a request to return a reasoning transcript. Configure structured output with the matching AgentEnvelope schema when the chosen model supports it; always validate after generation. Do not add another master prompt, hidden style suffix, separate self-critique call or duplicate prose from the architecture documents. One director call produces one decision. The existing observer remains the evidence/quality stage after generation.

The previous handoff's alternative assembly orders are superseded by this release for these two roles. Keep the full substantive prompt leaves. Context selection may remove duplicate or optional task data; it may not quietly replace the authored decision guidance with a short summary.

## Exact task sections

The outer transport can be JSON or labeled multimodal message parts. These section names and meanings are fixed; each source record retains its canonical schema instead of being reauthored into a second story model.

| Section | Required content and meaning |
|---|---|
| `CALL` | `prompt_release`, `agent_role`, scheduler-allocated `decision_id`, a pool of unique `reference_binding_ids`, `context_manifest`, `execution_mode` (`production` or isolated `evaluation`) and any structured prior validation error. The model copies IDs rather than inventing persistent identities. |
| `PROJECT` | Project ID, adaptation authorization, dramatic/visual brief, whole-project synopsis, viewer/reveal policy, and complete project index with exact tag/type/summary/retrieval mappings. Full context means globally discoverable and locally complete, not every full-size image sent every turn. |
| `TARGET_FRAME` | For the frame director: exact `FrameIntent`, its runtime-computed `intent_sha256`, and `pinned_references` (full ReferenceBinding array when `reference_selection` is locked; otherwise null). The pinned set is resolved from the approved source/user selection, not invented by the runtime. For video: absent. |
| `TARGET_CLIP` | For the video director: exact `ClipIntent` defined below. For frames: absent. |
| `STORY_SLICE` | Complete scoped Story Atom graph for this revision (authored sources, edges, chronology, utterances) plus a nested `cached_story_context` / `target_slice`. The provider transport caches the graph by `graph_sha256` / story revision. The live call receives only `TARGET_SLICE`: assigned `chr_` ids, scene/beat, and focus handles. The slice is an attention mechanism, not a second copy of the graph. |
| `CATALOG` | Complete entity/variant discovery index and searchable tagged roll-call PDF; loaded canonical profiles and exact approved eligible asset bindings for this slice. All identity types remain distinguishable. PDF labels cross-reference JSON IDs and do not replace the machine index. |
| `LOOK` | Exact resolved `LookSnapshot`, its approved source bible and field origins, plus any approved look-reference bindings. No director-authored replacement grade is implied. |
| `CONTINUITY` | Scene anchor, previous accepted frame/clip and paired observations when present, accepted-board state, known review decisions and exact IDs of authorized continuity decisions. No predecessor is represented explicitly. An unresolved blocking predecessor discrepancy prevents readiness. |
| `MEDIA` | Actual attachments plus an artifact manifest: exact ID, type, source-frame/clip mapping, available representation (`full_media`, `samples`, `text_only` or `unavailable`), sample timestamps where relevant, clean/annotated status and allowed reference roles. Availability is recorded by the runtime; the model reports only what it actually used/inspected. |
| `BOARDS` | Current scene analysis board with cell→frame→artifact→checkpoint mapping; optional clean provider boards with exact ordered-cell mappings and route eligibility. At scene start this is an explicitly empty board. Tagged analysis media is not silently substituted for clean provider inputs. |
| `EXECUTION` | Unique operation options, each with a `ProviderCapability`, allowed input-role/asset mapping, route-specific settings already selected by the runtime, and a budget-service assessment (`allowed`, `needs_context`, `blocked`) with an assessment ID, reason and exact current limits. Also identify the observer capability needed for dependent continuation. |
| `USER_NOTES` | Current creative instructions and their provenance. The caller resolves an authorized change into revised canon/intent/look/limits before asking for a ready direction when it conflicts with a lock. Free text is not an authorization token or a substitute for a new budget assessment. |

These sections are views over the same pinned source objects. Do not maintain independent copies with contradictory values. When exact-ID retrieval is available, the runtime adds fetched objects to the manifest and reinvokes or resumes within the agent budget. If required closure is incomplete, no provider-ready result can proceed.

## Routing and identifiers

The output contracts currently select an `operation`, not a model/route ID. Therefore `EXECUTION` must present **at most one eligible route per operation** in a director call. Each route's capability record uses the supplied capability snapshot revision. The context's `capability_id` resolves the exact option bundle. The runtime resolves the chosen operation to that unique record and writes the full model/route/parameter provenance into RenderRecipe. Multiple routes with the same operation are an invalid ambiguous input, not permission for the agent to hide a route choice in prose. A future multi-provider choice requires a versioned typed selector.

`decision_id` is allocated by the scheduler for this attempt. `reference_binding_ids` is a supplied pool; use its values in chosen reference order without duplicates. The binding-ID pool must include any locked baseline bindings; the model copies those full bindings verbatim. Existing entity, variant, frame, clip, observation and artifact IDs are copied exactly. A generated board or extracted endpoint needs an existing artifact receipt before it can be referenced. Hashes are supplied/computed by code, never by the language model.

A `ready` envelope means the decision is complete under this snapshot. It is not permission to pay, accept the media, or bypass a changed reservation. The runtime rechecks revisions, references, authority, quote validity and funds immediately before execution. Production options require verified enabled capabilities. Synthetic/evaluation-only fixtures cannot authorize real provider calls.

## ClipIntent: the missing video input is now defined

`ClipIntent` is owned by the evolved Story Atom clip planning/performance boundary. WP01 publishes its contract; WP06 integrates its producer and consumer. It is an input to the Morpheus video director, not a new parallel story-authoring agent. It contains:

- Target and chronology: `schema_version`, `clip_id`, `scene_id`, `chr_ids`, `lane_id`, `narrative_purpose`, `look_snapshot_id`.
- Hard requirements: `required_start_facts`, ordered `required_progression`, `required_end_facts`, `constraints`, `locks`, `required_variant_ids`, `eligible_variant_ids`, `offscreen_entity_ids`.
- Selected-image rules: `selection_mode` (`exact` or `subset_allowed`), `required_frame_ids`, optional `opening_frame_id` represented by null when unspecified. Candidate order comes from `base_design.selected_frame_ids`; the director preserves that order. The opening frame, when specified, must be in the selected set.
- `base_design`: the authored operation, frame selection, references, duration, start/end description, camera motion, performance, dialogue timing and transition. It supplies the exact value of each non-editable output field.
- `allowed_changes`: an explicit subset of `operation`, `selected_frame_ids`, `references`, `target_duration_ms`, `start_condition`, `end_condition`, `camera_motion`, `performance`, `transition`. Required facts and locks still apply. `dialogue_timing` always comes verbatim from the authored baseline; a timing change goes to its owner for a new intent.
- `delivery_plan_id` and optional `audio_plan_id`: canonical finishing/timing records joined by the compiler. No new free-form audio field is invented in VideoDirection.

The JSON schema is in [the shared contracts file](../contracts/handoff-v1.schema.json), with a [valid input fixture](../fixtures/valid-clip-intent.json). An exact selection is preserved even if selection editing is listed. A permitted subset must contain every required frame, use only listed candidates and keep their original order. This release does not permit appending an unselected future frame or secretly reordering the board.

`required_variant_ids` can be empty. `opening_frame_id` can be null for a route that does not require first-frame conditioning; for image-to-video, select and bind an actual accepted opening image from the available selection. An ending frame, cast, props, a predecessor and dialogue are not universal requirements. An initial image-to-video clip with one opening frame and empty dialogue is a first-class case.

`preserve` and `change` are director-authored continuity instructions constrained by the intent and actual evidence. They may explain an authorized progression or permitted design change; they may not introduce another editable channel for locked base fields, identities, event order, timing or look. `previous_clip_artifact_id` and `previous_observation_id` come from CONTINUITY rather than from a guessed narrative predecessor.

## Frame permissions and sensible creative defaults

For newly authored flexible frame intents, the planner should normally permit shot size, angle, lens intent, camera height, composition, focus, performance and reference selection. Permit camera-axis or motion-phase changes only when the authored checkpoint and geography admit them. Existing explicit user composition locks still win. This is a planner policy; the runtime director never fills in a missing permission on its own.

For newly authored flexible clip intents, normally permit operation, references, camera motion and performance interpretation. Permit duration and frame-subset changes when the timing/selection plan allows them. Keep required events, start/end facts, dialogue timing and palette/identity constraints authoritative. Users can choose tighter locks without requiring a different agent prompt.

## Compiler mapping: keep expressive instructions intact

| Director content | Provider/production use |
|---|---|
| Frame shot fields; video start/end, performance and camera fields | Render as coherent instructions with field provenance. Preserve substantive wording; do not reduce authored performance to tags. |
| Exact entity/variant/reference IDs and role bindings | Resolve approved descriptions and ordered media inputs deterministically. Tags remain traceable; do not ask the model to guess an ID's meaning. |
| `look_snapshot_id` | Join approved medium, lighting, palette, grade, motion grammar and relevant prohibitions. Preserve local color vs lighting vs grading distinctions. |
| `dialogue_timing` and approved audio/delivery plans | Resolve exact words, timings, sound intent and downstream generation/finishing behavior. Never retime semantically by code. |
| `preserve` / `change` | Serialize relevant concrete invariants and authorized changes; resolve conflicts as errors rather than silently choosing a winner. |
| `decision_summary`, errors and internal deliberation | Review/provenance only. Do not append rationales or reasoning to the provider prompt. |

The compiler must report a required authored field it cannot express. The director then chooses a feasible permitted route or requests a replan. Provider-specific length limits are not permission to truncate away required story/performance/look instructions.
