# Morpheus Wire Testing Plan

This plan consolidates the scattered Python, web UI, desktop, architecture, and live smoke checks into one repeatable harness for the current Railway/Supabase implementation.

## Test lanes

| Lane | Command | Scope | External services |
| --- | --- | --- | --- |
| `unit` | `python scripts/test_harness.py --lane unit` | Hermetic Python contracts for graph schema, prompt assembly, server state, workers, media paths, Supabase persistence doubles, and architecture tooling | No |
| `frontend` | `python scripts/test_harness.py --lane frontend` | Morpheus Studio lint, TypeScript build, Vite build, and reusable golden-path Playwright specs | No |
| `architecture` | `python scripts/test_harness.py --lane architecture` | Regenerates `docs/Architectural_Report.md` and validates the architecture-report tests | No |
| `deploy-parity` | `python scripts/test_harness.py --lane deploy-parity` | Local Railway-parity stack smoke: frontend build, Supabase env validation, sidecar/gateway/worker startup guidance, and optional live pipeline smoke | Optional Supabase + model APIs |
| `all` | `python scripts/test_harness.py --lane all` | Unit + frontend + architecture | No |

`deploy-parity` is intentionally not part of `all` because it may claim live Supabase queue jobs when `SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1` and the live generation smoke can spend real API credits.

## Coverage matrix

| Surface | Automated now | Harness owner | Gaps to add next |
| --- | --- | --- | --- |
| Graph and prompt contracts | `tests/test_alignment_contracts.py`, `tests/test_prompt_refactor_unit.py`, `tests/test_corrective_fixes.py`, `tests/test_phase_2_resume.py` | Python unit lane | Add fixture snapshots for every public sample story archetype |
| Phase orchestration and resume | `tests/test_pipeline_resume.py`, `tests/test_server_pipeline_jobs.py`, `tests/test_server_stage_context.py`, `tests/test_worker_service.py` | Python unit lane | Add queue reclaim race tests with a fake clock and multiple workers |
| Media and cloud-first storage | `tests/test_media_io.py`, `tests/test_media_paths.py`, `tests/test_supabase_persistence.py`, `tests/test_web_gateway_media.py`, `.agents/skills/testing-cloud-storage/SKILL.md` | Python unit + deploy-parity lanes | Add a nightly Supabase storage signed-URL probe against a disposable project |
| Worker failure classification | `tests/test_worker_failure_classification.py`, `tests/test_rep_health_coordinator.py`, `tests/test_rep_coordinator.py` | Python unit lane | Add circuit-breaker timing tests with deterministic half-open probes |
| Workspace projection/API | `tests/test_workspace_api.py`, `tests/test_project_tools.py`, `tests/test_project_report.py` | Python unit lane | Add schema snapshots for every UI project status |
| Studio shell and workflow gates | `apps/morpheus-studio/e2e/*.spec.ts`, `npm run test:e2e:harness` | Frontend lane | Add live authenticated browser smoke against deployed `app.morpheuswire.io` |
| Desktop/Electron bootstrap | `npm run test:e2e:smoke` | Optional frontend sub-lane | Add harness flag after Electron smoke is stable in headless CI |
| Architecture guardrails | `build_architecture_reports.py`, `tests/test_architecture_reports.py`, `docs/Architecture/run_architecture_reports.sh` | Architecture lane | Add CI artifact upload for generated architecture snapshot |

## Harness defaults

- Tests are hermetic by default. `tests/conftest.py` strips local dotenv and API credentials unless `MORPHEUSWIRE_TEST_ALLOW_DOTENV=1`.
- The Python lane runs `python -m pytest tests/ -q` and relies on existing skips for expensive live smoke checks.
- The frontend lane runs in `apps/morpheus-studio/` and uses the reusable deterministic Playwright harness rather than real Supabase.
- The architecture lane writes generated docs under `docs/`, which is gitignored, then runs the architecture unit tests.
- The harness always writes a JSON report to `.test-artifacts/latest/<lane>.json` for CI and local inspection.

## Live deploy-parity process

Use this only when intentionally testing production-shaped behavior:

```bash
# Observe-only local stack: does not claim live queue jobs.
SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... \
SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=0 \
python scripts/test_harness.py --lane deploy-parity

# Full local queue parity: can claim configured Supabase queue jobs.
SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... \
SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1 \
python scripts/test_harness.py --lane deploy-parity --allow-live
```

For generation smoke, start the sidecar first and opt in explicitly:

```bash
bin/local-dev.sh web
SCREENWIRE_LIVE_SMOKE=1 python -m pytest tests/test_pipeline_smoke_e2e.py -q
```

## PR checklist

Before merging non-trivial changes:

1. Run `python scripts/test_harness.py --lane all`.
2. If backend/storage behavior changed, run the relevant focused tests under `tests/test_web_gateway_media.py`, `tests/test_supabase_persistence.py`, and `tests/test_worker_service.py`.
3. If UI behavior changed, run `python scripts/test_harness.py --lane frontend`; add or update Playwright coverage.
4. If architecture or workflow changed, run `python scripts/test_harness.py --lane architecture`.
5. For production incidents or media-serving regressions, run `deploy-parity` in observe-only mode before testing live queue claims.
