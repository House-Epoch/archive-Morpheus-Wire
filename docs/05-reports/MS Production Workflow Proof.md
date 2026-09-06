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

The next production run must record its exact budget and run identities,
reviewed visual bible and plates, complete canonical coverage, ordered frame
acceptances, director renderer/input explanations, full clip/audio review,
cloud resume evidence and accepted export. Until those results are recorded,
the entire generated-story workflow is not claimed complete.
