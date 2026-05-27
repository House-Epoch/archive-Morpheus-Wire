# Legacy Cleanup Audit — Phase A Inventory

**Date:** 2026-05-26
**Branch:** `chore/legacy-cleanup-phase-a`
**Source command:** see "Reproducing this audit" at the bottom.

This is the audit deliverable for **Phase A** of `docs/CLEANUP_PLAN.md`. It maps every surface that still references the legacy terms `screenwire*`, `team_console*` / `TeamConsole*`, and historical product-name typos. Subsequent phases (B-F) will use this inventory to plan and verify renames.

---

## 1. Totals

| Metric | Value |
|---|---|
| Total legacy-term hits across tracked source files | **1,266** |
| Distinct `screenwire_*` SQL/Python identifiers | **122** |
| Distinct `SCREENWIRE_*` env vars | **~107** |
| Distinct `team_console_*` SQL/Python identifiers | **26** |

Globs searched:
`*.py *.md *.ts *.tsx *.yaml *.yml *.sh *.toml *.json *.sql *.css *.html`

---

## 2. Hits by file extension

| Extension | Hits | Notes |
|---|---:|---|
| `.sql` | **685** | Dominated by historical migrations. See §4 — these are append-only history; cleanup writes *new* migrations, doesn't edit past ones. |
| `.py` | **397** | Real code surface — the renames here matter most. |
| `.md` | **84** | Docs + plans + skills. |
| `.ts` | **70** | Frontend API client + types. |
| `.tsx` | **23** | React components referencing the Admin Console concept. |
| `.sh` | **4** | `bin/local-dev.sh` (data-dir naming). |
| `.toml` | **1** | `supabase/config.toml` project_id. |
| `.json` | **2** | misc. |
| `.css` | **2** | App.css comment refs. |
| `.yaml`/`.yml`/`.html` | 0 | Clean. **`.github/workflows/` has zero hits** — CI is already clean. |

---

## 3. Hits by term

| Term | Hits |
|---|---:|
| `screenwire` (lowercase) | **1,068** |
| `team_console` | **373** |
| `TeamConsole` (PascalCase) | **81** |
| `Screenwire` (PascalCase) | **13** |
| historical product-name typo | **15** |
| `screen_wire` | 0 |

---

## 4. Top 25 hottest files

```
178  supabase/migrations/20260421220000_team_console_usage.sql
 80  supabase/migrations/20260415180000_screenwire_persistence.sql
 74  supabase/migrations/20260430000000_infra_cost_tracking.sql
 67  web/team_console_api.py
 64  apps/morpheus-studio/src/lib/teamConsoleApi.ts
 42  supabase/migrations/20260501010000_team_id_attribution_columns.sql
 30  tests/test_team_console_split.py
 27  supabase/migrations/20260418060000_screenwire_pipeline_events.sql
 23  web/gateway_app.py
 20  workers/supabase_pipeline_worker.py
 19  web/routes/gateway_bridge_projects.py
 19  docs/archive/pipeline_observability_plan.md
 17  supabase/migrations/20260429200000_team_console_crud_policies.sql
 16  supabase/migrations/20260501050000_fix_project_member_recursion.sql
 16  docs/build_specs/team_console_v2_spec.md
 15  supabase/migrations/20260508130000_admin_observability.sql
 15  supabase/migrations/20260422040000_pipeline_owner_attribution.sql
 15  scripts/live_pipeline_probe.py
 14  supabase/migrations/20260524020515_claim_rpc_rescue_stale_queued_revision.sql
 14  supabase/migrations/20260508140000_claim_rpc_relax_revision_for_stale_running.sql
 14  supabase/migrations/20260508091000_claim_rpc_legacy_revision_guard.sql
 14  supabase/migrations/20260426110000_checkpoint_approval_state.sql
 13  supabase/migrations/20260502010000_expense_reports.sql
 13  supabase/migrations/20260429110000_pipeline_reports.sql
 12  docs/build_specs/team_console_v2_focused_spec.md
```

**Important note on SQL migrations:** these files are historical and applied — editing them would rewrite history that production has already executed. The Phase C.1 rename plan must instead **write a new migration** that performs the table/column/policy renames at runtime, and update the *code* to use the new names. Past migrations stay as-is and become historical context only.

---

## 5. Per-category top files

### Python (`.py`) — top 15
```
67  web/team_console_api.py
30  tests/test_team_console_split.py
23  web/gateway_app.py
20  workers/supabase_pipeline_worker.py
19  web/routes/gateway_bridge_projects.py
15  scripts/live_pipeline_probe.py
11  core/usage_tracking.py
10  scripts/backfill_graph_storage.py
 9  scripts/generate_monthly_expense_report.py
 9  pipeline/llm/xai_client.py
 8  web/sidecar_app.py
 8  persistence/assets/core.py
 7  persistence/usage.py
 7  persistence/projects.py
 7  core/quotas.py
```

### Docs (`.md`) — top 10
```
19  docs/archive/pipeline_observability_plan.md
16  docs/build_specs/team_console_v2_spec.md
12  docs/build_specs/team_console_v2_focused_spec.md
10  MORPHEUS_REDESIGN_CHECKLIST.md
 9  .agents/skills/local-dev-bringup/SKILL.md
 8  docs/archive/pipeline_redesign.md
 2  docs/Architecture/README.md
 2  docs/AGENT_READ_HERE_FIRST/README.md
 2  .agents/skills/parser-and-graph-validation/SKILL.md
 1  docs/PROJECT_STATUS/ACTIVE_OBJECTS.md
```

### Frontend (`.ts` / `.tsx`) — top 10
```
64  apps/morpheus-studio/src/lib/teamConsoleApi.ts
11  apps/morpheus-studio/src/App.tsx
 4  apps/morpheus-studio/src/components/Navigation.tsx
 3  apps/morpheus-studio/src/components/TeamConsoleWorkspace.tsx
 2  apps/morpheus-studio/src/lib/errorToast.ts
 2  apps/morpheus-studio/src/components/ErrorBoundary.tsx
 1  apps/morpheus-studio/src/types/index.ts
 1  apps/morpheus-studio/src/services/bridge.ts
 1  apps/morpheus-studio/src/services/api.ts
 1  apps/morpheus-studio/src/main.tsx
```

### SQL (`.sql`) — top 10 (historical, see §4 note)
```
178  supabase/migrations/20260421220000_team_console_usage.sql
 80  supabase/migrations/20260415180000_screenwire_persistence.sql
 74  supabase/migrations/20260430000000_infra_cost_tracking.sql
 42  supabase/migrations/20260501010000_team_id_attribution_columns.sql
 27  supabase/migrations/20260418060000_screenwire_pipeline_events.sql
 17  supabase/migrations/20260429200000_team_console_crud_policies.sql
 16  supabase/migrations/20260501050000_fix_project_member_recursion.sql
 15  supabase/migrations/20260508130000_admin_observability.sql
 15  supabase/migrations/20260422040000_pipeline_owner_attribution.sql
 14  supabase/migrations/20260524020515_claim_rpc_rescue_stale_queued_revision.sql
```

---

## 6. `SCREENWIRE_*` env-var inventory (107 distinct)

These are the names that must move to `MORPHEUSWIRE_*` under Phase C.1 with the dual-read alias layer described in the plan.

<details>
<summary>Full list (alphabetized)</summary>

```
SCREENWIRE_ALLOWED_ORIGINS
SCREENWIRE_ALLOW_QUEUE_CLAIMS
SCREENWIRE_APP_ROOT
SCREENWIRE_BUILD_REVISION
SCREENWIRE_CLAIM_PIPELINE_JOB_RPC
SCREENWIRE_CORRELATION_ID
SCREENWIRE_CURRENT_
SCREENWIRE_CURRENT_PHASE
SCREENWIRE_CURRENT_PROJECT_ID
SCREENWIRE_CURRENT_RUN_ID
SCREENWIRE_CURRENT_TEAM_ID
SCREENWIRE_CURRENT_USER_ID
SCREENWIRE_DEFAULT_PROJECT_ID
SCREENWIRE_ENABLE_MANIFEST_QUEUE
SCREENWIRE_ENABLE_PROMPT_IMAGE
SCREENWIRE_EXECUTION_MODE
SCREENWIRE_FRAME_REF_PROTOCOL_PREAMBLE
SCREENWIRE_GRAPH_OPS_TABLE
SCREENWIRE_GRAPH_SNAPSHOTS_TABLE
SCREENWIRE_GRAPH_SOURCE
SCREENWIRE_GRAPH_SYNC_TTL_SECONDS
SCREENWIRE_LIVE
SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS
SCREENWIRE_LOCAL_DATA_DIR
SCREENWIRE_LOCAL_DEV
SCREENWIRE_LOCAL_SKIP_STUDIO
SCREENWIRE_LOG_DEDUP_MAX_BURST
SCREENWIRE_LOG_DEDUP_WINDOW
SCREENWIRE_LOG_DIR
SCREENWIRE_LOG_JSON
SCREENWIRE_LOG_LEVEL
SCREENWIRE_LOG_RETENTION_DAYS
SCREENWIRE_MAINTENANCE_INTERVAL_SECONDS
SCREENWIRE_MODEL_PRICING_TABLE
SCREENWIRE_OWNER_USER_ID
SCREENWIRE_PHASE
SCREENWIRE_PIPELINE_EVENTS_TABLE
SCREENWIRE_PIPELINE_JOBS_TABLE
SCREENWIRE_PIPELINE_REPORTS_TABLE
SCREENWIRE_PIPELINE_SMOKE_GATEWAY_URL
SCREENWIRE_PIPELINE_SMOKE_PROJECT_DIR
SCREENWIRE_PIPELINE_SMOKE_SIDECAR_URL
SCREENWIRE_PROJECT_ASSETS_TABLE
SCREENWIRE_PROJECT_EXPORTS_TABLE
SCREENWIRE_PROJECT_MEMBERSHIPS_TABLE
SCREENWIRE_PROJECTS_ROOT
SCREENWIRE_PROJECTS_TABLE
SCREENWIRE_PROMPT_IMAGE_TRIGGER_CHARS
SCREENWIRE_QUEUE_VISIBLE_WORKER_SLOTS
SCREENWIRE_RESOLVE_TEAM_QUOTA_RPC
SCREENWIRE_RUN_ID
SCREENWIRE_RUNTIME_IDLE_TTL_SECONDS
SCREENWIRE_RUNTIME_MAX_BACKENDS
SCREENWIRE_SCAFFOLD_REFRESH_TTL_SECONDS
SCREENWIRE_SERVICE_ROLE
SCREENWIRE_SESSION_ID_HEADER
SCREENWIRE_SKIP_SERVER_BOOT
SCREENWIRE_TEAM_MEMBERS_TABLE
SCREENWIRE_TEAMS_TABLE
SCREENWIRE_TEAM_USAGE_MTD_RPC
SCREENWIRE_TEMPLATE_ROOT
SCREENWIRE_TMP_RETENTION_DAYS
SCREENWIRE_TOKEN_USAGE_TABLE
SCREENWIRE_USAGE_ALERTS_TABLE
SCREENWIRE_USAGE_JOBS_TABLE
SCREENWIRE_USAGE_QUOTAS_TABLE
SCREENWIRE_VIDEO_API_INPUT_AUDIT
SCREENWIRE_VIDEO_API_INPUT_AUDIT_DIR
SCREENWIRE_VIDEO_API_INPUT_AUDIT_MAX_STRING_CHARS
SCREENWIRE_VIDEO_CONCURRENCY
SCREENWIRE_VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD
SCREENWIRE_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD
SCREENWIRE_VIDEO_DIALOGUE_EXTENSION_CHUNK_WORDS
SCREENWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS
SCREENWIRE_VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS
SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_BATCH_SIZE
SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED
SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_LANGUAGE
SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL
SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER
SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_TIMESTAMP
SCREENWIRE_VIDEO_GENERATION_STEP_AUDIT
SCREENWIRE_VIDEO_GENERATION_STEP_AUDIT_DIR
SCREENWIRE_VIDEO_REFINE_CONCURRENCY
SCREENWIRE_VIDEO_RETRIES
SCREENWIRE_WEB_DIST_DIR
SCREENWIRE_WORKER_CHECKPOINT_HISTORY
SCREENWIRE_WORKER_ERROR_MARK_RETRIES
SCREENWIRE_WORKER_FAILURE_BACKOFF_SECONDS
SCREENWIRE_WORKER_HEALTH_ENABLED
SCREENWIRE_WORKER_HEALTH_HOST
SCREENWIRE_WORKER_HEALTH_PORT
SCREENWIRE_WORKER_HEALTH_STALE_SECONDS
SCREENWIRE_WORKER_MAX_CONCURRENT_JOBS
SCREENWIRE_WORKER_MAX_DISTINCT_SIGNATURES
SCREENWIRE_WORKER_MAX_SAME_FAILURES
SCREENWIRE_WORKER_MAX_TOTAL_FAILURES
SCREENWIRE_WORKER_NAME
SCREENWIRE_WORKER_ORIGIN
SCREENWIRE_WORKER_POLL_SECONDS
SCREENWIRE_WORKER_REPEATED_FAILURE_ALERT_MIN_COUNT
SCREENWIRE_WORKER_STALE_RUNNING_REPAIR_INTERVAL_SECONDS
SCREENWIRE_WORKER_STALE_RUNNING_REPAIR_LIMIT
SCREENWIRE_WORKER_STALE_RUNNING_REQUEUE_SECONDS
SCREENWIRE_WORKER_STUCK_PROGRESS_PHASES
SCREENWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS
SCREENWIRE_WORKER_SUPABASE_TRANSIENT_BASE_DELAY_SECONDS
SCREENWIRE_WORKER_SUPABASE_TRANSIENT_MAX_DELAY_SECONDS
SCREENWIRE_WORKER_SUPABASE_TRANSIENT_RETRIES
SCREENWIRE_WORKER_SYNC_INTERVAL_SECONDS
SCREENWIRE_WORKSPACE_SNAPSHOT_TTL_SECONDS
SCREENWIRE_WRITE_LEASE_JITTER_MAX_SECONDS
SCREENWIRE_WRITE_LEASE_TTL_SECONDS
```

</details>

> One spurious match — `SCREENWIRE_CURRENT_` — is the regex catching a partial; ignore.

---

## 7. `screenwire_*` SQL/Python identifier inventory (122 distinct)

These are table names, view names, RLS policy names, index names, RPC names, and event constants. Phase C.1's table-rename migration will need to cover all of them. Highlights (table groups):

| Group | Examples |
|---|---|
| Pipeline jobs | `screenwire_pipeline_jobs`, `screenwire_pipeline_jobs_team_id`, `screenwire_pipeline_jobs_next_eligible` |
| Pipeline events | `screenwire_pipeline_events`, `screenwire_pipeline_events_owner_read`, `screenwire_pipeline_events_trigger` |
| Pipeline reports | `screenwire_pipeline_reports`, `screenwire_pipeline_reports_project_job_key_unique` |
| Projects | `screenwire_projects`, `screenwire_project_assets`, `screenwire_project_exports`, `screenwire_project_memberships`, `screenwire_project_graph_ops`, `screenwire_project_graph_snapshots`, `screenwire_project_team_links` |
| Teams + members | `screenwire_teams`, `screenwire_team_members`, `screenwire_team_memberships`, `screenwire_team_quota` |
| Usage / quotas | `screenwire_usage_jobs`, `screenwire_usage_alerts`, `screenwire_usage_quotas`, `screenwire_token_usage`, `screenwire_team_usage_mtd`, `screenwire_team_infra_cost_mtd` |
| Cost / pricing | `screenwire_infra_cost`, `screenwire_infra_costs`, `screenwire_infra_pricing`, `screenwire_model_pricing`, `screenwire_expense_reports`, `screenwire_token_cost` |
| Admin / audit | `screenwire_admin_audit_log`, `screenwire_client_errors`, `screenwire_deployments` |
| Event log constants (Python) | `screenwire_phase`, `screenwire_request_id`, `screenwire_request_user`, `screenwire_run_id`, `screenwire_project_dir`, `screenwire_persistence` |

Full list is in §10 (collapsed).

---

## 8. `team_console_*` SQL/Python identifier inventory (26 distinct)

```
team_console_access_denied
team_console_api
team_console_api_reexports_admin_console_helpers
team_console_api_uses_admin_console_router
team_console_auth_transient
team_console_external_pointer
team_console_filters
team_console_import_registers_demo_project_routes
team_console_import_registers_packaged_infra_routes
team_console_import_registers_packaged_member_routes
team_console_import_registers_packaged_news_more_routes
team_console_import_registers_packaged_news_post_routes
team_console_import_registers_packaged_project_admin_routes
team_console_import_registers_packaged_trial_routes
team_console_mechanics
team_console_pgrest_failed
team_console_pgrest_service_get_failed
team_console_pgrest_write_failed
team_console_platform_button
team_console_project_mirror_failed
team_console_registers_mechanical_project_route
team_console_role_lookup_failed
team_console_router
team_console_router_import_failed
team_console_rpc_failed
team_console_trial_granted
team_console_usage
```

The Python-side `TeamConsoleWorkspace` PascalCase variant has 81 hits across `apps/morpheus-studio/src/**` — concentrated in `App.tsx`, `Navigation.tsx`, `TeamConsoleWorkspace.tsx`.

---

## 9. Historical product-name typo inventory (15)

These were the places the typo lived during the audit; each one was independently actionable:

| File | Line | Surface |
|---|---:|---|
| `.agents/skills/local-dev-bringup/SKILL.md` | 32 | env var example path |
| `.agents/skills/local-dev-bringup/SKILL.md` | 33 | env var example path |
| `.agents/skills/local-dev-bringup/SKILL.md` | 34 | TMPDIR example path |
| `.agents/skills/local-dev-bringup/SKILL.md` | 85 | repo clone path |
| `.agents/skills/local-dev-bringup/SKILL.md` | 87 | env var example path |
| `.agents/skills/local-dev-bringup/SKILL.md` | 119 | team slug example |
| `MORPHEUS_REDESIGN_CHECKLIST.md` | 429 | Phase 8.11 line (already targets the rename) |
| `bin/local-dev.sh` | 96 | comment about Windows cygpath conversion of data dir |
| `bin/local-dev.sh` | 105 | `_local_data_posix="${HOME}/.morpheuswire-local-data"` |
| `bin/local-dev.sh` | 158 | data-dir fallback echo |
| `bin/local-dev.sh` | 159 | data-dir fallback assignment |
| `docs/build_specs/media_tools_verification_report_20260525.md` | 13 | logged absolute path (historical report) |
| `scripts/backfill_world_lock_2026_05_02.py` | 62 | HTTP `User-Agent` string |
| `supabase/config.toml` | 5 | `project_id = "morpheuswire"` ⚠ Supabase project id |

> Supabase project_id and the on-disk `~/.morpheuswire-local-data` data dir are *external* coupling — renaming either has migration cost. Plan needs an explicit decision before mechanical replace.

---

## 10. Surfaces beyond the source tree (manual verification needed)

These are not greppable from the repo. Each must be confirmed/coordinated separately during Phase C:

- **Supabase project id** (currently `morpheuswire` in `supabase/config.toml`) — renaming changes the production URL hostname. May not be worth it; consider leaving the project_id and only renaming inside the schema.
- **Supabase tables / views / RLS policies / RPCs** — 122 identifiers listed in §7. Phase C.1 must include a new SQL migration with `ALTER ... RENAME ...` statements and a rollback view per the plan's §4.
- **Railway env vars** — at minimum the 107 `SCREENWIRE_*` names need to be re-keyed to `MORPHEUSWIRE_*` (the plan's dual-read code change lets Railway adopt the new vars one deploy at a time).
- **Storage bucket names** — `project-assets`, `user-media` (not in scope for naming standardization; flagged here for completeness).
- **GitHub repo name** — currently `morpheuswire`; renaming breaks every clone URL and webhook target. The plan's checklist Phase 8.11 already calls this out.

---

## 10a. Decisions locked (2026-05-26)

Confirmed by the repo maintainer before Phase B begins:

1. **SQL migrations stay immutable.** Phase C.1 writes a *new* migration that performs the `ALTER ... RENAME ...` statements. The 685 hits in past migration files are historical context only — never edited.
2. **`~/.morpheuswire-local-data` transition required** before any code-side rename of the data directory. (Strategy TBD inside Phase C.1; flagged here so it isn't forgotten.)
3. **Supabase `project_id` stays `morpheuswire`.** Only the schema identifiers (tables, views, policies, RPCs) get renamed; the production URL hostname does not change.
4. **`SCREENWIRE_CURRENT_*` env vars must be dual-written for one deploy.** The dual-read alias layer is insufficient by itself because these vars cross subprocess boundaries; both names need to be set outbound until every child process is on the new name.

---

## 11. Risks discovered during audit

1. **SQL migrations are append-only history.** Editing past migrations would break replay on a fresh DB. Phase C.1 must add *new* migrations that perform the renames; the historical 685 SQL hits in past migrations are immutable history.
2. **`bin/local-dev.sh` writes to `~/.morpheuswire-local-data` by default.** Renaming the directory would orphan every existing local-dev developer's project tree. Recommend: add a one-time symlink/move helper or accept both paths during a transition window.
3. **`SCREENWIRE_CURRENT_*` env vars** are correlation/context vars written by the worker and read by downstream code in subprocess boundaries. The dual-read layer in the plan needs to also dual-*write* both names for one deploy so subprocesses can be on either version.
4. **Frontend `teamConsoleApi.ts` and `TeamConsoleWorkspace.tsx`** appear in 87 places across the React tree. A bulk rename is mechanical but needs typecheck + smoke after each chunk; coordinate with any open PRs to avoid merge conflicts.
5. **Supabase RLS policy names** (`*_team_console_crud_policies`) cannot be silently renamed if any application code references the policy name directly. Audit before Phase C.2.

---

## 12. Recommended sequence for Phase B and beyond

Given the inventory, the suggested ordering inside the plan's Phase B/C/D is:

1. **First:** stabilize the dual-read env-var layer in code (Phase C.1 prep). Land the alias layer with **no** rename so production keeps reading `SCREENWIRE_*` from Railway.
2. Add Railway `MORPHEUSWIRE_*` env vars (manual ops step).
3. Switch the worker + gateway to *write* only `MORPHEUSWIRE_*` outbound; keep dual-read inbound.
4. Land the table-rename migration on Supabase staging; verify queries; promote to prod in a maintenance window.
5. Frontend `team_console → adminconsole` (C.2) — chunk by file count so each chunk's typecheck is cheap.
6. Typo sweep (C.3) — narrow, low-risk.
7. Delete shims + alias layer (Phase D).
8. Refresh architecture snapshot (Phase E) — the regenerated docs are now ignored by `.gitignore`, so the snapshot regen step needs no commit churn.

---

## 13. Reproducing this audit

```bash
git grep -nE 'screenwire|team_console|TeamConsole|Screenwire|screen_wire|morpheuswire' \
  -- '*.py' '*.md' '*.ts' '*.tsx' '*.yaml' '*.yml' '*.sh' '*.toml' '*.json' '*.sql' '*.css' '*.html' \
  > /tmp/legacy_audit_raw.txt

wc -l /tmp/legacy_audit_raw.txt                 # total
awk -F: '{print $1}' /tmp/legacy_audit_raw.txt | sort | uniq -c | sort -rn | head -25
git grep -hoE 'SCREENWIRE_[A-Z_]+' -- '*.py' '*.sh' | sort -u | wc -l
git grep -hoE 'screenwire_[a-z_]+' -- '*.sql' '*.py' | sort -u | wc -l
git grep -hoE 'team_console_[a-z_]+' -- '*.sql' '*.py' | sort -u
```
