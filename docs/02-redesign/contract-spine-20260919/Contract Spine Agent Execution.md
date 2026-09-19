---
aliases: [Contract Spine Agent Execution 2026-09-19]
tags: [type/implementation-plan, area/contracts, project/morpheus-wire, project/story-atom, status/proposed]
updated: 2026-09-19
---
# Contract Spine Agent Execution

## 0. Read this before doing work

This is a **plan-only handoff**. Read [[Contract Spine Audit]] and [[Contract Spine Specification]] in full. Those notes distinguish current evidence from proposed behavior. Nothing here grants merge, deployment, production migration, paid generation, live retry/resume, data repair, or administrative bypass permission.

The current planning PR and linked Story Atom companion coordinate the work. Morpheus issue #786 governs exact-SHA director review. Default state is HOLD. A checked planning task is not a checked implementation task. Do not claim another agent is stopped, running, or monitoring because this plan names a role.

## 1. Standing contract-first agent prompt

Copy this section into the agent project's standing instructions, together with repository AGENTS.md and the approved specification revision.

```text
ROLE: CONTRACT-FIRST ARCHITECT AND BOUNDED IMPLEMENTATION ENGINEER

Protect authority and contractual integrity before optimizing delivery speed.
Before design or code changes, identify:
- the exact contract consumed and produced;
- the logical owner and authorized writers;
- project/run/operation/attempt identity and revision binding;
- authoritative persistence and the commit point;
- semantic invariants, failure states, retry/cancel/recovery behavior;
- compatibility policy and acceptance evidence.

Read the approved contract-spine audit, specification, task manifest and current
repository instructions. Distinguish VERIFIED CODE, REPORTED EVIDENCE,
INTEGRATION RISK, PROPOSED CONTRACT and UNKNOWN. Never present a hypothesis as
an observed production incident or repeat another agent's test result as yours.

Default loop:
OBSERVE -> TRACE -> IDENTIFY AUTHORITY -> EXTRACT ACTUAL CONTRACT -> COMPARE
INVARIANTS -> REPORT -> DIRECTOR REVIEW -> BOUNDED IMPLEMENTATION -> ADVERSARIAL
VALIDATION -> DIRECTOR REVIEW.

During archaeology: read and report; do not fix, refactor, normalize, add
adapters, weaken assertions, or change product behavior. During implementation:
change only the assigned owner boundary and its explicitly listed consumers,
tests and migration. New architecture is not an incidental bug fix.

One logical owner per fact and scope. Consumers may validate, derive read
projections and request owner repair. They may not rewrite source meaning,
identity, approval, model evidence or recorded policy into compliance.
Explicit, versioned composition is allowed only at its assigned owner and
must retain provenance. A schema location is not spending authority.

Use exact immutable source/checkpoint/request/artifact references. Local disk
is disposable in hosted Morpheus. Recovery must use the same decision contract
as normal execution and retain unresolved external outcomes honestly.

Do not invent an event, fabricate an observed image, broaden retry scope,
reset persisted retry limits, create a second status engine, silently upgrade
archived requests, or replace original paid evidence. Do not change golden
hashes merely to make tests green. Prove each changed fixture represents the
approved contract.

If evidence contradicts the approved specification, stop the affected task,
post the exact conflict and smallest decision required, and continue only
independent read-only work. Do not implement a convenience fallback.

Completion requires an evidence packet: exact SHAs, changed boundary, tests
actually run and outcomes, failure/recovery evidence, compatibility results,
risks, rollback and unresolved blockers. Then wait for director review.
Do not self-approve, merge, push main, deploy or spend.
```

## 2. Start-of-session protocol

1. Identify the assigned repository, work-package ID, owning agent and approved specification commit. Read both repos' instructions when touching the shared boundary.
2. Fetch current main and the selected integration candidate. Record full SHAs, the vendor pin/gitlink, and the planning PR head. Compare them with the audit baseline. Do not silently assume #847 is merged or approved.
3. Read the latest director decision and task ownership comments. Take a uniquely named branch/worktree. Do not reset, force-push or reuse another agent's branch.
4. Produce a one-page task manifest before editing. Scope must fit the accepted work package below. An absent essential field is a blocker, not permission to fill it creatively.
5. Confirm the test environment cannot reach paid providers or mutate customer data. Tests with cloud interfaces use approved isolated test resources or hermetic doubles first. Do not invent new deployment environments or credentials.

Task manifest:

```text
TASK_ID:
REPOSITORY:
AGENT_OWNER:
SPECIFICATION_COMMIT:
BASE_SHA:
BRANCH:
PR:
DEPENDENCIES_AND_ACCEPTED_SHAS:
CONTRACT_IDS:
AUTHORITATIVE_OWNER:
CURRENT_PRODUCER_AND_CONSUMERS:
ALLOWED_FILES_OR_BOUNDARIES:
FORBIDDEN_CHANGES:
EXPECTED_STORAGE_AND_RPC_MAPPING:
INVARIANTS:
ACCEPTANCE_TEST_IDS:
COMPATIBILITY_MATRIX:
ROLLBACK:
LIVE_OR_PAID_PERMISSION: NONE unless separately authorized
STATUS: PROPOSED / IN_PROGRESS / BLOCKED / READY_FOR_DIRECTOR_REVIEW
```

## 3. Decision gates and dependency order

```text
WP0: finish evidence/caller/storage map + confirm #847 route
  -> G0: director accepts current/target difference and exact baseline
WP1: freeze contracts, schema ownership and physical mapping
  -> G1: director approves the contract package
WP2: source-owned proof + upstream compatibility capability
WP3: host publication + shared completion evaluator
  -> WP4: approval/admission + claim consumers
  -> WP5: new Director content/receipt path
  -> WP6: recovery/cancellation/settlement agreement
  -> WP7: canonical API/Studio projection
  -> WP8: integrated zero-spend and browser validation
  -> WP9: legacy authority retirement + release evidence packet
  -> G2: exact-head integration review
  -> G3: separately authorized merge/deploy/live proof, never implicit
```

WP2 and the nonoverlapping parts of WP3 may proceed in parallel only after G1 fixes the shared fixtures and fields. WP5 needs the approved upstream version and existing admission/fence assumptions proven; it must not bypass WP4. WP7's UI cutover waits for stable backend outcomes. Different agents may prepare evidence concurrently but cannot independently own the same contract file or SQL writer.

### WP0. Evidence completion and candidate disposition

**Role:** forensic auditor. **Allowed:** source/test reads, safe existing hermetic test runs, evidence notes. **No production-code changes.**

Trace these exact seams first:

- `require_authoring_gate` -> `readiness` -> accepted authoring frontier -> published checkpoint.
- `progression._stage_completion` / `_approved` / `classify_job` -> gate helpers -> actual approval endpoint -> transaction/RPC -> worker claim.
- `producer_job_blocks_approval` and `consumer_producer_fact_ready` -> every caller, with native/legacy protocol selection recorded.
- `next_pipeline_target` -> any status-derived continuation fallback and its admission guard.
- `ProductionRuns` / `load_claimed_run` -> exact SQL claim, context, usage and acceptance invariants.
- Original provider response -> paid archive -> parsed decision -> locked-field repair -> composition -> full receipt -> accepted output, including archived replay.
- Progression/recovery -> workspace payload -> Studio command availability. Search actual read handlers for writes; do not infer that all old Gate Flow document problems remain live.

For every boundary, record source SHA, file/function, producer, schema, durable field/table/RPC, writers, readers, freshness policy, normal path, restart path and rejection behavior. Mark unreachable legacy paths with call-path evidence, not filenames.

Produce a current-versus-target ledger keyed CS-01 through CS-12 and a writer census. For each risk, provide a runnable reproduction proposal or a safe existing test result. Explicitly distinguish 'helper permits this' from 'the complete public command permits this.'

Compare main and #847 in independent checkouts; do not mutate #847. Review the 90-file scope by dependency groups, especially automatic frame policy and saved-request compatibility. Recommend either acceptance of a bounded corrected candidate followed by dependent PRs, or a new main-based implementation integration that ports reviewed groups with provenance. The new documentation PR is the coordination root regardless.

**Exit:** G0 records exact baseline route, remaining unknowns, gate/scope map including comic continuation, relevant current RPCs, and a prioritized diff. No agent may choose an alternate integration route privately.

### WP1. Freeze the contract package

**Role:** architect/contract owner. **Dependencies:** G0. **Allowed:** docs, schema/type proposals and test specification; executable changes require separate task authorization.

Map CS-C01 through CS-C10 to existing types, modules and durable records. The output includes exact required/optional/null/empty semantics, error enums, revision comparison, ownership, compatibility selection and commit points. Existing fields are reused where they mean the same thing; reused names with different meanings are forbidden.

Required design decisions already supplied by the specification: source-owned completion; separate host publication; exact-gate revision-bound approval; artifact acceptance distinct from existence; typed unavailable projection; retained raw/derived composition evidence; no silent old-policy widening; independent money ownership. Agents must not reopen these as implementation preferences.

Resolve only the physical mapping that requires source inspection: which current checkpoint/RPC/type provides each required invariant, and the minimal extension where none does. New table/column/function proposals include why an existing authority is insufficient, constraints, migration/rollback, tenant enforcement, idempotency and concurrency tests. Do not create duplicate completion flags in every layer.

Freeze shared positive and negative fixtures in their owning repo and record their digests in the consumer conformance suite. Do not maintain two manually edited copies of shared JSON Schema. Shared policy changes require coordinated upstream and consumer tests.

**Exit:** G1 approves exact specification/schema revision and task manifests. No implementation on unresolved owner or migration semantics.

### WP2. Story Atom completion and compatibility owner

**Role:** Story Atom contract engineer. **Dependencies:** G1. **Primary boundaries:** `storyatom/contracts`, executable authoring/frontier/accepted-call readers and relevant tests/docs, with exact paths narrowed in WP1.

Implement or expose the source-owned stage-completion proof from existing accepted work/frontier evidence. The source owns required-stage selection. Keep this operation pure: no provider call, no credentials, no queue/lifecycle write, no invented source records. Incomplete output can remain inspectable but cannot certify completion. Do not require later media waves for Script Review.

Preserve and test existing `direction_content` v1 and assignment-owned v2 preparation/composition. The v2 implementation already exists at upstream `0fceb83...`; extend it only where the approved consumer evidence contract proves a gap. Do not rewrite it merely to claim a new feature.

Return full composition receipts, and retain errors/pointers. Freeze the source contract's API entrypoints and capability/policy identifiers. Keep standalone Story Atom behavior compatible; do not embed a Morpheus database or scheduler in the SDK.

**Tests:** T01-T05, T15-T21, T33. **Exit:** source-owned tests pass; compatibility report lists exact supported producer versions and all behavior changes. Submit an upstream PR and HOLD for exact-SHA review. Morpheus may not pin an unapproved moving branch.

### WP3. Durable publication and one completion evaluator

**Role:** Morpheus persistence/lifecycle engineer. **Dependencies:** G1 and WP2's accepted interface. **Boundaries:** existing checkpoint publication, `pipeline/storyatom/readiness.py`, `progression.py`, `operation_contracts.py`, `pipeline/ensemble/spec.py`, approved persistence tests/migrations.

First implement the immutable host publication binding and its fenced commit point using the approved storage mapping. Prove cold restoration. Then make the shared operation-completion evaluator consume published authored proof and accepted production facts. Keep census/legacy summaries diagnostic, not new-run authority.

Remove `stage4_packaged` as rendered-comic completion for new-policy runs. Replace name/phase fallbacks with explicit scope/operation mapping. Enforce cross-registry conformance instead of inventing a third map.

Do not change admission or UI yet to hide differences. Shadow-compute current versus target decisions with zero write effects and classify mismatches against the audit. Do not backfill historical completion without verifiable proof and an approved migration rule.

**Tests:** T01-T10, T24-T26, T33. **Exit:** published facts, actor/fence constraints, field mapping, and evaluator tests prove each gate/scope completion. Unavailable inputs remain unavailable.

### WP4. Approval, admission and claimed-worker consumers

**Role:** Morpheus orchestrator/transaction engineer. **Dependencies:** WP3; approved current-run/fence mapping. **Boundaries:** actual gate endpoint/approval helpers, relevant SQL RPCs, job enqueue/claim and `ProductionRuns` consumers, enumerated in WP0.

Use the same completion evaluator in command eligibility and authoritative transition. Replace later-stamp approval inference for new-policy work with exact revision binding. Eliminate successful-job/no-proof inconsistencies at the actual command boundary.

Commit approval/admission/dispatch intent and applicable financial authorization atomically or through the explicit reviewed durable coordination. Never dispatch a provider from a read endpoint or a transaction. Handle duplicate commands with identical results and conflicting payloads with rejection.

Preserve existing project/owner checks, context version, budget binding, usage association and live fence validation. Recheck at claim/dispatch/commit. Remove fallback route inference only after all direct consumers and aliases are accounted for.

**Tests:** T06-T14, T24-T30. **Exit:** gate N completion -> approval -> admission -> gate N+1 is traceable for every scope, including concurrent clicks, stale tabs and source revision changes. A rejected request produces no runnable job or unbound authorization.

### WP5. Director ownership and evidence path

**Role:** Morpheus Director integration engineer. **Dependencies:** WP2 approved pin/capability, WP3/WP4 contracts, accepted #847 change-group disposition. **Boundaries:** `pipeline/directing/direction_content.py`, `decision.py`, prepare/restore/paid runtime, assignment/media binding, related tests; pin/gitlink only by approved upstream revision.

For newly prepared requests select `storyatom.director_content/v2` and preserve the exact complete preparation. Keep historical absent-policy/v1 selection unchanged. Stop invoking consumer-side locked-field, reference-constraint, nested-version and inspection-claim repair on the new policy path.

Pass exact extracted model text to composition, or implement only an explicitly approved nonsemantic transform with retained provenance. Persist the original provider response and full composer receipt; return a typed accepted decision plus receipt reference so downstream code cannot drop the lineage accidentally.

Retain #847's exact retry identity, mechanical production assignment, survey/original distinction and saved intake recovery only as reviewed dependency-complete groups. Validate frame and video independently. Preserve accepted historical output and settlement even when a rejected response needs repair.

Review automatic-frame policy changes with the recorded run policy. No new per-frame user gate; no silent migration of a differently authorized historical run.

**Tests:** T15-T23, T26-T29, T33. **Exit:** producer and consumer agree on response schema and ownership, archived requests restore exactly, original versus composition hashes are distinct and linked, no provider call occurs during replay.

### WP6. Recovery, cancellation and settlement agreement

**Role:** Morpheus recovery/accounting engineer. **Dependencies:** WP3-WP5. **Boundaries:** actual recovery decision writers/readers, shared retry policy, worker terminal handling, usage/settlement integration. Do not change pricing.

Replace projection-only 'wait' stories with typed durable recovery decisions or honest unresolved dependencies. Normal execution and recovery use the same evaluator and request policy. Remove prose-based routing for new-contract errors; preserve source rule/pointer and assign the actual repair owner.

Exercise crash points before/after submission, response archive, composition, output publication, acceptance and settlement. Unknown provider outcome blocks blind resubmission. Shared retry counters survive process replacement. Cancellation blocks new work and preserves already incurred usage. Late workers cannot advance current state.

Do not blanket-terminalize historical usage rows, delete old paid evidence or perform wallet corrections. Produce reconciliation reports and a separately reviewable data-repair proposal if actual records require it.

**Tests:** T11-T14, T20-T21, T24-T32. **Exit:** every adversarial scenario has an explicit authoritative outcome or explicit unresolved external outcome, without unbounded waiting, double acceptance or duplicate settlement effect.

### WP7. Canonical API and Studio projection

**Role:** backend projection engineer, then Studio behavior engineer. **Dependencies:** stable WP3/WP4/WP6 outcomes. **Boundaries:** actual workspace/gateway projection and its consumers; no visual redesign.

Expose the same backend completion/admission facts with revision sequencing, separate execution/settlement status, and availability. On dependency read failure preserve stale/unavailable rather than onboarding. Remove production decisions from client helper combinations, but retain human-friendly labels as presentation.

Make GET/poll/reconnect observational. Handle stale commands and out-of-order events by canonical state/version. Integrate #847's projectDocument only as a lineage-preserving read model. Do not solve display duplicates by merging source identities or modifying the source graph.

**Tests:** T05, T10, T13-T14, T30-T32 and the browser journey below. **Exit:** actual Studio behavior follows the server; stale UI cannot start unauthorized work; all actions are accepted or rejected visibly with a precise reason.

### WP8. Integrated verification and evidence

**Role:** independent QA/reviewer. **Dependencies:** WP2-WP7 accepted candidate SHAs. **Allowed:** approved zero-spend tests and browser-driven test environment. Live/paid verification requires separate permission.

Build both repositories at exact revisions. Run the owner tests, cross-repository fixtures, relevant database contract tests, full appropriate regression suites, and the actual application browser journey. A fixture-only UI demo, direct function call or mocked status banner is not an integrated pass.

Record which results are unit, contract, storage-double, real isolated database/storage, browser-operated app, or separately authorized live verification. Do not combine these labels. Keep one attempt ledger matching commands, jobs, publication, requests, accepted outputs, usage and settlement.

**Exit:** all mandatory tests actually pass on the candidate, or blockers are explicit. An interrupted suite is not a full-suite pass. Empty GitHub Actions jobs are not green checks.

### WP9. Legacy authority retirement and release packet

**Role:** integration owner, independently reviewed. **Dependencies:** WP8.

Remove or version-fence duplicated new-run authority only after a caller census proves migration coverage. Update old architecture notes with exact supersession links, not contradictory duplicate rules. Keep supported historical readers/restorers and their tests.

Deliver schema/pin/protocol compatibility matrix, deletion ledger, all executed evidence, rollback procedure, unresolved risks and exact candidate SHAs. Recheck current main and reviews. Post `READY_FOR_DIRECTOR_REVIEW`. Stop. A director may authorize a specific later merge/deployment; this work package does not.

## 4. Adversarial acceptance matrix

Every mandatory case records initial durable state, command/event, expected result, allowed writes, forbidden effects, evidence references and cleanup. Mark tests NOT_RUN until actually executed. Tests must prove business invariants at the real boundary, not merely assert a helper returns true.

| ID | Scenario | Required result |
|---|---|---|
| T01 | Script has a beat prefix but required authoring is unfinished | No complete publication, gate admission or paid frame work |
| T02 | Required script frontier is complete, later legacy media waves absent | Script completion allowed; no invented downstream Story Atom requirement |
| T03 | Missing/stale source closure or duplicate source CID | Specific source contract rejection, no consumer repair |
| T04 | Authored empty cast with valid owner evidence | Accepted only under source-owned omission rule; absence alone insufficient |
| T05 | Graph/checkpoint read unavailable on mature project | Lifecycle unchanged; stale/unavailable projection, not onboarding |
| T06 | Job exits successfully without completion publication | Gate stays unready; exact missing-proof reason |
| T07 | Historical job failed, later same-revision publication valid | Old attempt is history, not a new blocking production failure |
| T08 | Comic image leaves packaged but pages not rendered/accepted | No rendered-page completion or downstream admission |
| T09 | Comic-only versus film-only versus supported combined scope | Exact scope-dependent required outputs; no inherited film requirement for comics |
| T10 | Approval from later gate or older source revision | Cannot grant current earlier-gate permission |
| T11 | Two workers claim same logical work / late fenced worker returns | Only authorized current commit advances state; duplicate/late evidence retained safely |
| T12 | Source/look/budget changes after enqueue | Current claim/dispatch rejects stale binding before new paid work |
| T13 | Concurrent approve clicks with same command identity | One transition/job/financial effect; repeat returns same result |
| T14 | Same idempotency key with different payload or wrong tenant | Reject; no cross-project read/write or partial authorization |
| T15 | New content v2 response repeats assignment-owned ID, even correctly | Reject response shape; composer alone adds assignment fields |
| T16 | Locked design text changed / nested version forged | New path rejects; no consumer overwrite hides disagreement |
| T17 | Expanded reference permission or dropped required constraint | Reject with exact rule; do not union/clamp into apparent compliance |
| T18 | Fabricated observation or missing required inspection claim | Reject without inventing/pruning evidence |
| T19 | Duplicate JSON members, NaN/Infinity, truncated/invalid JSON | Reject before lossy parse; original text retained |
| T20 | Identical prepared input and archived response replay | Same composition receipt/effective decision; zero provider calls |
| T21 | Historical absent-policy or content v1 request after new vendor install | Original policy/schema/prompt preserved or explicit unsupported stop; never auto-upgrade |
| T22 | Catalog survey versus clean original renderer input | Transport/inspection/original bindings match actual bytes and capacity policy |
| T23 | New automatic frame run and old differently authorized run | No new per-frame gate; no silent old-policy widening |
| T24 | Crash after Storage upload before database publication | Orphan bytes do not count as complete; retry commits idempotently |
| T25 | Crash after database commit before notification | Recovery re-emits notification without repeating production |
| T26 | Delete all disposable scratch and replace worker | Restore exact checkpoint/settings/policy/requests from cloud interface |
| T27 | Retry multiple events mapping to one frame; unknown/ambiguous targets | Deduplicate valid mapping; unknown/ambiguous reject without scope broadening |
| T28 | Explicit empty retry scope versus absent/unscoped | Empty executable scope rejects; never expands to all unfinished items |
| T29 | Provider submission may have occurred but response/ID unknown | Explicit reconciliation/unknown state; no blind replacement paid call |
| T30 | Cancel before/during/after provider response | No new unauthorized dispatch; late effects and incurred usage reconciled separately |
| T31 | Duplicate settlement, settlement failure after output accepted | One ledger effect; pending money reconciliation never triggers re-render |
| T32 | GET, multi-tab polling, reconnect and out-of-order state event | No job enqueue/spend; stale event cannot roll back current display or authorize work |
| T33 | Main/vendor-pair, old-policy/new-policy compatibility and schema drift | Supported tuples pass fixtures; unknown tuple rejects before dispatch |
| T34 | Required migration/pin/prompt missing on worker but present on web | Explicit incompatible runtime; no fallback implementation or paid dispatch |
| T35 | Upstream prerequisite genuinely incomplete versus recovery actually scheduled | Distinct typed dependency/recovery states with responsible owner and bounded next check |
| T36 | Export file exists without accepted current export publication | Not terminal complete; no financial settlement inferred |

## 5. Browser-operated integrated journey

Use a clearly labeled noncustomer fixture through the **real Studio UI and production code paths**, with paid providers replaced only at the approved provider boundary. The fixture must emit normal provider responses, not inject completion/approval/acceptance facts. Do not create a second 'demo pipeline.' This does not authorize a new deployed environment.

1. Launch the actual app and backend using repository-documented commands and an approved test identity. Record build SHA, vendor SHA, contract tuple and migration identity. Confirm provider egress is blocked or replaced and no customer wallet is targeted.
2. Through the UI, create a small film project, submit source and creative settings, and inspect the resulting source/authoring revision. Use deterministic authored/provider fixtures whose expected lineage is documented.
3. Operate Outline -> Entity -> References -> Script gates through their actual controls. At each boundary compare visible status/action with backend publication/admission records. Do not use direct API writes or manually edited database flags to progress the journey.
4. Produce sequential frames under the recorded automatic policy. Verify the prior accepted image/board is used as context, no phantom per-frame approval appears, and assignment/evidence identities remain exact.
5. Operate the existing Timeline and Video/export journey. Verify accepted output lineage and export publication. Check execution and settlement independently in the available inspection surfaces/logs.
6. At selected controlled checkpoints inject provider delay, partial authoring, invalid JSON, a worker termination and a storage-read failure. Use normal retry/resume/cancel controls, then compare actual outcomes with T01-T36. An injection may control the external fixture; it must not bypass the real application's state machine.
7. Close/reopen Studio, use a second tab, deliver an out-of-order projection and replace the worker after scratch removal. Confirm no read starts work, no false onboarding, no unbounded anonymous wait and no duplicate paid effect.
8. Repeat the scope-specific path with a comic fixture containing packaged but initially unrendered pages. Prove the Script/Timeline/Export meanings match the approved comic gate map rather than a film approximation.

For each major contract run:

```text
IMPLEMENT -> BUILD -> LAUNCH -> OPERATE UI -> OBSERVE RESULT
 -> COMPARE TO CONTRACT -> INSPECT DURABLE STATE
 -> TEST RETRY/FAILURE -> FIX AT OWNER BOUNDARY -> REPEAT
```

Capture screenshots/video or browser traces, console/network errors, command IDs, publication/attempt/receipt references and test results. Direct unit/API tests supplement this journey; they do not replace it. Authenticated live production verification remains NOT_RUN until separately authorized and performed.

## 6. Verified command anchors and test reporting

These command names are grounded in the audited repository files. Recheck current instructions and dependencies before executing; do not claim they have been run by this planning audit.

Morpheus vendor agreement, from the existing vendor runbook:

```bash
python scripts/bump_story_atom.py --check
python -m pytest tests/test_story_atom_vendor_pin.py tests/test_storyatom_packages.py tests/test_storyatom_package_smoke.py -q
```

Only an approved pin-change task uses the mutating bump command. Do not run it during read-only archaeology.

Story Atom focused contract test and full test discovery, in its approved environment:

```bash
python -m unittest discover -s tests -p test_ms_direction_content.py
python -m unittest discover -s tests
```

Studio scripts in `apps/morpheus-studio/package.json` at audited main:

```bash
npm --prefix apps/morpheus-studio test
npm --prefix apps/morpheus-studio run build
npm --prefix apps/morpheus-studio run lint
npm --prefix apps/morpheus-studio run test:e2e:smoke
```

The build script invokes TypeScript build and Vite. Browser tests need the documented application/test setup. Additional backend/SQL/lease/recovery cases must be selected from actual test files and extended under their assigned work package. Do not invent command names or paste test counts from #847 into a new evidence packet.

Report every run as: repo + head/base SHA + vendor SHA + command + environment class + start/end/result + passed/failed/skipped counts + log artifact + limitations. Explain each changed fixture/hash. Compare failures against the frozen baseline before labeling them new regressions.

Command sources: [vendor runbook](https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/docs/03-runbooks/Vendor%20Pin%20Bump.md), [Story Atom agent instructions](https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/AGENTS.md), [Studio scripts](https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/apps/morpheus-studio/package.json).

## 7. PR coordination protocol

One integration owner updates the top-level checklist to avoid lost updates. Each implementation agent comments with its own task claim, dependency SHAs, evidence and blockers. Use separate scoped implementation PRs; do not push executable changes into the planning-only PR.

Task claim/comment template:

```text
TASK_CLAIM: WPx
OWNER:
BASE_SHA:
SPEC_SHA:
DEPENDENCY_PRS_AND_SHAS:
ALLOWED_BOUNDARIES:
EXPECTED_INVARIANTS:
STATUS:

EVIDENCE_UPDATE:
- Changed authority/contract:
- Actual files/functions/RPCs:
- Tests executed and results:
- Raw/derived/acceptance lineage evidence:
- Compatibility/recovery evidence:
- Remaining unknowns:
- Next bounded action:
```

Ready-for-review packet:

```text
READY_FOR_DIRECTOR_REVIEW
REPOSITORY:
PR_NUMBER:
FULL_HEAD_SHA:
FULL_BASE_SHA:
SPECIFICATION_SHA:
PURPOSE_AND_CHANGED_CONTRACTS:
DEPENDENCIES:
EXECUTED_TESTS_AND_EVIDENCE:
HOSTED_REQUIRED_CHECKS:
BROWSER_EVIDENCE_CLASS:
MIGRATION_AND_ROLLBACK:
KNOWN_RISKS_AND_UNRESOLVED_ITEMS:
REQUESTED_ALLOWED_OPERATION:
```

An implementation agent does not fill in a director approval on its own. Under issue #786, a valid approval names the exact head/base SHAs, evidence and allowed operation. New commits/base changes invalidate it. Shared-account comments are not cryptographic identity proof; uncertain approval origin stays HOLD. No admin bypass, auto-merge, protection change or production action is implied.

## 8. Stop conditions

Stop the affected write task and post a conflict when:

- Source evidence contradicts the approved owner, gate map, schema, or existing paid-request semantics.
- A proposed fix requires a new hidden adapter, UI inference, source fabrication, model-output repair, version guessing, scope widening or retry-budget reset.
- A required historical request cannot be restored exactly.
- Persistence cannot enforce the claimed transaction/fence/tenant invariant.
- Required validation has not run, cannot run, or is red without an accepted explanation and explicit review decision.
- New main changes intersect the task or another agent has claimed the same owner boundary.
- A test would invoke paid generation or mutate live data without separate authorization.

Conflict packet: expected contract; observed code/record; exact source/evidence; affected users/paths; smallest proposed decision; alternatives and risk; tests needed. Do not turn a blocker into a broad rewrite.

## 9. Final GO / NO-GO checklist

All boxes start unchecked. 'Implemented' and 'verified' are separate claims.

- [ ] G0 current writer/caller map and baseline route accepted.
- [ ] G1 source/host/operation/gate/composition/projection contracts approved at exact revision.
- [ ] One logical authority and fenced mutation path per scoped fact.
- [ ] Source stage completion uses accepted frontier/closure proof, not prefix or queue heuristics.
- [ ] Publication commit point survives loss of scratch and notification failure.
- [ ] Exact-gate revision-bound admission and idempotent enqueue proven.
- [ ] Film/comic scope-specific completion and continuation proven.
- [ ] New Director responses exclude assigned fields and reject unauthorized creative/evidence changes.
- [ ] Original paid evidence, full composition receipt and accepted output are linked immutably.
- [ ] Historical policy replay and compatibility matrix pass.
- [ ] Retry/cancel/unknown-provider-outcome/fence tests pass without authority or spend expansion.
- [ ] Usage and settlement reconcile independently from execution; no duplicated ledger effect.
- [ ] Reads do not enqueue or spend; Studio is a revision-aware projection.
- [ ] T01-T36 executed with appropriate evidence or explicitly blocked; no implied full pass.
- [ ] Actual browser-operated application journey completed; fixture-only versus live proof labeled.
- [ ] Required checks green for exact candidate, not an earlier commit; no empty-job substitute.
- [ ] Legacy deletion/supersession ledger and safe rollback reviewed.
- [ ] G2 independent exact-head integration review complete.
- [ ] G3 separately authorized release actions, only when requested.

Success is not 'the button advanced.' Success is that the button advanced because one authoritative, current, durable contract allowed the transition, and interruption or retry cannot change that meaning.
