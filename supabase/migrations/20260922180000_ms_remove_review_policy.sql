-- Director execution no longer carries a media review policy.  The owner
-- authorization in the run budget remains the only execution gate.
begin;

create or replace function public.morpheuswire_create_production_run_automatic_core(
  p_run_id uuid,p_project_id text,p_owner_user_id uuid,p_plan jsonb,
  p_context jsonb,p_context_reference jsonb
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare result public.morpheuswire_production_runs%rowtype;
begin
  if p_context->>'format' is distinct from 'ms.director_runtime/v1'
    or p_context->>'mode' is distinct from 'ms.director'
    or p_context->>'run_id' is distinct from p_run_id::text
    or p_context->>'project_id' is distinct from p_project_id
    or coalesce(p_context->>'authoring_revision','')=''
    or jsonb_typeof(p_context->'refs') is distinct from 'object'
    or jsonb_typeof(p_context->'prerequisites') is distinct from 'array'
    or p_context ? 'review_policy'
    then raise exception 'production_context_invalid'; end if;
  perform public.morpheuswire_create_production_budget(p_run_id,p_project_id,p_owner_user_id,p_plan,p_context->'revision_stamp');
  perform public.morpheuswire_assert_production_artifact(p_project_id,p_context_reference,'manifest');
  insert into public.morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,status)
    values(p_run_id,p_project_id,p_owner_user_id,p_context,p_context_reference,
      case when jsonb_array_length(p_context->'prerequisites')=0 then 'ready' else 'pending_preparation' end)
    on conflict(run_id) do nothing;
  select * into result from public.morpheuswire_production_runs where run_id=p_run_id for update;
  if result.project_id is distinct from p_project_id or result.owner_user_id is distinct from p_owner_user_id
    or result.context is distinct from p_context or result.context_reference is distinct from p_context_reference
    then raise exception 'production_run_identity_conflict'; end if;
  return to_jsonb(result);
end; $$;

create or replace function public.morpheuswire_create_production_run(
  p_run_id uuid,p_project_id text,p_owner_user_id uuid,p_plan jsonb,
  p_context jsonb,p_context_reference jsonb
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
begin
  return public.morpheuswire_create_production_run_automatic_core(
    p_run_id,p_project_id,p_owner_user_id,p_plan,p_context,p_context_reference);
end; $$;

drop function if exists public.morpheuswire_create_automatic_run(uuid,text,uuid,jsonb,text,jsonb,text);
commit;
