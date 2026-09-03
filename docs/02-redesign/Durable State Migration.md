---
aliases: [durable state, disk to supabase, pod-local state]
tags: [type/plan, area/data, project/morpheus-wire, status/planned]
updated: 2026-09-03
implements: "[[ADR-002 Supabase is the only durable state]]"
---
# Durable State Migration

Every fact that today lives only on a pod's disk, with its durable home.

| Fact | Today | Durable home | Notes |
|---|---|---|---|
| Gate approvals | `workspace_state` approvals map on disk, reconciled from DB with a TTL | `morpheuswire_approval_events` (exists) + `user_projects.*_approved_at` | gateway writes the row in the approve request; readers never consult disk |
| Spend gate vouchers | `reports/media_spend_gate_approvals/<stage>.json`, uploaded by the caller (3 of 4 paths forgot) | `morpheuswire_media_execution_authorizations` (exists) | the authorization row *is* the voucher; the file is deleted |
| Spend authorizations | `reports/media_spend_authorizations/<stage>_<hash>.json` + DB row | DB row only | worker reads the row by `(project_id, stage, authoring_revision)` |
| Production state | `graph/production_state.json`, synced with merge-on-hydrate | Storage object `…/graph/production_state.json` + `morpheuswire_project_assets` row; single writer = the job that owns the fence | read by gateway through a 20 s cache; written only by the worker/job or by an edit request under the write lease |
| Story Atom `store.db` | uploaded at terminal sync only | upload a closed snapshot at every wave boundary (`store.db` is closed between waves) + checkpoint receipt as a `morpheuswire_pipeline_jobs.payload.checkpoint` field | bounds loss to one wave |
| Execution-frontier / retry checkpoint | sandbox files, deliberately not hydrated | `payload.checkpoint` on the job row (wave suffix, attempt) | a rescued claim on another pod resumes at the same suffix |
| Write leases | `_write_leases` dict in gateway memory | `morpheuswire_write_leases(project_id pk, session_id, expires_at)` | one row per project, 30 s TTL, renewed by mutations |
| Media revisions (undo stack) | `.revisions/<id>/` folders, 3 deep | Storage objects + `morpheuswire_media_revisions` rows (table exists) | revert = pointer swap in production state |
| Media style branches | `media_branches/<style>/` folders | Storage prefix per style + production state field | |
| Operator-upload lock | `<still>.operator-upload.json` | production state field `operator_upload: true` on the cid | |
| Workflow ledger | per-project SQLite | keep as local diagnostic only; drop the 13 mirror tables | not durable by design |
| Circuit breaker | per process | keep (provider health); job quarantine already on the row | |
| Project rows cache, snapshot cache, asset index | per process, ≤ 20 s | keep; writer invalidates its own pod; TTL bounds staleness | |

## Rules

1. A read path never hydrates a folder to answer. It reads rows and objects.
2. A write path writes the row/object first and updates any local copy second.
3. Local disk is scoped to a job attempt and deleted with it.
4. Any `.json` under `graph/` or `reports/` that is still read by a request is
   a bug; grep `project_dir /` in `web/` after WP-3 and treat every hit as a
   defect to fix.

## Verification

- Kill the worker pod mid-stage in a canary; the rescued job resumes at the
  same wave suffix on a fresh pod and the final CID count equals the expected
  count with no duplicate provider calls.
- Two web replicas: approve a gate on one, read the workspace on the other
  within 1 s; both agree.
- Delete `/data/projects` on a running web pod; every read still succeeds.

Related: [[Data Model]] · [[Worker and Job Lifecycle]] · [[Sidecar Retirement]]
