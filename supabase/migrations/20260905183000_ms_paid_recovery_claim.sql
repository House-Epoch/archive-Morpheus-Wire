-- GET-only paid recovery requires tenancy and a current worker claim, but
-- expired execution evidence or changed authoring cannot erase bought output.
begin;
create function public.morpheuswire_validate_paid_recovery_claim(p_run_id uuid,p_owner_user_id uuid,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint)
returns jsonb language plpgsql stable security invoker set search_path=public,pg_temp as $$
declare project text;
begin
  select project_id into project from public.morpheuswire_production_budgets
    where id=p_run_id and owner_user_id=p_owner_user_id;
  if project is null then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.user_projects where id=project and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and project_id=project
    and owner_user_id=p_owner_user_id and status='running';
  if not found then raise exception 'production_claim_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=project and status='held'
    and lease_token=p_fence_token and fence_version=p_fence_version and owner_job_id=p_job_id
    and expires_at>clock_timestamp();
  if not found then raise exception 'production_stale_fence'; end if;
  return jsonb_build_object('valid',true,'project_id',project,'run_id',p_run_id);
end; $$;
revoke all on function public.morpheuswire_validate_paid_recovery_claim(uuid,uuid,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_validate_paid_recovery_claim(uuid,uuid,uuid,uuid,bigint) to service_role;
commit;
