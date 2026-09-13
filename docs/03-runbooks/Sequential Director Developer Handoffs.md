---
tags: [type/handoff, project/morpheus-wire, reference-images, implementation]
updated: 2026-09-13
status: implementation-required
---
# Sequential Director Developer Handoffs

## Read first: owner clarification and precedence

The owner confirmed the Q01-Q22 quality gaps, with this reference clarification:
**image references are the previously generated cast plates, location images,
and prop images; existing frames may also be used when helpful.** They are real
image inputs, not state labels, path strings, or a new image-certification stage.

This document controls new implementation of reference inputs. Read it together
with [[Sequential Director Integration Handoff]] and [[2026-09-13 Director
Self-Audit and Release Gaps]]. The other quality, product, and release requirements
remain in force. Old evidence stays historical; it is not erased or upgraded.

### Reference contract for new requests

Use the existing frozen EntityCatalog, its variant-to-asset mappings, and images
actually hydrated for the request. Do not create a second asset catalog.

- Cast plates: select the correct cast -> age -> state appearance for the story
  instant. A composite plate can supply the base and condition overlays that its
  actual selected catalog variant binds. Do not require a new separate image for
  every component, a compulsory image reviewer, or a per-frame approval. Preserve
  the established reference-generation gate and its ready/approved artifact state.
- Locations/sublocations and props: use their actual generated images and exact
  catalog variants when required or useful. Do not attach every asset indiscriminately.
- Existing frames: optional continuity, composition, editing, or temporal-anchor
  ingredients when relevant and runtime-eligible. Do not force a previous-frame
  dependency on the first still or an intentional scene/sequence cut. A video's
  required opening anchor remains a separate provider/clip contract.
- Clip-wide cast: include the appropriate cast plate for every featured character
  intended to appear anywhere in the clip, including later entrants. Voice-only
  speakers require speaker/voice bindings, not an invented visual appearance.
- Do not treat frame ancestry as proof that all its source characters or states
  are pictured. A prior frame must not silently replace required cast plates.
- A reference deck or storyboard is packaging of these images, with exact source
  mappings. It is not a fifth unverified source of story identity. Keep analysis
  boards distinct from provider inputs. Qualify board-conditioning behavior before
  submitting it, and prevent labels/gutters leaking into cinematic output.
- Asset IDs, hashes, ownership, versions, and actual bytes are runtime checks.
  Catalog bindings describe intended reference appearance, not a guarantee of
  perfect generated pixels. Visual quality is evaluated separately, without a
  new mandatory semantic reauthoring or reference-certification loop.

### Code supplied in PR #787

`pipeline/directing/reference_inputs.py` consumes the EXISTING catalog shape:
`entries[].kind`, `variants[].variant_id`, `component_ids`, `availability`, and
`assets[].artifact/role/approval/look_revision`. It labels selected inputs as
cast plates, location images, prop images, or eligible existing frames.

New explicit policy: `CALL.reference_policy = ms.catalog_reference_inputs/v1`.
The existing `validate_selected_bindings` now accepts a separate `catalog_inputs`
argument containing `CatalogReferenceInputs(catalog, attached_artifacts,
frame_artifacts)`. Construct it inside trusted media preparation from the exact
frozen catalog, actual verified image attachments, and eligible existing frames.
Never take it from a model response, arbitrary client JSON, file names, or the
union of an artifact's ancestors. This object is an ephemeral view, not a new
persistent table, provider call, authorization, or visual certificate.

The request must persist explicit `required_state_ids` and
`required_reference_variant_ids`. They are allowed to be empty when the intended
shot genuinely does not need that category. Resolve them from the trusted story
and authorized direction over the complete clip, not just its first frame.
Selected required plates must be in the catalog AND actually attached. A missing
plate is a specific material-preparation requirement, not permission to substitute
another person/age/state. Do not silently trim references to fit a model limit.

The older `ms.state_reference_closure/v1` and its `depicted_states_by_artifact`
argument remain compatibility behavior for any exact saved experimental request.
They are not the requested reference architecture for NEW sequential runs.
No-policy historical requests retain their original path. Persist the new policy
before spending and prevent policy stripping/downgrade at the real run boundary.

The new catalog checks are called by the shared selected-binding validator, but
production image/video callers do not yet supply the new runtime context or
activate the new policy. Do not claim that helper integration is a finished
Studio-to-provider workflow. Full wiring is assigned below.

## Common instructions for every development agent

You are an implementation engineer, not a release approver. Read AGENTS.md,
`docs/README.md`, the latest PR discussions, and Morpheus issue #786. The shared
technical lead owns product direction and exact-revision review. Passing tests
or the absence of a reply does not authorize a release.

Re-fetch the current refs before starting. The reviewed starting point for this
increment was Morpheus #787 at `5fe5d2ae1f0c3812df4ea58fdbfad204a6c00c40`, stacked
on #785 at `aa801f2fe8629fe0175bcede6397af80421b16bc`. StoryAtom #135 was prepared
at `a858b9baf11da2058c42bddf554f98d6e41b1a15`; #134 is separate single-summary
work. Use the current published PR heads, not these values as stale defaults.

Work in an owned branch/worktree. Do not force-push, rewrite or merge into another
agent's branch. The integration owner combines reviewed changes on a separate
branch. Coordinate shared interface changes before parallel implementation.

Preserve the product:
1. StoryAtom authors one complete output per enabled global semantic agent,
   one pass ending at 3.5 for the new Morpheus film profile. No continuation,
   has_more, truncation acceptance, or scene fan-out. Other consumers stay intact.
2. Full upstream semantics, normalized source coordinates and exact reference
   IDs remain traceable and cacheable. Code moves/validates declared structure;
   agents own semantic judgment. Never invent source provenance or repair meaning.
3. The Frame Director owns the complete visual adaptation within the initialization
   frame budget. It plans globally, directs one cinematic still at a time,
   prepares needed materials, inspects actual results, and adapts the remaining
   work. Reference images, rejected takes and finishing are not story-frame slots.
4. The Video Director owns performance, camera, entrances, speech and continuity,
   using the correct opening input plus cast/location/prop/frame ingredients.
5. Cinematic outputs are 16:9. Prefer qualified low-resolution generation plus
   selected-take 1080p finishing where total cost/quality justify it. Do not hardwire
   one low-cost model irrespective of its reference/editing capability.
6. Supabase is durable truth; scratch is disposable. Preserve paid requests,
   raw responses, accepted media and immutable versions. No browser dependency
   between autonomous steps and no duplicate purchase during recovery.
7. Keep Project/World/Frames/Video/Pages and useful progressive content. Do not
   replace the approved experience with extra plan, budget or approval forms.

No new staging deployment is required by this assignment. Offline tests and
disposable isolated services are appropriate. Do not use live credentials in
fixtures. Protected-main merges, migrations, deployments and paid generations
remain separate operations requiring the exact clearance under #786. Read-only
Railway/Supabase diagnosis is allowed; never publish tokens or signed media URLs.

## Agent A: StoryAtom and semantic handoff

**Assignment:** implement the complete semantic boundary consumed by Morpheus.
**Owned paths:** StoryAtom semantic prompts/context/runner/package interfaces and
its tests; Morpheus `pipeline/storyatom/` and associated tests. Coordinate the
consumer handoff data contract with Agent B before changing shared definitions.
Do not edit Director decision/compiler logic or Studio components.

Review StoryAtom #134 and #135 against their current base and each other. Prove
the body-registry fix in the real installed Store/context path, not only the
isolated fixture. Reconcile enabled emit documents, worked examples, generated
mandates and actual readers. Preserve compact symbolic IDs and exact source-grid
lineage. Do not add semantic quotas to satisfy tests.

Implement and publish the explicit semantic-only profile through Wave 3.5,
including correct strict/creative expansion and authored-dialogue behavior.
Derive dispatch from the real vendor roster, not a second drifting scheduler.
Assert one complete response per enabled semantic agent; transport retrieval and
worker resumption must not become hidden additional authorship.

Publish complete immutable semantic results with source/graph/prompt/policy
identity and unresolved requirements. Make completed coherent agent artifacts
available for UI projection without changing still-running siblings' frozen
context. Do not require scene_, beat_, or legacy frame/video packages for the
new handoff. Keep standalone and other output profiles compatible.

Return a new or updated vendor PR and a scoped consumer PR, actual Store/CLI
fixtures, before/after failures, prompt/parser/context round trips, cache-prefix
checks, and cloud-checkpoint/cold-restore proof. Clearly label any unexecuted
provider or hosted proof. Cover Q05, Q11 and the semantic portions of Q18/Q19/Q21.

## Agent B: Directors, real reference inputs, execution and finishing

**Assignment:** implement the rolling production engine, not merely its prompts.
**Owned paths:** `pipeline/directing/`, `pipeline/production/`, production API
write paths, worker execution, related tests, and coordinated database migrations.
Agent D controls final integration and CI. Agent C owns Studio and read projection.

Start with Q04: a new immutable prompt/schema release must allow the Frame
Director's exact renderer_prompt and submit it without creative rewriting.
The current v2 rejection/compiler path conflicts with this. Preserve historical
requests and do not enable the new version until all readers agree.

Replace new-profile scene/CoveragePlan/look prerequisites with the complete
semantic handoff, the existing reference catalog, and a durable production cursor.
Maintain a revisable whole-story treatment, remaining frame allowance and explicit
coverage. Never manufacture scenes or freeze all future renderer prompts.

Wire the catalog reference contract above into BOTH actual image/video paths.
Use the existing cast, location and prop images; include optional eligible prior
frames. Keep the exact cast-age-state resolver separate from image storage. Test
composite plates, condition overlays, flashback ages, state triggers, late entrants,
voice-only speakers, repeated subjects, missing plates and state mismatch. A prior
frame cannot satisfy absent cast plates just because it has their ancestry.

Construct CatalogReferenceInputs only after cloud ownership/revision and byte
verification. Required reference IDs must be bound to the saved run and actual
intended visibility; a model cannot omit a required person by deleting the policy
or roster. Map semantic roles to real provider slots and assert the emitted
request includes the selected bytes/URLs in the intended order. The helper does
not authorize network fetching, money, or missing-asset substitution.

Implement actual material retrieval/inspection/derivation and provider choice,
with current primary-doc capability checks and installed account evidence.
Support appropriate generate/edit/reuse routes, explicit preserve/change prompts,
combined opening plus references where qualified, and separately qualified boards.
Keep source/props semantics under StoryAtom ownership while allowing visual realization.

Add atomic frame-position and money admission using the existing run locks,
fences and accounting. Prove concurrent last-slot, retake replacement, exact
reacceptance, Stop, late results and unknown-provider reconciliation. Do not
count reference preparation or upscales as cinematic positions. Coverage must be
based on trusted requirements, with dialogue delivery checked separately.

Implement selected-take finishing and assembly as independently resumable work.
Verify actual geometry, crop/pad/alignment policy, audio, timing, FPS, frames,
playability, authenticated access, and total cost. A finishing failure must not
repurchase the original clip. Preserve original and finished artifacts.

Return scoped PRs plus full installed-module and real PostgreSQL tests, exact
request capture, interrupted recovery, and evidence that the actual worker uses
the contracts. Cover Q01/Q03-Q08/Q12-Q14/Q16/Q18/Q19 and backend Q17/Q20. Coordinate
immutable publication and error DTOs with Agent C; do not let agents independently
implement incompatible state machines or duplicate SQL migration numbers.

## Agent C: Progressive Studio, read projections and operational visibility

**Assignment:** make the real backend journey visible, usable and diagnosable.
**Owned paths:** Studio components/store/services/tests, read-only workspace and
presentation projections, and coordinated telemetry/read endpoints. Do not edit
money/admission SQL or Director request semantics without Agent B coordination.

Use the current navigation and design. Show source/story information, cast
profiles and their plates, locations, props, frames, clips and finishing results
as coherent artifacts become durable. Distinguish reference assets from final
cinematic outputs; do not present every reference upload as another story frame.

Implement one durable snapshot/delta revision rule at the central hydration
boundary. Reject older same-project data, preserve current selection and scroll,
treat omitted fields as unchanged rather than deleted, and handle reconnect,
project switching, two tabs/clients and missed events. Match visible recovery
actions to real server capability. UI reads must not initiate paid work.

Prove mobile, keyboard/focus, reduced motion, useful errors, accurate waiting/
working/blocked/canceled/finishing/complete states, and authenticated large export.
Port useful #762 fixes after inspecting current overlap and maintaining lineage.

Use the existing run/attempt/artifact/event records for diagnostics. Coordinate
publication revision/outbox with B rather than introducing another status store.
Expose sanitized IDs linking agent/wave, prompts, context/cache metrics, frame
position, plate variant and artifact, provider request, usage and finishing.
Never log image base64, private source text, tokens or expiring signed URLs.
The existing SQL snapshot is a diagnostic read, not an alerting implementation.

Return UI/read-model PRs, component tests, real integration and Playwright cases,
revision-12-before-11 and two-client proof, and screenshots from the actual test
journey. Cover Q02/Q09-related reporting/Q14/Q15/Q17/Q20 and UI portions of Q21.

## Agent D: Integration, independent validation and release evidence

**Assignment:** coordinate the development agents, integrate their actual code,
and independently attempt to break the intended customer journey.
**Owned paths:** integration branch, CI/test harnesses, cross-system tests,
release/evidence documents. Implement production logic only under explicit file
ownership to avoid concurrent edits. Do not merely merge branches and report success.

Re-fetch heads and inspect diffs, not just PR descriptions. Keep #785 recovery
fixes, count #783 once, independently review StoryAtom #134/#135, port useful #760
reasoning without restoring its obsolete assumptions, and compare #692/#708
migrations to installed history before applying anything. Keep one explicit
vendor pin and prompt/schema/executor/migration manifest for the candidate.

Before parallel code starts, freeze A/B semantic handoff and B/C publication/error
interfaces in an owned integration note. Decide unique migration ownership and
merge order. Combine branches only on your non-production integration branch,
then rerun tests at the resulting commit. Moving a base invalidates old evidence.

Run the actual supported versions: Python 3.12; frontend Node 22; SQL Node 24
where specified by the checked workflow. Use locked dependencies and actual
FFmpeg. Run baseline and candidate independently. The attached selected-module
97-test result is not a full-repository pass. The stacked PR's CI target is
currently filtered out; provide an eligible safe test route without broadening
secret exposure or bypassing protections. The dependency audit is nonblocking;
review its actual findings and justify any exceptions explicitly.

Independently test catalog/source-ancestry confusion, unselected assets, altered
hashes, wrong age/state, late entrants, voice-only speech, no required previous
frame, stopping on a final frame slot, duplicate/deferred provider results,
contract downgrade, stale UI updates and cross-tenant reads. Test real image
inputs and actual submitted prompts, not only mocked validators. Evaluate output
pixels/audio against a documented strict/creative long-form rubric.

After offline acceptance, propose the smallest finite live canary and its spending
ceiling for director approval. Verify cold cloud restoration, reference reuse,
no duplicate debit, final playback/listening/download and exact release identities.
Do not apply migrations, merge main or deploy merely to obtain a test result.
No numeric capacity, quality threshold or release date is invented: document the
launch contract and report unresolved decisions clearly.

Return READY_FOR_DIRECTOR_REVIEW only when meaningful review evidence exists;
otherwise return BLOCKED with completed work and specific blockers. Neither
status authorizes a release. Include exact consumer/vendor head/base SHAs,
PR disposition, changed files/contracts, environment and test commands, raw logs,
pass/fail/skip counts, before/after regressions, requirement matrix, missing proof,
risks and ordered rollback. Classify failures as introduced, baseline, environment
blocked or unexecuted. Cover every Q01-Q22 item with an owner and evidence.

## Quality register ownership: no omissions

| Quality items | Primary owner | Independent acceptance |
| --- | --- | --- |
| Q01 reference ancestry versus catalog binding | B | D: real plate/attachment request evidence |
| Q02 stable context and actual cache usage | A/B; C for mutable progress projection | D: exact request and usage comparison |
| Q03 appearance overlap and temporal resolution | B | D: flashback, trigger and overlap cases |
| Q04 exact authored renderer prompts | B | D: end-to-end prompt equality |
| Q05 scene-independent bootstrap | A/B | D: actual Studio-to-worker handoff |
| Q06 atomic frame budget and coverage | B | D: real database concurrency and story proof |
| Q07 tools, material preparation and model choice | B | D: real eligible adapters and cost evidence |
| Q08 video anchors and clip-wide cast | B | D: late entrant plus correct speech |
| Q09 CI trigger mismatch; Q10 dependency audit | D | Technical lead reviews final evidence |
| Q11 prompt/emit/documentation drift | A/B | D: actual package/parser examples |
| Q12 narrative/visual quality; Q13 audio/time | B | D: independent media inspection/listening |
| Q14 finishing and delivery | B/C | D: large final export and failed-upscale recovery |
| Q15 progressive UI and accessibility | C | D: browser, mobile and two-client proof |
| Q16 editing and invalidation | A/B/C by interface | D: active-run edit and stale result scenarios |
| Q17 security, uploads and tenant isolation | B/C | D: two-account and malicious-input cases |
| Q18 capacity/concurrency/total cost | A/B | D: measured supported envelope |
| Q19 durable recovery and data lifecycle | A/B | D: cloud restore, retention and rollback |
| Q20 observability, alerts and operators | B/C | D: locate one failure via connected tools |
| Q21 scope and launch criteria | D coordinates; A/B/C verify | Owner/lead resolves explicit launch scope |
| Q22 independent validation and provenance | D | Technical lead reviews exact final candidate |

All previously recognized gaps remain open until their actual acceptance passes.
Do not downgrade them to a generic checklist or declare a capability implemented
because its prompt, helper, mock, or documentation exists.
