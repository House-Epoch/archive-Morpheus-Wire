# Contributing to Morpheus Wire

## Source of truth

The active product and pipeline contract is `docs/morpheus_wire_v0.2.1.md`.
The implemented runtime map is `docs/Architecture/GRAPH_V5_ENSEMBLE_PIPELINE.md`.
Operational invariants live in `docs/Architecture/PRODUCTION_OPERATIONS.md` and
`docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md`.

The graph-v5 named-agent engine is the active path for new projects. The
retained Stage 0–7 orchestrator, manifest language, phase-2 node-REP writer,
and graph-v4 adapters are compatibility code for existing projects. Do not
add new product behavior to a compatibility module when the graph-v5 boundary
owns that behavior.

## Repository layout

- `apps/morpheus-studio/` — React/Vite Studio.
- `web/` — authenticated gateway, sidecar, workspace, and admin routes.
- `workers/` — hosted queue worker.
- `pipeline/ensemble/` — active graph-v5 execution engine.
- `pipeline/orchestrator.py` and `pipeline/phases/` — retained compatibility
  renderer and phase adapters.
- `pipeline/contracts/`, `docs/contracts/` — runtime and API contracts.
- `persistence/`, `supabase/` — database/storage access and migrations.
- `tests/` — canonical pytest suite; generated reports and project fixtures are
  not source files.
- `docs/archive/` — historical documents retained for context only.

## Local setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Set-Location apps\morpheus-studio
npm ci
Set-Location ..\..
```

Copy `.env.example` to a local environment file and provide the required
Supabase/provider values. Never commit `.env`, `.env.*`, credentials, tokens,
generated project data, logs, media, or test reports.

## Validation

Run focused checks first, then the relevant full surface:

```powershell
python -m pytest tests\test_graph_v5.py tests\test_ensemble_worker_bridge.py
python -m pytest
Set-Location apps\morpheus-studio
npm run lint
npm run build
Set-Location ..\..
```

Live pipeline probes and tests that require real Supabase/provider credentials
are marked `live`, `network`, and where applicable `e2e`. They skip unless the
corresponding opt-in flag and credentials are present. Run them intentionally
with the documented `RUN_LIVE_*` variables, and describe the result in the pull
request; they must not be converted into local-only fallbacks.

## Change workflow

1. Branch from `dev`; keep `main` deployable and
   `stable-checkpoint-production` reserved for release checkpoints.
2. Read `AGENTS.md`, `README.md`, and the relevant files in
   `docs/AGENT_READ_HERE_FIRST/` before architectural work.
3. Keep changes scoped to one behavior or contract. Update tests with code.
4. Do not introduce generated snapshots, PDFs, media, local projects, or
   runtime logs into commits.
5. After a substantial code, architecture, configuration, or workflow change,
   refresh the required snapshot:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\Update-ArchitecturalReport.ps1
   ```

6. Report validation results, migrations, rollout risks, and any intentional
   compatibility-boundary changes in the pull request.

## Generated data policy

Local `projects/`, `logs/`, `.local/`, `.test-artifacts/`, `dist/`, test PDFs,
architecture snapshot parts, and frontend dependencies are disposable or
machine-local. They are ignored and should be regenerated rather than copied
between worktrees. Preserve user-created project data separately before
cleaning a workstation.
