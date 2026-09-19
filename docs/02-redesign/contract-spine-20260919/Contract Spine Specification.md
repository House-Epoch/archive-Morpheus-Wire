---
aliases: [Contract Spine Specification 2026-09-19]
tags: [type/specification, area/contracts, project/morpheus-wire, project/story-atom, status/proposed]
updated: 2026-09-19
---
# Contract Spine Specification

## 0. Status and authority of this document

**Proposed target, not installed behavior and not implementation approval.** Read [[Contract Spine Audit]] for commit-pinned evidence and [[Contract Spine Agent Execution]] for execution order. Once the director approves an exact revision of this specification, agents implement its decisions rather than silently changing them. A conflict is raised as a bounded decision request with evidence.

The `CS-Cxx` identifiers below identify logical contracts in this plan. They are not claims that corresponding database tables or wire formats already exist. Reuse existing types, records and RPCs wherever their semantics satisfy the contract. The implementation mapping must state the exact existing representation or justify a minimal additive change. Do not invent a parallel store because this document gives a concept a name.

## 1. Goal, non-goals, and fixed constraints

The goal is one coherent chain of authority from submitted source to accepted output, so every transition has a durable, revision-bound reason. A functioning Studio must be a consequence of that chain, not a separate implementation of it.

Non-goals: wholesale product rewrite; new orchestrator framework; MCP server; second story model; new provider/model selection; UI redesign; altered prices; a new human gate after every frame; a new staging architecture; automatic repair of existing customer projects; automatic migration of old paid requests; broad cleanup unrelated to an accepted work package.

Preserve these repository/product constraints:

- Story Atom owns narrative/source meaning through the authored story plan. Morpheus owns production planning, frame/clip direction, renderer execution and output acceptance.
- The location of a schema does not transfer scheduling or financial authority. Story Atom can validate a Morpheus-owned creative decision without owning its execution.
- Supabase Postgres is the hosted durable authority for operational records, leases, approvals, usage and audit. Supabase Storage is the durable authority for input/checkpoint/output bytes. Story Atom's standalone SQLite remains a valid local execution format; within Morpheus it must be restored and checkpointed as disposable execution state, not become a second durable backend.
- Local and hosted operation use the same business contracts. Environment configuration can choose endpoints and credentials, not alternate semantics. Credential use and live verification require their own authorization.
- Keep existing product gates unless an explicit product decision changes them. Autonomous frame production must not acquire a new per-frame human or observer-veto gate.
- Creative freedom and desired frame count are explicit, frozen project inputs. Desired count is pacing guidance; spend and call/resource limits remain hard authorization. Do not solve creative ambiguity by silently changing financial rules.

## 2. Authority map

One logical owner per fact and scope. Multiple authorized processes may write for that owner only through the same fenced, invariant-enforcing interface.

| Fact/domain | Authoritative owner | Durable evidence in hosted use | Non-authoritative consumers |
|---|---|---|---|
| Project identity, tenant, membership | Morpheus project/auth domain | Existing project/auth records | Story Atom, jobs, Studio reference it |
| Original submitted bytes and settings | User decision admitted by Morpheus | Immutable source/config publication | Agents cannot replace with current defaults |
| Narrative facts, chronology, beats/events, dialogue | Story Atom source authorship | Accepted source graph and call receipts in published checkpoint | Morpheus projects and validates, never fabricates missing story |
| Required authoring frontier and completion | Story Atom executable authoring contract | Stage-specific completion proof tied to source/checkpoint | Shape census and queue exit are diagnostics |
| Hosted checkpoint publication/current revision | Morpheus checkpoint/publication service | Postgres commit referencing verified Storage bytes | Local workspace is scratch |
| Operation and gate topology | Morpheus existing operation and gate definitions | Versioned executable policy | UI labels/numeric phases never choose operations |
| Approval and admission | Morpheus command/transition authority | Revision-bound approval and transition transaction | Studio requests; workers validate admission |
| Media production run, assigned coverage/intent | Morpheus production domain | Existing production run, coverage, intent, revision records | Story Atom contract SDK validates semantics, not spend |
| Attempt ownership and completion write permission | Morpheus lease/claim owner | Current fenced job/attempt records | Late workers cannot mutate current state |
| Model-authored creative content and observation claims | Assigned agent within its frozen permissions | Original response and validated decision/evidence | Consumers cannot rewrite claims into compliance |
| Mechanical response composition | Pinned Story Atom prepare/compose contract | Frozen prepared input and composition receipt | Morpheus preserves and links result |
| Media acceptance/board advancement | Morpheus authorized production commit | Accepted artifact references and board/run version | Artifact existence and observer recommendation are insufficient |
| Reservation, usage, settlement | Existing financial domain | Immutable attempt/usage/ledger facts and settlement records | Run/UI status does not imply money completion |
| Recovery | No independent business authority | Replay of the same current records/contracts | Recovery cannot invent progress or permission |
| Studio display | Read projection only | Revisioned projection of authoritative facts | No production decisions from client state |

A worker may report a result and invoke an authorized commit operation. The rule is not 'workers can never write'; it is 'workers cannot independently decide lifecycle truth outside the owning transition contract.' Likewise, validation may fail, while an explicitly designated composer may add fields it owns. These are different operations.

## 3. End-to-end spine

```text
User submits source/settings
  -> Morpheus immutable intake publication
  -> Story Atom required authoring frontier
  -> Story Atom stage completion proof
  -> Morpheus durable checkpoint publication
  -> Morpheus exact gate approval + admission decision
  -> durable operation/job with current lease and authorization
  -> frozen media assignment + prepared response contract
  -> paid request recorded / provider response archived
  -> source-owned composition + ordinary semantic validation
  -> renderer request / exact output / evidence
  -> Morpheus fenced acceptance + board/operation completion
  -> next gate or automatic continuation under recorded policy

Read projection -> Studio / tools / reporting
Financial ledger -> reservation, usage, settlement and reconciliation
Recovery -> same records, same policy, same identities
```

Authoring happens before the media production run currently used by `ProductionRuns`. Do not make a nonexistent media run a prerequisite for the initial outline. Bind authoring work to project + source/authoring revision + operation. Bind media work additionally to its production run and full revision stamp.

## 4. Contract design rules common to every boundary

Every contract must specify producer, owner, consumers, shape, semantic predicates, version selection, persistence commit point, mutation permissions, rejection codes, retry policy, and compatibility behavior. `null`, absent, empty and unknown are distinct states and must be specified, not normalized through truthiness.

Canonical identifiers retain their namespaces: project ID, Story Atom project ID, `chr_`, `beat_`, `evt_`, frame slot ID, clip ID, artifact ID, operation ID, job/attempt ID and provider request ID are not interchangeable. Use explicit stored relations. Prose similarity, list position or a filesystem scan cannot establish identity.

Consumer preconditions are validated again at the write/dispatch boundary. Earlier UI validation or admission is not a permanent capability after revision, lease, approval or budget changes. Validation must not secretly enqueue work, make paid calls or change facts.

All new operational decisions must be explainable by exact stored inputs. An unexpected external outcome may remain unknown; do not manufacture certainty to satisfy a 'deterministic' status field. Determinism means identical persisted inputs/policy lead to the same authorization decision and ambiguous external effects stay explicitly ambiguous.

## 5. CS-C01: intake identity and revision contract

**Owner:** Morpheus intake/project domain. **Consumers:** Story Atom runner, publication, production planning and Studio projection.

Bind the existing project and tenant identity to the original source ledger and configuration. The logical record includes:

- Morpheus project ID and authorized actor/tenant reference.
- Explicit mapping to the Story Atom project identity when created.
- Immutable source artifact references and content hashes; source ordering and extraction/coordinate version.
- Frozen onboarding/configuration reference including requested scope, creative freedom, desired frame count, media style and supplied visual references where present.
- Source/authoring revision and parent revision; creation command/idempotency identity.
- Selected executable authoring policy and compatible Story Atom commit.

No new global identity format is required. Reuse existing identifiers and revision records. A meaningful source/configuration change creates a new revision; it does not rewrite the input of an already submitted paid request. Reference URLs expiring does not change artifact identity.

**Invariant:** every execution can recover its original input/configuration solely from durable references. A process restart cannot substitute newer defaults. A legacy input without enough evidence stays legacy/unknown until explicitly resolved.

## 6. CS-C02: source-owned authored completion

**Owner:** Story Atom authoring contract. **Host publisher:** Morpheus. **Consumers:** gate/admission checks and production source preparation.

Introduce a mechanical stage-completion operation only if no existing owner operation can provide this exact proof. The proposed format is `storyatom.authoring_completion/v1`; it must be approved and exported through the existing pinned JSON subprocess, not reimplemented in Morpheus.

Logical fields:

| Field | Required semantics |
|---|---|
| `format` | Explicit selected completion contract version |
| `story_project_id` | Exact source-side identity, not a guessed Morpheus ID |
| `source_sha256`, `graph_sha256` | Hashes of the precise inputs inspected |
| `authoring_revision`, `scope`, `stage` | Exact revision and scope; stage is outline or script for this integration |
| `producer_commit`, `frontier_contract_id` | Executable source implementation/policy that defines required work |
| `required_call_ids` | Complete stage/scope roster derived from source executable policy |
| `accepted_call_receipts` | References/digests for accepted required work, including exact reused work where allowed |
| `unfinished_call_ids` | Required calls that do not have accepted completion proof |
| `status` | `complete`, `incomplete`, or `invalid`; never derived from queue status |
| `issues` | Typed rule code and source pointer for every blocking problem |

This proof is a validation result, not permission to spend or advance. It does not require Story Atom to know Supabase credentials or a Morpheus run ID. Morpheus wraps it in the hosted publication described below.

A complete result requires all required calls for that stage/scope accepted at the same input revision, required source closure valid, no stale required records, unique identities, valid obligatory source coordinates, and no unresolved blocking source issues. Reuse of a cached authoring call is valid only if its recorded effective input identity matches; absence of a new provider call is not incompleteness.

Required-frontier selection comes from the pinned Story Atom execution policy. Do not copy a wave-number list into multiple Morpheus helpers. Script completion ends at the approved story-plan boundary; later legacy frame/image/video waves cannot become its prerequisites. Outline must not require script completion. Optional/advisory Viewer work cannot become a new acceptance gate by accident.

**Important:** the presence of one `beat_` or all `image_` leaves is a census, not completion. A successful process exit is evidence about execution, not proof of publication. This contract proves declared completion and semantic consistency rules; it does not claim a machine can prove artistic quality.

**Rejections:** preserve existing source contract codes/pointers where applicable. Distinguish incomplete frontier, invalid source, unsupported policy and unreadable checkpoint. No consumer repair or synthetic source nodes.

## 7. CS-C03: hosted publication and durable commit point

**Owner:** Morpheus checkpoint/publication service. **Consumers:** gate evaluator, recovery, workers, projection.

Bind the completion proof to project ownership, source/authoring revision, immutable checkpoint/source/graph references, expected parent/current revision and publication identity. Reuse existing checkpoint/fence records. A local report is not the hosted publication.

Publication sequence:

1. Validate the producing attempt/lease and expected current revision.
2. Materialize checkpoint/source/graph/proof bytes in Storage under immutable identities and verify exact content and ownership.
3. Commit the publication pointer and completion facts in a fenced Postgres transaction, conditioned on the expected parent/version. The transaction also records a durable notification/outbox event or reuses an equivalent existing transactional mechanism.
4. Only after that commit may consumers observe authoritative completion or derive gate readiness.

Postgres and object storage are not assumed to share a transaction. Uploaded bytes without the publication commit are uncommitted/orphan candidates, never proof of completion. A committed pointer must reference verified bytes. Notification delivery can retry after commit without repeating publication or paid work. Cleanup of orphan bytes requires separate retention policy and never guesses that an unreferenced output is accepted.

Recovery must reconstruct the exact published state after all worker scratch is deleted. Publication retries use a stable identity/digest and return the existing commit for the same payload. Same identity with a different payload is a conflict, not an overwrite.

## 8. CS-C04: one operation/gate graph and one completion evaluator

**Owner:** Morpheus lifecycle domain. **Implementation anchors:** `pipeline/storyatom/operation_contracts.py`, `pipeline/ensemble/spec.py`, existing progression/production records.

Keep operation identity authoritative. The operation registry owns operation prerequisites and products; gate definitions own gate presentation identity and the continuation relationship. Cross-references must be derived or conformance-tested. Do not leave hand-maintained `_CONSUMER_REQUIRED_FACTS`, stage/job/status maps and recovery maps free to disagree with them.

The completion evaluator accepts an exact revision-bound fact bundle and returns a typed result:

```text
operation
scope and revision identity
completion: complete | incomplete | invalid | unavailable
proof references and proof digest
missing dependencies / issue codes
active attempt references (separate from completion)
applicable recorded approval/review policy
```

This is a pure evaluator. It must not fetch arbitrary local files, repair, requeue or spend. Collection/hydration is a separate boundary that can return unavailable. Successful job status never substitutes for proof. Old attempt failure never overrides a later valid completion of the same logical operation/revision. An active duplicate attempt may need cancellation/reconciliation, but must not erase a committed result.

### Gate map to preserve and enforce

| Gate | Producer and completion proof | Permitted continuation |
|---|---|---|
| Outline (`skeleton` display alias) | `atom_outline`; complete published outline proof | `preproduction_build` |
| Entity/reference preparation | `preproduction_build`; exact prepared reference plan plus applicable published outline | `reference_build` |
| References | `reference_build`; accepted required reference set at current source/look requirements | `script_generation` |
| Script | `script_generation`; complete published source-owned script proof | `frame_generation` / existing media-run preparation route |
| Timeline | Required accepted frame coverage for film, or required accepted page/panel composition for the approved comic route | `video_generation` or the existing scope-specific continuation |
| Video/final media | Accepted required clips or scope-specific composed outputs and applicable export plan | `export` |
| Export completion | Successful owned export publication covering the accepted current output set | Terminal output state, not automatic financial settlement |

The table fixes the producer/consumer meaning, not a new universal phase-number ladder. Current comic-only continuation must be traced and encoded explicitly in the existing scope policy; it must not demand film clips merely because the generic operation registry mentions them. Freeze that mapping at WP0 review. No packaged image leaf can substitute for rendered pages. Missing optional work needs an owner-declared omission, not inference from zero expected count.

## 9. CS-C05: approval, admission, and transition ownership

**Owner:** Morpheus authorized command/transition service. **Consumers:** queue/worker and Studio command response. Reuse existing approval, spend and enqueue RPCs where equivalent.

An approval binds: project/actor, exact gate, applicable source/authoring revision, production run when one exists, required plan/look/coverage/budget revisions, completion-proof digest, policy identity and command idempotency identity. A later approval timestamp is not an approval of an earlier gate at a different revision.

Admission inputs include the same binding plus the requested operation, current expected state/version, required explicit approvals, completion proofs, cancellation state, executable compatibility, resource prerequisites and financial authorization where spending can occur.

Admission outcomes are `accepted`, `already_applied`, `waiting`, or `rejected`. These are command outcomes, not a new job-status vocabulary. A waiting outcome must identify a real unresolved prerequisite and its owner; a rejected outcome carries the precise rule and safe next action. `already_applied` returns the original result, not a second job.

Within one invariant-enforcing transaction or reviewed equivalent:

1. Authorize tenant/project/actor and validate expected version and revision bindings.
2. Validate producer completion and required approvals using the same evaluator used elsewhere.
3. Validate/reserve the applicable financial permission without making a provider call.
4. Record exact approval/transition and uniquely enqueue the next logical operation, or record the existing durable dispatch/outbox instruction.
5. Return the canonical new state and identities. Publish notifications after commit.

An external provider call must not occur inside this transaction. If reservation/queue creation currently spans distinct subsystems, specify durable coordination and compensations; never claim non-atomic writes are atomic. A rejection creates no partial spend permission or orphan runnable job.

Deduplicate by the logical operation's project/run/revision/command identity, not only a human-readable gate name. Different payload under the same idempotency key is a conflict. The server verifies these bindings; a client-provided key is not an authorization token.

### Revalidation and approvals

The worker revalidates current lease, run/context version, revision stamp, authorization and exact scope at claim and before paid dispatch/commit. This protects against changes after admission; it does not authorize the worker to reinterpret upstream story completion.

Approvals are not inferred from later stamps. A source, look, coverage or budget change invalidates only dependent grants/outputs according to the dependency graph. Old records remain visible history. Do not bulk-mark all past approvals current to make the new code pass.

## 10. CS-C06: production assignment and response ownership

**Owners:** Morpheus assignment; Story Atom source-owned schema/composer; model limited to permitted creative content.

Preserve `ms.production_assignment/v1` from #847 as a mechanical live attention projection if its tests pass. The full scoped story remains cached context. The assignment selects what the current call is responsible for; broad context does not imply one frame per mentioned event.

For new requests, adopt upstream `storyatom.director_content/v2` only after the exact vendor pair is validated. Use the existing prepare/compose operation. Do not create a Morpheus clone of its schema or lock logic.

The prepared contract binds exact intent, context manifest, decision identity, allowed binding IDs, pinned references, semantics version and, for video, operation options/media/boards/continuity. Store the complete preparation immutably before dispatch. Restoration uses it, not today's regenerated defaults.

The model does not author assignment-owned identity, revision or locked fields excluded by content v2. Even repeating the correct excluded value is invalid. The composer adds those fields from frozen context and returns its full receipt. The model still owns allowed creative fields, tool choice, reference choices/constraints and inspection claims; these are validated without consumer repair.

New-path validation must not invoke `_sync_locked_*`, `_retain_authored_reference_constraints`, nested version injection or equivalent silent repair. Reject invalid authored content. Mechanical redundant-field composition is allowed only where the selected source-owned policy explicitly declares it and produces a receipt.

### Evidence chain to retain

```text
paid attempt / submitted request identity
 -> archived provider response artifact
 -> exact extracted response text + extraction identity/hash
 -> frozen prepared contract reference
 -> full composition receipt
 -> validated effective decision reference
 -> compiled renderer request identity
 -> provider media response and exact output reference
 -> evidence/observation reference
 -> accepted production record
```

For each link store the existing immutable ArtifactRef/digest and its owning attempt/run. The composer receipt's `raw_response_sha256` describes the exact text given to composition. Do not label that the provider artifact hash. Prefer the original extracted text as input. Any allowed transform must be explicitly named, versioned, and linked by input/output digests; it cannot erase duplicate-key/nonfinite JSON errors or change creative meaning.

A composition rejection still preserves the paid response and its billing facts. A new semantic attempt is a new authorized attempt, not a free invisible retry. A blocked envelope must remain blocked.

## 11. CS-C07: artifact identity, acceptance, and retry scope

**Owner:** Morpheus production domain. **Implementation anchors:** `ProductionRuns`, `CloudArtifacts`, existing frame/clip/board acceptance and claim RPCs.

Artifact existence proves bytes exist. A valid accepted production record additionally binds project, run, operation, target/slot, exact intent/revision, producer attempt, request/decision lineage, required evidence, acceptance policy and commit fence. A package leaf, catalog entry, URL or successful upload cannot assert completion.

Catalog page images are survey representations. Renderer inputs are verified selected originals. Preserve the distinction in IDs, roles, actual delivered transport, capacity accounting and observation claims. A metadata entry does not prove original bytes were inspected. Never substitute a contact sheet for an identity plate unless a renderer capability and explicit contract actually allow it.

Keep source-event identity separate from frame slots. Resolve event-to-slot retries only using the run's exact cloud CoveragePlan and its revision. Several events may intentionally map to one slot; ambiguous or missing mappings reject execution. Deferred diagnostic IDs may be retained losslessly but are not runnable targets.

`None`/absent scope may mean an explicitly authorized unscoped continuation under the saved contract. An explicit empty list must never become unscoped. At executable dispatch, either reject an empty list as invalid or return a documented no-op; this proposal selects **reject at dispatch**, consistent with the existing claimed-run guard. Diagnostic storage may still preserve an empty scope. Unknown target lists must not widen to all unfinished work.

Accepted output is immutable history. Replacement creates a new accepted version with lineage and an explicit replacement authorization, not mutation of the old object. Sequential continuation consumes the previous accepted board revision, not a rejected take or a newer unrelated run.

## 12. CS-C08: failure, retry, cancellation, and recovery

**Owner:** Existing Morpheus lifecycle/attempt authority; recovery is its client.

Preserve existing detailed source error code and pointer through the subprocess bridge. Use a typed failure envelope with:

- Stable code, owning boundary and safe public message.
- Project/run/operation/attempt/target and relevant revision identity.
- Expected versus observed contract version or evidence reference, without leaking private rejected content.
- Classification: contract/source repair, authorization, transient infrastructure, resource/credit wait, cancellation, unknown external outcome, or ordinary implementation fault.
- Responsible actor: machine, operator, source owner or user, chosen from the actual required action.
- Allowed action and durable recovery decision identity where scheduled.
- Retry eligibility, deadline/next check and shared attempt limit from the existing policy.

Do not classify business state by substring-matching exception prose in the new path. An unavailable read is not a failed story. A heartbeat timeout is not proof the provider did no work. A worker `needs_input` label is not proof a human can repair it.

Recovery rules:

1. Load canonical run/operation, published checkpoint, current fence, request identity and recorded protocol tuple.
2. Reuse the exact stored request/response when available. Do not rebuild a paid request with current prompts.
3. Reconcile known provider request IDs through the supported retrieval policy before considering new dispatch.
4. If external submission outcome is unknown and safe idempotent recovery is unavailable, remain explicitly unknown/blocked for reconciliation. Never promise exactly-once external execution where the provider cannot support it.
5. Reuse shared persisted retry counters across processes and restarts. Do not reset a retry budget by creating a new wrapper or worker.
6. Late results from an invalidated fence may be retained as historical evidence/accounting input but cannot advance the current run or board.
7. Cancellation stops new dispatch and revokes execution authority according to the existing lifecycle. It does not erase already incurred cost. Settlement/reconciliation continues under the financial owner's policy.
8. A contract failure is not automatically retried against unchanged inputs. Request owner repair or a reviewed new policy/revision.

These rules apply identically to normal execution, recovery and explicit retry. No recovery-only reinterpretation of package readiness or approval stamps.

## 13. CS-C09: usage and settlement

**Owner:** Existing financial domain, separate from source completion and production lifecycle.

Preserve reservations, tariffs/pricing snapshots, actual usage, provider request identities and settlement deduplication. This plan changes no prices or credit ratios.

Financial activity can occur before, during and after execution. Do not encode the earlier conversational shortcut 'settlement happens only after execution' as architecture. The necessary rule is independent ownership and explicit coupling through immutable attempt identities.

Every paid attempt must be reconcilable to one authorized request and its recorded outcome. Duplicate delivery of a settlement command must not double-debit; execution retry must not discard an unsettled original. Invalid model content can still incur provider cost. Cancellation does not imply refund or zero spend. Pipeline complete does not imply settled; settlement pending does not justify rendering again.

Migration must retain all historical usage rows and raw paid evidence. No mass terminalization, wallet correction or refund is authorized by the refactor. Any reconciled data correction requires a separate reviewed operation and audit trail.

## 14. CS-C10: Studio and API projection

**Owner:** Morpheus read-projection layer. **Consumers:** Studio, assistant tools, reports and realtime/polling clients.

Extend/consolidate the existing canonical projection rather than introduce another lifecycle engine. Its logical payload must contain:

```text
project identity and applicable run/operation identity
source/authoring revision and projection version/sequence
canonical lifecycle, current stage/gate and approval applicability
measured progress with denominator provenance, or unknown
command availability derived from the same admission evaluator
failure/dependency with owner and allowed action
availability: current | stale | unavailable
execution status and settlement status as separate dimensions
updated timestamp and evidence/diagnostic references
```

On read failure, preserve the last known state with staleness when possible, or show unavailable. Never synthesize onboarding/completion or schedule catch-up from a page view. `GET`, polling and reconnect must be observational. Repair scheduling belongs to an explicit backend recovery decision.

Studio may request commands. The server accepts or rejects with canonical state. Disable or reconcile optimistic UI using the returned version; never treat an optimistic label as completion. Discard out-of-order realtime/polling projections using project/run/revision and monotonic projection sequencing. A stale command is revalidated server-side and cannot spend simply because a button was enabled earlier.

Keep presentation improvements, including #847's explicit-lineage project document, as read-only. Do not merge events by prose/ordinal to fix duplicates. Keep original source and derived media identities separate. Visual redesign is outside this plan.

## 15. Compatibility and invalidation policy

Record the selected compatibility tuple with each relevant request/run/checkpoint:

```text
Morpheus executable build identity
Story Atom immutable commit/pin
authoring protocol/frontier contract
Director semantics version
Director content composition policy
observer evidence policy
assignment/visual transport policy
prompt release identifier and digest
request/response schema identity or digest
run source/look/coverage/budget/board revision pins
```

Reuse existing recorded fields; add only missing bindings. A documentation timestamp is not protocol identity. Version absence is an explicitly supported historical selection or an unsupported/unknown state; it is never silently interpreted as newest.

| Change | Allowed effect |
|---|---|
| New authoring source/revision | Invalidate dependent completion/admission; retain prior graph, requests, approvals and artifacts as history |
| New look/coverage/budget revision | Invalidate only dependent grants/decisions/output eligibility; require applicable reapproval |
| New accepted board revision | Advance subsequent sequential context through the owning commit; preserve existing submitted request context |
| Attempt retry | New attempt identity where needed; unchanged logical source/run authority; reuse submitted request when recovery requires it |
| New prompt/schema/content policy | New prepared request policy; never silently upgrade saved requests |
| New installed vendor commit | No semantic effect on archived policy selection; prove supported old/new matrix |
| New projection release | No lifecycle or financial mutation |

Do not 'repair' old receipts by rehashing modified content and presenting it as original. Unsupported historical continuation may be blocked with retained evidence and an explicit migration path. A separately approved migration can create a new revision linked to the original; it cannot overwrite original authorship, payments or approvals.

## 16. Migration shape and safety gates

1. Freeze authority/field/RPC mapping and establish baseline regression fixtures.
2. Add source-owned proof and any missing storage bindings additively. Existing behavior stays selected for existing requests.
3. Adopt a tested upstream pin and exact policy selection; retain v1 historical fixtures.
4. Consolidate completion evaluation, then approval/admission writes, then worker/claim/recovery consumers.
5. Introduce new Director composition/receipt path under an explicit saved new-request policy. No implicit global rollout.
6. Shadow-compute new projections from the same immutable facts with zero writes or provider dispatch; compare with legacy outputs and classify differences.
7. Switch Studio to the canonical projection only after backend invariants pass.
8. Retire duplicate authority paths only after caller inventory and tests show they are not needed for supported legacy reads/restores. Keep compatibility code isolated and version-fenced.

There must never be two concurrent authoritative writers during migration. Dual read/shadow evaluation is acceptable; dual independent admission is not. Rollback disables new admissions/policy selection while preserving in-flight requests and their required readers. Downgrading to code unable to understand already admitted requests is not a valid rollback.

**Completion condition:** every supported gate and automatic continuation is justified by a current durable proof and explicit policy; failures remain correctly classified; retry/recovery do not widen authority or spend; Studio displays that state. Passing a happy-path screenshot alone is insufficient.
