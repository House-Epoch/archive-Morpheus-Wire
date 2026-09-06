---
tags: [type/report, project/morpheus-wire, deployment]
updated: 2026-09-05
---
# MS Deployment Readiness Instructions

These are source-verified deployment prerequisites and verification steps, not a
claim that a paid production run or generated-video quality has passed. The
deployment owner records actual migrations, revisions, canaries, budgets and
live review outcomes in [[MS Director Integration Continuation]].

## Runtime configuration

Both Railway services must load the same release and vendor pin, the existing
Supabase key trio and internal shared secret. Provider credentials must be present
on the executing service. `vendors/STORY_ATOM_REF`, the gitlink and installed
`.story_atom_ref` must agree; do not override the pin with a Railway
`STORY_ATOM_REF` variable. The boot preflight refuses a missing or mismatched
vendor. The worker must use role `worker` with public `PORT=8080` so the platform
checks worker health instead of the loopback sidecar. See [[Deploy]].

For the director rollout, configure `MORPHEUSWIRE_MS_DIRECTOR_ENABLED=1`,
`MORPHEUSWIRE_MEDIA_BILLING_MODE=per_item` and an exact
`MORPHEUSWIRE_MS_EXECUTOR_REVISION` that selects the verified Supabase registry
row. The enabled flag defaults false; billing mode defaults legacy. An absent
executor revision reports `server_executor_configuration` and cannot authorize a
production plan. The registry requires current pricing/capability evidence,
actual account access and transport canaries; do not invent those attestations.

`MORPHEUSWIRE_ECONOMY_ENABLED` defaults **true** and
`MORPHEUSWIRE_ECONOMY_AUDIT_MODE` defaults **false**. Set their intended values
explicitly in hosted configuration so billing cannot silently change with an
environment edit. Director usage reconciliation runs in the fenced worker flow;
there is no extra director-reconciliation enable flag. Each run still requires
its owner-approved numerical budget, authoring consent, current stage grant and
real wallet/usage binding. Media item settlement and agent usage settlement must
both complete without charging an item twice.

Do not set `MORPHEUSWIRE_LOCAL_DEV` on hosted services. It disables gateway global
maintenance and makes local generation refusal apply unless separately enabled.
The hosted gateway starts payment reconciliation automatically: its interval
defaults to 300 seconds (minimum 60), and stale-order age defaults to 30 minutes
(minimum 5). The knobs are `MORPHEUSWIRE_PAYMENT_RECONCILE_INTERVAL_SECONDS` and
`MORPHEUSWIRE_PAYMENT_RECONCILE_STALE_MINUTES`.

## Required live probe

Run `python scripts/post_deploy_probe.py --base <live-url>` from the linked
checkout with Railway log access. Do not use the skip flags for release proof.
The probe requires all three results:

1. Five 200 responses each for `/ready`, `/version`, `/auth/config` and
   `/auth/lookup`, with each route's p95 at or below 1,500 ms.
2. Readable recent Railway web logs with zero `web-gateway` event-loop stalls.
3. The repository's live sign-in, existing-project open and agent-panel smoke:
   exactly three passed, zero failed and zero skipped.

Supply dedicated test credentials through the process environment as
`TEST_ACCOUNT_USER` and `TEST_USER_PASSWORD`, and pin
`TEST_WORKSPACE_PROJECT_ID` to a known existing workspace. If the source library
uses `TEST_USER_EMAIL` or `TEST_ACCOUNT_PASSWORD`, map those key names in the
loader without printing values. The probe's `.env.local` fallback understands
`TEST_ACCOUNT_PASSWORD`; an environment-only password under that alias is not
automatically mapped. The smoke performs sign-out, so schedule it after active
native UI verification and never substitute the operator account.

Keep the generated `output/post_deploy_probe.json` and corresponding logs as
evidence. Also confirm `/version` identifies the deployed commit and reports a
matching Story Atom pin, and that the worker publishes its current revision and
`worker_main_spawn` boot event. Green service status or `/ready` alone is
insufficient.

Native Browser verification must additionally exercise the actual production
budget, exact visual/clip review, Stop/resume and accepted export behavior against
the real database. Correlate the API, job, review and transaction IDs; the generic
three-test smoke does not exercise those director controls.

## Local bootstrap version-skew finding

After migrations became available, the running old per-project sidecar returned
a valid scene without `scopes` or per-scene `scope`. The modal accessed the absent
array and reached the application error boundary. The modal now keeps incomplete
setup responses blocked, and the backend's missing-graph branch always returns
both arrays while retaining executor prerequisites.

An authenticated read of the real Brass Key project before restarting returned
200 with gateway correlation `8230587e73c84952908b0d09c4655423`, a valid story
revision and `scene_0001`, but omitted both scope fields. Restarting only its
owned disposable sidecar produced 200 with correlation
`3919638d1bd4476f9e79d66c9de60522`, the same story revision,
`scopes: ["feature-length"]` and `scene_0001.scope: "feature-length"`. The only
remaining prerequisite was `server_executor_configuration`. No plan, paid request
or job was created by those reads. The bootstrap route tests pass (10), and the
modal behavior tests pass (9).

The deployment owner repeated the native Browser flow on the real running Studio:
opened Brass Key, then Production settings. The full budget form showed `key
exchange` and `feature-length`, the sole server-configuration blocker and a
disabled authorization button. No new browser console error followed the earlier
crash. Matching bootstrap reads at 02:15:20 and 02:15:24 UTC on 2026-09-06 returned
200: gateway correlations `fd327e008bcc48a5b1f84d26ea0da586` and
`edb56be32b2e4719b50cbc7433afdf8b`, with sidecar correlations
`e8918de40b25438f8614bbfe373e8680` and `922fed68d4414eecb755caf4602851e3`.
This verifies the live blocked-setup UI and its real DB read path. It does not
verify production authorization, paid execution or media acceptance.

Redacted response evidence and the original native console/screenshot are in
central `logs/20260905_director-continuation/bootstrap-before-restart.json`,
`bootstrap-after-restart.json` and `postmigration-modal-*`.
