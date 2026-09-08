---
tags: [type/report, project/morpheus-wire, verification]
updated: 2026-09-06
---
# MS production workflow proof

This is an in-progress record of the actual deployed Studio workflow. Successful
provider transport, structural validation and deployment health do not establish
accepted story quality. The final image, clip and export stages remain to be
recorded below after their real production execution.

## Installed foundation

Story Atom #101 and #102 landed on main; the installed vendor pin is
`922733908295abfddccc1337b96aeb3da765567d`. Morpheus #675 landed as
`46b042dc3d77ef02379f9959d24c6ac351c7be9f`, and both production Railway
services deployed that commit. All fourteen director migrations through
`20260905190000` were applied before rollout.

The required production probe passed with no skips: three authenticated smoke
checks, gateway p95 at most 737 ms, zero gateway event-loop stalls, and a fresh
worker heartbeat matching the gateway version and vendor pin. The evidence is
in the central project logs under `20260906-030917_*`.

## Native Studio and reference verification

The dedicated test owner opened The Brass Key — Full Browser Proof 20260905 in
the native Browser. Production budget bootstrap returned HTTP 200 at
03:13:16 UTC, request `1Hd2ClrITdmHBHRKnPRhug`. All reference plates loaded;
cast, prop and location views and full location previews were inspected, with
no browser warnings or errors. Screenshots are in the central logs under
`20260905_director-continuation/production-*`.

The source extent repair is recorded separately in [[Source Extent Repair]].
The old sixth derived frame still names undeclared `xtr_clerk_harbour`.
Canonical `cast_clerk`, `age_clerk_adult` and
`state_clerk_working_at_counter` exist, and `crd_dockworkers` remains a distinct
crowd. New coverage must preserve both canonical subjects; this record does
not treat the old frame's unresolved alias as repaired generated output.

Preflight exposed an importer defect: the legacy uploader normalizes repeated
underscores in Storage keys, but the importer required the literal project ID.
Commit `5af9f229` binds the exact writer-derived key, current project-owned
index, metadata, collision absence and bytes. Real ledger and clerk plate
reads passed those checks on 2026-09-06 at 03:30:48 UTC; no provider request
was involved. Evidence: `20260906-normalized-reference-*` in central logs.

Commit `6bc55cfd` also forwards the approved Studio preparation instruction
into every source-owner phase. Previously the consent reason was stored but
never supplied to those calls. Twelve owner-boundary checks pass, including
exact restoration of historical paid inputs that did not include a brief.

## Higher-resolution provider proof

A separate real-wallet run `2f2515ea-52fc-48f0-98b9-b1224added1e` bought two
four-second xAI outputs under a $3 cap. It made no image or reasoning calls.

| Request | Profile | Actual raster | Actual duration | Provider invoice |
| --- | --- | --- | --- | --- |
| `21a025b3-33a0-930b-8adf-f6ba50cf1997` | `xai_i2v_1080p_native_v3` | 1920 × 1088 | 4042 ms | $1.01 |
| `504d8928-119a-95c4-91b9-b43748afd225` | `xai_r2v_720p_native_v3` | 1280 × 720 | 4042 ms | $0.58 |

Both have 24 FPS and an audio stream. Their initial purchased request records
and diagnostics remain immutable. Both complete video/audio streams decoded
successfully twice from fresh cloud reads under the stricter source-bound
geometry policy. The separate audits are
`74dda092-25d5-50ed-9fcc-bfbf5e22e850` and
`e7d92f6c-01f1-5f0c-b97c-90e61651d8f5`. These are transport fixtures,
not accepted Brass Key clips.

Registry `ms-executor-20260905-jpeg-xai-quality-v2` is active in
Supabase and selected on both production services; the #679 checks below
confirm the actual deployed selection.
Its exact evidence and seven-day expiry are recorded in [[MS Executor Renewal]].
The combined follow-up passes 332 director tests under the upgraded deployed
dependency versions, with unchanged Python sources throughout the run. An
additional 66 legacy video handler/pricing/routing tests pass. Central evidence
is `20260905-ms-followup-upgraded-eb5437ae.*` and
`20260906-quality-legacy-handlers.xml`.

## Remaining live proof

The native owner authorized run `b1c71e04-fd7f-4c5b-95e7-7bec27800e82`
with $40 provider cost, $10 repair reserve, six exact frames, 18 image and
18 video attempts, 100 agent calls, 240 generated seconds and 60 final seconds.
Each target has at most three attempts, with three response repairs and two
coverage replans. Every frame requires review; framing and bounded clip timing
were explicitly approved. The exact brief is retained in the owner consent.

The first real preparation job `b13388f5-5c5a-44be-9927-bae9efed1515`
was claimed by Railway production at the deployed revision. It persisted the
repaired source and graph, imported the catalog and saved the complete owner
request. It then stopped before any paid attempt because the installed SQL
reservation guard admitted only `:director`, excluding both `:owner` and
`:observer`. The durable diagnostic is
`f265fa9a-940d-5c21-ad85-421399984d71`; committed cost and holds remained zero.

Migration `20260905200000_ms_reasoning_request_families.sql` fixes both
reservation and settlement gates, retaining all other authority, tariff,
receipt and replay checks. It passed six isolated hosted PostgreSQL checks
using the actual captured owner request, plus fifteen board SQL tests, and
was applied to production on 2026-09-06 at 04:01:51 UTC. Its reviewed SHA-256
is `0983fd6818274d312708e442d4796ef21614ea385afba11bd75d51448952b85f`.

The same native run exposed that the primary gateway workspace route skipped
the current production projection. Commit `7e5786ba` overlays current cloud
acceptances after cached authored data and clears legacy media for an empty
active plan; 72 gateway/output checks pass. Commit `123a6598` adds safe
failure call locations and HTTP status without response bodies or locals;
20 runtime checks pass. These changes landed in #677 as
`4f2f40e3f6f65766e3a36e9861f4ca4d587ae9de`. Both production services deployed
that revision. The 04:12:17 UTC probe passed all three authenticated checks
without skips, all twenty gateway samples returned HTTP 200 under the latency
budget, and 136 web log records contained no gateway event-loop stalls.
The exact worker heartbeat and Story Atom pin matched the gateway.

Native Studio then showed zero current frames and disabled exports, matching
the current cloud run's zero slots and acceptances. The original location
lightbox exposed a separate preview defect: it displayed a 320 × 320 crop of
the 1376 × 768 reference. The follow-up uses the original full-object preview
with contain sizing; the real DB-connected local Studio displayed all edges
at 640 × 357. The grid thumbnail remains cropped. Production verification of
this preview change follows its deployment.

## Provider storage failure and explicit replacement

The same native preparation resume submitted one source-owner request,
`3040329c-256a-508f-b71a-87c2d0132e16`, with all fourteen original PNGs
(9,851,293 bytes), complete task context and `store: true`. It reserved
$2.598304 and committed no known provider cost. The provider assigned response
`376034f5-f46c-9eec-8a31-b3f1d9c448e7`, streamed output, then returned its exact
response-storage-size error without a terminal response or usage. The retained
HTTP 200 SSE evidence is 1,228,043 bytes. A later GET of that same response
returned 404. This was a provider storage failure, not the local 300-second
timeout. Evidence is in the central `20260906-044143_*` diagnostic record.

The follow-up classifies only that exact checksummed stored failure and parks
automatic recovery for owner action. It never accepts partial deltas, discards
the receipt, switches off provider storage or releases the unknown charge.
An explicit same-ID lookup remains available for later operator reconciliation.

Migration `20260906220000` adds an immutable original-to-replacement
authorization. The authenticated owner must acknowledge the unresolved charge
and give a reason in Studio. The service binds the current run, source revision,
idle cloud queue/fence, exact original receipt and diagnostic bytes. A separately
authorized attempt consumes the existing repair budget and attempt caps; the
original liability remains independently recoverable. A mapping alone neither
submits a request nor changes accounting. Automatic run recovery may pass the
mapped liability while continuing the distinct authorized request.

The new reasoning image transport signs the original immutable cloud
objects, preserves their full ordered manifests and all text context, and
retains the exact signed request for recovery. It never renews URLs on replay.
A new POST requires sufficient remaining URL validity. The real fourteen-image
stored-response proof passed at $0.360760, including exact complete assistant
messages and usage from same-ID GET and fresh-process cloud recovery. Both raw
responses remain retained; GET omits the streamed reasoning item and normalizes
metadata. [[MS Reasoning Cloud Image Transport]] records the complete evidence
and the distinction from public-wallet or story acceptance proof.

The follow-up release activates this transport only for new Grok 4.6 attempts.
Original request transport, model, tariff, output limits and usage attribution
remain immutable. A separately authorized lineage stays authoritative even if
the original request later settles, and a proven pre-POST Stop keeps descendant
reservations within the repair caps. The production reasoning total deadline is
3,600 seconds, with a further 300-second URL-validity margin; same-ID recovery
has its separate 60-second HTTP deadline. These changes do not reclassify the
original provider storage-size error as a timeout.

Both additive migrations, `210000` for append-only cost corrections and `220000`
for replacement authorization, were applied in order. Hosted rollback checks,
exact real-row financial comparisons, concurrent-work guards and service-only
ACL checks passed. The original Brass Key attempt, usage identity and $2.598304
hold remained unchanged, with zero replacement mappings at the postcheck.

The combined MS suite passed 410 tests, Studio passed 496 tests plus its build
and lint, and 16 actual PostgreSQL-engine checks passed. Subsequent activation,
GET-only, route-conflict and lineage regressions passed separately. The 28
vendor-pin checks match Story Atom main at `922733908295abfddccc1337b96aeb3da765567d`.
GitHub Actions could not start because of the account billing/spending block;
the user authorized admin merge. The follow-up landed in #678 as
`d3b2c4e5f1834b4d4456806abc904608a8076900` and both production services deployed
it. The 05:11:19 UTC verification passed all three live checks without skips,
gateway p95 at most 810 ms, 262 web log records with zero gateway event-loop
stalls, matching Story Atom pin and a fresh worker heartbeat. Central evidence
is `20260906-051119_*`.

## Authorized replacement reservation gap

Native Studio on #678 displayed the complete location reference at 640 × 357,
zero current frames and disabled exports. At 05:17:58 UTC the owner filled the
replacement reason, checked the explicit unresolved-charge acknowledgment and
clicked Authorize replacement and continue once. The button remained disabled
until both inputs were present and disabled while saving. The cloud recorded
the immutable authorization and queued the same production run.

The worker then stopped at 05:19:01 UTC before reserving or posting the new
request. Diagnostic `e6650aa3-35dd-50d8-84b6-5f55314e63c4` located the HTTP 400
at the paid reservation RPC. A rollback-only replay of the exact new cloud
request confirmed `production_target_attempt_unresolved`: the underlying
reservation rule still rejected the explicitly mapped original attempt.
The original attempt and $2.598304 hold remained unchanged; no replacement
provider call or additional committed cost occurred.

Additive migration `20260906221000` permits only the exact authorized lineage,
preserves unresolved ancestors and the spending/attempt/fence guards, and
supports a proven pre-submission Stop without creating arbitrary identities.
Nineteen actual-migration tests, nine isolated hosted lifecycle checks and an
exact real-request rollback passed. The reviewed migration was applied at
05:42:50 UTC. Its SHA-256 is
`4ac4b523d24d4f26765f6416baff6329ea4118f3df97c8eb909128c2b7dd8346`.
This is separate from #677's owner/observer request-family correction.

The same native inspection found that the header Retry action queued a generic
retry rather than opening production recovery. Commit `c159fae3` routes an idle
current MS plan needing input to its production dialog; 13 navigation tests
pass. Commit `ee9cf322` gives cloud-operation failures a safe operator action
while preserving redacted diagnostic type/location; 25 runtime/recovery tests
pass. Commit `84a0f6a8` uses the complete available image in prop, base-location
and frame lightboxes; Studio build and targeted lint pass. These changes
landed in #679. The native recovery control was verified after its deployment
as recorded below; this note does not infer native verification for every
lightbox from that control check.

Actual full character previews confirm that Ivo's exchange coat is charcoal
while his holding pose is navy, and the holding pose does not clearly retain
the prop plate's round blue tag. The prop plate adds lettering absent from the
source. These are unresolved visual choices for the authored visual review,
not accepted final-story output. Screenshots are retained under the central
`20260905_director-continuation/production-*` records.

## Deployed replacement, accounting and pending visual review

#679 landed as `f0b8d98a4fc9e845bef1d2d41ff18f126275707a` at 05:44:22 UTC.
Both production services deployed that exact commit with the quality-v2
executor. The 05:49:36 UTC full no-skip probe passed all three authenticated
smokes in 45.9 seconds; all twenty gateway samples returned 200, route p95
was at most 802 ms, and 420 production web log lines contained zero gateway
stalls. Gateway/vendor pin and fresh worker heartbeat matched. The test
account completed sign-out before native browser control returned to the
operator. Evidence: `20260906-054936_deploy-verify-summary.md` and the matching
`*_final-deployment-readiness.json`, `*_post-deploy-probe.*` central logs.

In a new native production tab, the header Retry control opened Production
settings without enqueueing a job. The existing $40/$10 caps, original hold
and immutable prior diagnostic were shown. The owner clicked APPROVE
PREPARATION once using the existing replacement mapping. The corresponding
stage POST returned 200 at 05:53:11 UTC, request
`6D1wBdPfS4CBORG_6WHkDg`. The same job was claimed under fence 50 by the
matching production worker, correlation `fe15acdf74424d74904dcebd2f2425b3`.

Replacement `6c0c6bcc-9e5e-5fdf-9114-fa1625b465cb` reserved and submitted
with `repair=true`, `purpose=contract_repair`, and new usage job
`9417f5d1-ef2c-4109-8314-841020e9d4a4`. Its immutable request preserves the
original full input digest, source reference, target, revisions and model
parameters while supplying all fourteen original images through recorded
cloud URLs. It retains `store=true`, `stream=true` and disabled truncation.
The provider response was `71137eb8-ef7e-97b9-81b7-62db585cdb2b`.

The replacement completed at 05:57:39 UTC and settled **$0.358468**: 146,646
input tokens, 5,584 output tokens, 512 cached input tokens and 5,236 reasoning
tokens, with the actual provider invoice retained. The public wallet recorded
exactly one 11-credit settlement, transaction
`b58ee3df-0500-4121-932a-af7a0cff97fd`, and marked the replacement usage
succeeded. The original submitted attempt, provider ID and usage job remain
unchanged with **$2.598304 held** and no original settlement transaction.
The replacement's success does not waive that independently recoverable
liability. Evidence: `20260906-live-replacement-input-audit.json`,
`20260906-055337_native-replacement-resume-verify-summary.md`,
`20260906-055857_native-production-run-observation.json` and
`20260906-060033_native-production-run-observation.json`.

The worker published a real pending look review,
`3709d7bd-4082-5104-9d4a-9743fc3ed3b4`, then released the fence and paused.
Its draft bible is `61890065-4756-54e5-8271-f01d7a03b762`, SHA-256
`8566a829e37abd8ca7c896731dd30b969487247dca53c68db2aed01cb41c5324`.
Independent read-only preflight with the next pinned SDK
`51043b819dbd67cc40c7a8c0dea5d19b6fdf7907` finds six blocking issues: each
of three scene overrides changes a locked field and uses a scalar string
for an append requiring an array. The fields are lighting, animation and
forbidden treatments. The draft also retains six unresolved visual decisions.
It has not been approved. Exact source and draft evidence is in
`20260906-live-look-review-preflight.json` and
`20260906-live-look-source-facts.md`; the latter records all eleven chronology
moments, both exact dialogue lines and the canonical cast/state identities.

The next application release is still pending. Its semantic look safeguards,
new SDK pin and directory progress correction must not be treated as deployed
by this record. Ordered migrations `20260906230000` (finite operator AV audit)
and `20260906233000` (run-wide reasoning purpose caps) were separately applied
at 06:10:47 UTC after hosted rollback and exact-file CLI checks. Installed
function composition, service-only permissions and unchanged owned
run/budget/attempt/review/usage/wallet facts were verified; the AV authorization
table remained empty. This is schema proof, not an AV provider invocation or
acceptance. Central evidence is
`20260906-av-purpose-hosted-migration-preflight.json`,
`20260906-av-purpose-production-migrations.json` and
`20260906-av-purpose-production-postcheck.json`.

The pending bible also has a separate rendering constraint: serializing just
its `approved_look` values consumes 11,355 characters, while each eligible
frozen video profile permits 4,096 for the entire renderer prompt. SDK validity
alone cannot establish renderability. The follow-up release reports both
results separately, binds the capacity check to the exact bible and frozen
executor, and requires explicit owner repair before new frame spending. It
does not shorten source material or silently discard visual constraints.

The follow-up backend suite at `5ed30b20` completed with 3,785 passes, eight
skips, one deselection and one failing registry test. The missing workspace
event was independently reproduced on `f0b8d98a`; the new directory event
needed registration too. Both are registered by `c14a73fb`, and all nine
registry/workflow-observability rechecks passed. GitHub Actions could not start
the hosted job because of its account billing/spending limit; this is not a
green hosted CI result. Subsequent focused review checks cover the changed
recovery, renderer-capacity and audiovisual boundaries. Live validation of
these changes remains a required deployment step.

The continuing run must record its reviewed visual bible and plates,
complete canonical coverage, ordered frame
acceptances, director renderer/input explanations, full clip/audio review,
cloud resume evidence and accepted export. Until those results are recorded,
the entire generated-story workflow is not claimed complete.

## 2026-09-07 authoring retry routing

The live Orchid video retry (correlation `1dd5412e26744d48bd745ed739b96b49`) was remapped from script_generation to reference_build because both use phase 5. Its incomplete authoring package then prevented reference pricing, creating a recovery cycle. Reference prerequisite routing now applies only to frame_generation; script_generation retains its authoring-only bridge operation and existing revision, queue and accounting fences. The unspent production plan 769edbb8-b504-40cd-afa0-3b832181f214 was closed through Studio at version 3 before recovery.

Automated validation: 65 gate, worker-route and worker-bridge tests pass on Python 3.12. No migration. Live generation and exports remain unproven; deployment and recovery verification follow.

The next worker attempt (3052bbb0e17543f4bcf23b19409eb21d) exposed the matching worker prerequisite cycle: references_complete was false even though the current checkpoint had already completed every stage-three authoring call and started later waves. The worker now admits that exact authoring-tail recovery using the same checkpoint/package evidence as stage-three reuse. Initial authoring still requires references, stale or incomplete authorship cannot use this path, and active/failed reference producers remain blocking. Reference readiness is never marked complete by this recovery. 100 checkpoint/worker tests pass; live rerun pending.

### 2026-09-07 dialogue source recovery — preparation, not export proof

Live run d49bbce5-5cb6-41cd-823a-f1620399ba2c is blocked before media spending by SOURCE_DIALOGUE_MISMATCH (diagnostic bd5e1d36-036d-5242-bfb8-ca0e5341a69e). A census of cloud checkpoint 04dad6d9551ea6816683b0c15c7bd05b614b36521fad7b6d811eff6b8acc6e9e found 161 invalid dialogue source claims. Repairs use the existing multiple-span format, preserve identity and original source, restore omitted words and punctuation, and exclude narrator attribution from quoted speech. The unchanged source contract validates every proposed repaired line.

A disposable rehearsal hydrated from Supabase applied those exact proposals, rebuilt selected speech chunks and preserved all prior authoring-call rows. It produced 1,717 nodes (seven additional mechanical speech chunks) and correctly marked 217 downstream records stale. This rehearsal made no live checkpoint mutation and bought no media. Live publication, renewed authoring, video render/export, and comic proof remain outstanding.

PR746 (f81fd41f) deployed the earlier producer admission fix. Required live post-deploy probe passed 3/3 signed-in smoke tests; detailed latency and event-loop evidence is in the central 20260907-orchid-proof log directory. This validates deployment health, not generation/export.

### Live source recovery and size-contract correction

Repair 54b80df4-790d-436e-b1fc-d441e3e5e6f9 published the exact reviewed dialogue repair. The first post-publication rehydrate stopped because its SQLite audit history grew to 32,739,328 bytes, above the legacy 32,000,000-byte document cap. The immutable receipt prevented replay. Recovery now distinguishes bounded SQLite checkpoints (128 MB) from source/JSON documents (32 MB), and validates the same bound before publishing artifacts and when rehydrating them.

The same repair resumed as verified_existing with scratch_discarded=true, using proof artifact 445c6c94-1c2d-53de-aee5-b10ce75f8ae2 (SHA bec3c5b0b9a62084c63b662be73fe8b203fc2a52f701b0ecdb3afc0df724ab08). Checkpoint SHA is 7a0af87c7f04fd461708618a154fc7934eb02401e3ba78eb0c400caf29646a9f. Both old video plans are closed and unspent. This is live cloud repair/recovery evidence, not a completed video or comic export.

Validation: 36 repair tests passed, including matching write/read limits, unchanged source-document limits, and refusing oversized checkpoints before download or publication.

### Gateway recovery read boundary

The first normal outline retry on a449b3c0 returned 409 before spending because its eligibility helper looked for worker-only store.db in a gateway scaffold. The gateway hydrates the durable graph projection. The helper now reads that projection inside story_atom_graph_read_scope and runs through asyncio.to_thread; worker execution still derives its wave frontier from the complete checkpoint. Exact source-repair staleness and absence of an earlier unfinished source wave remain required. 41 recovery and route tests pass. This fixes the read-boundary cause; the refused request did not purchase authoring.

## Producer facts do not complete artifact tails — 2026-09-08

The live Orchid comic proof exposed a failed script PDF being marked complete by its frame consumer solely because beats_compiled was true. Consumer prerequisites now use that fact without changing the producer row, preserving artifact failures and retry eligibility. Historical script rows carrying the exact reconciliation result may use the normal version-checked retry route; a later actual producer result removes that eligibility. No paid request, charge or immutable manifest is rewritten.

Validation: 121 worker and recovery-route tests pass. Live discovery: comic frame job242682b7-26ab-4f6d-8c5f-acad8d3fce78 was cancelled before subprocess spawn. Script retry initially returned409 because consumer reconciliation had replaced its error with complete. Full media/export proof remains outstanding.

## 2026-09-08 cost and recovery proof

Cost updates are live at9f05ef2b03b4a7140af1257dd4de8ed6ed0693b1 (PR752). The saved Astra response, token-usage row948e158b-7037-4d36-b1dd-02f97a56845b and regenerated Story Atom report agree on $0.811193. Cloud proof artifact3c71c384-84e6-579d-8f7b-9dece4460da6, SHA0340c209eea4a04da817594e45e2f76ce8e7cbd7af89c422e272c519631de2e9. No provider call repeated. Deployment probe passed: p95 at most859ms, zero gateway stalls, three signed-in smoke checks.

Comic script recovery completed at00:11:25Z, correlatione36c5b764daf495599b9710c4d15b548, without new token calls. Its cloud comic wiki artifacteff355cd-791f-4b34-800a-bdb732195738 parses538 pages and first-page rendering is legible. This is a story wiki, not the final rendered comic.

The authorized adaptation agent reported no writes because it could not resolve records. Direct live tool calls subsequently resolved cho_0001, Mei and go-board nodes. Clarify locate_change's literal lookup contract and require index/node inspection before an edit; no semantic search implementation is claimed. Focused chat/project-tool tests:21 pass,1 skipped. Full comic/video render and export remain unproven.

## Observed edit actions — 2026-09-08

The second live adaptation attempt resolved its named nodes but still made no edits. Its graph listing used an invalid query argument. The deeper cause was generate_with_action_plan: all actions were authored before any result was observed, followed only by narrative synthesis. The agent could neither use discovered data nor repair a failed query within that pass.

Replace that single-shot path with bounded single-action planning, complete accumulated tool observations, validation against offered tool schemas, and a limit summary. Authorization and durable writes stay in the existing executor. Unit proof covers read → invalid arguments → corrected write → verification, unoffered tool rejection, and the action limit.32 focused action/structured-output/receipt/retry/chat tests pass. Live adaptation and media proof remain pending.


## 2026-09-08 live billing summary correction

Native Studio billing showed zero monthly credits and cost while listing paid September usage. The summary read only retired stage holds (latest live hold dated August 30). The current wallet ledger instead contains 6,678 September credits debited. Additive migration `20260908005000_monthly_usage_ledger.sql` aggregates wallet transactions, recorded token/media provider costs, pipeline job starts, and both historical and current unsettled reservations. Grants are excluded; no financial rows are rewritten. At validation the live RPC returned 245 jobs, 6,678 credits, $226.0979871 recorded estimated provider cost, and 16,617.35 credits in unresolved reservations. These are account-wide figures, not the Orchid project totals or an invoice reconciliation.

Gate-edit agent calls also bypassed the existing attributed usage-job wrapper. They now use the same usage context and idempotent postpaid settlement path as execute chat. Automated evidence: 27 focused accounting/runtime tests and TypeScript compilation pass. Live deployment/browser verification follows separately.

The observed action loop deployment da2f6d2ef37d passed the required latency/stall/signed-in smoke probe. Comic edit correlation 987c381ce69b4bd6aaa9688f6c7347b9 completed its agent execution after 356 seconds, writing ten cloud ask records and a new projection (SHA d87adf88d302c999ca4bf1a34e1fbcdbfb42ab9407d56e0c404648ddfff6b7a1). The HTTP response was non-JSON before completion; it was not retried. Ask 0010 corrects cho_0001 from [106,105] to [103,105]. The asks remain pending canonical application; this does not prove rendered pages or exported video.


## Live attributed edit cost proof (2026-09-08)

Deployment c0e80980b224 passed the full post-deploy probe (maximum gateway p95 775 ms, zero stalls, three signed-in smoke checks). Native Studio Billing showed 6,678 monthly credits, 245 pipeline jobs, and 16,617.35 unsettled reservation credits, matching Supabase. Recorded provider cost increased as new calls landed.

Comic edit usage job a88d19bd-182d-482d-977b-84ae58b50889 succeeded; six Grok 4.6 calls recorded $0.179856 and settled six credits in transaction 340bfd7f-8b0e-43b0-b0db-f7e950d9a00b. HTTP 200 returned the focused ask_0011 edit. A fresh Railway process repeated settlement from durable state: no_delta, already_charged=6, charged_credits=0, balance unchanged at 9181. No provider generation was repeated. This proves agent edit attribution and settlement idempotency, not an image/video export.

The response exposed a stale one-credit quote appended before settlement. The runtime now replaces that exact generated footer with the cumulative wallet settlement; it no longer exposes the quoted combined job total as actual. Ten focused runtime/billing tests pass, including zero-delta settlement replay retaining the original six-credit display. This follow-up still needs deployment verification.


## Cold-pod edit approval regression

After the cost proof edit, native Reference continuation returned 409 (correlation e2486340f5e04fe6b651c15d0a15a97a) because the durable project row had lost all earlier approvals. The gate-edit route used the pod workspace cache and then replaced every approval column. The earlier saved live response (comic-adaptation-response-lookup-fixed.json) retained original outline, entity and reference timestamps, while comic-cost-tracked-edit-response.json had an empty mapping. The route now refreshes durable approvals before any revocation/write. Sixteen focused route/runtime tests pass, including an empty-pod test that preserves prior timestamps and revokes only the requested gate and successors. No approval is invented by this code.


## Pending story edits must precede media

The cost-accounted edit and preceding adaptation produced eleven durable pending SDK asks. A Reference replay treated the old completed script job as current; the later picture action selected media-only page consumption from the frozen package. The operator cancelled before subprocess spawn (worker event 2026-09-08T01:14:30.911629Z, correlation c57dd2203612434baf1ba20069e5cda6), so no page was bought. Readiness now checks pending asks from the hydrated scaffold: old script completion is recoverable through the existing fenced authoring retry, Reference replay cannot skip that work, and frame/video consumers fail before generation if it remains. 131 worker/route/SDK patch tests pass. This is not yet live proof of applied packages or rendered pages.

Prior approval timestamps were restored using a conditional update against the exact project version and empty prior fields, with audit c0618017-ef23-4318-8c77-135f8c29bed4. The source was the earlier successful response SHA417faf57f36ae57354a43ab66b06a73f191782872cc419f372f5c77d8a4b2633. Later gates remained revoked. Deployment90e6460f67dc passed p95<=747ms, zero stalls, three signed-in smoke checks.
