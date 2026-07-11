# Workflow Ledger and Pipeline Integrity Observability

## Outcome

Pipeline runs now produce a durable, queryable shadow execution ledger and
portable integrity reports without changing queue/claim authority.
`morpheuswire_pipeline_jobs` remains the only queue/claim/lease authority. The
workflow ledger proves what a run, stage, attempt, and artifact actually did;
its stage lease fences compiler completion and does not claim queue jobs.

This closes a different failure class than ordinary logging: a process can
return success while dropping authored spatial data, omitting an artifact, or
leaving the manifest and filesystem inconsistent. The integrity analyzer joins
the lifecycle record with artifact evidence, manifest state, quality gates,
structured telemetry, and the native-3D handoff audit so those silent outcomes
are visible in Studio.

## Local architecture

```text
Studio operation
    -> local sidecar launches pipeline/orchestrator.py
       -> jobs/process remains execution authority
       -> LocalWorkflowLedger records shadow facts
          -> observability/workflow_ledger.sqlite3 (queryable history)
          -> observability/workflow_report.json (portable/UI contract)
          -> observability/workflow_report.md (human incident artifact)
       -> integrity analyzer reconciles
          - project_manifest.json phase state
          - phase quality/reuse gates
          - logs/telemetry/events.jsonl
          - artifact path/size/SHA-256 evidence
          - ActFrame/construct/grounding/prompt lineage
    -> GET /api/projects/{id}/observability
    -> Studio Integrity panel
```

The SQLite file and its WAL/SHM companions are intentionally excluded from
project-assets synchronization. A live database cannot be uploaded safely
during a transaction. JSON and Markdown exports remain eligible for artifact
sync and incident collection.

## Recorded model

The local schema is versioned by `workflow_meta.schema_version` and contains:

- `pipeline_runs`: run scope, status, timing, safe host/build/config metadata,
  graph revision/hash, errors, configured/effective mode, claim authority.
- `stage_runs`: stable stage key, phase, lifecycle, input hash, input/output
  counts, timing, skip/failure details, post-stage quality issues.
- `work_items`: the stage execution item today, with the frozen uniqueness
  contract `(run_id, stage_key, entity_key, input_hash)`. Compiler extraction
  can expand this to per-frame/entity items without replacing the schema.
- `work_attempts`: numbered attempts, terminal outcome, duration, errors, and
  diagnostics.
- `artifacts`: role, project-relative path, kind, byte count, modification time,
  SHA-256 or explicit deferred-hash state.
- `artifact_edges`: declared input-to-output lineage.
- `workflow_events`: recorder lifecycle events.
- `anomalies`: reconciled integrity findings and evidence.
- `stage_leases`: monotonic fence versions and terminal lease state.
- `stage_commits`: immutable manifest identity keyed by input and contract
  hashes.
- `outbox_events`: atomic downstream notification evidence.

Secrets are never enumerated from the environment. The recorder uses an
allowlist of non-secret runtime settings, excludes common secret/key files from
artifact discovery, stores no prompt bodies in the workflow report, and applies
PII/credential redaction recursively before API/report output.

## Stage and artifact flow

`pipeline/orchestrator.py` is the lifecycle choke point. At run start it opens
the shadow ledger when the exact flag parser returns `shadow` or `primary`. At
every phase it:

1. registers declared input artifacts and computes the stage input hash;
2. opens the stage work item and numbered attempt;
3. dispatches the existing phase implementation;
4. records skipped, completed, cancelled, or failed lifecycle state;
5. registers declared outputs and input-to-output edges;
6. reruns the phase reuse/quality contract after success;
7. exports a live report after each terminal stage and after the run.

Report/export failures are fail-open. A required transactional Stage-2 commit is
not observability-only: if its validation, fence, object verification, or atomic
database commit fails, the job cannot be reported successful. Conversely, a
pipeline exception is recorded before it is re-raised.

## Integrity findings

The analyzer currently raises structured findings for:

- a completed run containing failed, cancelled, or open stages;
- stage success without output evidence;
- stage success while its recorded or current quality gate fails;
- ledger/manifest phase-state disagreement;
- stale open stages and repeated recent pipeline failures;
- stage duration regression against at least three historical samples;
- missing, resized, path-escaping, or SHA-mismatched artifacts;
- successful runs with error/failure telemetry;
- ledger activity with no correlated telemetry;
- native camera-facing mismatch;
- missing ActFrames, spatial grounding, or location constructs;
- broken ActFrame content-hash lineage;
- frame prompts that fail to attach native camera previs.

The health score is a transparent severity rollup, not an ML verdict: start at
100, subtract 25 per critical, 8 per warning, and 2 per informational finding;
a failed run is capped at 35.

## Studio operations UX

The project navigation exposes an `Integrity` control. Its operator panel is a
live read surface, not a queue mutation surface. It includes:

- overall score, recording mode, and explicit `jobs authority` label;
- run/stage/attempt/artifact totals and live run state;
- ordered stage timeline with duration and evidence counts;
- native-3D scorecard for ActFrame, grounding, camera facing, and prompt previs;
- severity-sorted findings with expandable evidence;
- filterable artifact/hash/lineage table;
- manual integrity scan (full hashes only when the run is not writing files);
- JSON and Markdown artifact links.

While a recorded run is active, the open panel refreshes every four seconds.
Closing it stops the extra polling.

Local Studio traffic remains same-origin through the Vite gateway proxy,
including `/runtime/.../ws` upgrades. Browser WebSocket bearer credentials are
offered through a credential-bearing subprotocol while the gateway negotiates
only `morpheuswire-v1`; access credentials are therefore absent from socket
URLs and browser connection-error text. Shared observer links retain their
separate read-only share-token path.

Windows file logging uses a contention-tolerant rotating handler. If another
gateway/sidecar/worker process temporarily owns the rollover file, the active
record is appended and rollover is retried later instead of emitting an
internal logging traceback or dropping the event.

Failed-stage reports reconcile the manifest's persisted `blockedReason` and
`blockedDetails` over a generic CLI `SystemExit(1)`, so the operator sees the
actionable cause in the stage timeline. Phase-2 checkpoint publication also
uses the compact `creative_output/p2cp/` layout, collision-resistant bounded
path components, short process-unique sibling temp files, and Win32
extended-length I/O. This removes the live 268-character temp-source failure
class instead of retrying the same over-limit path. Atomic publishing recreates
the complete temp source when it genuinely vanishes, and persistence tree scans
exclude `.tmp`, `.partial`, and `.lock` scratch files.

The gateway reads a proxied request body before starting a project runtime or
renewing a writer lease. If browser navigation cancels a superseded request,
Starlette's `ClientDisconnect` is recorded as the informational
`proxy_runtime_http_client_disconnected` event and terminates as HTTP 499. It no
longer escapes as an unhandled ASGI exception or appears to be a project error.

Local-subprocess worker status survives a sidecar restart at the read and
retry boundaries. When no in-memory subprocess is attached, `/workers` reads
terminal rows mirrored to `morpheuswire_pipeline_jobs` and ignores orphaned
queued/running rows. A retry can recover its target from that durable failure
or, when local cloud sync is disabled, from the manifest's explicit blocked
phase. Studio treats `user_projects.status` as a workflow-stage label rather
than proof of live execution: blocked state wins over the legacy generating
fallback, and Stop is shown only for an authoritative running worker marked
cancellable. This prevents a terminal Phase-2 failure from remaining frozen at
29% with a non-functional Stop button after a runtime restart.

## Flags and authority

`MORPHEUSWIRE_WORKFLOW_LEDGER` accepts exactly:

- `0`: recorder off;
- `shadow`: recorder on, jobs remain claim authority;
- `primary`: reserved configured value. The local recorder still reports
  effective `shadow` and `jobs` authority and emits a critical cutover warning.

The explicit local frontend subprocess branch promotes unset/off to `shadow`
so local user-driven tests always produce evidence. Queue mode returns before
that branch and is not silently changed.

For a true local frontend canary, launch the gateway/sidecar with
`MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION=1`. Project phase operations then use the
local orchestrator subprocess even when Supabase queue persistence is
configured. `MORPHEUSWIRE_LOCAL_PIPELINE_SYNC_TO_SUPABASE=0` (default) keeps
generated outputs local; set it to `1` only when an intentional cloud artifact
sync is part of the test. Authentication/project authorization still follows
the normal gateway path.

`MORPHEUSWIRE_WORKFLOW_LEDGER_HASH_MAX_BYTES` controls the automatic hashing
ceiling (default 128 MiB). Larger files retain path/size/mtime and an explicit
`deferred_large_file` state. A manual scan verifies recorded hashes up to
256 MiB when the run is not active.

## Supabase path

The hosted shadow/transaction path is defined by these ordered migrations:

- `20260710090000_workflow_ledger_baseline.sql`
- `20260710193000_workflow_observability_extensions.sql`
- `20260711130000_fenced_transactional_stage_commits.sql`

The extension adds timing/error/config columns, artifact evidence, and anomaly
rows. The fenced migration adds service-only lease/begin/heartbeat/commit/release
RPCs. Stage 2 dual-records its locally verified commit through those RPCs. RLS
is enabled with no public access. None of these functions claims a pipeline job;
the existing jobs table remains authoritative.

Hosted rollout/check remains:

1. apply and verify the ordered migrations;
2. configure `MORPHEUSWIRE_WORKFLOW_LEDGER=shadow` and keep jobs authoritative;
3. run a Stage-2 canary and verify matching run, stage, item, attempt, commit,
   artifact, lease, and outbox rows;
4. verify a forced abort becomes terminal and a stale fence cannot commit;
5. reconcile outbox lag and open-stage anomalies in Admin Console;
6. only then consider a separately designed primary claim cutover.

## Operator commands

Inventory or refresh any project, including a legacy benchmark:

```powershell
.\venv\Scripts\python.exe scripts\workflow_observability.py C:\path\to\project
```

Recompute eligible SHA-256 values and return non-zero on critical findings:

```powershell
.\venv\Scripts\python.exe scripts\workflow_observability.py C:\path\to\project --verify-hashes --strict
```

The same scan is available in Studio and at:

```text
GET  /api/projects/{project_id}/observability
POST /api/projects/{project_id}/observability/scan?verify_hashes=true
```

Windows local-canary gateway (authenticated gateway on port 3000, local
pipeline subprocesses, no Supabase artifact upload):

```powershell
.\venv\Scripts\python.exe scripts\run_local_canary_gateway.py `
  --projects-root "$HOME\.morpheuswire-local-data\projects" --port 3000
```
