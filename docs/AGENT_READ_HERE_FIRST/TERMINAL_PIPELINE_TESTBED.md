# Terminal Pipeline Testbed

## Purpose

`python -m pipeline.testbed` is the terminal-only driver for the active
`ensemble_v0_2_1` graph-v5 pipeline. It does not call Studio, gateway, sidecar,
or browser routes. Every invocation records command inputs, terminal events,
stage input/output artifact evidence, mechanical checks, structured-agent call
metrics, JSON field inventories, stdout/stderr records, and a US-Letter PDF.

The testbed wraps `pipeline.ensemble.runner.EnsemblePipeline`; it is not a
second pipeline implementation. A per-project SQLite control envelope at
`observability/terminal_envelope.sqlite3` mirrors the deployed job lifecycle,
event stream, explicit gate actions, and fenced single-writer behavior. The
canonical runner remains the authority for phase ownership, project artifacts,
approval gates, prompt contracts, native-3D checks, consent, and paid-media
authorization.

The terminal route loads only the repository-root `.env` file. It does not
overlay `.env.local`, so the batch launcher and Python module have one explicit
configuration source.

## Local-only boundary

Terminal operations are local-only even when provider calls are live. For the
duration of every operation the envelope removes Supabase, `DATABASE_URL`,
Redis/Valkey, and R2 credentials from the process environment and forces the
graph source to `local`. The root `.env` may contain those values for the web
stack; the CLI records their key-name presence in diagnostics but cannot use
their values. `XAI_API_KEY` and `REPLICATE_API_TOKEN` remain available so an
operator can exercise the real providers without exercising hosted persistence.

The SQLite envelope is a control-plane twin, not a replacement database for
the narrative graph. It records terminal jobs, ordered events, gate actions,
error fingerprints, and a monotonically fenced writer lease. A heartbeat thread
renews only the local lease and never polls the pipeline, frontend, or a remote
service. A second CLI process fails closed while the lease is active.

This is deliberately not a hosted security twin: it exposes no server or
listener and has no Supabase Auth/RLS boundary. Access is therefore the host
filesystem and organization endpoint policy. Do not place the project on a
publicly shared directory.

## Execution lane

Live-provider execution is the only authoring lane. It requires an existing
local project, uses configured providers, and still keeps all persistence
local. There is no offline/smoke/fixture mode.

```powershell
python -m pipeline.testbed `
  --project-dir C:\path\to\project `
  --through-phase 1
```

A full authoring test can explicitly approve test checkpoints:

```powershell
python -m pipeline.testbed `
  --project-dir C:\path\to\project `
  --through-phase 5 `
  --auto-approve `
  --approval-actor terminal-test-operator
```

## Phase and media boundaries

The staged authoring report uses the active graph-v5 phase names:

| Phase | Testbed stage |
|---|---|
| 0 | Source freeze |
| 1 | World / Story / Scene / Cast |
| 2 | Prop / Spatial BUILD |
| 3 | Beat / ACTS |
| 4 | Mechanical six-camera frames |
| 5 | Scope media plan |

Billable work remains a separate operation. `--render` may be repeated in live
mode for `references`, `frames`, `clips`, and `export`. The existing immutable
spend-plan authorization and graph gate checks still fail closed; the testbed
does not create or weaken approvals.

```powershell
python -m pipeline.testbed `
  --project-dir C:\path\to\approved-project `
  --from-phase 5 --through-phase 5 `
  --confirm-media-spend `
  --render references `
  --render frames `
  --render clips `
  --render export
```

## Observability

Every live run rolls agent usage into:

- `reports/agent_outputs/*.json` — per-call metrics envelopes (ensemble roles
  and harvested Story Atom calls)
- `reports/ensemble_run.json` — `agentCalls`, `usage` token/cost rollup,
  `storyEngine`, and `storyAtomObservability` harvest summaries
- `reports/storyatom_usage_<stage>.json` — stage harvest snapshots
- `story_atom/<project_id>/usage.json` — vendor-native usage ledger
- `reports/cli_runs/<run-id>/` — stage evidence, terminal events, PDF
- Central-Docs content-free process log under the project label

Story Atom stages 1 and 3 never leave empty CLI `agentCallCount` values: the
runner harvests `usage.json` after each successful stage (and on resume).

Paid media remains a separate `--render` step with `--confirm-media-spend`.
Phase 5 authoring only writes the media plan and may list intentional
blockers until spend is confirmed.

## Evidence layout

Live runs default to:

```text
<project>/reports/cli_runs/<run-id>/
  command.json
  run.json
  terminal_events.jsonl
  stdout.log
  stderr.log                    # failure only
  pipeline_testbed_report.pdf
```

The same content-free terminal events are also written to:

```text
CENTRAL_DOCS_DIR/morpheuse-wire/logs/<yyyyMMdd-HHmmss>_pipeline-testbed.log
```

`run.json` is the machine-readable report authority. Each phase carries hashed
inputs, new or changed outputs, changed/new/deleted JSON field paths, mechanical
checks, duration, and content-free failure fingerprints. The PDF presents those
same facts as stage tables. Unchanged checkpoint fields are omitted rather than
reproducing the final graph six times.

## Privacy and logging

Smoke output is repository-owned fixture data, so exact values may appear in
the local PDF. Live output values remain content-free by default: string fields
are represented by byte count and SHA-256 while field paths, types, numeric
metrics, booleans, validation, tokens, and costs remain visible. Exact live
values appear only when the existing trusted, consent-backed full-pipeline
observability context is active. A CLI flag cannot enable capture.

Secret values are never written. `command.json` records only the presence of
required environment key names. Provider errors are stored as type, byte count,
and SHA-256 rather than response bodies.

Progress is event-driven: phase and media-operation lifecycle events start and
stop a local spinner. Redirected/non-interactive output receives stable progress
lines without carriage-return animation. There is no frontend/status endpoint
polling loop. Pass `--quiet` when another process needs JSON-only stdout.

## Operations and upkeep

Inspect prerequisites without creating an envelope database:

```powershell
scripts\pipeline_testbed.bat --doctor --project-dir C:\path\to\project
```

Doctor also verifies the `vendors/` submodule pins (`vendor_spatial_pin`,
`vendor_spatial_artifacts`, `vendor_story_atom`) against
`pipeline/spatial/spatiallang/VENDOR.md`, and every recorded run repeats the
same filesystem-only comparison as a `vendor lineage` stage check. An
uninitialized submodule is a warning, never a failure; an initialized
submodule that drifted from the recorded pin fails until
`scripts/sync_spatial_vendor.py` and a matching pin commit reconcile it (see
`docs/VENDORS.md`).

Inspect recent jobs and the redacted writer-lease state:

```powershell
scripts\pipeline_testbed.bat --status --project-dir C:\path\to\project
```

Approve one existing canonical checkpoint locally. The actor is mandatory and
the mutation is protected by the same writer fence:

```powershell
scripts\pipeline_testbed.bat `
  --project-dir C:\path\to\project `
  --approve-gate outline `
  --approval-actor internal.user
```

Resume is the normal canonical phase range operation: use `--from-phase` with
an existing validated checkpoint. The runner revalidates its own prerequisites;
the envelope records a new job instead of mutating prior job history.

## Verification

```powershell
pytest -q tests/test_pipeline_testbed_cli.py
```

This proves lane selection, remote-store credential projection, SQLite job
history, writer fencing and takeover, privacy-safe field inventorying, JSON
delta reporting, the full Phase 0-5 smoke, terminal and Central-Docs logs, and
PDF generation. The worker-bridge tests additionally verify the deployed
operation-to-graph/media command mapping. The broader ensemble/media/export/
ledger suites remain required because the testbed delegates to those production
components.
