---
tags: [type/contract, area/runtime, project/morpheus-wire]
updated: 2026-09-11
---
# MS Missing Response Recovery

Prepared locally on `codex/pipeline-local-parity`; not deployed or proven by a
paid source-to-export canary. This repairs the failures identified in
[[2026-09-11 Runtime Failure Audit]].

## Missing provider responses

`PaidImageDirector` recognizes only a complete, checksummed HTTP 404 diagnostic
whose request digest, saved provider ID and provider error body all agree.
The first such observation records `missing_since` in an immutable observation
artifact and attaches its reference to the durable attempt. Subsequent GET
failures retain the earliest saved timestamp. Historical diagnostics without
a timestamp start one new bounded window; worker restart never resets it.

The recovery window is ten minutes, matching the database's minimum age for
explicit unavailable-response replacement. At or after the deadline, one more
GET must actually fail with the same exact evidence before the attempt is
classified `provider_response_unavailable`. A successful delayed response is
still persisted before validation or settlement, even after the deadline.
Unrelated 404 bodies, wrong IDs and corrupt evidence cannot enter this path.

The terminal recovery diagnostic is durable. Later normal worker invocations
return `operator_reconciliation` without repeating the unavailable GET. The
frame job moves to `needs_input` instead of a repeating provider wait. Structured
worker logs carry `provider_response_unavailable`, not an unclassified fault.

The original attempt remains submitted with its original identity, receipt,
reserved liability and any already purchased media. This classification never
settles an unknown invoice, releases the hold or submits another request.

## Explicit recovery in Studio

The existing replacement controls now carry a closed `failure_kind`:
`provider_storage_limit` (the historical default) or
`provider_response_unavailable`. The GET route exposes the unavailable action
only for the worker's classified diagnostic and automatic production policy.
The owner supplies a reason and acknowledges the original uncertain charge.

The POST route passes unavailable-response authorization to the existing
`ReasoningReplacements` service and guarded SQL RPC. Exact owned cloud evidence,
current source/context, budget, provider receipt and original attempt remain
mandatory. New requests still pass the existing reservation/attempt/spend gates.
An existing authorization yields the existing resume action instead of a second
replacement. Authorization and stage queueing remain separate calls.

The client-supplied mode cannot accelerate the recovery window. The service
selects an exact immutable diagnostic with the worker's terminal classification
and a valid timezone-aware `missing_since` at least ten minutes old. A first
404 or unclassified older observation cannot authorize replacement. Six direct
service cases reject absent, invalid, naive, recent or future timestamps and
unclassified evidence. The live SQL RPC is executable only by `service_role`;
neither `authenticated` nor `anon` can bypass the service check.

The navigation action mounts the existing recovery dialog only for a classified
replacement on the current idle project. Active Pause and normal continuation
keep their behavior. Direct `startFromProject` calls refuse a pending replacement
until its durable authorization produces the resume action. Live pre-release
inspection exposed that the dialog was previously unmounted; modal unit tests
alone had not established reachability from the site.

No schema migration is required for these fields: diagnostics use the existing
immutable artifact/attempt references, and the unavailable replacement RPC
already shipped in migration `20260907052000`.

## Planned shutdown

On SIGTERM/SIGINT, the worker stops taking new claims. A claim that returns
after the signal is handed back without starting its subprocess. Existing
jobs retain their leases, job heartbeats and process heartbeat for up to
600 seconds to finish. The helper observes the live task registry; completed
jobs are excluded from the requeue list.

After the completion window, only unfinished claims enter the existing fenced
requeue/cancellation path. An owner Stop still takes precedence. This is a
bounded whole-job completion opportunity, not a guarantee that a long job will
finish before shutdown. Sudden pod loss and provider failures still require
the durable recovery path described above.

`bin/start-service.sh` signals and waits for the worker before stopping its
sidecar. Cleanup is idempotent and does not resume the supervisor loop after a
shutdown signal. `bin/local-dev.sh` uses the same ordering and signals the
worker supervisor rather than killing its entire process tree immediately.
The Windows PowerShell launcher starts independent background roles; forcibly
terminating them remains abrupt loss, not a demonstrated graceful stop.

`railway.json` requests 660 seconds between SIGTERM and SIGKILL, leaving room
after the completion interval for queue writes and persistence flushing. This
uses Railway's documented [drainingSeconds setting](https://docs.railway.com/config-as-code/reference#draining-seconds).
The first rollout still replaces an old worker with the old shutdown handler;
the new handler protects later planned shutdowns. Verify actual deployment
teardown settings before claiming hosted drain behavior.

## Validation and remaining release gates

Local tests cover cloud diagnostic persistence and service discard, repeated
404s, historical evidence, delayed success, exact route action/authorization,
liability acknowledgment, SQL proof acceptance, lease-preserving task drain,
completed-task exclusion and real Bash worker-before-sidecar signal ordering.
Provider, Storage and database interactions in Python are doubles; the SQL
replacement tests execute actual migrations in PGlite.

The final focused backend run passed 237 tests. All 25 SQL replacement tests
and 41 Studio modal tests passed. TypeScript build
checking, changed-file ESLint, shell syntax and Python compilation passed.
Python Ruff was unavailable in the installed interpreter.

Release preparation also corrected Linux normalization of Windows-style asset
paths, so backslashes cannot bypass the `ms/` CloudArtifacts ownership rule.
The shared cloud request exception now lives in `core/cloud_errors.py` and is
re-exported by persistence, preserving exception identity without a reverse
dependency from operational classification into persistence.

Retired bridge expectations now verify that unbound frame/video jobs cannot
start native media children, including targeted retries, comic and compatibility
flags. Story Atom subprocess fixtures retain their authored beats rather than
overwriting them with an outline-only graph; reuse fixtures supply the required
null render prompt. Dead event names and an unresolved documentation link were
removed. The affected contract suite passed 206 tests with three existing skips;
the Go/Moby packaging check passed separately. Full hosted CI is still required.

Live preparation uses the repository's signed-in Playwright driver because
the interactive Browser surface is unavailable. The old deployment opens the
canary workspace and displays its original generated image; the image also
passes a fresh CloudArtifacts download, checksum and JPEG decode. Its baseline
post-deploy probe fails the gateway latency budget despite passing sign-in,
workspace and chat checks with zero gateway stalls. These are baseline facts,
not proof of the repaired deployment.

The saved automatic run contains a historical machine-managed look review.
Current diagnostics take precedence over retained reviews in the dialog so
the replacement reason and liability acknowledgment remain reachable. The
navigation, modal, refresh and recovery API suite passes 100 tests, including
replacement authorization and saved-work recovery with this review history.

The user authorized live Railway/Supabase investigation and deployment to
main. The dev executor registry remains empty; live canary evidence must be
identified as such. Full hosted CI, the repaired deployment's required probe,
and the cloud frame-to-export/restart canary remain release gates. Additional
paid canary generation awaits the user's requested spending decision.

Related: [[MS Paid Director]] · [[MS Worker Outcomes]] · [[Reliability Contract]] · [[Deploy]]

## Live recovery proof — 2026-09-11

PRs 763 and 764 merged after all four CI jobs passed. Main and both Railway
services run `df0911f669a1530031f81019332199e8f2dedaed`. The first rollout
revealed a Railway configuration type error: `drainingSeconds` requires a
number, not a string. PR 764 corrected it; the live deployment reports 660
seconds and no configuration errors.

Post-deploy probe workflow `34657152531` passed: all 20 HTTP checks returned
200, all three signed-in browser smoke tests passed, and the new gateway logs
contained zero event-loop stalls. Endpoint p95 values were 219 ms (`/ready`),
58 ms (`/version`), 70 ms (auth config), and 308 ms (auth lookup).

The Lantern Relay canary run `fd255721-e07a-4bf6-9882-1c1086116f9a` and Blue
Door run `1c06fe8d-8c19-496f-a69b-23bdde272bba` retained their original
unavailable-response timestamps across a worker replacement. The replacement
worker had a different host ID and the same deployed build. Exact cloud
diagnostics retained first observations at 23:14:29 and 23:14:35 UTC. Later
real provider GETs produced terminal `provider_response_unavailable` evidence.

The final comparison passed at 23:27 UTC. Both jobs exited `awaiting_provider`
to `needs_input`; follow-up at 23:32 UTC confirmed their terminal timestamps
were unchanged (23:25:53 and 23:26:13). No ordinary requeue resumed. Original
attempt IDs, request IDs, budget totals and holds remained unchanged, and the
original generated JPEG passed a fresh Storage checksum and decode.

Signed-in Studio verification opened Lantern Relay's replacement controls,
confirmed the reason and liability acknowledgment gates, and found no browser
errors or failed requests. The authorization button was never submitted.
This proves unavailable-response recovery and the reachable authorization
boundary after worker loss. It does **not** prove a new paid replacement,
accepted frames, clips, or full source-to-export generation. That paid canary
remains pending the spending decision.

Local evidence: `output/live-recovery/verified-recovery-comparison.json`,
`output/live-recovery/deployed-probe/post_deploy_probe.json`,
`output/live-recovery/verified-browser.txt`, and Studio screenshot
`output/live-lantern-recovery-verified.png`. These are ignored test artifacts,
not durable application authority. The new canonical telemetry schema remains
undeployed while its accounting and lifecycle invariants are verified.
