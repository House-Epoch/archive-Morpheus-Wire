---
tags: [type/report, project/morpheus-wire, area/media, verification]
updated: 2026-09-05
---
# MS Cloud Loop Verification

The draft's cloud persistence path was exercised on 2026-09-05 America/Phoenix
using an owned disposable schema in the actual project database and an explicitly
synthetic Supabase Storage project. This did not install production migrations,
invoke a provider, debit a real wallet or approve media quality.

`scripts/ms_cloud_loop_probe.py` passed twelve checks. It compiled the twelve
current MS migrations through `20260905184000_ms_owner_stop.sql`, copied the
actual baseline wallet table definitions without their rows, and installed only
the isolated baseline `economy_release_media_item` function. The report records
the exact migration/function hashes. They matched the working files when the
probe completed.

The hosted checks covered:

- An owned active run starts with empty lanes that can be registered.
- Ordered frame and clip acceptance records project current cloud artifacts;
  missing required clips block final-film export.
- Clip replay is idempotent; stale fences, automatic review under the human
  policy, and duplicated extension-source intervals cannot advance acceptance.
- New media submissions require the exact run, budget, actor, stage, authored
  revision and mode grant. A different run or budget and a revoked grant fail.
- A known provider receipt and cloud response survive grant revocation. Wallet
  and budget settlement retain one exactly attributed usage row on replay.
- Paid recovery requires the owner and live job fence.
- A fresh Python process reconstructs the accepted output from Storage after
  the original scratch directory is deleted. It generates image and clip ZIPs,
  persists exports and provenance manifests to Storage, deletes new scratch,
  and reads the exports back from cloud.
- Changing the current accepted source frame hides dependent clips and their
  successors, resets delivered-duration accounting and retains paid history.
- Owner Stop cancels a wallet proven never submitted, replays without a second
  transition, preserves an unknown submitted request and its hold, and refuses
  to close usage while that request remains unresolved.
- The exact owned schema is dropped and its absence is verified.

The final report is
`C:/Users/Nikoles/Dropbox/01-Central-Docs/morpheus-wire/logs/20260905-hosted-cloud-loop-probe-final.json`.
Its synthetic project is `ms-test-1b229b1ae2044c99`, run
`1b1d6b32-e6d1-4309-8eee-f0c7cbcfb640`, and usage job
`bd14342f-de66-4b01-9f61-f7ce3bd34c4e`. The synthetic project and immutable
artifacts are retained for audit. The disposable schema
`ms_frame_probe_029cadcda76247e79c145ceab0aef559` was removed.

This probe calls acceptance SQL with explicit synthetic records; it is not a
shared-SDK or model inspection test. Clip bytes deliberately identify themselves
as non-video fixtures. It proves byte preservation, ordering and cloud export
recovery, not MP4 decoding, final-film quality, audible dialogue, full-video
observation or actual human approval. Real FFmpeg and PDF writers are covered by
separate offline tests. No public wallet function or real credit balance was
modified.

The full in-process PostgreSQL suite (`npm test` in `tests/postgres`) passed
42 cases. The focused compiler, transport, paid execution/recovery, current
output, executor and legacy routing Python suite passed 107 tests; provider
transport in those tests is intercepted. Ruff passed for the owned compiler,
transport, execution, output, probe and focused test modules.

The later targeted parked-Stop probe passed four checks against the final
`20260905184000_ms_owner_stop.sql` hash
`ac72ab068dc2d94ff430228dbaeb82905adcf29d09234df43686e0b0185790db`.
It copied the hosted job constraints, called the authenticated owner Stop RPC,
verified one distinct phase-zero cleanup job on replay, refused an unclaimed
cleanup and stale original fence, then exercised cleanup under an explicit
synthetic replacement claim. The unsubmitted reservation was canceled while
an uncertain submission retained its hold. This proves the hosted SQL path,
not an actual worker claim or provider request. The owned schema was removed
and absence verified. Exact identities and hashes are in central logs
`20260905-hosted-parked-stop-probe.json`.

Installed and prospective shared contracts remain distinct evidence. At the
pre-pin verification, Story Atom pin `ff7eb982` rejected five clip-acceptance tests
with `UNKNOWN_OPERATION` for `video_direction`. The earlier explicitly labeled
prospective two-draft check passed those five tests through an actual
`story-atom-handoff` subprocess selected by a temporary pytest-only adapter.
No production runtime fallback, vendor file or pin changed for that experiment.
Source hashes and output are recorded in central logs
`20260905-prospective-two-draft-sdk.json` and `.log`. They prove only that exact
uninstalled pair, not installed-vendor integration.

The profile, compiler and rollout boundaries are documented in
[[MS Video Renderer Profiles]] and [[MS Paid Media and Output]]. No verification
result here enables a renderer, installs a server tariff/canary registry, or
replaces native authenticated Studio verification and deployment probes.
