# Active Project Objects

This page is the compact status index for contributors. Detailed product and
runtime authority remains in the active architecture documents.

## Active

- Product contract: `docs/morpheus_wire_v0.2.1.md`
- Graph-v5 runtime: `pipeline/ensemble/`
- Native spatial runtime: `pipeline/spatial/`
- Hosted queue worker: `workers/supabase_pipeline_worker.py`
- Gateway and sidecar: `web/gateway_app.py`, `web/sidecar_app.py`
- Workflow integrity: `pipeline/kernel/`, `observability/`, and
  `docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md`

## Compatibility

The Stage 0-7 renderer, manifest language, phase-2 node-REP path, and v3/v4
adapters remain only for existing-project migration and the pre-release Studio
media bridge. New graph-v5 behavior belongs in `pipeline/ensemble/` and its
explicit contracts.

## Known follow-up

- Keep billing and economy policy changes separate from infrastructure cleanup.
- Replace intentional fail-open operational paths with explicit maintenance
  mode before enabling production billing.
- Run credentialed live smoke and provider checks in a deployment canary.
