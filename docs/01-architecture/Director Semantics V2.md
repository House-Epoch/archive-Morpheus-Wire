---
tags: [type/architecture, area/production]
updated: 2026-09-12
---
# Director Semantics V2

Status: consumer implementation in progress, not deployed or production-proven.

> [!warning] Runtime authority update
> The implementation now uses Morpheus-owned durable selected moments and
> per-clip selected-moment decisions; this note's accepted-slot/observer
> authority above describes the earlier consumer design. See
> [[MS Frame Director Runtime]]. Postpaid calls use a start-minimum doorway,
> settle actual completed usage, and check the remaining wallet before each
> following paid operation. They do not reserve the maximum tariff.
> Model choice belongs to the Video Director, which should infer suitability
> from project settings and selected visual context. It should prefer Seedance
> for suitable animation/3D or shots without live-action people, and xAI when
> live-action people are present or Seedance is otherwise unsuitable. No
> runtime people-detection rule is added.

## Published contract

Story Atom #125 merged as `cb2d530a925207399036ee53aa3b7d855b1a05ae`.
The vendor pin and gitlink agree at consumer commit `334dc7e7`.
The existing subprocess/default schemas remain legacy. Explicit new types use
`storyatom.director_semantics/v2`, schema version `2.0.0`, video wrapper
`ms.video-tools/3.0.0`, clip plan `storyatom.clip_plan/v2`, and lane
`morpheus.clip_lane/v2`. Existing persisted objects are never rewritten.

Story Atom owns chronology, dialogue, actions, temporal locks, fixed duration,
and the legal delegated envelope. Directors choose one next visual unit;
Video Director selects a semantic target only when delegated. The compiler
selects an executable provider duration. Observers own generated-media facts;
acceptance alone promotes those facts into predecessor state. Financial and
recovery services retain all paid authorization and settlement authority.

## Consumer integration points (static trace)

- `pipeline/production/runs.py`: content-addressed creation context and retry
  identity; version selection must be explicit and match any existing run.
- `pipeline/directing/intent_authoring.py`: frozen owner requests, coverage
  composition, clip planning/performance and accepted intent attachment.
- `pipeline/directing/runtime.py`: sequential target preparation, accepted
  predecessor lookup, durable repair replay, capability checks before reserve.
- `pipeline/directing/prompts.py`: frozen prompt release selection and exact
  task/instruction hashes. Current release `ms.director-semantics/2.0.4`
  states the complete VideoToolDecisionV2 Emit shape, chronology minimum and
  transition enum. Historical 2.0.2 and 2.0.3 instruction leaves remain
  unchanged for paid replay.
- `media.py`, `video_media.py`, `decision.py`: exact Storage hydration, subprocess
  contract checks, image/sample transport and immutable input restoration.
- `image_compile.py`, `video_compile.py`, `video_routes.py`: semantic prompt
  representation, selected reference semantics, provider duration, request digest.
- `duration.py`: filters actual installed whole-second executable profile values
  against all timing bounds; nearest legal candidate, shorter on ties. No new
  capability registry. Range intersection alone never proves executable timing.
- `observer.py`, `observed_state.py`: versioned Morpheus observation extension,
  evidence citations, uncertainty and explicit negative assumptions.
- `rolling_frame_board.py`, `production/visual_board.py`: existing accepted
  history/provenance framework; v2 derives an ordered Chronicle board and
  observation document from accepted records, retaining original cloud lineage.
- `production/board.py`, `clips.py`, `frame_metadata.py`: typed intent and
  accepted-media identity checks, predecessor ordering and settled evidence.
- `paid.py`, `storyatom/contracts.py`, runtime `_pending`: preserve upstream
  code/pointer separately from runtime classification and retain artifact links.

## Reference identity proof

The original `test_v2_frame_cloud_restore_and_semantic_provider_compilation`
failure was an incorrect fixture reconstruction: two references reused one binding
ID. Story Atom's `BINDING_ID` check correctly rejected it and remains unchanged.

Inspection also exposed a consumer authority gap: the runtime supplied an ID
pool and eligible artifacts without pinning each ID to one artifact. V2 now
creates `CALL.reference_candidates` in `runtime._prepare_target` using
`reference_bindings.scheduler_bindings` after existing selection merging.
Each identity pins an artifact, its allowed roles, and its source identities.
Analysis boards and rejected images cannot become provider reference candidates.

`media.py` and `video_media.py` check candidates against exact hydrated inputs.
The saved task retains this mapping. Cold restore rehydrates the same immutable
input. `decision.py` first calls the unchanged vendor direction validator, then
rejects binding-to-artifact/role/source substitutions. The compilers receive only
the selected authorized bindings. V2 semantic metadata decorates these identities;
it never replaces them. Legacy interpretation remains unchanged.

The cold-restore regression persists both input and output through CloudArtifacts,
constructs a fresh client, and verifies identity and semantic fields in the final
provider payload. It rejects invented IDs, substitution of another eligible
artifact, expanded `allow_change`, removed preserve/exclusion requirements, and
dropped mandatory negatives. V2 also rejects the legacy `renderer_prompt`
extension so it cannot override structured semantic compilation.

## Persistence compatibility

New selection is copied from frozen authority, never inferred from the installed
vendor. Existing creation retries cannot change contract version. Saved inputs,
accepted intents and compiled request digests retain their original semantics.
No database/run backfill or in-place object migration is part of this change.
Before deploying the consumer, apply the additive projection migration
`20260912054628_director_diagnostic_causes.sql` after the existing build-provenance
migration. It replaces only the current diagnostic function, preserving owner
scoping, service-role grants and the existing financial/recovery read boundary.
It adds structured causes and derived execution_state to the diagnostic snapshot;
it never changes run lifecycle or grants recovery authority.

Compiled video v5 adds `duration_execution` with the accepted intent hash,
Story Atom envelope, semantic target/rationale, supported values, actual provider
duration and normalization decision. Replay independently rechecks the decision
against the installed frozen profile; acceptance also checks the exact intent.
Legacy compiled formats retain their interpretation.

`morpheus.observed_visual_state/v1` extends the Morpheus observer output. A strict
projection of the original observation is passed to Story Atom. Structured state
never writes narrative facts. Claims retain evidence IDs and observed/uncertain
classification; unknown cannot be promoted to observed. Legacy observer output
cannot acquire this extension.

## Repair and diagnostic boundaries

Malformed retained Director output is `contract_repair`; a failed provider receipt
or transport failure is `provider_execution_repair`; a machine-observed visual
failure requiring a different strategy is `semantic_replan`; known unavailable
capability is `capability_block`. Normal provider waiting is not classified as a
failure. These labels do not authorize replacement, reservation, or semantic
changes. Existing recovery and financial purposes remain authoritative.

Tests now carry a structured Story Atom rejection through paid settlement,
cold replay, runtime result and durable pending diagnostic. Worker logs retain
known machine codes through their closed vocabulary and never emit vendor prose.
The SQL diagnostic projection prefers the specific reason_code, retains the
source code/pointer, runtime classification, user-input flag and artifact link,
and clears stale causes when the job runs again. SQL tests compare authoritative
run/job/attempt/budget rows before and after refresh to prove it is a read model.

## Evidence

### PROVEN BY CONTRACT TEST

The complete Story Atom MS suite was rerun after consumer integration:
**159 tests and 90 subtests passed** (including the v2 direction suite). These cover version
selection/recovery, fixed and delegated timing, dialogue floors, rationale,
locks, reference preservation, negative constraints and strategy compatibility.
There is no hosted upstream workflow; the admin merge used existing explicit
owner authorization, not a bypass of failed checks.

### PROVEN BY MORPHEUS TEST

The six requested consumer suites passed together: **68 tests**
(`director_semantics_consumer`, `director_media`, `video_media`,
`rolling_frame_board`, `observed_state`, `duration_normalization`). They exercise
actual pinned Story Atom subprocess validation, actual image bytes, and
CloudArtifacts persistence/rehydration against test storage doubles. They are
not a live Supabase or provider proof.

Coverage includes discrete duration failure before paid execution, semantic and
provider duration retained separately, frame/video reference constraints reaching
provider payloads, immutable binding identity, accepted-history ordering, rejection
of unaccepted predecessors, uncertainty preservation, and legacy restore.
Additional consumer/runtime checks passed: **39 tests**, including strict rejection
of the legacy prompt override and v2 semantic repair classification. Architecture
boundary, production-run, paid reasoning, replacement, worker, observer and video
route regressions passed together: **136 tests**. Counts overlap and must not be
summed. A final video-media/consumer batch passed **19 tests**, including
accepted ending-state cold restore and rejection of invented certainty.
Authoring/coverage/acceptance/output regressions: **91 passed**. Taxonomy and
paid/worker cause and architecture checks: **92 passed**, including the final
closed-log-vocabulary guard. Full production SQL suite: **508 passed**, including **21 execution
trace tests**. Full hosted CI is still required.

### PROVEN BY STATIC TRACE

Legacy canary run `91eaae1f-da6a-400c-8fed-1be6206111ea` accepted one frame.
The next failure's immutable diagnostic `d9dae5b3-c4e8-5d93-a43a-4217ad37f8c8`
points through rolling board construction to accepted_frame_metadata validating
the Morpheus-extended direction against the strict vendor schema. This is
legacy evidence only. That run has not been upgraded or manually repaired.

### UNPROVEN UNTIL NATIVE LIVE RUN

Consumer v2 has an explicit optional creation API contract field in this branch;
it is not deployed. The default remains legacy. The Chronicle currently uses the
existing rendered board plus structured observations as document context; a PDF
export is not implemented or claimed. Direct video input is not claimed: the
existing supported temporal sample representation remains in use.

Video preparation also compares the supplied structured predecessor state with
the exact accepted observation read from Storage. A context cannot relabel an
unknown key location as observed. Temporal image samples remain explicitly
labelled as samples, with no audio or complete-video claim.

Remaining release proof includes complete sequential clip/predecessor consumer
coverage, detailed diagnostic projection, full relevant CI and the deployment
probe. Fresh v2 native proof must show accepted frame -> next Director consumes it
-> accepted clip -> subsequent continuation. Existing legacy or synthetic results
do not satisfy it. No live run was upgraded or resumed by this change.
