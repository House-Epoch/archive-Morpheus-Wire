---
tags: [type/report, project/morpheus-wire, verification]
updated: 2026-09-05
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

Registry `ms-executor-20260905-jpeg-xai-quality-v2` has been staged in
Supabase and selected for the next deployment on both production services.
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
the user authorized admin merge. Matching production revisions, the complete
live deployment probe and native replacement action are still required after
the follow-up merge.

The continuing run must record its reviewed visual bible and plates,
complete canonical coverage, ordered frame
acceptances, director renderer/input explanations, full clip/audio review,
cloud resume evidence and accepted export. Until those results are recorded,
the entire generated-story workflow is not claimed complete.
