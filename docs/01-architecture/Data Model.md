---
aliases: [data model, supabase schema, tables, rls]
tags: [type/concept, area/data, project/morpheus-wire]
updated: 2026-09-03
source: supabase/migrations/* (118 files, 20260414 → 20260903) · persistence/*
---
# Data Model

One Supabase project holds Auth, Postgres and Storage. Migrations are
forward-only SQL files in `supabase/migrations/`; `supabase/schema.sql` is a
stale April snapshot and must not be read as truth (WP-2 deletes it).

## Access pattern

The Python services use the **service-role key** for every query
(`persistence/client.py`, hand-rolled `httpx` against PostgREST and Storage).
RLS therefore does **not** protect server paths; ownership is enforced in
code by resolving the caller's `user_projects` row first ([[Security and Multi-tenancy]]).
RLS protects the browser, which holds only the anon key and uses Supabase JS
for Auth plus one staff realtime channel.

Client facts: 100 connections / 20 keep-alive, 120 s timeout; 5 retries on
408/429/5xx with jitter; `PoolTimeout` is deliberately not retried. A
process-local 30 s TTL cache fronts hot reads.

## Live tables

| Table | Purpose | Key facts |
|---|---|---|
| `user_projects` | the Studio's project directory | owner-scoped; `status` is a derived projection; `archived_v5` marks retired-engine projects |
| `morpheuswire_projects` | FK parent for jobs, assets, snapshots | mirror of `user_projects`; backfilled once, drift possible → WP-5 adds a trigger |
| `morpheuswire_pipeline_jobs` | **the queue** | unique `(project_id, job_key)`; `payload` carries dispatch_revision, worker_origin, circuit breaker, retry counters; fence columns |
| `morpheuswire_project_execution_fences` | one lease per project | 5-min expiry renewed by any job write (trigger) |
| `morpheuswire_pipeline_events` | append-only event log | dedup key, repeat count, resolution columns |
| `morpheuswire_project_assets` | **index of everything in Storage** | unique `(project_id, logical_path)`; kind, checksum, size |
| `morpheuswire_project_exports` | final deliverables | |
| `morpheuswire_project_graph_snapshots` | JSONB graph snapshot per project | multi-MB writes tripped statement timeouts; WP-4 moves snapshots to Storage objects and keeps a pointer row |
| `morpheuswire_media_execution_authorizations`, `morpheuswire_media_item_charges` | per-item post-paid media billing | settle requires a durable artifact hash |
| `morpheuswire_media_spend_authorizations` | immutable spend audit | |
| `morpheuswire_credit_wallets`, `_credit_transactions`, `_credit_holds` | wallet, immutable ledger, LLM-path holds | `balance_credits >= -100` check; `_credit_holds` no longer used by media |
| `morpheuswire_usage_jobs`, `_token_usage`, `_model_pricing`, `_usage_quotas`, `_usage_alerts`, `_project_usage_daily` | usage and pricing | |
| `morpheuswire_subscription_tiers`, `_credit_packs`, `_user_subscriptions`, `_payment_orders` | commerce | Stripe |
| `morpheuswire_charge_rates`, `_charge_rate_audit`, `_overdraft_floors` | operator rate console | read by the admin console only; billing still uses `core/financials.py` |
| `morpheuswire_project_share_links`, `_project_audit_log`, `_error_diagnostic_reports`, `_agent_runs`, `_api_call_logs`, `_improvement_*`, `_provider_billing_*`, `_infra_*`, `_admin_audit_log`, `_client_errors`, `_expense_reports`, `_pipeline_reports`, `_media_revisions`, `_outbox_events` | product and observability | |
| `worker_health_signals` | worker heartbeat, breaker state, version, host | the claim RPC joins it to detect a dead deploy |
| `access_grants`, `trial_invite_tokens`, `beta_signups`, `contact_requests`, `alpha_feedback`, `user_consents`, `user_profiles`, `news_posts`, `news_more_posts`, `featured_demo_project`, `idempotency_cache`, `api_rate_limits` | access, consent, content | |

## RPCs that matter

- Queue: `claim_morpheuswire_pipeline_job`, `heartbeat_…`, `transition_…`,
  `replan_…_revision`, `recover_…_stale_pipeline_claim`, prelaunch fence
  `acquire/heartbeat/release/transition`, `recover_…_orphaned_prelaunch`;
  trigger `guard_morpheuswire_project_execution_fence`.
- Economy: `economy_debit_credits`, `economy_credit_credits`,
  `economy_reserve/settle/release_media_item`, `economy_settle_postpaid_meter`,
  `economy_apply_incremental_charge`, `economy_fulfill_payment_order`,
  `morpheuswire_project_credit_spend`, `morpheuswire_overdraft_floor`.
- Auth helpers (SECURITY DEFINER): `current_app_role`, `is_screenwire_team_member/admin`,
  `is_screenwire_project_member`.

### Security mode belongs in the function body

`CREATE OR REPLACE FUNCTION` resets every property the new definition does not
restate, so a function elevated by a trailing `ALTER FUNCTION … SECURITY
DEFINER` silently reverts to INVOKER at the next replace of its body — with
nothing in the diff that looks like a security change.
`morpheuswire_commit_clip_acceptance` was in exactly that state: elevated by
`20260914170000`, redefined without the clause by `20260914130000`. As INVOKER
its release of the held observer/AV commitments raises `42501` / PostgREST 403
and the worker reports `cloud_state_operation_failed` after a delivered take,
which is #832.

Every `morpheuswire_*` function therefore declares its mode **inline**.
`tests/test_function_security_mode.py` scans the migrations for the whole class
and carries `EXPECTED_PROSECDEF`, the matching expectation for a live catalog:

```sql
select proname, prosecdef from pg_proc
 where pronamespace = 'public'::regnamespace
   and proname in ('morpheuswire_commit_clip_acceptance',
                   'morpheuswire_release_frame_observer_commitment',
                   'morpheuswire_commit_frame_acceptance');
```

`morpheuswire_commit_clip_acceptance` and
`morpheuswire_release_frame_observer_commitment` must report `prosecdef = t`;
`morpheuswire_commit_frame_acceptance` is deliberately `f` — it inserts under
the caller's own RLS and delegates its one privileged write to the helper.

## Known problems and their work packages

| Problem | Evidence | WP |
|---|---|---|
| **Orphan ledger tables** (`morpheuswire_artifacts`, `_artifact_edges`, `_work_items`, `_work_attempts`, `_invalidations`, `_stage_leases`, `_graph_revisions`, `_approval_events`, `_timeline_selections`, `_pipeline_runs`, `_stage_runs`, `_workflow_anomalies`, `_stage_commits`) | zero readers/writers; the workflow ledger writes a per-project SQLite instead | WP-5 drops them and the 5 stage-lease RPCs |
| Legacy `screenwire_*` compat views with `GRANT … TO authenticated` | 24 views, no Python reader | WP-5 drops them after switching the SECURITY DEFINER helpers to the real tables |
| Recursive RLS history | three migrations fought `54001`; helpers are `SECURITY DEFINER` and query views | WP-5 rewrites helpers against base tables |
| Three overdraft floors | schema `-100`, `morpheuswire_overdraft_floor()` `-100`, Python `20`, per-tier table unread | WP-7 makes `resolve_overdraft_floor(tier)` the only floor |
| Two half-migrated hold models | `_credit_holds` (LLM path) vs post-paid media | WP-7 |
| `job_queue` + RPCs, `morpheuswire_charge_rates_v0_stub`, `screenwire_pipeline_phase_renumber_backup`, `public.projects`/`project_assets` showcase tables | vestigial | WP-5 drops |
| `config.toml` storage limit 50 MiB vs prod bucket 512 MiB | local `supabase start` rejects `store.db` uploads | WP-2 |
| Graph snapshot JSONB size | statement timeouts (57014) | WP-4 |

## Storage

Buckets and key layout are in [[Storage and CDN]]. The `project-assets` bucket
limit is 512 MiB because Story Atom's `store.db` reached 66 MB.

## Migration discipline

- One file per change, timestamped, idempotent (`IF EXISTS` / `DO $$` guards).
- Applied with the Supabase CLI (`supabase db push`) from a checkout of `main`
  before the deploy that needs it; CI runs `supabase db reset` against the
  migration chain (WP-2 adds this job).
- Never edit a shipped migration; add a new one.

Related: [[Security and Multi-tenancy]] · [[Worker and Job Lifecycle]] · [[Durable State Migration]]
