---
tags: [type/report, project/morpheus-wire, production-readiness]
updated: 2026-09-13
---

# Morpheus Wire Production Readiness Assessment

## Assessment

Morpheus Wire is an internal production canary, not yet a product-ready studio. Its deployed services, database connection, CI, and signed-in smoke checks work. Its durable journals and media acceptance records demonstrate important parts of the intended architecture. The evidence does not establish reliable completion of the current source-to-film workflow, and the ratified panel-to-page comic workflow remains incompletely implemented.

The recommended direction is to retain Story Atom as narrative authority, retain Morpheus as media and runtime authority, and consolidate the contracts that connect them. The recurring failures are concentrated at source identity, semantic acceptance, publication, provider recovery, runtime projection, and release boundaries. Replacing the whole stack or adding more autonomous agents would increase the number of boundaries before these are dependable.

Public release should remain blocked on three outcomes: privileged database operations are properly restricted; a current-version film project finishes with accepted continuity, export, settlement and restart recovery; and the comic path either meets ADR-012 or is explicitly presented as unavailable until it does. These are separate acceptance obligations.

This assessment covers shared Story Atom authoring plus both product outputs: film/video and comics. Evidence was collected against Morpheus commit e1351953e29e6c6bce6c6350c41782829f359eba and Story Atom pin f609fbcd5a1379746f35a9912668bff075060bf5. The final database census cutoff is September 13, 2026, approximately 01:54 UTC. Runtime changed during inspection: another actor resumed the clean Orchid project. Observed changes below are not changes made by this audit.[^1][^2][^3]

## 1. What is deployed and what has actually been proved

| Layer | Observed evidence | Meaning and limit |
|---|---|---|
| Railway web | Deployment 37cbf781-fa52-45da-a040-83f80b990933, SUCCESS, main e1351953e29e | The current web process started. |
| Railway worker | Deployment 190a51d9-f7f1-4cc7-bd08-6145a466ef96, SUCCESS, same commit | No current web/worker deployment split was observed. |
| Installed vendor | Live /version reports the exact f609fbcd pin and pin match true | The source investigation is tied to the installed vendor. |
| Current CI | Backend, Frontend, E2E Smoke, Production budget SQL all succeeded | These checks actually ran; this is not a missing-credential skip. |
| Post-deploy probe | Run 34730751217; endpoint p95 values 324, 149, 146 and 362 ms; zero gateway stalls in its scan; three signed-in checks passed | Login/workspace availability was tested. Complete production was not. |
| Current direct HTTP reads | /version, /ready and /auth/config each returned 200 | Three one-off observations; elapsed times of roughly 3.8–5.1 seconds include this audit's network path and are not a gateway p95 measurement. |
| Supabase | Project ecemhjaqlfzbirxwtudc ACTIVE_HEALTHY | Connection/platform health does not imply workflow correctness. |
| Database activity sample | 29 connections, one active, zero lock waits | No evidence of lock contention in that instant; no load-capacity claim. |
| Trace projection | Zero unprojected execution-outbox rows; maximum recorded projection attempts one | The inspected outbox was caught up. Instrumentation coverage is narrower than the entire product. |

The current release does deserve credit for real CI and smoke coverage. The appropriate conclusion is that deploy health is better than production-flow health, not that all tests are meaningless. The repository's own Deploy runbook makes the same distinction and requires a coherent canary after the probe.[^1][^2][^4]

Railway's 24-hour samples showed web CPU maximum approximately 0.60 and memory maximum 1.30 GB; worker CPU maximum approximately 0.35 and memory maximum 0.49 GB. These reported resource samples do not establish saturation or a need to scale replicas. One runtime event-loop stall was visible at 01:34:54 UTC: 1.028 seconds, classified blocking_call_on_loop, with package discovery and Story Atom progress projection in its stack. It was in the runtime process, not labeled web-gateway. Keep that distinction when prioritizing latency work.[^2]

### Recent job outcomes

Rows created from September 6, 2026, 00:00 UTC through the census cutoff:

| Operation | Complete | Error | Running |
|---|---:|---:|---:|
| atom_outline | 9 | 5 | 1 |
| preproduction_build | 8 | 2 | 0 |
| reference_build | 8 | 0 | 0 |
| script_generation | 9 | 0 | 0 |
| production_prepare | 9 | 4 | 0 |
| frame_generation | 1 | 5 | 0 |
| video_generation | 0 | 1 | 0 |

These are mutable job-row states, across canaries, revisions and retries. They are not customer success rates, independent attempts, or evidence that every completed script is semantically current. The same clean Orchid job changed from error to running during the audit while attempt_count remained one. Submission identities and transition history are necessary for accurate attempt counts.[^3]

Five frame-acceptance records and one clip-acceptance record exist in the current production tables. Four frame acceptances belong to the older Paper Boat run; one belongs to Native Trace Lantern. Those are meaningful component successes. They do not prove a current v2 source-to-export journey.

The legacy project-export registry contains no September rows; its newest row is August 24. That is a registry-coverage finding, not proof that no September output exists anywhere: the newer production artifact path must be reconciled with the export registry and output API before claiming universal export absence.[^3]

## 2. Reconstructed failure cases

### 2.1 Clean Orchid: semantic validation failure, then accepted recovery

Project: orchid__clean_pipeline_v2__20260913_1789261813343_2jma43b3e0k4ryh7ca8m557vwa. Job: 7a24b056-e0f3-4415-95bc-b743e2ed6995.

At 01:41:44 UTC the current deployment recorded storyatom_authoring_incomplete at wave 2.7, choreography_agent:main. Eleven earlier semantic submissions were accepted. The failed choreography submission, 76b8886d-0d00-46da-93d2-660eee801e27, retained a provider response and a content-addressed cloud reference in response_received state.

This is not the older unknown-response failure. Transport produced a response; semantic completion did not follow. The journal implementation intentionally returns without recording accepted state when the authoring call is not complete. Its preserved response is the right starting point for diagnosis.[^3][^5]

During the audit another actor resumed the job. A second choreography submission, a05b3204-0c2f-4147-a718-916e29e03467, became accepted at 01:48:51 UTC. Chrono became accepted at 01:53:18, followed by faction, relation and lore. At the cutoff the job was still running and arc_agent had a provider acknowledgement. The first failed response remained preserved. This demonstrates bounded progress and retained earlier accepted work; it does not establish why the first choreography output failed or prove complete recovery.

The exact rejected response and worker-only authoring ledger were not downloaded in this audit. The available connection exposed SQL state and artifact references, not an authenticated Storage-byte retrieval operation. Logs retained hashes and lengths of stderr rather than its original text. Therefore the first choreography validation cause remains unresolved. It would be unsound to label it truncation, source mismatch or a broken model without that evidence.

**Direction:** publish a structured semantic rejection record beside the preserved response: validator code, JSON pointer, required subject, relevant dependency receipt, transport completion, accepted-artifact status and allowed recovery. A hash of stderr is useful for deduplication but insufficient as the operator's explanation. Retrieve and replay the first response against its exact frozen request before considering any further repair.

### 2.2 Older Orchid: an unresolved paid outcome

Project: orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a. Outline job: 8c5009e8-19f1-4465-a578-ce2b0b4e3ddc.

Its terminal cause is storyatom_outcome_unknown for Viewer. A prior source-repair job published preserved Chrono data and reported cold restoration, but that did not resolve the later Viewer request. The prior synchronous request did not retain a usable retrieval identity. The runbook explicitly preserves unknown cost and prohibits automatic repurchase.[^3][^6]

The accepted operational policy uses a conservative cooling basis of September 12, 19:28:17.202519 UTC, giving an earliest 24-hour boundary of September 13, 19:28:17.202519 UTC. Expiry is only one prerequisite. The host authorization/consumption mechanism for the exceptional replacement remains a separate requirement; the SDK's optional policy cannot authorize a live request on its own.

Current xAI documentation confirms that a deferred result is retrievable once within 24 hours. This makes a lost successful retrieval fundamentally different from an ordinary retryable GET. Durable request IDs reduce ambiguity but cannot eliminate the window between receipt and local/cloud persistence.[^7]

**Direction:** retain this incident as an unresolved historical liability. Keep response retrieval, deterministic publication, semantic replacement and a new paid request as different operations. Do not reset the project or classify elapsed time as proof that the original provider work was free.

### 2.3 Director V2 Lamp: a summary mismatch labeled stale context

Run: 2f355427-c245-489f-8fbe-30a3306b1055. Frame job: 4ce2beb6-f339-5361-b0a0-95cc65a31519.

The durable diagnostic says:
- stage frames; execution_state blocked;
- source error STALE_CONTEXT at /decision_summary;
- contract_repair; requires_user_input false;
- dispatch, worker and web builds aligned at 7ae93e81d8f9;
- Frame Director provider attempt complete, response persisted, financial liability settled;
- that Director call cost 199,630 micro-USD ($0.199630), with $0.772392 total committed across the inspected preparation/director attempts.[^3]

The pinned Story Atom validator places decision_summary in the same equality loop as context_manifest_id, decision_id, revision and look_snapshot_id. It raises STALE_CONTEXT when the nested result summary differs from the envelope summary. Therefore this diagnostic does not establish an actual source-revision mismatch.

An isolated execution of that exact equality block reproduced STALE_CONTEXT at /decision_summary while all assigned identities and revisions matched. This was a synthetic, isolated validator reproduction, not replay of the paid response or a full vendor test run.[^8]

The defect is in the contract design and its diagnostic taxonomy: the model emits two copies of the same narrative summary, and a disagreement masquerades as stale runtime context. The existing coverage-identity fix already demonstrates the stronger pattern: runtime-owned fields should be composed from frozen assignments rather than guessed by the model.[^9]

**Direction:** version a single authoritative summary location. Keep the original paid envelope immutable. For a new compatible contract, derive the redundant representation from that single field or remove it. Maintain strict identity, revision, intent, reference and semantic validation. Give remaining summary disagreement its own error code. Replay retained responses only through an explicit compatibility/composition policy, with full revalidation and no automatic new purchase.

### 2.4 Native Trace Lantern: accepted work followed by a consumer mismatch

Run 91eaae1f-da6a-400c-8fed-1be6206111ea now has a durable frame acceptance at 04:01:29 UTC on September 12. This is newer than earlier notes that describe it as having no accepted frame.

The Director Semantics note identifies the subsequent failure as accepted-frame metadata revalidating a Morpheus-extended direction against a strict Story Atom schema. Current accepted_frame_metadata now uses the same projection helper as original acceptance, removing the Morpheus-only renderer_prompt before vendor validation while retaining the stored envelope. That is an implemented boundary correction.[^10]

No current live continuation proof for that historical run was established in this audit. The correct status is “code correction present; retained-run continuation still unverified,” not “still missing the fix” and not “fully repaired.”

### 2.5 Comic production: a capability gap behind compatibility routing

ADR-012 requires panel generation, panel observation/acceptance, Page Director, deterministic Page Composer and lettering, then comic export. It deliberately separates story-owned panel coverage from Morpheus-owned layout and art direction.[^11]

The deployed OperationContract table has no panel_generation, page_direction, page_composition, page_lettering or comic_export operations. frame_generation produces both frames_rendered and pages_rendered. Worker compatibility routing adds --comic-pages at a numeric phase boundary. The comic architecture note explicitly identifies this as lagging implementation.[^12]

This means comic production needs completion of its ratified path, not merely another repair to film labels. A story wiki PDF, an image of a page and a finished editable comic are different deliverables. The historical proof note correctly labels the 538-page Orchid wiki as a story report rather than a final rendered comic.[^13]

**Direction:** expose capability truthfully. Implement PanelIntent consumption, reuse the existing paid image/observer/acceptance machinery in panel mode, persist PagePlan, and compose exact lettering deterministically. Do not introduce a second story graph or default to whole-page image regeneration.

## 3. Security and financial isolation are release blockers

The Supabase security advisor identified an RLS-disabled public backup table. Direct catalog inspection confirmed public.screenwire_pipeline_phase_renumber_backup has RLS disabled, anonymous SELECT and INSERT privileges, and authenticated SELECT privileges. The table's contents were not read to demonstrate exposure, and no anonymous write was attempted.[^14]

The more consequential finding is privileged RPC exposure. Direct database inspection confirmed anonymous EXECUTE permission on these SECURITY DEFINER functions:

| Function family | Observed boundary problem |
|---|---|
| economy_reserve_media_item | Checks supplied authorization/user/project arguments, but contains no authenticated-caller check. |
| economy_settle_media_item | Uses supplied item/lease identifiers and caller-supplied cost/credits; no authenticated-caller check. |
| economy_release_media_item | Checks supplied item/lease identifiers; no authenticated-caller check. |
| economy_settle_postpaid_meter | Accepts a hold ID and caller-supplied settlement/release values; no authenticated-caller check. |
| morpheuswire_prune_telemetry | Privileged deletes based on retention windows, anonymously executable. |
| morpheuswire_publish_staff_outbox_event | Privileged publication/update by supplied event ID, anonymously executable. |

No exploit or financial mutation was performed. UUIDs, lease tokens and existing authorization rows constrain several operations, so this is not a claim that arbitrary wallet theft was demonstrated. It is a confirmed privilege-boundary defect: table RLS does not make publicly executable definer functions service-only.[^14][^15]

**Required remediation:** identify each exact overloaded signature and its production callers, revoke EXECUTE from PUBLIC, anon and authenticated for service-only mutation functions, and grant the intended backend role. Where client execution is intentional, require verified caller ownership inside the function and preserve business authorization. Lock search_path and schema-qualify privileged accesses. Do not blanket-convert every function to invoker without testing legitimate backend behavior.

For the retired backup, preserve any required audit material in a private surface, then restrict access or retire it through a reviewed migration. Enabling RLS without policies denies ordinary client access; that is suitable only after confirming it is not a supported client table.[^15]

The advisor also reported 33 mutable-search-path warnings and 14 anon-callable definer findings, some of which are trigger or membership helpers rather than independently exploitable APIs. Triage by actual signature, grants, caller checks and reachable behavior. Nineteen RLS-enabled tables with no policies include intended service-only journals; they should not receive permissive policies merely to clear an informational warning.

Historical held credit rows also need reconciliation: 165 legacy_prepaid holds totaling 11,658.35 credits, and ten postpaid_meter rows with 5,086 nominal hold credits. The latter are metering values, not automatically refundable cash reservations. The newest held rows predate August 27. Preserve liability and compare each billing mode against its settlement rules and current wallet ledger before any release. “Old” is not evidence of “safe to refund.”[^3]

## 4. Why the repair stream has not yet produced a ready product

Forty recent main commits and thirty merged PR summaries were reviewed, with selected production code and upstream contracts inspected at exact revisions. The pattern is consistent:

| Change group | What it corrected | Remaining architectural lesson |
|---|---|---|
| #751, #757, #758 | Producer artifact failures, cloud approval loss, pending edits skipped by downstream reuse | Consumer readiness must not mutate producer completion; approvals and edits must survive empty pods. |
| #759 and #768 | Story/media authority split and versioned Director semantics | Persist the chosen contract per run; installed vendor version cannot silently upgrade historical objects. |
| #763–#766 | Missing-response recovery, drain configuration, trace outbox, execution provenance | Recovery and tracing must preserve financial truth and original execution identity. |
| #767 | Model-generated coverage bookkeeping rejected otherwise usable content | Frozen runtime identity should be composed mechanically. |
| #769–#772 | Incomplete authoring gates, compact recovery, duplicate source authority, atomic publication | Source truth and accepted publication must be explicit before downstream spending. |
| #773, #776, #777 | Multiple status surfaces disagreed about current execution | A shared projection is needed across header, journey, activity and document. |
| #774–#779 | Paid response publication, durable semantic journal, capacity gate, actual Storage client composition | Test the configured host across real persistence interfaces and full workflow boundaries. |

These are substantial improvements, but most PRs prove a local boundary and explicitly defer full media/export proof. Repeatedly deferring that proof creates a growing stack of individually tested changes with uncertain composition.[^16]

### 4.1 Too many representations can be mistaken for authority

The system has authored graph receipts, packages, project artifact status, listing/gate status, pipeline jobs, production-run lifecycle and diagnostics. These are not all redundant: several describe genuinely different dimensions. The problem is letting consumers infer one dimension from another.

For example, raw morpheuswire_projects.status remains an artifact mirror by design. Current code projects execution status from jobs and exposes the old value as artifactStatus. Repeated ready_with_active_authoring and ready_with_failed_authoring warnings show that the legacy mirror remains a source of ambiguity. They do not, by themselves, prove the latest Studio selector still displays the wrong state.[^17]

Similarly, production_runs.status = ready can mean preparation readiness while a current execution diagnostic says blocked. Deleting one because the names differ would destroy information. Name and type their meanings, then prohibit direct consumption of ambiguous legacy fields.

### 4.2 Model output carries unnecessary protocol obligations

The coverage identity correction and decision-summary mismatch expose the same pattern: paid semantic output is forced to reproduce server facts or repeated envelope data. Every extra copy is an avoidable rejection opportunity. Deterministic assignments belong to the runtime; creative meaning belongs to the model.

This does not justify silently accepting malformed story content. Separate a model-authored payload from a server-authored envelope and validate the combined object. Record raw response and the exact composition policy so historical replay stays accountable.

### 4.3 Observability can explain fragments but not every complete run

The newer execution tables held 160 spans across twenty pipeline jobs; every span had a media production_run_id. The semantic journal supplied additional story-phase evidence, but that was a separate join. Five unresolved native_execution_build_missing anomalies persisted for historical attempt projections. Missing history should stay unknown rather than be filled from the latest deployment.

The older workflow observability route still constructs a report from a local shadow ledger, manifest-derived stages, local inventory and limited telemetry. Its fallback behavior is unsuitable as the sole cloud production-readiness authority. It also stores local anomaly results during report construction. This is a migration target, not proof that every current observability tool is useless.[^18]

The immediate need is one owner-scoped incident view spanning authoring job, semantic submissions, accepted publication, production run, provider attempts, diagnostics and financial state. It should read existing durable records. The ratified sequencing currently defers broader tracing and inspector work until native recovery proof; widening that scope should be an explicit amended decision, not a new tracing platform introduced silently.[^19]

### 4.4 Test success is not a production compatibility policy

Current Morpheus CI is green. Upstream PR #130 reports 189 failing test/subtest identities unchanged from its baseline; #129 reports 187 prior failing identities. These are historical reported full-suite results, not a fresh full-suite run at #131. Baseline parity proves a patch did not add failures to that comparison. It does not establish that the shared producer contract is production ready.[^20]

The release-critical subset must be explicit and clean: semantic receipt reuse, source ownership, chronology completeness, publication, handoff, Director acceptance, recovery and export. Existing failures need classification, ownership and an expiry for quarantine. Passing counts cannot substitute for knowing which invariants remain unproved.

## 5. Recommended target architecture

Keep the existing deployment and persistence shape while making six boundaries explicit.

| Boundary | Authority and invariant | Implementation direction |
|---|---|---|
| Source admission | Canonical manuscript/source identities are distinct from pitch, attachments and derived documents. | Persist roles and hashes at intake; reject duplicate canonical bodies by policy; never infer source authority from file inventory. |
| Story publication | Story Atom owns entities, states, chronology, dialogue and accepted semantic receipts. | Produce one revision-bound publication manifest referencing the exact cloud checkpoint and required semantic acceptance. |
| Production admission | Morpheus checks current story publication, scope, approvals, pending edits and spend authority. | Use the existing operation contract and fenced transaction; failed preconditions return typed reasons before paid work. |
| Unit execution | Directors author the next visual operation; observers evaluate it; runtime enforces identity and money. | Preserve generate/edit/reuse → persist → observe → accept; only current accepted evidence advances continuity. |
| Studio projection | UI displays durable facts and submits commands. | One projection contract with explicit execution, publication, artifact, financial and action dimensions. |
| Release evidence | A release is an exact set of code, vendor, schema, prompts and capability proofs. | Record and promote the verified set together, then run the complete output-specific canary. |

The publication manifest is a typed handoff over existing authoritative data, not a new story database. It should bind source revision, authoring receipt/dependency revision, graph/checkpoint hashes, operation/scope, accepted subjects, schema/vendor identity, pending invalidations and required coverage counts. A preview manifest must be explicitly incomplete and never authorize spending.

Morpheus should acknowledge consumption of the exact publication revision in a durable event or existing command record. That receipt makes “Story Atom finished” distinguishable from “Morpheus accepted the correct output.” A cloud restore test must recover both sides and reject a changed pointer or stale fence.

### Film/video

Use the accepted story publication to derive adaptive coverage and exact FrameIntent context. Keep the initialization frame target as pacing guidance. Do not turn it back into per-scene quotas.

Each frame must retain its target chronology, relevant entities/states, selected references, exact prompt/semantic decision, raw provider output, observation and acceptance. The next frame uses the previous accepted evidence under the current continuity policy. Video applies the same principle with supported temporal inputs, locked dialogue and an executable duration.

Full audiovisual observation is a capability obligation for autonomous audiovisual acceptance. Current open #692 and #708 must be reconciled with the supported product scope; sampled video frames do not prove spoken wording, audio quality or full temporal continuity. Do not change an already approved autonomous product into per-frame approvals to conceal an implementation gap.[^21]

### Comics

Preserve Story Atom's page/panel narrative segmentation and allowed chronology mappings. Use the existing image execution machinery in panel mode. After panel acceptance, Page Director produces a durable PagePlan; the composer handles geometry, gutters and exact editable text. Export PDF/CBZ/ZIP/page images from current accepted panels and layout.

The operation model must distinguish these steps from film. Existing compatibility names may remain for archived projects behind a versioned adapter, but new comic execution should not depend on a film-only clip prerequisite. A mixed-scope project shares story truth while retaining separate film and comic completion facts.

### Recovery and commands

Use distinct outcomes: transport pending; response unavailable; outcome unknown; validation rejected; publication failed; stale prerequisite; insufficient funds; capability unavailable; owner input required; operator repair required. Attach allowed actions to the reason and current authority.

Prefer replay of persisted valid bytes and deterministic publication over a new model call. A new paid replacement needs the existing bounded authorization. Replays retain original model, prompt, contract, request identity, accounting and rejected history. A deployment must not reset repair budgets.

Studio should show what is preserved and who can act. A system-owned contract failure should not tell the user to revise their story. “Writing” should mean active semantic work; “Publishing” should mean persisted output is being committed; “Needs repair” should remain visible with usable content.

## 6. Release, infrastructure and operational design

Railway web and worker both have source.checkSuites = false. Current CI passed, so this is not evidence that this particular release was red. It is evidence that Railway is not waiting for GitHub check suites before deploying.[^2]

Do not simply enable Wait for CI on the current workflow graph. The post-deploy probe is itself triggered on push to main and waits for the pushed commit to appear on Railway. Railway documentation says Wait for CI waits for every GitHub Actions workflow run on the commit. Combining those behaviors introduces a circular wait: Railway waits for the probe; the probe waits for Railway.[^22][^23]

Recommended sequence:
1. Keep deterministic CI and vendor/schema checks as pre-deploy gates.
2. Trigger deployment only after that evidence is complete for the exact commit.
3. Trigger the live probe after deployment success through a separate release orchestration or deployment event.
4. Run an output canary and publish its evidence before public promotion.
5. Record rollback compatibility for application, schema, vendor and in-flight persisted contracts.

Inspect actual GitHub branch protection through an appropriately permitted connection. This audit received 403 from that endpoint and cannot assert whether the required checks are enforced. Do not repeat the September 10 “protection is off” note as a current observed fact.

The file railway.json specifies a Dockerfile build, /ready health check and 660-second drain; the service-configuration summary reported Railpack and a limited deploy block. Config-as-code may override the summarized settings. Confirm the effective deployment snapshot/build logs before describing this as an actual builder mismatch.

Align shutdown with transport semantics. A thirty-minute semantic provider window is longer than an eleven-minute drain interval. Durable deferred retrieval can make interruption recoverable; an unresolved synchronous call cannot automatically become safe to retry. An operator should be able to see unresolved submissions before changing the worker deployment. Test late-response persistence after lease loss separately from authority to publish acceptance.

Do not add replicas until the current ownership/lease path is proven under two competing workers. The observed workload does not justify infrastructure expansion by itself. First measure time in provider execution, validation, Storage, graph hydration, queue waiting and projection.

## 7. Cleanup plan

Cleanup should remove ambiguity while preserving historical contracts and financial evidence.

| Candidate | Evidence | Recommended action |
|---|---|---|
| Public backup table | Confirmed missing RLS and anonymous grants | Restrict/archive through a reviewed migration after dependency inspection. |
| Public privileged economy/maintenance RPCs | Confirmed execute grants and absent caller checks | Correct permissions and test with anon, authenticated and service roles. |
| Duplicated decision_summary | Exact validator reproduction and matching live diagnostic pointer | Version one summary field; compose compatibility representation mechanically. |
| Old workflow ledger/report path | Still imports shadow ledger and manifest/inventory fallbacks | Mark its scope clearly; replace production incident authority with durable joins before retirement. |
| Retired Railway variable names | MAPCOG, SPATIAL, NATIVE3D and SCREENWIRE names remain configured | Trace current reads and precedence; remove only proven unused names in a scoped config change. Values were not available here. |
| Old phase routing | Current worker still has numeric-phase compatibility branches | Route new operations by explicit identity and scope; isolate archived compatibility. |
| Stale architectural status prose | Director Semantics V2 note says not deployed, while #768 is merged and installed | Update current status and retain dated evidence separately. |
| Duplicate migration stamps | Same names appear under multiple recorded versions | Compare SQL/content and intended repair history; do not blindly rerun or delete migration records. |
| Historical holds | Old held rows span different billing modes | Reconcile, classify and preserve liability; no automatic bulk release. |
| Open #762, #760, #692, #708 | Export/event projection, Director authority and AV capability work remains open | Decide dependencies against current contracts, rebase and prove the behavior, or close superseded work with reasons. |

The older Deletion Ledger contains both an initial “safe to delete” list and later corrections documenting production importers. It specifically reverses several recommendations. Use its latest amendments and a fresh reachability scan. An unused-looking filename or an empty table is not sufficient deletion evidence.[^24]

A full repository-wide dynamic/import reachability census was not completed here. Confirmed defects and traceable stale surfaces are identified; unproved candidates should not be labeled dead or deleted wholesale.

## 8. Ordered implementation work packages

### A. Close privileged access boundaries

**Outcome:** public clients cannot invoke backend financial or maintenance mutations.

Implement an additive privilege migration for exact signatures; inspect the backup-table dependency; lock function search paths as needed. Verify all supported backend calls still work. Run advisor checks and role-level negative tests. Acceptance requires no anonymous or cross-tenant mutation authority and no change to historical wallet balances caused by the migration itself.

### B. Remove protocol duplication and fix failure taxonomy

**Outcome:** paid creative output is not rejected because it restated runtime bookkeeping differently.

Start with decision_summary, using a coordinated Story Atom change and exact Morpheus pin. Audit response schemas for other repeated server-assigned fields, using #767 as precedent. Replay the retained Lamp envelope offline/cloud-isolated against the proposed composition rule. Acceptance requires valid content reusable without repurchase, while actual stale identity, changed intent, unauthorized references and changed semantics still fail.

### C. Prove story publication and recovery

**Outcome:** the right complete story revision reaches Morpheus, and recovery preserves accepted work.

Use the existing clean Orchid run's cloud evidence; do not start another large project merely because the previous one is hard to inspect. Recover the first choreography rejection diagnostics, verify its authorized replacement lineage, then audit complete speech-to-chronology ownership, states, reveal order and accepted publication. Exercise restore with discarded scratch and conflicting publication/fence cases in staging. Acceptance requires zero missing/duplicate required speech ownership and no downstream spending on incomplete publication.

The compact Viewer preflight remains a purchase gate. Its reported 76,069-token estimate for 484 events against a 104,857 safety threshold is planning evidence from two reviewed samples, not proof that every long-form story fits. Record actual tokens and semantic coverage when the fresh whole-chronology call completes.[^25]

### D. Complete one film canary on the chosen release

**Outcome:** a user can finish a coherent film and resume it safely.

Start through the normal Studio wizard, observe progressive source/script/world results, approve the existing production scope, and prove at least two accepted frames with predecessor evidence. Continue through an accepted clip and an authenticated final export. Inspect actual output coherence, identity, lighting, dialogue, timing and continuity. Verify wallet settlement and cloud restart.

Contract tests must inject failures before and after provider acknowledgement, response persistence, acceptance and export publication. Live tests should use normal production behavior; do not induce ambiguous paid failure in production. Acceptance requires no unapproved second purchase, no rejected take becoming continuity, and a playable/downloadable final artifact.

### E. Complete the comic production path

**Outcome:** a user can finish and edit a composed comic.

Implement explicit panel/page operations and persist PagePlan using existing cloud and financial infrastructure. Validate exact lettering, reading order, speech attribution, panel membership and approved coverage exceptions. A panel edit must invalidate only affected downstream continuity/layout/export as defined by lineage. Acceptance requires a rendered multi-page comic, a valid export, targeted edit proof and empty-scratch resume. A wiki PDF cannot satisfy this gate.

### F. Unify runtime projection and incident explanation

**Outcome:** every screen and operator can explain the same current stop.

Expose a typed execution projection separate from artifact availability, story acceptance and financial status. Include reason, responsibility, legal actions, last accepted work and provider state. Consolidate current header/journey/activity selection and replace misleading generic failures. Preserve structured validator evidence; aggregate repeated mirror warnings instead of flooding logs on reads.

Honor the current instrumentation sequencing decision. Propose a bounded amendment if authoring incident correlation is needed before broader native-recovery proof. Acceptance requires identical current state across Studio surfaces and durable explanation after a worker replacement, without observability writes changing workflow or money.

### G. Make release promotion evidence-based

**Outcome:** only the tested release reaches supported production.

Restructure the CI/deploy/probe dependency graph before changing Railway gating. Record exact code, vendor, migration versions, prompt contracts and capability evidence. Classify upstream baseline failures and make release-critical invariants blocking. Rebase or close open conflicting PRs. Acceptance requires the exact deployed SHA to pass CI, live signed-in probe and the relevant output canary with restart proof.

### H. Retire proven stale compatibility

**Outcome:** fewer active paths and fewer misleading instructions.

After A–G stabilize their boundaries, run current import, route, configuration and data-consumer inventories. Move historical-only adapters behind explicit version boundaries. Remove only proven unreachable code/variables and obsolete diagnostic paths after replacement parity. Update Deletion Ledger, affected architecture notes and runbooks in the same PRs.

## 9. Product-ready acceptance matrix

| Area | Required evidence |
|---|---|
| Source integrity | Original source roles and hashes survive intake, publication and restore; derived pitch is not a second canonical manuscript. |
| Story completeness | Every required semantic subject accepted; exact speech/chronology ownership; no unresolved stale/pending edit bypass. |
| Handoff | Morpheus acknowledges the exact publication; incomplete or wrong revisions fail before paid execution. |
| Film continuity | At least two accepted frames, with exact predecessor evidence; rejected takes remain historical. |
| Video | Supported duration/input semantics, exact dialogue and required audiovisual review; accepted output continues correctly. |
| Comic | Panel art, accepted panels, PagePlan, deterministic lettering and final export all operate as ratified. |
| Money | Reserve/settle/release semantics verified by billing mode; unknown liability retained; duplicate submission prevented where the provider contract permits. |
| Recovery | Persist → discard scratch → new worker → restore → resume; stale fences and late-response behavior exercised. |
| UX | Partial usable content remains visible; status is truthful; system repairs do not masquerade as creative user decisions. |
| Security | Service-only mutation privileges, tenant isolation and private artifact access verified with negative role tests. |
| Delivery | Authenticated export works from Studio, bytes validated, correct current accepted assets included. |
| Release | Exact revision/pin/schema compatibility, CI, post-deploy probe and output-specific canary recorded together. |

One complete small canary is the minimum integration gate, not a reliability SLA. Follow it with a representative long-form source and an observation period under a declared supported workload. Define the workload and completion/latency targets before claiming scalability.

## 10. Evidence limits and implementation status

This audit inspected connected Railway status, logs, metrics and configuration; Supabase schema, grants, function definitions, jobs, semantic journals, media attempts, acceptances, diagnostics and outbox state; GitHub history and selected exact-revision source; and the current hosted CI/probe evidence. Thirty-four source/document files were materialized for focused inspection, with additional upstream prompts and metadata read through GitHub. Primary provider/platform documentation was checked for the recommendations that depend on it.

No production database writes, retries, provider calls, deployments or application fixes were performed by this audit. No new signed-in browser session was run; the existing current-SHA probe logs were inspected. The isolated summary-validator block was executed locally. Full repository tests, complete raw response replay, a new Storage cold-restore exercise and full-output visual inspection were not performed here.

Git cloning lacked local credentials; source inspection continued through the authenticated GitHub connection. GitHub branch-protection access returned 403. Railway connection values were not available, so variable presence is not evidence of effective values. Artifact references prove recorded persistence claims; this audit did not independently fetch and hash every referenced object.

These limitations narrow specific conclusions. They do not erase the confirmed RPC privilege problem, duplicate-summary failure classification, incomplete comic operation model, real current CI/probe results, or the absence of a verified current end-to-end production proof.

The practical priority is A, B and C, followed by a frozen-version film proof; complete comics and release controls as explicit deliverables. Infrastructure expansion and broad deletion should follow demonstrated ownership and recovery correctness.

## Sources

[^1]: House-Epoch/morpheus-wire, live /version and /ready at [app.morpheuswire.io](https://app.morpheuswire.io/version), September 13, 2026; exact code commit [e1351953e29e](https://github.com/House-Epoch/morpheus-wire/commit/e1351953e29e6c6bce6c6350c41782829f359eba).
[^2]: Railway, private project morpheuse-wire, project 20c05602-a62b-42ce-88a0-dddac63a07a2, production environment 8a9f7113-32e4-427e-b0cb-b4e25b7a6cef; connected status, configuration, 24-hour metrics and deployment logs inspected September 13, 2026. [Project dashboard](https://railway.com/project/20c05602-a62b-42ce-88a0-dddac63a07a2).
[^3]: Supabase, private morpheus-wire project ecemhjaqlfzbirxwtudc; read-only SQL against morpheuswire_pipeline_jobs, semantic_submissions/events, production_attempts, production_frame/clip_acceptances, production_runs, run_diagnostics, execution_spans/outbox, project_exports, credit_holds, worker_health_signals and pg_stat_activity. Census cutoff approximately 2026-09-13 01:54 UTC. [Project dashboard](https://supabase.com/dashboard/project/ecemhjaqlfzbirxwtudc). Exact incident IDs and query dimensions appear in this report; results are private account evidence.
[^4]: House-Epoch/morpheus-wire, [CI run 34730751266](https://github.com/House-Epoch/morpheus-wire/actions/runs/34730751266), [post-deploy probe 34730751217](https://github.com/House-Epoch/morpheus-wire/actions/runs/34730751217), and [Deploy runbook at inspected revision](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/03-runbooks/Deploy.md).
[^5]: House-Epoch/morpheus-wire, [semantic submission host](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/pipeline/storyatom/submissions.py), especially Journal.complete; [PR #779](https://github.com/House-Epoch/morpheus-wire/pull/779).
[^6]: House-Epoch/morpheus-wire, [Semantic Submission Recovery](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/01-architecture/Semantic%20Submission%20Recovery.md).
[^7]: xAI, [Deferred Chat Completions](https://docs.x.ai/developers/advanced-api-usage/deferred-chat-completions), accessed September 13, 2026. One-time retrieval and 24-hour retention.
[^8]: House-Epoch/story-atom, [direction validator at deployed pin](https://github.com/House-Epoch/story-atom/blob/f609fbcd5a1379746f35a9912668bff075060bf5/storyatom/contracts/direction.py), validate_direction; House-Epoch/morpheus-wire, [decision boundary](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/pipeline/directing/decision.py). Isolated equality-block reproduction performed during this audit.
[^9]: House-Epoch/morpheus-wire, [PR #767](https://github.com/House-Epoch/morpheus-wire/pull/767); House-Epoch/story-atom, [PR #124](https://github.com/House-Epoch/story-atom/pull/124).
[^10]: House-Epoch/morpheus-wire, [accepted frame metadata](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/pipeline/production/frame_metadata.py) and [Director Semantics V2 note](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/01-architecture/Director%20Semantics%20V2.md). Note contains historical implementation-status prose that is superseded by deployment evidence.
[^11]: House-Epoch/morpheus-wire, [ADR-012](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/04-decisions/ADR-012%20Comic%20panel%20and%20page%20direction.md), [ADR-013](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/04-decisions/ADR-013%20Sequential%20Director%20production%20without%20creative%20budget%20plans.md), [ADR-014](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/04-decisions/ADR-014%20Progressive%20Studio%20project%20journey.md).
[^12]: House-Epoch/morpheus-wire, [operation contracts](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/pipeline/storyatom/operation_contracts.py), [worker](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/workers/supabase_pipeline_worker.py), [MS Comic Panel and Page Direction](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/01-architecture/MS%20Comic%20Panel%20and%20Page%20Direction.md).
[^13]: House-Epoch/morpheus-wire, [MS Production Workflow Proof](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/05-reports/MS%20Production%20Workflow%20Proof.md), dated incident entries.
[^14]: Supabase private project ecemhjaqlfzbirxwtudc, security advisor report at 2026-09-13 01:50 UTC and direct pg_class/pg_proc privilege and function-definition inspection. No privileged function invoked. [Security advisor](https://supabase.com/dashboard/project/ecemhjaqlfzbirxwtudc/advisors/security).
[^15]: Supabase, [Database Functions](https://supabase.com/docs/guides/database/functions) and [Row Level Security](https://supabase.com/docs/guides/database/postgres/row-level-security), accessed September 13, 2026. Privilege and RLS remediation principles.
[^16]: House-Epoch/morpheus-wire, [main history](https://github.com/House-Epoch/morpheus-wire/commits/main/); merged PR summaries [#751](https://github.com/House-Epoch/morpheus-wire/pull/751), [#757](https://github.com/House-Epoch/morpheus-wire/pull/757), [#758](https://github.com/House-Epoch/morpheus-wire/pull/758), [#759](https://github.com/House-Epoch/morpheus-wire/pull/759), [#763](https://github.com/House-Epoch/morpheus-wire/pull/763), [#765](https://github.com/House-Epoch/morpheus-wire/pull/765), [#766](https://github.com/House-Epoch/morpheus-wire/pull/766), [#768](https://github.com/House-Epoch/morpheus-wire/pull/768), [#769](https://github.com/House-Epoch/morpheus-wire/pull/769), [#770](https://github.com/House-Epoch/morpheus-wire/pull/770), [#771](https://github.com/House-Epoch/morpheus-wire/pull/771), [#772](https://github.com/House-Epoch/morpheus-wire/pull/772), [#774](https://github.com/House-Epoch/morpheus-wire/pull/774), [#775](https://github.com/House-Epoch/morpheus-wire/pull/775).
[^17]: House-Epoch/morpheus-wire, [Runtime Projection Consistency](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/05-reports/2026-09-12%20Runtime%20Projection%20Consistency.md), [#776](https://github.com/House-Epoch/morpheus-wire/pull/776), [#777](https://github.com/House-Epoch/morpheus-wire/pull/777), and private live logs.
[^18]: House-Epoch/morpheus-wire, [observability route](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/web/routes/observability.py), [workflow report builder](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/observability/workflow_report.py).
[^19]: House-Epoch/morpheus-wire, [Canonical Execution Trace](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/01-architecture/Canonical%20Execution%20Trace.md).
[^20]: House-Epoch/story-atom, [#129](https://github.com/House-Epoch/story-atom/pull/129), [#130](https://github.com/House-Epoch/story-atom/pull/130), [#131](https://github.com/House-Epoch/story-atom/pull/131), reported validation status.
[^21]: House-Epoch/morpheus-wire, open PRs [#762](https://github.com/House-Epoch/morpheus-wire/pull/762), [#760](https://github.com/House-Epoch/morpheus-wire/pull/760), [#692](https://github.com/House-Epoch/morpheus-wire/pull/692), [#708](https://github.com/House-Epoch/morpheus-wire/pull/708), inspected September 13, 2026.
[^22]: Railway, [Controlling GitHub Autodeploys](https://docs.railway.com/deployments/github-autodeploys#wait-for-ci), accessed September 13, 2026.
[^23]: House-Epoch/morpheus-wire, [post-deploy workflow](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/.github/workflows/post-deploy-probe.yml). Circular dependency is an architectural inference from the workflow and Railway's documented waiting behavior.
[^24]: House-Epoch/morpheus-wire, [Deletion Ledger](https://github.com/House-Epoch/morpheus-wire/blob/e1351953e29e6c6bce6c6350c41782829f359eba/docs/02-redesign/Deletion%20Ledger.md), including its later corrections.
[^25]: House-Epoch/morpheus-wire, [#778](https://github.com/House-Epoch/morpheus-wire/pull/778); House-Epoch/story-atom, [#131](https://github.com/House-Epoch/story-atom/pull/131). Capacity estimate is reported preflight evidence, not a completed long-form output measurement.


## Historical preservation in PR 847

Imported from PR #780 at `a6605922054ae57e3e23a7174ad6aa645b088a70`. The original evidence cutoff and observations above remain historical. They were not re-executed during consolidation. See [[2026-09-15 PR 847 Consolidation]] for current implementation and test scope.
