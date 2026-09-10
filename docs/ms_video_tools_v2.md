# Video tool selection and typed intent preparation

The shared SDK registers the exact supplied `ms.video-tools/2.0.0` wrapper in
`storyatom/contracts/video-tool-decision.schema.json`. Its inner VideoDirection,
ReferenceBinding and other shared definitions remain byte-equivalent JSON values
to `handoff-v1.schema.json`; loading the wrapper checks that equivalence.

The JSON subprocess supports these additional operations:

- `propose_dialogue_extent_repairs`: read-only exact-coordinate proposals for
  existing uniquely matched dialogue. See [source repair](source_extent_repair.md)
  for complete input, evidence and the separate fenced owner-apply workflow.

- `validate` with type `VideoToolDecision`: exact outer/inner shape and existing
  semantic checks.
- `video_direction`: validate the complete wrapper against `context` containing
  `intent`, `context`, `decision_id`, `binding_ids`, `operation_options`, `media`,
  `boards`, `continuity` and optional `pinned_references`. Route/profile pairs are
  unique; several offered providers may share an operation. Returned selection
  must stay with the direction in the immutable prepared request.
- `director_context`: pass `projected_graph`, `target_id`, optional `scope` and
  `max_objects`. The existing package compiler and scoped graph projection
  produce exact source records, catalog and many-to-many coverage edges. The
  output explicitly distinguishes complete source closure from director readiness.
- `prepare_intent_authoring`: pass the argument object under `context` with
  `source_context`, `contract_type` (`FrameIntent` or `ClipIntent`), `request_id`,
  `assignment`, `context_manifest`, `look_snapshot`, `catalog` and `budget_plan`.
  It returns the named Story Atom owner, trusted instruction, exact dynamic
  output schema, full untrusted task data and immutable request hash.
- `accept_intent_authoring`: pass `prepared` and exact `raw_response` text. The
  receipt retains text/hash even when JSON is malformed, contains duplicate
  fields, changes assigned facts, or fails its schema. Only status `accepted`
  supplies an intent and its digest. This accepts an authored intent, not media.
- `production_source`: pass `context={source_files,source_grid}`. Every source
  file carries its original name, complete extracted text and UTF-8 text hash.
  The actual text must reproduce the exact intake grid. The resulting immutable
  `ms.production_source/v1` wrapper contains text, grid, text hash and file byte
  spans. Its cloud ArtifactRef hash covers the wrapper bytes; `source_sha256`
  separately covers the text. No coordinate grid is guessed from partial prose.
- `production_target_context`: pass `context={projected_graph,source_text,
  source_grid,runtime_context,intent}`. Returns `context_manifest`, `story_slice`,
  `cached_story_context` and `target_slice`. The cached body is the complete
  scoped graph at this story revision (`graph_sha256`). `target_slice` is the
  assigned `chr_` attention handle, not a second graph copy. Scope is the
  canonical medium; a scene alias resolves only when it names one unambiguous
  authored medium. Full scoped chronology, source extent bounds, verbatim
  extracted dialogue and speech-parent provenance are checked before directing.
- `prepare_production_authoring`: pass `context={projected_graph,source_text,
  runtime_context}` with phase `coverage` or `clips`. It returns a named owner,
  full source data, exact response schema and immutable request hash. Coverage
  considers every scoped chronology moment independently of legacy frame roots;
  numerical scene allocations and explicit editing policies are pinned.
- `accept_production_authoring`: pass `prepared,raw_response`. A ready coverage
  plan must account for every chronology moment, preserve all delivered speech,
  use exactly its authorized frame allocation, resolve variants/source IDs/locks,
  and keep account/frame many-to-many mappings consistent. Audio-only, implied or
  omitted moments require explicit prior authority. Every raw response survives
  rejection. Clip partition and timing are copied from actual W10 planner/acting
  records bound to the complete ordered accepted FrameIntents. Stale frame IDs,
  missing clocks or unsupported extension timing require owner input/replanning.
- `production_catalog_sources`: pass the same full source context arguments.
  Returns the complete canonical cast, age, state, extra, crowd, prop, mode,
  location, sublocation and species census and exact links. This is a source
  projection, not fabricated catalog variants or reference approval.
- `prepare_visual_development` and `accept_visual_development`: prepare with
  full source context plus assigned request/bible/context IDs and numerical
  BudgetPlan; accept exact response text. Only a DRAFT VisualBible is accepted.
  Its source-owner context has no invented approved-look, catalog or board claim.
  The model cannot approve its own bible or claim unsupplied visual evidence.
- `resolve_look`: pass `context={bible,scene_id,snapshot_id,...}` to the existing
  approved-only inheritance resolver. Human approval remains the cloud API's
  responsibility, separate from accepting a structurally valid owner draft.
- `prepare_clip_authoring` and `accept_clip_authoring`: separate metered
  `clip_planning` and `clip_performance` source owners. Planning returns
  `storyatom.clip_plan/v1` with assigned IDs, exact coverage hash/revision,
  complete ordered accepted-frame partition, complete utterance ownership and
  authored clocks. Existing W10 clocks remain pinned by their exact clock and
  utterance identities even when their historical frame handles are obsolete;
  planning may bind current accepted frames without retiming that clock. New
  previously untimed speech receives timing from the performance author inside
  the accepted planner clock. No compiler derives timing from word count. Every
  interval must fit the numerical budget and an eligible supplied renderer.
  Performance emits full canonical ClipIntents while preserving that accepted
  plan, existing timing, required visual variants, actual references and finite
  director authority. `clip_plan_schema` exposes the exact new outer schema.

Owner requests require existing runtime-assigned identities, complete chronology,
resolved look/catalog/budget revisions and explicit editing permissions. They do
not mint missing accepted-artifact IDs or derive authored dialogue timing. Clip
requests require the complete existing base design, including accepted references
and timing; the author can supply missing semantic intent but cannot change that
pinned baseline. Source projection gaps name the responsible owner instead of
silently selecting the legacy package route.

Video direction validation checks selected accepted clean frames, actual full
media for provider references, reference role and variant ownership, exact
predecessor/observation identity, operation/duration limits, and provider-guidance
board source hashes, branch/revision, annotations, chronology and cell order.
Analysis boards cannot be provider inputs; storyboard inputs cannot masquerade
as first-frame conditioning. Native API mutual exclusions and complete parameter
constraints remain the selected Morpheus profile compiler's responsibility.

Frame prompt leaves now preserve explicit authored coverage slots and their
many-to-many chronology/event mappings. Legacy calls without an explicit slot
plan retain their existing allocation. This does not install a new coverage
planner or change wave scheduling.

The SDK and source exporter perform no provider call and write no durable state.
The coordinated Morpheus draft implements a claimed worker caller and paid owner
bridge which use the existing ProductionBudget, usage job, current fence and
early provider receipt. Inputs, exact paid responses, owner receipts and accepted
typed outputs are cloud artifacts. A purchased owner response is recovered before
re-reading source or mutable frame acceptance. This code still needs a published
vendor pin and real cloud/UI integration verification; unit tests do not prove
generated-video quality or installed production behavior.

The coordinated Morpheus caller checkpoints `clip_plan` to Storage and the
fenced production run before invoking the separate performance owner. Visual
development receives actual pending cloud reference bytes with exact canonical
subject/state mappings; those inputs do not become approved references until
human review. A rejected visual draft becomes a distinct bounded semantic-replan
attempt carrying the exact rejected draft and owner reason.

Existing authored clocks cannot be silently dropped or changed. Infeasible
regrouping, out-of-budget duration or legacy extension timing still requires an
explicit source-owner replan. Text-only source import is implemented;
document/image source intake needs an explicit complete source-owner export.
Natural-language story fidelity remains an owner-review concern, not a structural
validator claim.

Focused checks now include `test_ms_production_authoring`,
`test_ms_visual_authoring` and `test_ms_clip_authoring` alongside intent, source
context, wrapper and base handoff tests. Real CLI tests exercise the JSON
request/response wrapper. Morpheus bridge tests use an explicitly synthetic SDK
boundary; published-pin integration is a separate required check.

The four `test_ms_working_closure.py` tests also pass. The broader existing
`test_frame_presence.py` suite runs 35 tests with four failures and one error.
Running that suite with the three original HEAD frame prompt leaves substituted
in memory produces the same five failing test IDs; those pre-existing prompt
expectation failures are not a green integration baseline.

An expanded 194-test source/package/scope run produced 190 passes and four
pre-existing failures: the scope harness omits branching waves 3.4/9/10, and three
legacy package tests expect parent `dlg_` delivery where current code delivers
`spk_`/`dlgx_`. The same four failures reproduce with the original HEAD frame
prompt leaves substituted in memory. These are recorded separately from passing
new contract/producer checks.

The catalog review now covers the actual `cul_`, `vis_`, `aes_`, `syn_`, and
`exp_` namespaces, preserves `state_trigger_` as transition context, and retains
top-level authored ownership edges. Provenance tags such as `cast_agent` never
become cast references; actual lane and story references still require closure.
Conflicting component owners and an orphaned sublocation block preparation.
The affected contract/source/package suite passes 180 tests and 25 subtests.

A read-only check of the current Brass Key cloud checkpoint reproduced its
original text and 22 intake rows exactly. Its catalog projects 11 entries and
20 canonical components, including the clerk, crowd and held key. Full source
preparation correctly stops at `dlg_0001` extent `[413, 413]`; `dlg_0002` also
cites `[415, 416]`, beyond the 22-row source. The original story graph was not
edited. This is a source-owner repair prerequisite, not generated-media evidence.

The complete repository suite was rerun on 2026-09-05: 1,687 passed, 198 failed,
5 skipped, and 3,673 subtests passed. Normalizing the reported failures to test
identities gives exactly the same 107 identities as the pre-change baseline,
with none introduced or resolved. Full-suite artifacts and the comparison are
recorded under the central Story Atom logs as
`20260905-ms-continuation-storyatom.{log,xml}` and
`20260905-ms-continuation-storyatom-comparison.json`. This baseline comparison
does not turn the existing failures into a green full-suite result.
