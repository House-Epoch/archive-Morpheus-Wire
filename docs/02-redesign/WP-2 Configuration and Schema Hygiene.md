---
aliases: [WP-2, config hygiene, settings module]
tags: [type/workpackage, project/morpheus-wire, status/planned]
updated: 2026-09-03
depends_on: nothing
---
# WP-2 Configuration and Schema Hygiene

## Goal

One typed settings module, canonical names only, no dead flags, a schema that
CI actually exercises, and the last legacy files gone. Zero behaviour change.

## A. Settings module

1. Create `core/settings.py`:
   ```python
   @dataclass(frozen=True)
   class Settings:
       supabase_url: str; supabase_anon_key: str; supabase_service_role_key: str
       asset_bucket: str = "project-assets"; export_bucket: str = "project-exports"; user_media_bucket: str = "user-media"
       signed_url_ttl_seconds: int = 3600
       service_role: Literal["web", "worker"] = "web"; port: int = 8000
       internal_shared_secret: str = ""; require_internal_shared_secret: bool = True
       allowed_origins: tuple[str, ...] = (); public_app_url: str = "https://app.morpheuswire.io"
       xai_api_key: str = ""; replicate_api_token: str = ""; elevenlabs_api_key: str = ""; deepseek_api_key: str = ""
       stripe_secret_key: str = ""; stripe_publishable_key: str = ""; stripe_webhook_secret: str = ""
       super_admin_emails: tuple[str, ...] = (); support_email: str = "info@morpheuswire.io"
       log_level: str = "INFO"; log_json: bool = True; log_dir: str = ""; build_revision: str = "dev"
       projects_root: Path = Path("/data/projects")
       # worker
       worker_poll_seconds: float = 2.0; worker_max_concurrent_jobs: int = 4; worker_stale_running_seconds: int = 600
       worker_sync_interval_seconds: int = 30; worker_origin: str = ""
       # economy
       economy_enabled: bool = True; project_open_fee_credits: int = 5; trial_frame_cap: int = 30
   def settings() -> Settings  # lru_cache, reads os.environ once; tests call settings.cache_clear()
   ```
   `from_env()` reads canonical names only (`SUPABASE_URL`, not
   `MORPHEUSWIRE_SUPABASE_URL`). Unknown/legacy names are ignored, and a
   startup log line lists any `SCREENWIRE_*` or `MORPHEUSWIRE_SUPABASE_*`
   variable it found so operators delete them.
2. Migrate readers module by module, largest first: `workers/supabase_pipeline_worker.py`
   (42 names, lines ~114–320), `web/gateway_app.py`, `web/sidecar_app.py`,
   `persistence/client.py` (`SupabaseSettings.from_env` becomes a view over
   `settings()`), `core/economy.py`, `core/storage_policy.py`. Each PR
   replaces `os.getenv("X")` with `settings().x` and deletes the module-level
   constant. Import-time env reads disappear, which also makes
   `monkeypatch.setenv` work in tests.
3. Delete alias readers: `core/storage_policy.py:16` (`SCREENWIRE_SERVICE_ROLE`),
   `web/gateway_app.py:255–263` and `web/sidecar_app.py:383–388, 847–853`
   (`SCREENWIRE_ALLOWED_ORIGINS`, `SCREENWIRE_LOCAL_DEV`, `SCREENWIRE_SERVICE_ROLE`),
   `bin/start-service.sh` line 4 fallback, every `SCREENWIRE_*` export in
   `bin/local-dev.ps1` and `bin/local-dev.sh:103–131`. Add
   `tests/test_no_legacy_env_names.py`: `grep`-style assertion that no file
   under `pipeline web workers core persistence bin` contains `SCREENWIRE_`
   or `MORPHEUSWIRE_SUPABASE_`.

## B. Retire dead flags (readers named)

| Flag | Remaining readers | Action |
|---|---|---|
| `MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE`, `_SPATIAL_BACKEND`, `_NATIVE3D_REQUIRED`, `_REQUIRE_FRAME_SPATIAL_REFERENCE`, `_GRAPH_SCHEMA`, `_EXECUTION_MODE` | `pipeline/kernel/workflow_ledger.py` (run metadata), `workers/supabase_pipeline_worker.py` (child env) | delete the reads; ledger metadata records `story_engine="storyatom"` only |
| `MORPHEUSWIRE_PREFERRED_SPATIAL`, `_SPATIAL_BACKEND`, `_NATIVE3D_REQUIRED`, `_REQUIRE_FRAME_SPATIAL_REFERENCE` | `pipeline/spatial/runtime_defaults.py` | replace functions with constants (`False`), then delete the module once `pipeline/handlers/location_grid.py` stops importing it |
| `MORPHEUSWIRE_FRAME_SPATIAL_REFERENCE`, `_STAGE_CONTRACTS_REQUIRED`, `_FULL_PIPELINE_OBSERVABILITY`, `_FULL_PIPELINE_OUTPUTS_REPORTS` | worker only | delete reads and the code behind them (see D) |
| `MORPHEUSWIRE_WORKFLOW_LEDGER` | `pipeline/kernel/workflow_flags.py`, `workflow_ledger.py`, sidecar, worker | keep for now as `shadow`/`0`; the ledger is a local diagnostic ([[Observability]]) |
| `MORPHEUSWIRE_PRIOR_FRAME_REF` | `pipeline/handlers/reference_pack.py` | **keep** — live media behaviour (prior composed frame as low-confidence reference); WP-10 adds a per-call allowance on top, it does not replace the flag ([[ADR-009 Director agents steer prompts on the Morpheus side]]) |
| `MORPHEUSWIRE_LLM_PROVIDER`, `DEEPSEEK_API` | `pipeline/llm/xai_client.py`, `task_routes.py`, `pipeline/storyatom/adapter.py` (forwarded to Story Atom) | **keep**; document in [[Environment Variables]] |
| `MORPHEUSWIRE_IMPROVEMENT_CAPTURE` | worker, `core/usage_tracking.py`, `observability/api_call_logger.py` | keep; worker-internal consent flag |
| `MORPHEUSWIRE_MAPCOG_URL/_TOKEN`, `_STAGE1_MODE`, `_MANIFEST_AUTHORING_FORMAT`, `_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS`, `ENABLE_INLINE_WORKER`, `SERVICE_MODE` | none | delete from Railway and `.env.example` |

Dockerfile: remove `ENV` lines 33–44 except `MORPHEUSWIRE_PRIOR_FRAME_REF=1`,
`MORPHEUSWIRE_REQUIRE_INTERNAL_SHARED_SECRET=1`, `MORPHEUSWIRE_IMPROVEMENT_CAPTURE=0`.
CI `backend` job: drop the four spatial env pins (lines 45–48).
Railway: `railway variables delete <NAME> --service web` and `--service worker`
for every retired name and every `SCREENWIRE_*` / `MORPHEUSWIRE_SUPABASE_*` /
`SUPABASE_MORPHEUSWIRE_PROJECT_*` duplicate (list in [[Environment Variables]]).
`.env.example`: rewrite by concern to match that note; ~40 variables, not 80.

## C. Schema and CI

1. `git rm supabase/schema.sql` (April snapshot, 9 tables, never read).
2. `supabase/config.toml:112` → `file_size_limit = "512MiB"` (Story Atom `store.db`).
3. Add a `database` job to `.github/workflows/ci.yml`:
   ```yaml
   database:
     name: Database (migrations + pgTAP)
     runs-on: ubuntu-latest
     steps:
       - uses: actions/checkout@v4
       - uses: supabase/setup-cli@v1
         with: { version: latest }
       - run: supabase db start
       - run: supabase db reset            # applies supabase/migrations in order
       - run: supabase test db             # runs supabase/tests/*.sql
   ```
   Make `backend` depend on it (`needs: [database]`) once green.
4. `pip-audit`: run it once, fix or pin the advisories it names, then delete
   `continue-on-error: true` (line 82).

## D. Last legacy code

1. Rename the live clip-dialogue helpers into the media package:
   `pipeline/phase6_video_clips.py → pipeline/media/clip_extension.py`,
   `phase6_video_extension.py → media/dialogue_extension.py`,
   `phase6_dialogue_extension.py → media/dialogue_tail.py`,
   `phase6_video_media.py → media/video_probe.py`,
   `phase6_video_stitching.py → media/stitching.py`,
   `phase6_video_transcription.py → media/transcription.py`,
   `pipeline/whisper_check.py → media/whisper_check.py`,
   `pipeline/ensemble/clip_dialogue.py → media/clip_dialogue.py`. Update the
   imports in `pipeline/media/workflow.py`, `pipeline/storyatom/packages/execute.py`
   and tests. Pure moves; verify with `import_all` and the video tests.
2. Delete the report generators the worker spawns only behind dead flags:
   `scripts/generate_full_pipeline_outputs_log_report.py` and the worker block
   at ~10311–10370; keep `scripts/generate_test_report.py` but remove the
   `APP_DIR / "docs" / "tests"` fallback at ~10464 (reports go to the
   project's `reports/`, which syncs to Storage).
3. `pipeline/project_template/creative_output/` and `reports/archive/` are
   scaffold dirs for the retired text pipeline; delete them and the
   `deploy_shared_conventions` CLAUDE.md copy in `pipeline/reporting.py` if no
   test asserts it.
4. `pipeline/contracts/registry.py` stage strings marked `retired:2026-09-03`:
   delete `pipeline/contracts/` once `pipeline/kernel/workflow_ledger.py` and
   `web/admin_console/project_debug.py` stop importing `STAGES`.

## Acceptance

- `railway variables --json | python -c "import json,sys; print([k for k in json.load(sys.stdin) if k.startswith(('SCREENWIRE_','MORPHEUSWIRE_SUPABASE_'))])"` prints `[]` on both services.
- `tests/test_no_legacy_env_names.py` passes; CI has a green `database` job; `pip-audit` is blocking.
- `import_all` passes; `pytest tests/test_media_workflow.py tests/test_ensemble_clip_dialogue.py tests/test_storyatom_video_contract.py` green after the moves.
