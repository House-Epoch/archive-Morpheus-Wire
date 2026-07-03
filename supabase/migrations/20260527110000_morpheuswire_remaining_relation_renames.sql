-- Migration: canonical morpheuswire names for remaining legacy relations (2026-05-27)
--
-- The application now uses morpheuswire_* table and RPC names. Rename the
-- remaining public screenwire_* tables in place, then recreate screenwire_*
-- compatibility views so older deploys can finish rolling through safely.

BEGIN;

CREATE TEMP TABLE _morpheuswire_relation_rename_map (
  old_name text PRIMARY KEY,
  new_name text NOT NULL UNIQUE
) ON COMMIT DROP;

INSERT INTO _morpheuswire_relation_rename_map (old_name, new_name)
VALUES
  ('screenwire_admin_audit_log', 'morpheuswire_admin_audit_log'),
  ('screenwire_client_errors', 'morpheuswire_client_errors'),
  ('screenwire_expense_reports', 'morpheuswire_expense_reports'),
  ('screenwire_infra_cost_daily', 'morpheuswire_infra_cost_daily'),
  ('screenwire_infra_costs', 'morpheuswire_infra_costs'),
  ('screenwire_infra_pricing', 'morpheuswire_infra_pricing'),
  ('screenwire_model_pricing', 'morpheuswire_model_pricing'),
  ('screenwire_pipeline_events', 'morpheuswire_pipeline_events'),
  ('screenwire_pipeline_jobs', 'morpheuswire_pipeline_jobs'),
  ('screenwire_pipeline_reports', 'morpheuswire_pipeline_reports'),
  ('screenwire_project_assets', 'morpheuswire_project_assets'),
  ('screenwire_project_checkpoint_log', 'morpheuswire_project_checkpoint_log'),
  ('screenwire_project_exports', 'morpheuswire_project_exports'),
  ('screenwire_project_graph_ops', 'morpheuswire_project_graph_ops'),
  ('screenwire_project_graph_snapshots', 'morpheuswire_project_graph_snapshots'),
  ('screenwire_project_memberships', 'morpheuswire_project_memberships'),
  ('screenwire_project_usage_daily', 'morpheuswire_project_usage_daily'),
  ('screenwire_projects', 'morpheuswire_projects'),
  ('screenwire_team_members', 'morpheuswire_team_members'),
  ('screenwire_teams', 'morpheuswire_teams'),
  ('screenwire_tier_defaults', 'morpheuswire_tier_defaults'),
  ('screenwire_token_usage', 'morpheuswire_token_usage'),
  ('screenwire_usage_alerts', 'morpheuswire_usage_alerts'),
  ('screenwire_usage_jobs', 'morpheuswire_usage_jobs'),
  ('screenwire_usage_quotas', 'morpheuswire_usage_quotas')
ON CONFLICT (old_name) DO NOTHING;

DO $$
DECLARE
  item record;
  old_kind "char";
BEGIN
  FOR item IN SELECT old_name, new_name FROM _morpheuswire_relation_rename_map LOOP
    IF to_regclass(format('public.%I', item.new_name)) IS NOT NULL THEN
      CONTINUE;
    END IF;

    SELECT c.relkind
    INTO old_kind
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relname = item.old_name;

    IF old_kind IN ('r', 'p') THEN
      EXECUTE format('ALTER TABLE public.%I RENAME TO %I', item.old_name, item.new_name);
    END IF;
  END LOOP;
END $$;

DO $$
DECLARE
  item record;
  old_kind "char";
BEGIN
  FOR item IN SELECT old_name, new_name FROM _morpheuswire_relation_rename_map LOOP
    SELECT c.relkind
    INTO old_kind
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relname = item.old_name;

    IF old_kind = 'v' THEN
      EXECUTE format('DROP VIEW public.%I', item.old_name);
    ELSIF old_kind IS NOT NULL THEN
      CONTINUE;
    END IF;

    IF to_regclass(format('public.%I', item.new_name)) IS NOT NULL THEN
      EXECUTE format(
        'CREATE OR REPLACE VIEW public.%I WITH (security_invoker = true) AS SELECT * FROM public.%I',
        item.old_name,
        item.new_name
      );
      EXECUTE format(
        'GRANT SELECT, INSERT, UPDATE, DELETE ON public.%I TO authenticated, service_role',
        item.old_name
      );
    END IF;
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION public.resolve_morpheuswire_team_quota(target_team_id uuid)
RETURNS TABLE (
  tier text,
  jobs_limit_monthly integer,
  tokens_limit_monthly bigint,
  cost_limit_monthly_usd numeric(12,2),
  alert_threshold_percent integer,
  feature_flags jsonb
)
LANGUAGE sql
STABLE
AS $$
  SELECT *
  FROM public.resolve_screenwire_team_quota(target_team_id);
$$;

CREATE OR REPLACE FUNCTION public.morpheuswire_team_usage_mtd(target_team_id uuid)
RETURNS TABLE (
  team_id uuid,
  month_start date,
  jobs_count bigint,
  failed_count bigint,
  total_tokens bigint,
  total_cost_usd numeric(14,6),
  projects_active bigint
)
LANGUAGE sql
STABLE
AS $$
  SELECT *
  FROM public.screenwire_team_usage_mtd(target_team_id);
$$;

CREATE OR REPLACE FUNCTION public.morpheuswire_team_infra_cost_mtd(target_team_id uuid)
RETURNS TABLE (
  team_id uuid,
  month_start date,
  session_count bigint,
  total_duration_ms bigint,
  compute_cost_usd numeric(14,6),
  network_cost_usd numeric(14,6),
  storage_cost_usd numeric(14,6),
  total_cost_usd numeric(14,6)
)
LANGUAGE sql
STABLE
AS $$
  SELECT *
  FROM public.screenwire_team_infra_cost_mtd(target_team_id);
$$;

ALTER FUNCTION public.resolve_morpheuswire_team_quota(uuid) SET search_path = public;
ALTER FUNCTION public.morpheuswire_team_usage_mtd(uuid) SET search_path = public;
ALTER FUNCTION public.morpheuswire_team_infra_cost_mtd(uuid) SET search_path = public;

COMMIT;
