# Pipeline Stage Contracts

The authoritative Stage 0-7 definitions live in `pipeline/contracts/registry.py`.
Do not create stage-local copies of input/output patterns, retry policy, or
concurrency limits. The workflow ledger, transaction runner, Studio pipeline,
and Admin Console all consume this registry.

## Mechanical workflow

```powershell
.\venv\Scripts\python.exe -m pipeline.contracts list
.\venv\Scripts\python.exe -m pipeline.contracts describe --stage 2
.\venv\Scripts\python.exe -m pipeline.contracts template --stage 2
.\venv\Scripts\python.exe -m pipeline.contracts validate --stage 2 --project <project-dir> --role inputs
.\venv\Scripts\python.exe -m pipeline.contracts validate --stage 2 --project <project-dir> --role outputs
```

A compiler fulfills a contract only when it validates inputs, holds a current
fenced lease, creates idempotent work items, writes into transaction staging,
validates outputs, content-addresses them, and atomically records the commit,
artifact evidence, completion state, and outbox event. A mutable file existing
at an expected path is not completion evidence by itself.

The generated `template` is the implementation checklist. Its work-item fields
match the ledger record (`run_id`, `stage_key`, `entity_key`, `input_hash`,
`attempt_no`, `status`), and its retry/concurrency values come from the same
stage definition used by execution. A compiler must not invent a parallel
configuration copy.

Stage 2 is the first strict handoff: it publishes
`creative_output/stage2_bundle.json`. Stage 3 must resolve and verify this bundle
instead of independently guessing between `manifest.md` and stale prose files.
The bundle distinguishes authored references from deterministic compatibility
projections and verifies every referenced file by SHA-256.

## Stage 2 commit boundary

```text
validated Stage-1 inputs
  -> atomic hosted begin (run + stage + item + attempt + fenced lease)
  -> Phase-2 compiler and quality gate
  -> stage2_bundle.json
  -> content-addressed .pipeline/objects/sha256/*
  -> immutable .pipeline/commits/{run}/phase_2_writer.json
  -> atomic hosted commit (artifacts + terminal states + outbox)
  -> Stage 3 may consume the verified bundle
```

If the subprocess, worker ownership, heartbeat, validation, or commit fails,
the held lease cannot produce success. Releasing an uncommitted hosted lease
terminally marks its run/stage/item/attempt failed and emits `stage.aborted`, so
Admin Console never mistakes an abandoned Stage 2 for live work.
