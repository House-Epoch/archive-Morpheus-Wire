---
aliases: [incident, on-call, triage]
tags: [type/runbook, area/ops, project/morpheus-wire]
updated: 2026-09-04
---
# Incident Playbook

## A project looks stuck

1. Read its jobs (see [[Supabase Read-only Queries]]): is there a non-terminal
   row? If not, the status label is stale — re-derive
   ([[Project Status Derivation]]); nothing is running.
2. If a row is `running` with `updated_at` older than 5 minutes, the worker
   died: the fence lapses, `repair_stale_running_jobs` requeues at 10 minutes.
   Check `worker_health_signals` for a live worker of the current deploy.
3. If a row is `error`: read `payload.failure_cause` and `payload.stderr_excerpt`.
   - `retry_transient` → it will requeue itself; wait one backoff.
   - `needs_input` → the message names the action (credits, outline, upload).
   - `storyatom_authoring_problem` → Story Atom exit 2; the problem lines are
     the message; fix the input or the vendor package.
   - blank/`unknown` → a contract violation; classify from the excerpt and
     file a fix under [[Reliability Contract]] rule 3.
4. Dead-lettered (`payload.dead_lettered`): clear with
   `POST /api/projects/{id}/workers/{key}/clear-failure`, then retry.

## Video jobs fail after clips exist

Verifier rejecting paid work is a rule-2 violation. Confirm the clips exist in
production state and Storage; if they do, the fix is in the classifier, not a
re-render. Never re-render paid clips to satisfy a verifier.

## Users see retry screens

- `503 Retry-After: 2` on everything → GoTrue blip (auth middleware). Check
  Supabase status; WP-6 removes the dependency.
- `502/503/504` on `/runtime/*` → per-project sidecar churn; restart the web
  service; WP-3 removes the sidecar.
- Blank project list → `fetch_user_projects_rows` failed; the gateway falls
  back to a recent cache for a bounded time.

## The landing page appears after opening a project

Treat this as **session loss**, not a workspace bug. Check, in order:

1. Browser: is the `sb-*-auth-token` localStorage key gone, and did the tab
   make any `supabase.co` request? No key and no request means the session
   was cleared by a SIGNED_OUT event, not by a failed refresh.
2. Was any other client (a Playwright smoke, a live probe, another browser)
   signed in as the same account and did it sign out? Sign-out is global
   scope until WP-12 Part A; every session of the user is revoked.
3. Supabase auth audit log for a `logout` at the minute in question.
4. `railway logs --service web` for `gateway_request` lines on
   `/auth/bootstrap` and `/bridge/projects/{id}/workspace` (once Part A
   lands; today there is no request log, so the server side has no evidence).

Reproduced live on 2026-09-04: [[2026-09-04 Production Audit]] § Incident.

## Media missing from the Studio

1. `morpheuswire_project_assets` row exists? If not, the upload never landed.
2. Object exists in Storage at `storage_object_path`? If not, re-render.
3. Production state pointer for the cid? If not, the stamp step was skipped;
   hydration from the asset index rebuilds it.
Never call media "missing" before checking all three; the asset overlay once
re-uploaded whole graphs every few seconds because of a false negative.

## Money disagrees

Compare the immutable ledger (`morpheuswire_credit_transactions` for the
project) with the Studio total; the ledger wins. Provider spend without an
authorization row is a rule violation; find the call in
`morpheuswire_api_call_logs` by correlation id. See [[Financial Reconciliation]].

## Vendor drift

`GET /version` → `storyAtomPinMatches: false` means Railway's `STORY_ATOM_REF`
variable or a stale build beat the pin file. Delete the variable, redeploy.

## Privacy

Suppress capture (`MORPHEUSWIRE_IMPROVEMENT_CAPTURE` stays 0), mark samples
for purge, run `purge_expired_morpheuswire_improvement_samples`, keep the
content-free audit rows.

Related: [[Observability]] · [[Worker and Job Lifecycle]] · [[Reliability Contract]]
