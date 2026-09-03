---
aliases: [WP-1, derived status implementation]
tags: [type/workpackage, project/morpheus-wire, status/planned]
updated: 2026-09-03
implements: "[[Project Status Derivation]] · [[Reliability Contract]] rules 3 and 10"
depends_on: nothing (first package after the cutover)
---
# WP-1 Derived Status and Terminal Classes

## Goal

`user_projects.status`, `current_gate` and `progress` become projections of
durable facts, written by exactly one function, and every job failure lands in
one of the three terminal classes. This closes the two largest user-visible
wedges from [[2026-09-03 Live Census]]: 68 projects "generating" with no job,
and 14 of 31 failures with no class.

## Current writers (all of these change)

| Writer | File | What it does today |
|---|---|---|
| Gateway workspace read | `web/routes/gateway_bridge_projects.py` `bridge_project_workspace`, the `checkpoint_patch` loop (~lines 1660–1700) | builds a status patch from the snapshot and calls `deps.touch_user_project_row(owner, project, status=…, progress=…, current_gate=…)` |
| Worker completion | `workers/supabase_pipeline_worker.py` `_sync_completed_project_listing` (~2124) → `_completed_project_listing_fields` → `_direct_graph_listing_fields` (~2057) | derives listing fields after a job completes and calls `persistence.update_user_project_listing_fields` |
| Project ensure | `persistence/projects.py` `project_metadata_from_dir` → `_project_phase_status(manifest)` (line 37) | stamps `morpheuswire_projects.status` from the legacy manifest ladder |
| Status math | `web/workspace_progress_storyatom.py` `derive_storyatom_status(project_dir, approvals, *, graph=None) -> (status, phase) | None` | the Story Atom-native ladder, already used by both writers above and by `web/workspace_phase_status.py`, `web/gateway_project_summary.py`, `web/sidecar_pipeline_gates.py`, `pipeline/llm/project_tools.py` |

## Steps

1. **Move the derivation out of `web/`** so the worker does not import web
   code for it. Create `pipeline/storyatom/status.py`:
   ```python
   @dataclass(frozen=True)
   class ProjectStatus:
       status: str            # onboarding | skeleton_review | generating_references | … | complete | archived_v5
       phase: int             # ladder phase, 0..7
       gate: str | None       # current human gate or None
       progress: int          # 0..100, monotone within a stage
       failure: FailureCard | None   # only for needs_input

   def derive_project_status(project_dir: Path, *, approvals: dict, jobs: list[dict]) -> ProjectStatus
   ```
   Body = today's `derive_storyatom_status` plus the job rows: a non-terminal
   row for a stage forces `generating_<stage>`; a terminal `error` row whose
   `payload.terminal_class == "needs_input"` yields the review status for that
   stage plus a `FailureCard(cause, message, action)`. Keep
   `web/workspace_progress_storyatom.derive_storyatom_status` as a thin
   wrapper for one release, then delete it.
2. **One writer.** Add `persistence/projects.py::write_derived_status(project_id, owner_user_id, ProjectStatus)`
   that patches `user_projects` (`status`, `current_gate`, `progress`) and
   `morpheuswire_projects.status` in one call, and refuses any status not in
   `pipeline/storyatom/status.KNOWN_STATUSES`. Route the gateway checkpoint
   patch and the worker listing sync through it; delete `_project_phase_status`
   and the manifest-based stamp in `project_metadata_from_dir`.
3. **Call it at the right moments.** After every `transition_morpheuswire_pipeline_job`
   in the worker (`_transition_claimed_job`, `_publish_completed_job_while_owned`,
   the requeue paths); after every gate approval in the sidecar/gateway; on
   every `bridge_project_workspace` read when the derived value differs from
   the row (cheap: the read already loads jobs and production state).
4. **Terminal classes.** In `workers/supabase_pipeline_worker.py`
   `_classify_failure_cause` (~6203) add the final fallback: if no rule
   matched, classify `retry_transient` when the excerpt matches a transport
   signature (`_has_transient_supabase_5xx_text`, timeouts, connection reset),
   otherwise `needs_input` with the redacted excerpt as the message. Persist
   `payload.terminal_class` next to `payload.failure_cause` on every error row.
   Never write blank or `unknown`.
5. **Sweep.** Add `repair_stale_status_labels(persistence)` to the worker loop
   (every 60 s, alongside `repair_stale_running_jobs`): select
   `user_projects` where `status like 'generating_%'` and no row in
   `morpheuswire_pipeline_jobs` with status in (queued, running, cancel_requested)
   for that project; re-derive and write; emit `worker_status_label_repaired`
   (register the event in `core/event_registry.py`).
6. **One-off migration of the column.** `scripts/rederive_project_status.py`:
   dry-run by default, prints `project_id, before → after`; `--apply` writes.
   Run once after deploy; expected to touch ~68 rows.
7. **Tests.** `tests/test_project_status_derivation.py` on the frozen fixture
   (`tests/fixtures/storyatom_package_smoke/orchid_confident_short_film_20260818`):
   every ladder position with and without a running job, a `needs_input`
   failure card, `archived_v5`, and the sweep re-deriving a stale label.

## Acceptance

- `select count(*) from user_projects where status like 'generating_%'`
  equals the count of distinct projects with a non-terminal job, continuously
  (checked by the sweep's own metric).
- Zero error rows with blank or `unknown` `payload.failure_cause` in 7 days.
- `grep -rn "\"status\":" web workers persistence` shows a single writer.

## Rollback

The column values are projections; reverting the code restores the old
writers and the sweep stops. No schema change is involved.
