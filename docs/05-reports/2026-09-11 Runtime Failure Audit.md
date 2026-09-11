---
tags: [type/report, area/runtime, project/morpheus-wire]
updated: 2026-09-11
---
# 2026-09-11 Runtime Failure Audit

Read-only live investigation on `codex/pipeline-local-parity`, application
`0a23005fd31712087ac6be5fdd8822f2b2189324`. No deployment, paid submission,
replacement authorization, database mutation or migration was performed.
The four pre-existing modified launcher/runbook/release-report files were preserved.

## Revision and database baseline

- After `git fetch origin`, HEAD and `origin/main` have zero commits of divergence.
- Hosted and loopback gateway `/version` both report `0a23005fd317`, with
  `storyAtomPinMatches: true`. The submodule matches `vendors/STORY_ATOM_REF`:
  `bd93638d480f32a6b9d5c458dd88e0ff00d9acce`.
- Production worker heartbeats report the same application revision.
- Production Supabase `ecemhjaqlfzbirxwtudc` and dev `srnruvuqzwnqlrwjivmq`
  each have all 179 checkout migration versions, through `20260911180000`.
  Set comparisons in both directions returned no differences. Migration
  history agreement does not independently prove the absence of manual DDL drift.
- All 63 literal RPC names extracted from `.rpc(...)` calls in
  `pipeline/production`, `pipeline/directing` and `persistence` exist in
  production's public schema. This checks names, not every signature, grant,
  dynamic RPC name or PostgREST schema-cache entry.
- No pipeline-event details since September 10 matched the inspected missing
  relation/column/function, permission or PostgREST surface error codes
  (`42P01`, `42703`, `42883`, `42501`, `PGRST202/204/205`). This is a bounded
  event-log finding, not proof that every application path works.
- Dev has **zero executor configuration rows**. Matching migrations alone
  cannot enable paid production; an approved, verified executor release is
  also required. Production has three active release rows.

## P1: unavailable provider responses remain pending indefinitely

Both active canaries have an agent attempt marked `submitted`, a saved provider
ID, no response manifest and no settled actual cost. Their frame jobs continue
to be requeued rather than progress. Read-only provider GETs using the deployed
worker's existing credentials produced:

| Project / operation | Attempt | Provider ID | GET result |
|---|---|---|---|
| Blue Door / first frame director | `e812dfdb-312e-58a0-8f91-d456f0668c23` | `0d8567da-d33b-9e27-8312-ef3ba4697dac` | 404 |
| Lantern Relay / first frame observer | `fead03e1-ca2e-55d0-a84c-b6076e1eb1a1` | `40f4ba5b-437e-9930-b407-6596a1ad1647` | 404 |
| Blue Door / completed coverage control | `7cb8d1aa-2b2b-51e4-b21f-328256227579` | `0b24efe5-7c20-92b9-8e69-0400e6178cf8` | 200, completed, matching identity |

At approximately 20:52 UTC the frame jobs were still queued; the unresolved
attempts date from approximately 11:28 and 11:39 UTC. Worker logs repeatedly
classify them as `provider_response_pending`, `controlled_pending`, location
`paid_recovery`, with no database error code.

Blue Door's retained cloud diagnostic provides a more specific cause: its
HTTP 200 event stream ended with an `error` event whose message was
**`Service temporarily unavailable.`** Subsequent retained evidence contains
the exact missing-response 404. This incident began after the current deploy;
it must not be attributed to deployment without additional evidence.

Lantern Relay has exact retained missing-response evidence. The earlier live
investigation documented interruption during deployment; see
[[2026-09-11 Pipeline Repair Release]]. Its image attempt
`bbe7559d-1574-553b-a617-247220654877` is complete and delivered, with a saved
response and actual cost. The unavailable observation blocks acceptance and
the next dependent frame; the purchased image itself was not lost.

The current mechanism is explicit in code:

- `pipeline/directing/paid.py`, `PaidImageDirector._provider_failure`: any
  failure with a saved provider ID returns `awaiting_same_response`, except
  the separately recognized provider storage-limit failure.
- `pipeline/directing/runtime.py`, `_pending`: maps that outcome to
  `awaiting_provider`.
- `workers/supabase_pipeline_worker.py`, director outcome handling: requeues
  waiting work with a 60-second eligibility delay. There is no unavailable-ID
  recovery deadline at this boundary.

The provider distinguishes a response ID from a completed response. Its
[`background` field is compatibility-only and unused](https://docs.x.ai/developers/rest-api-reference/inference/responses);
adding that flag cannot establish durable asynchronous execution.

## P1: planned shutdown and recovery action are incomplete

`workers/supabase_pipeline_worker.py::_drain_and_requeue_on_shutdown` requeues
owned work and then cancels active tasks. `bin/start-service.sh::cleanup_worker`
signals the sidecar and worker together. This does not drain an active paid
stream through terminal-response persistence. Railway supports a configured
[SIGTERM draining interval](https://docs.railway.com/deployments/deployment-teardown),
but an interval alone cannot protect against sudden pod loss or provider errors.

There is already an exact-evidence replacement service:
`pipeline/production/replacements.py::ReasoningReplacements.authorize` accepts
`unavailable_response=True` and preserves original uncertain debt. However,
the `/production-runs/{run_id}/replacements` route always calls it with the
default `False`; its request model has no unavailable-response mode. Ordinary
route access therefore cannot select this service capability for these 404s.
This is an application integration gap, not a missing database RPC.

## Assets, naming and historical database errors

Production asset-index entries were joined to `storage.objects` by their
stored bucket and complete object key:

| Project | Indexed objects | Absent Storage metadata rows | Immutable MS artifacts | Malformed immutable keys |
|---|---:|---:|---:|---:|
| Blue Door | 740 | 0 | 72 | 0 |
| Lantern Relay | 351 | 0 | 54 | 0 |

This verifies metadata presence and key structure, not the checksum of all
1,091 object bodies. The relevant paid diagnostics were additionally downloaded
and inspected. Legacy normalized key prefixes can differ from the display/project
identifier; the stored `storage_object_path` is the lookup value. Do not rename
objects merely to make prefixes look uniform.

The recent database failures were nine HTTP 400 RPC rejections reporting
`P0001: production_plan_invalid: repair_hold_micro_usd`, ending at 05:55 UTC.
Those are contract validation failures, not connection failures. The current
migration set and release fixes postdate them. The release report also records
fixed observation-versus-manifest diagnostic reads, immutable verdict replay
shape, coverage-policy and approved-look binding mismatches. These explain why
earlier errors appeared around database fields, artifact roles and frame inputs.

Separate transport problems are real: September 11 events include DNS
`getaddrinfo failed`, cover `ConnectTimeout`, and featured-demo `ReadError`.
Current worker logs also show two Lantern hydration timeouts at 18:38 UTC.
The hydrator has a 12-second attempt and 6-second retry. The indexed objects
exist; these logs alone do not establish missing data or bad names.
The inspected current-deployment web logs returned no `event_loop_stall` matches
in the requested 12-hour window. This was not a full readiness probe.

## Verification and test gap

- Five focused transport/artifact/frame-recovery files: **48 passed** on Python 3.12.10.
- Storage-failure/reasoning-replacement/runtime files: **28 passed**.
- Two additional CI-failure spot checks: **1 passed, 1 failed**. Frame reuse
  reproducibly fails because the fixture changes operation to `reuse` but leaves
  `renderer_prompt` non-null; current validation correctly rejects that shape.
  The direct-workspace asset guard test passed individually here but failed in CI;
  the platform or suite-order cause was not established.
- Current-main [CI](https://github.com/House-Epoch/morpheus-wire/actions/runs/34594115789)
  reports **31 failed, 4,511 passed, 5 skipped, 1 deselected** in backend tests.
  Frontend, SQL contracts and Playwright smoke jobs passed. Separate post-deploy
  probes also passed. These gates do not prove a complete paid generation run.
- Recovery doubles exercise lost scratch and cloud rehydration, but do not prove
  that the real provider keeps an interrupted streaming response retrievable.
- Visual verification was unavailable: the installed Browser skill was absent;
  the available controller returned `Browser is not available: iab` and its
  inventory contained no browser surfaces. Enable the Browser skill and connect
  the in-app browser, then reload the session to perform the prescribed UI check.
  HTTP version checks were used only for revision evidence.

## Repair order and acceptance criteria

1. Bound unavailable-response recovery using durable, exact-ID evidence and
   time/count state. After the bound, show a classified operator reconciliation
   outcome; retain original request identity, paid artifacts and financial
   liability. Never interpret a 404 as proof that the original request was free.
2. Drain planned shutdown through a safe paid-response checkpoint, while
   maintaining leases and stopping new claims. Exercise abrupt loss separately.
3. Connect the existing exact-evidence replacement capability to an explicit
   reviewed action. Preserve original debt and enforce the current budget,
   ownership, revision and one-successor rules. Audit alone does not authorize
   purchasing replacement requests.
4. Establish a verified dev executor release, then run the same full cloud path
   locally. Add provider-failure acceptance cases: stream-created ID followed by
   service-unavailable and repeated 404; interrupted observer; delayed successful
   retrieval; unavailable provider with no ID. Discard scratch between instances.
5. Resolve the backend CI failures and gate releases on the combined evidence.
   Validate accepted frames, dependent-frame progression, clips, cloud export and
   restart recovery. After any deployment, run the required live post-deploy probe.

The audit itself made no runtime correction. The subsequent local repair is
documented in [[MS Missing Response Recovery]]; it has not been deployed.
See [[MS Paid Director]],
[[MS Worker Outcomes]], [[MS Saved Request Recovery Display]], [[Local Development]]
and [[Reliability Contract]] for the contracts the repair must preserve.
