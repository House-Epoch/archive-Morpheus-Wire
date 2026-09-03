---
aliases: [status derivation, project status, derived status]
tags: [type/plan, area/pipeline, project/morpheus-wire, status/planned]
updated: 2026-09-03
implements: "[[Reliability Contract]] rule 10"
---
# Project Status Derivation

The census found 68 projects labelled `generating_*` with zero running jobs.
The label was a cached string written by whichever process last computed it,
and nothing ever recomputed it after the job died. Status must be a function.

## The function

```text
status(project) =
  if archived_v5                         → archived_v5
  elif no atom_outline job ever          → onboarding
  else for stage in ladder (outline … export):
      if stage has a running/queued job   → generating_<stage>
      elif stage facts incomplete
           and last job for stage failed  → <stage>_review with failure card  (needs_input)
      elif stage facts incomplete         → generating_<stage> ONLY if a job exists; else <previous>_review
      elif gate for stage not approved    → <stage>_review
  → complete
```

Inputs, all durable:

1. `morpheuswire_pipeline_jobs` for the project (status, job_key, failure class).
2. Production state facts through `pipeline/storyatom/recovery.py`
   (expected ids from the Story Atom package vs. rendered ids).
3. Approvals (`morpheuswire_approval_events` / `user_projects.*_approved_at`).

`web/workspace_progress_storyatom.derive_storyatom_status` already implements
most of this ladder; WP-1 makes it the **only** writer of
`user_projects.status` and `current_gate`, called on every workspace read and
after every job transition, and removes every other assignment
(`web/workspace_phase_status.py` fallbacks, listing sync in the worker).

## Invariants

- `generating_*` implies a non-terminal job row exists for that stage. The
  repair sweep asserts this every minute and re-derives violators.
- A failed job with `needs_input` shows the review state for the stage plus a
  failure card naming the action; it never shows `generating_*`.
- `complete` requires the export artifact to exist in production state.

## Migration

1. Ship the derivation as the single writer (code).
2. One-off: re-derive every non-archived project and update the column
   (`scripts/rederive_project_status.py`, idempotent, logs before/after).
3. Add the worker-loop assertion sweep.

Acceptance: `SELECT count(*) FROM user_projects WHERE status LIKE 'generating_%'`
equals the number of distinct projects with a non-terminal job, within one
sweep interval, continuously.

Related: [[Worker and Job Lifecycle]] · [[Studio Frontend]] · [[Execution Plan]]
