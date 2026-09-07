---
tags: [type/report, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# MS Autonomous Production Verification

Latest automated release checks: 1,022 Python media tests, 444 PostgreSQL
contract tests, and 591 Studio tests pass. TypeScript and the production Vite
build pass. These are automated checks, not a substitute for the live evidence
below.

All four Paper Boat frames were machine-accepted by 22:00:41 UTC. Native
Studio showed three accepted images and the remaining story intent while the
last frame was running. Mobile progress and upload-form contrast were checked
at 390x844; cancel left production running. No browser warnings/errors appeared.

The frame job then completed and settled, but video did not queue. Inspecting
the actual deployed `morpheuswire_advance_pending_automatic_continuations`
revealed its inherited selector only included prepare/frames. The exact saved
frame-to-clip intent is `d80e7030-0d88-5c9f-964c-d325b3204e67`;
usage `8832d239-788f-4b88-b8dd-c76b9e7a5a8a` is succeeded and the fence released.
Additive migration `20260907055000_ms_clip_continuation_sweep.sql` changes only
that selector to include clips. All 60 automatic-policy PostgreSQL tests pass;
clip acceptance fixtures now use the batch sweep instead of bypassing it with
direct dispatch. The new regression checks settlement ordering and exactly-once
video admission. The migration preserves the current function's guards and ACLs.
Immediately before deployment, the real queue had no running/queued/canceling
jobs and Paper Boat had no unsettled attempts or holds.

PR 717 deployed `1e735c0c7f7e` to both services before applying 550. The migration
was applied at 22:07 UTC; history was aligned from connector timestamp
20260906220704 to repository version 20260907055000. Security advisors remain
the same 73 findings. All 445 PostgreSQL tests pass after the migration.
The new worker `worker:5ea0c455:01f55b03dc30:26` automatically claimed video job
`ce80fea9-aed9-541a-a7e0-16345d8ec7c2` at 22:07:05 UTC and hydrated the project
at 22:07:24 (correlation `c36f4b4884b74712b75b367769c703f0`). No browser request
dispatched it. The four exact accepted frame attempts and charges remained
unchanged. Clip planning and performance authoring began on that worker.

Native progress on this release exposed “Generating clip 0 of 0” between
preparation calls before lane registration. The follow-up read-only projection
uses “Preparing video production” until slots exist; five focused state tests
pass. This display correction still needs deployment and native verification.

Video planning and performance calls settled at $3.907208 total production
cost. Performance `07b0a886-1ec8-5829-a279-279150657ce0` was rejected with
`UNKNOWN_SOURCE_ID /references`: each later clip used the exact preceding
accepted image as `previous_frame`, but the contract permitted only its own
selected frames. Story Atom PR 106 permits that one role-bound predecessor
while rejecting future/unknown frames and opening-anchor substitution. All ten
upstream clip-owner tests pass. Replaying the exact paid response and request
now yields accepted, result SHA
`99d730a508c47e88ef565de62c7ea3628cfe5a83a7f7c7c26ba9afd6949349c5`.
No historical manifest was changed and no new authoring call was purchased.
An initial local hash diagnostic was caused by the verification helper using
Windows' default text encoding; explicit UTF-8 and deployed-worker replay both
confirm the original request hash is valid. Recovery after pin deployment is
still required before claiming live clip generation.

PR 718 deployed `e53fde0d43f4` with the matching 20a8033 pin. Authorized recovery
at 22:30:34 UTC (correlation `4ba6826c81014e4790a6d9db00a8b598`) consumed the saved
performance response and registered clip intent context without increasing
the $3.907208 production spend. Before any renderer purchase it stopped at
`build_visual_board`: default columns=2 rejected a one-frame clip. The default
now chooses one column for one source, retaining rejection of explicitly invalid
geometry and all pixel/revision/provenance checks. The 45 video/board/runtime
tests pass; a further predecessor-input test brings focused runtime checks to
26. Declared preceding frames are attached as full images with previous_frame
permissions only. The gateway-only probe on e53fde0d passes with zero stalls;
the skipped dedicated-account smoke still prevents a full probe claim.

At 21:35:42 UTC the Paper Boat first frame was machine-accepted, verdict
`80500f74-a7ef-5257-b3c7-4e6c80b5071a`, acceptance
`b580e631-a44d-5be0-a68c-b25ffad3f862`. The actor is machine and the reviewer is
null. Two warning differences (ripple origin and soft daylight) and four
uncertainties were retained without a pause. The project browser was closed.
The next director request `058e3b2a-e6bb-5434-bc5b-9de742dfee57` contains the exact
accepted JPEG `efad567a-a28f-5135-80d7-f788974348b1`, observation
`d1b5e516-f0a5-5ba6-96b7-380140464f89`, and rebuilt scene storyboard
`89dc7136-2b3f-54da-b0c4-caa43454ddb6`. Its hash-verified cloud input artifact is
`0d877150-41d2-5cda-80b5-d3e4b24cf6c0`.

Native Studio on `9344b6431960` showed the actual first image, “Preparing next
shot”, the retained differences/uncertainties, and “Machine-managed result”.
Only stop/close controls were offered; no media approval was required. Browser
warning/error logs were empty. The screenshot and exact cloud audit are saved
under the central `20260906-autonomous` log directory. The tab was closed again
after inspection. Clips and final assembly remain to be proven live.

Implementation: [[MS Autonomous Sequential Production]]. Release branch:
`codex/autonomous-sequential-media`, based on `d4c2b248` from current main.

## Automated evidence

- Entire PostgreSQL contract suite: 432 passed, including 57 automatic-policy
  tests executing the additive migration. The new cases cover clip machine
  acceptance, retained differences, exact provider/usage/frame/delivery binding,
  stale human decisions, bounded repairs, frame-to-video continuation,
  production AV reservation replay and fenced submission.
- Final expanded Python media suite: 1,012 passed. Initial execution had nine failures. Four
  failures reproduced on main (gateway projection fixtures omitted
  `media_status`; historical recovery fixtures expected new input preparation).
  Those fixtures were corrected. The other failures were updated test doubles
  for the newly required AV service, consolidated budget projection and
  historical policy routing. Focused reruns and final release results follow.
- Full frontend suite initially had 579 passes and one obsolete expectation
  for the removed review-policy selector; its corrected component suite passes.
- TypeScript build passes. ESLint has zero errors and one existing
  `TimelineBar.tsx` hook dependency warning.
- Production AV cold replay test passes with one intercepted POST, one settled
  usage identity and retained malformed-response evidence. Recovery works after
  authorization closes; new submission does not.
- Worker assembly test uses actual FFmpeg, persists four export kinds, discards
  temporary directories and re-reads their exact cloud manifests. The focused
  output/runtime suite passes 26 tests.

These tests use synthetic provider and cloud adapters or an isolated local
Postgres engine. They do not attest hosted visual quality, real provider
understanding, charges or browser-closed cloud execution.

## Hosted release evidence

PR 709 deployed web and worker revision `9d7cd2a69613`. Native Studio testing
found the inherited continuation function used `claim_count`, while the live
queue has `attempt_count`. The first amendment rolled back without charges or
policy changes. Additive migration `20260907051000` corrects the exact live
function; the SQL fixture now matches that column and all 57 policy tests pass.
The websocket route also now binds its authenticated identity before spawning
the shared feed (HTTP middleware does not bind websocket scope); eight focused
identity/feed tests pass.

The native Studio retry recorded amendment
`54bfc541-4908-4a61-b985-72852a48abd9` at `2026-09-06T19:35:24Z`, from version
6 to 7, preserving prior context and accounting. The frame job became running.
The native Studio tab was then closed to test worker-owned continuation.
These observations establish admission, not yet completed media production.

The exact migration from commit `b1e92034` was applied successfully to the
Morpheus Supabase project on 2026-09-06. Its migration-history version was
aligned to the repository version `20260907050000` after the connector assigned
an execution timestamp. Anonymous execution is denied and worker execution is
granted for the new AV reservation RPC. Security advisors report no findings
for the new functions. Brass Key subsequently transitioned to version 7 as recorded above.

GitHub Actions did not start because GitHub reported account billing/spending
restrictions. The owner explicitly instructed that Actions be ignored. Local
and hosted checks remain required; no Actions pass is claimed. The full
frontend suite now passes all 580 tests and the production build passes.

The Brass Key run is `b1c71e04-fd7f-4c5b-95e7-7bec27800e82`; its pre-transition version was 6,
policy `human_every_frame`, committed cost 3,115,536 microUSD and held cost
2,598,304 microUSD. The authorized maximum is 40,000,000 microUSD including
10,000,000 microUSD repair allowance. Its existing image count is one.

The release must record migration application, identical web/worker revisions,
post-deploy probe, native Studio verification, the exact policy amendment,
first-frame reuse, updated second-frame storyboard context, machine clip
evaluation, browser-closed continuation and final export. Do not interpret
this report as a completed live-generation claim.

## Live recovery findings and follow-up

The stored first image `52129001-1d43-597c-9f6e-635aa3b1c191` and its existing
observation were machine evaluated without a new renderer request. Verdict
`ee91dcef-470b-50fd-a2db-621afd3f8a81` requested repair on specific blocking
geography and look constraints. Its reviewer remains a machine, not the owner.

Deploying PR 710 interrupted the subsequent streamed repair director request
`6fc63b00-228f-904c-9877-2cca48432c2d`. A replacement worker recovered its
original identity repeatedly while the Studio tab was closed; the provider
returned exact `not-found` responses. No duplicate POST or refund was inferred.
The unknown liability remains reserved. This proves durable recovery routing,
not successful completion of that provider request.

Additive migration `20260907052000_ms_unavailable_reasoning_recovery.sql`
permits an explicit operator-authorized replacement only with retained,
checksum-bound, nontruncated evidence for that exact unavailable response,
minimum age, current version, no conflicting execution, and existing budget.
Authorization `2e980a8a-fc26-59cc-9615-ba3a7325c7ce` maps the lost director to
`6749df64-0e76-5c93-8d48-55a6b7999124`; both historical unknown holds remain.
The historical storage-limit RPC and immutable request manifests are unchanged.

The next live recovery stopped before purchase on
`production_observer_commitment_conflict`. Migration
`20260907053000_ms_observer_replacement_commitment.sql` transfers only unused
future observation capacity across that exact authorized director mapping.
It preserves the canceled allocation audit, refuses any existing media or
observer attempt, and atomically rolls back if current caps cannot fund it.
Both migrations were applied from their exact repository SQL; connector history
versions were aligned with the repository migration versions. Security advisors
report no findings naming either new function.

Follow-up automated evidence: all 442 PostgreSQL tests pass, including exact
replacement identity, retained liability, age and fence refusals, unspent
capacity transfer, paid-media refusal and rollback. Nineteen focused Python
recovery/progress tests pass. Studio checks retain Stop while recovering,
remove the misleading continuation message while blocked, and render observed
differences as readable text. These are automated checks, not live completion.

Native live Studio was exercised at 1440×900, 1024×768 and 390×844. The mobile
dialog has no horizontal overflow; preview, observations and spending are
visible without human media approval controls. Screenshots are retained under
the central project logs in `20260906-autonomous`. Current live production is
blocked pending resumption after the observer-capacity fix. No accepted second
frame, clip acceptance or final export has yet been demonstrated.

PR 711 deployed revision `a5a7354ffe96` to both services. Operator stage recovery
returned correlation `f10215dc8c9142ce8a5ca92151ca3968`; the worker hydrated from
Storage and stopped before another purchase at
`production_observer_purpose_capacity_required`. Diagnostic
`d308a12f-105b-5f8d-bfd5-670b422203ab` states the approved repair/replan allowance
cannot cover mandatory observation. Native Studio displays this exact reason,
the saved image, readable differences, and unchanged spent/held balances.
This is live evidence of bounded repair refusal, not successful final output.

The owner additionally authorized a fresh project. Native Studio created
`the_paper_boat__autonomous_live_proof_20260906_1788725382582_6jx0eyksjtseyfm5na0a9dj1rf`:
three frames, two requested scenes, no dialogue, a continuous blue paper boat.
The stated total verification ceiling is $20. The outline was generated and
reviewed in Studio; outline approval opened `entity_review` without purchasing
references. Remaining reference spending and production budget gates are pending.

The deployment probe recorded gateway p95 below 1500ms and zero event-loop
stalls, but its dedicated test-account login smoke is blocked by first-login
legal consent. No agreement was fabricated. A full probe pass remains required.
The repeat probe on `a5a7354ffe96` with `--skip-smoke` passes: highest measured
gateway p95 765ms, zero stalls across 1,594 web log lines. Its skipped browser
smoke must not be represented as a full deployment proof.

PR 712 deployed `f4ef8288bc4a`. Native desktop Upload references selected the
boat gallery; Continue without uploads focused the spending gate. The database
still had only completed outline/preproduction jobs, no reference job, and
provider cost $0.428142. The explicit reference-spending click then created a
worker-owned reference build. Studio showed the saved blue boat and pond images.

Script preparation subsequently stopped before submitting its beat-agent call:
`INCOMPLETE_CONTEXT` named `prop_agent` and `scene_agent`. Cloud hydration confirmed
these are `tags.authored_by` values. Story Atom PR 104 fixes only this provenance
extraction and preserves missing-object validation. Ten targeted upstream tests
pass; a broader selection has 86 passes and 15 failures, with the exact same 15
failure identities reproduced on the previous pin. The consumer pin must deploy
before the saved script job is retried. No full script or media completion is
claimed yet.

Mobile reference testing exposed its separate legacy reference panel. The
mobile follow-up exposes the same optional choices and a base-reference upload
form, using the existing cloud upload API and upload-in-progress spending lock.
Thirteen focused mobile tests pass, including duplicate-submit suppression,
failed-upload honesty and project binding. Full native verification follows its
deployment; no mobile upload transport success is claimed by these synthetic tests.

Fresh native budget authorization created run `9f861504-2886-4f47-a10f-b5b1cb771e47`
with automatic_clear, a $18.50 production ceiling, four explicitly authorized
frames (2/1/1), twelve image/video attempts, and bounded repair allowances. Prior
project provider cost was $0.735744, keeping the combined ceiling below $20.
The initial queue stopped before purchase because expected_authoring_revision
was absent on the job row despite the matching payload revision. Additive
migration 20260907054000 binds expected and retry revisions on insert and reuse,
using the inspected live function and preserving accounting/fence guards.
All 59 automatic-policy PostgreSQL tests pass, including both queue paths.

Native mobile testing on revision 35cd3f13a523 opened the later-upload form and
confirmed Cancel causes no write and Save is disabled without a file. The
screenshot exposed an unstyled select with poor contrast; the follow-up reuses
the established modal input class. This is form/navigation proof, not successful
file-upload transport. All 588 Studio tests and the production build pass before
that class-only correction; its 14 focused tests and TypeScript also pass.

At 21:17 UTC an operator pause used the existing production-stop RPC under the
budget row lock, with run version 3, the exact running job, and an empty set of
reserved/submitting/submitted/reconcile-required attempts as preconditions.
Cleanup 4e36e218-cc7c-4a9f-a188-f5e1806890a4 completed. All five owner calls were
settled, committed provider cost was $1.074134, and held amount was zero. No
stream was terminated mid-request. The old visual prompt had retained human
review deferrals despite the automatic policy; Story Atom PR 105 adds a separate
machine-managed prompt selected by the trusted runtime. Nine upstream tests
pass. Consumer verification has 122 passes before committing the new gitlink;
the only failure then was the deliberately uncommitted pin vs HEAD comparison.
PR 716 includes the pin and the native preparation-progress button correction.

PR 716 deployed 9344b6431960 with upstream pin 78bf6ccbb24b7162b1777013b6423ac2c63ef300.
All 123 consumer owner/repair/package/pin checks pass; both Railway services have
no STORY_ATOM_REF override. Resume correlation f857b943af8d4e20bf868f74de08a852
recovered the paid history. Native Studio opened the preparation progress view
without an approval action and reported no browser errors.

Machine look acceptance 5c9d9427-280a-5839-8f5d-929ff2d4f03b at 21:24:08 UTC
accepted the new draft with actor=machine and reviewer_user_id=null. Its original
paid decision summary retains compatible reference-lighting and framing choices.
Coverage then completed, and automatic dispatch started frame job
50512e28-8070-5880-80c3-2e5804fd536e while the project tab was closed. Four frame
slots were registered. At 21:31 UTC the first image request was submitted and the
worker yielded to recover that same request. No accepted frame or clip is yet
claimed by this evidence.

Two additional read-only progress corrections follow native inspection: choose
the latest machine look rather than an older undecoded draft; keep its repair
copy machine-managed. Surface a worker's terminal cancel_requested flag as stopped
rather than a new error. Thirty-seven route/state tests and 35 focused modal tests
pass. The full Studio suite passes all 591 tests after a historical-review test
was made to wait for its inspection control to become enabled; production build
passes. No financial or acceptance RPC changes are part of these display fixes.

## Accepted frames and cold-worker video continuation

Paper Boat run `9f861504-2886-4f47-a10f-b5b1cb771e47` accepted all four
frames by 22:00:41 UTC, each with an explicit machine actor and null human
reviewer. Nonblocking differences and uncertainties were retained. Native
Studio showed the growing storyboard, accepted image previews, observations,
spending and stop controls at desktop and mobile widths. Browser error logs
were empty during these checks. Production continued with project tabs closed.

Frame two's input artifact `0d877150-41d2-5cda-80b5-d3e4b24cf6c0` binds
first-image artifact `efad567a-a28f-5135-80d7-f788974348b1` and updated scene
board `89dc7136-2b3f-54da-b0c4-caa43454ddb6`, including its accepted observation.
The evidence is in the central log's `20260906-frame-continuity-proof.json`.

The live frame-to-video sweep exposed an inherited SQL filter omitting clips.
PR 717's additive migration `20260907055000_ms_clip_continuation_sweep.sql`
changes only that stage filter in the inspected live function. All 445
PostgreSQL tests passed. Security advisors returned the same 73 findings before
and after. At 22:07:05 a new worker claimed video job
`ce80fea9-aed9-541a-a7e0-16345d8ec7c2` automatically and hydrated cloud state;
no browser request dispatched it and the four image identities stayed unchanged.

Paid clip plan `58beb3ca-6112-55e5-b2a3-32a20c1325e0` partitions the accepted
frames into four three-second clips. Paid performance attempt
`07b0a886-1ec8-5829-a279-279150657ce0` was recovered without another purchase.
Live preflight exposed three independent context defects: prior-frame references
were rejected, a single-frame board assumed two columns, and plan-owned locks
lacked their accepted plan authority. PRs 718, 719 and 720 correct those defects.
Upstream PRs 106 and 107 preserve strict source binding. Exact saved response
hashes and historical request manifests were not changed.

PR 720 deployed `73a4639b3770`, with matching upstream pin
`c01c0c0166b54488e7b8a1bcb28d24ef78da75fb`. Validation: 135 consumer tests,
34 upstream tests and 7 subtests passed; Python 3.12 compilation and committed
pin agreement passed. All four saved clip intents pass pure context replay.
This is replay evidence, not generated-video proof. At 22:53:49 authorized
recovery correlation `04b9405a7dd54aa4ad46e5d8a38b0667` resumed the existing
job after native browser inspection and closing the tab. Committed production
cost before directing was $3.907208, with zero held. Video acceptance and final
assembly remain to be proven.

The 73a4639b worker passed plan context but stopped before purchasing direction
with `renderer_unavailable`, diagnostic `59739c9c-24bb-53f5-a10a-40ca611c7c4c`:
4,210 immutable prompt characters exceeded the eligible 4,096-character limit.
The follow-up adds a separately paid, bounded clip-performance replan before
any clip direction/media purchase. It preserves plan bindings, dialogue, clocks,
locks, accepted frames, budget and original cloud artifacts. An additive fenced
transaction journals both context/lane versions and binds the settled owner
response, receipt, new context and every new intent hash. Replaying the same
attempt is idempotent. Once any clip has direction/media work or an accepted
take, this amendment refuses to run. The existing bounded media repair path
continues to handle generated candidates.

Automated validation before applying migration 20260907056000: 48 focused Python
tests; 72 focused PostgreSQL tests; 456 full PostgreSQL tests before the final
additional request-guard assertion (which is included in the 72 focused tests).
The new owner input restores from exact cloud records in the storage double;
that test is not a live cold-storage proof. No additional live purchase was
made while implementing or testing this recovery.

Migration 20260907056000 was applied at 23:17 UTC. The connector-assigned history
version was aligned to the exact committed migration filename without changing
its SQL. Security advisors reported one new informational no-policy finding
for the service-only audit table (74 total versus 73 before). Additive migration
20260907057000 supplies explicit service-only SELECT/INSERT policies; browser
roles retain no access and the journal remains append-only. Fifty
focused Python tests now pass, including worker-owned re-entry and pending paid
response recovery; 72 focused PostgreSQL tests pass, including an independently
existing clip request that forbids the amendment. All generation remains idle.

After 20260907057000, the advisor count returned to 73 with no added or removed
finding identities relative to the pre-replan baseline.

The broader media suite completed: 1,033 tests passed in 383.42 seconds. The two
additional worker-routing assertions also pass in the 50-test focused follow-up.

PR 721 deployed c12dbe198d69. Recovery correlation
9988ff677e8b4a44927cd75cd1405e3e started repair owner attempt
c7356d44-e03b-5a27-914f-b01a48d3f420 with the production tab closed.
Native Studio displayed “Repairing clip within budget,” $3.907208 spent and
$2.598304 reserved, with no approval controls or browser errors. The screenshot
is 20260906-live-clip-capacity-repair.png. The partial deployment probe measured
/ready p95 691 ms, /version p95 675 ms and zero gateway stalls in 239 log lines;
the dedicated-account sign-in smoke was skipped and is not claimed complete.

The repair owner settled $0.308102, bringing production cost to $4.215310 with
zero held. Its ready response preserved all plan bindings, but shortened
camera wording (already permitted) and still measured 3,630–3,670 characters,
leaving less than the required 700-character director allowance. No lane
amendment or clip purchase occurred. The follow-up allows camera prose only
under existing camera authority, feeds exact measured failures and the paid
proposal into bounded subsequent owner attempts, and derives each identity
from its settled predecessor. It does not lower provider or capacity limits.
New video directors receive their measured remaining allowance directly.

Follow-up verification: 107 focused Python tests passed, including owner,
renderer, runtime and route checks; Studio summary tests and production build
passed. Label corrections distinguish initial requested frames, show short
films in seconds, and remove legacy review-gate text from autonomous recovery
responses. Native verification of those labels awaits deployment.

PR 722 live verification found all four frames accepted with no active holds.
The second capacity owner ea1ba2a7-28bb-567f-9f13-858898835f13 settled
$0.311446; total production cost is $4.526756. Its response shortened only
explanatory text in locks and reference bindings, while preserving exact
pointers, source IDs, artifact IDs, variants, roles and order. The follow-up
permits equivalent explanation prose and keeps all other binding fields exact.
Replaying the original cloud response passes both SDK validation and measured
capacity for all four clips, with no provider purchase. 57 focused tests pass,
including rejection of changed reference identities and lock sources.

Native browser proof confirmed Requested frames: 3 frames, duration in seconds,
and a progress entry rather than an approval popup. The full deployment probe
passed login, gateway latency (worst p95 796 ms), and zero stalls in 454 lines,
but failed workspace checks because the dedicated test account owns only an
unfinished onboarding project. This is not a passing deployment probe. Video
rendering and final export remain unproven.

PR 723 deployed 52144ce2982b. The fenced lane amendment committed the exact
second paid owner response at 23:54:22 UTC with actor machine, advancing run
version 7 to 8; original lane and context remain in append-only history.
First clip director c02adf68-9a7a-57b4-9a30-57819b858217 settled $0.184986.
Its complete renderer prompt measured 4,590 characters against the 4,096 limit,
so no video was purchased. Production spent $4.711742; the $2.598304 observer
commitment remains reserved. The new bounded director rewrite preserves the
original response and derives each repair identity from its paid predecessor.
It uses the existing contract-repair cap and budget, resumes submitted rewrites,
and cannot purchase another rewrite after media has already been bought.

Verification: 64 focused tests passed plus the submitted-rewrite continuation
regression (5 module tests total). Full live post_deploy_probe.py passed all
three smoke cases using the dedicated account and the real Blue Cup workspace;
worst gateway p95 was 830 ms and zero stalls appeared in 635 log lines. Native
browser created Blue Cup and opened its actual workspace. Its outline is real,
but reference/media generation has not been authorized in that smoke project.
A stale landing chunk during deployment auto-reloaded successfully; recorded
console errors are retained and are not represented as an error-free session.
The owner's native session was restored and Paper Boat's first accepted frame
is visibly rendered. Autonomous video acceptance remains unproven.

## Director owns the complete provider prompt

Following the user's correction, new video director inputs carry the explicit
ms.director_renderer_prompt_policy/v1 instruction amendment. The existing typed
VideoToolDecision remains intact; selection.visual_guidance now contains the
entire provider-ready prompt. Each eligible provider's real character maximum
is in the director context. The compiler sends that string exactly, appending
zero characters. It preserves canonical intent, approved look, references,
source identities, exact original decision and provenance in a separate durable
record, ms.director_renderer_bindings/v1, inside compiled-video/4.0.0. Technical,
identity, dialogue, artifact and machine-observation acceptance checks remain.
Semantic compliance still requires observation of actual generated media; a
length-valid prompt alone is not proof of story fidelity.

Historical v2/v3 requests and instructions remain recoverable unchanged. New
bounded rewrite inputs also use the complete-prompt instruction. The live
rewrite exposed an incorrect budget field name before any new reservation;
this is corrected to the actual contract_repair_call_cap field. Original paid
direction, $4.711742 production charges and $2.598304 observer hold are intact.

115 focused tests passed: complete prompt byte equality, Unicode limit,
required exact speech, tamper rejection, historical projection compatibility,
AV context, paid recovery and runtime sequencing. The 811349c7 deployment probe
passed three live smoke cases, worst gateway p95 770 ms and zero stalls in
183 log lines. Native frame-grid/viewer checks confirm the Accepted label is
removed; loaded prop pixels measure 320x320 and the location gallery contains
its source image and six orbital references. Live generated video remains
outstanding; these are not claims of completed media production.


### Rewrite observation allocation, 2026-09-07

The complete-director-prompt deployment (367fb882) passed all 1,051 MS Python
tests and the full live probe: three signed-in smoke cases, worst gateway p95
741 ms, zero stalls in 166 log lines. Live recovery then stopped before a new
request at production_observer_commitment_required. The original observation
hold was bound to the original director identity, not its bounded rewrite.

Migration 20260907058000_ms_clip_director_rewrite_commitment.sql adds an
append-only machine binding from each deterministic rewrite to its settled
predecessor and the same held observer allocation. It requires an active worker
fence, autonomous run, exact cloud input and paid output identities, settled
usage, and an unpurchased unfinished clip. It neither transfers nor duplicates
the original hold. The existing guard retains tariff, budget and purpose-cap
checks, allowing only registered contract-repair identities to share it.
Historical requests and settled accounting are unchanged.

465 PostgreSQL contract tests passed, including eight new rewrite cases; eight
focused Python cases passed. These synthetic tests prove reservation behavior,
not generated-video quality. Live video proof remains outstanding.


### Complete prompt produced live; void RPC response correction

On 78c6b654, the worker recovered the original direction and completed rewrite
b07e832b-0953-51fd-9264-e93d0e117c05 once (provider
3bc5861b-fd97-9156-9991-57c129179f18, settled $0.193880). Its durable input
d7d77a83-010c-5de4-99c0-ddfc6153dcae contains the complete-prompt instruction,
all four eligible 4,096-character caps, and five actual visual attachments.
The saved renderer request 7482a61a-ad35-5476-a45d-82f135a3ad28 selects
xai_i2v_1080p_native_v3 and contains the director's 1,620-character prompt.
The four accepted frames remain unchanged.

Before provider submission, the successful void AV-capacity RPC returned an
empty body, exposing JSONDecodeError in the generic RPC client. A separate
read-only live assert_production_artifact call confirmed HTTP 204 with zero
response bytes. The client now returns None for 204 while preserving decoding
errors for malformed HTTP 200 responses. 94 persistence tests pass, two skip;
17 focused persistence/director tests pass. Clip attempt
81a25eb3-35ba-5abc-870c-4155628ba707 remains reserved with no provider ID.
Production committed $4.905622 and held $3.368804; no clip was purchased.
The 78c6b654 full probe passed three live smoke tests, p95 931 ms, and zero
stalls in 145 log lines. Live rendered/observed video proof remains outstanding.


### Live provider submission and startup stall

On 46181521, the original clip reservation was submitted once with provider ID
474eb616-b843-9dc2-bc8b-69d65e9d0ac9. The clip's saved prompt remains 1,620
characters; the original and rewritten director attempts were recovered rather
than repurchased. Video generation/observation is still in progress.

The full deployment probe passed all three signed-in smoke cases but FAILED
its zero-stall requirement: one 1.016-second gateway stall at
2026-09-07T02:24:03Z, with StripeClient construction under the payment-reconcile
loop. Startup now awaits payment-client construction in a thread before
serving requests or scheduling reconciliation. No Stripe API call is made by
this initialization. Fifteen startup/RPC tests pass, including a thread/order
assertion. Deployment is deferred until the active paid run reaches a safe
boundary. This failure is retained rather than hidden by a later probe window.


### Examiner input transport and narrowly scoped failed-run recovery

Native Studio playback shows the generated first clip; screenshot:
20260907-live-first-video.png in the central verification log directory.
The settled clip is 73f484a5-c4f7-5122-b1ae-11a13c931a87, measured 3,042 ms,
provider 474eb616-b843-9dc2-bc8b-69d65e9d0ac9, $0.760000. It is generated,
not yet machine-accepted.

Examiner request 2296fba0-aed8-5de8-bbfb-80a338250a03 / provider
xa3fp2yq65rmt0d0f6s8gcs85m failed in MIME preprocessing before analysis.
Its exact terminal response is 1c3e9bc6-98d4-5b46-9218-07afebf35fbc; the
provider returned version hidden and no output or token quantities. The run
correctly retained its $5.80 reservation pending reconciliation.

New AV requests use ms.paid_av_observation/v2. A named source.mp4/source.wav
Storage object is create-only and byte-verified against the original artifact,
with exact hash/size/MIME and signed-path binding in the request. The source
artifact and historical v1 request remain unchanged. Official Gemini requests
explicitly accept the documented hidden response-version marker; the original
model metadata version and schema are still verified before submission.

Migration 20260907060000_ms_av_input_failure_recovery.sql narrowly settles
only this exact official Gemini MIME-input failure at zero using the retained
terminal response and Replicate's failed-run policy. Other failures, cancellation,
outputs and unexpected billing metrics remain unreconciled. Shared-schema token
counters retain zero defaults but are explicitly marked unobserved, not used as
a cost basis. Each retry is linked to its failed predecessor, uses the existing
repair purpose and call limits, and cannot buy another clip.

Sources verified 2026-09-07: [failed-run billing policy](https://replicate.com/docs/topics/billing#failed-and-canceled-runs),
[official endpoint version semantics](https://sdks.replicate.com/resources/models/subresources/predictions/methods/create/),
and [Gemini input schema](https://replicate.com/google/gemini-3.1-pro/api/schema).
126 focused Python tests and 471 PostgreSQL tests passed, followed by 79
autonomous-policy database cases including the added repair-limit check. Live
retry, completed audiovisual observation and automatic clip acceptance remain
outstanding at this checkpoint.

## Live usage-schema correction (2026-09-07 03:05 UTC)

Revision ab908f18 passed the full post-deploy probe: three signed-in smoke
checks, zero gateway stalls in 160 scanned log entries. The complete MS Python
suite passed 1,055 tests. Recovery correlation bb5174e793dd4751ba88fad1afd19170
then stopped with SQLSTATE 23514 before changing the existing AV hold.
The live token-usage constraint permits generic request categories, while the
AV settlement functions incorrectly inserted av_observation/audio_observation.
The prior synthetic table omitted this constraint and therefore missed the bug.

Additive migration 20260907061000_ms_av_usage_schema_alignment.sql is based
on the live function definitions. AV accounting uses other; audio accounting
uses audio. Immutable tariff and evidence metadata retain the precise operation.
The successful-settlement guard now admits production-authorized repaired
observations, including the recorded predecessor for contract repairs. Human
operator audit grants retain their original nonrepair requirement. Accounting,
terminal evidence, and reservation functions are otherwise unchanged.

The two relevant PostgreSQL fixtures now enforce the live category constraint.
The failed-input test also completes and replays successful successor settlement.
All 472 PostgreSQL tests passed. No live examination success or complete film
is claimed at this checkpoint.

## Exact JSON-fence recovery (2026-09-07 03:15 UTC)

The resumed examiner 982b4f47-c332-5f19-ab88-5d84dfe63056 / provider
3mzx5md33drmy0d0f7avhzxbar succeeded: 91,775 input and 328 output tokens,
$0.187486 settled. Response 37569ab7-7774-57f2-bc40-374e57ff686c contains
valid report JSON wrapped in one Markdown JSON code block. The original parser
stored report fed6d18f-6e6f-5066-82e9-05f55e625d3a with a syntax warning.
The worker continued from its own queued recovery while Studio's production
view was closed, but stopped on that report-format warning before acceptance.

The parser now accepts only an exact outer JSON fence, with all source, schema,
timestamp and uncertainty validation retained. Migration
20260907062000_ms_av_report_normalization.sql records an append-only machine
interpretation tied to the original settled report and raw receipt. Its RPC
checks exact cloud bytes, current execution fence, and that the only report
changes are the parsed original findings and removal of the syntax warning.
Acceptance recognizes only this recorded lineage. No original artifact, paid
request, settled usage or provider receipt is replaced. No new inference or
render request is needed to recover this response.

58 focused Python tests and 472 PostgreSQL tests pass, including normalization
replay, forbidden direct writes, altered findings, stale fencing, and rejection
of unregistered derived evidence before accepting the registered exact evidence.
This is automated proof; live clip acceptance remains outstanding.

## Full audiovisual affordability (2026-09-07 03:25 UTC)

Before resuming the first clip's saved report, inspection found that the regular
observer commitment did not also earmark mandatory full AV examination. Migration
20260907063000_ms_full_av_commitment.sql extends the exact current allocation,
AV reservation, and Stop definitions. New autonomous video reserves the frozen
$5.80 AV maximum and an agent slot before direction; a database trigger requires
that allocation before reserving/submitting a new video. Redemption exchanges
the allocation for the exact source-bound AV request atomically. Recovery of
already-paid historical clips remains allowed. No plan authorization is raised.
Stop releases unused AV allocations once and preserves them after video POST.

All 480 PostgreSQL tests passed, including total/normal-partition/call exhaustion,
rollback, replay, no allocation bypass, Stop before/after submission, and AV
redemption with unchanged holds and counters. The complete Python MS suite passed
1,061 tests on the report-normalization implementation. No new video is claimed
for this change; live recovery and acceptance remain outstanding.

## Exact decoded-sample citations (2026-09-07 03:36 UTC)

Regular clip observer 23c56bc0-980f-5965-82b7-1145e50d9a71 settled at
$0.228806. Its original output 82f4f013-8637-59ee-85f9-11b6366a371e has
four warning differences, zero blocking differences and six uncertainties.
Validation wrongly rejected timestamps attached to the actual decoded sample
artifact IDs, treating those frames as unrelated still references. The measured
whole-source evidence also correctly used a null timestamp.

The validator now binds each supplied sample image to its exact decoded source
time. Unseen images and incorrect times remain rejected; ordinary reference
stills cannot acquire video timestamps. Whole-source evidence may remain untimed.
Sampled evidence still requires uncertainty and cannot itself approve a take.
Machine acceptance separately evaluates the settled observation and full AV proof.

49 focused Python tests passed. The actual SHA-verified saved input
(df7e3c90-feb7-59a9-a6a4-290a6e0048cc) and unchanged saved output passed the
real validator locally, with zero provider calls. This is replay validation,
not yet a live acceptance transaction. Run spending is $6.081914, held $0.
The 37ea4f5d live deployment probe passed: three authenticated smokes,
zero stalls among 292 log entries, all gateway p95 measurements within budget.

## Paid prompt-rewrite candidate lineage (2026-09-07 03:49 UTC)

Machine verdict f6e58c10-ceca-50ea-b443-130b3201f012 accepted the original
clip's observation with all four warnings and six uncertainties retained.
Final commit correctly refused the candidate because its director_attempt_id
still named c02adf68-9a7a-57b4-9a30-57819b858217 while its input/output came
from paid rewrite b07e832b-0953-51fd-9264-e93d0e117c05. No charge changed.

New candidates now use the actual returned paid director ID. Existing candidates
recover through a new immutable candidate and review record only after checking
the exact settled output, original input, revision and registered rewrite chain.
Original candidates/verdicts remain audit facts; video, observations, provider
requests, and usage stay unchanged. Machine evaluation runs on the corrected
candidate before ordinary exact acceptance validation.

Migration 20260907064000_ms_reserved_av_capacity.sql also makes the existing
pre-submit check recognize the already-held full AV allocation instead of
counting its maximum and call twice. Owner, media identity and current fence
checks still execute first. 84 focused Python and 480 PostgreSQL tests passed.
The 4f61363b live probe passed all three signed-in smokes and found zero gateway
stalls among 175 entries. Live final commit remains outstanding at this checkpoint.
