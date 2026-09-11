-- Usage summaries follow the current ledgers, not retired stage holds.
-- Read-only: no historical charges or unresolved reservations are changed.
create or replace function public.morpheuswire_monthly_usage_summary(p_user_id uuid)
returns jsonb language sql stable security definer set search_path = public
as $$
with bounds as (
  select date_trunc('month', now() at time zone 'UTC') at time zone 'UTC' as start_at
)
select jsonb_build_object(
  'month_credits', (select greatest(0, -coalesce(sum(t.credits), 0))
    from public.morpheuswire_credit_transactions t, bounds b
    where t.user_id = p_user_id and t.created_at >= b.start_at
      and t.kind in ('job_hold', 'job_settle', 'hold_release', 'project_open')),
  'month_jobs', (select count(*) from public.morpheuswire_usage_jobs j, bounds b
    where j.user_id = p_user_id and j.started_at >= b.start_at
      and j.job_type = 'pipeline_run'),
  'month_cost_usd', (select coalesce(sum(coalesce(u.canonical_cost_usd, u.estimated_cost_usd, 0)), 0)
    from public.morpheuswire_token_usage u, bounds b
    where u.user_id = p_user_id and u.created_at >= b.start_at),
  'pending_credits',
    (select coalesce(sum(h.hold_credits), 0) from public.morpheuswire_credit_holds h
      where h.user_id = p_user_id and h.status = 'held') +
    (select coalesce(sum(m.reserved_credits), 0) from public.morpheuswire_media_item_charges m
      where m.user_id = p_user_id and m.status = 'reserved')
)
$$;
revoke all on function public.morpheuswire_monthly_usage_summary(uuid) from public, anon, authenticated;
grant execute on function public.morpheuswire_monthly_usage_summary(uuid) to service_role;
