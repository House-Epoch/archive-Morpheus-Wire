-- One explicitly requested retry for a confirmed image failure. Unknown dispatch outcomes remain non-retryable.
create unique index if not exists mwcp_execution_manual_image_retry_once
  on public.mwcp_execution_jobs ((spec->>'manual_retry_of'))
  where spec ? 'manual_retry_of';

create function public.mwcp_execution_manual_retry(p_owner text, p jsonb)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare original public.mwcp_execution_jobs; retry jsonb; key text;
begin
 if p_owner is null or not public.mwcp_valid_id(p->>'project_id') or not public.mwcp_valid_minted(p->>'job_id','job') then
  raise exception 'invalid_request';
 end if;
 select * into original from public.mwcp_execution_jobs
  where job_id=p->>'job_id' and project_id=p->>'project_id' and owner_user_id=p_owner for update;
 if not found then raise exception 'not_found'; end if;
 if original.state<>'provider_failed' or coalesce(original.spec->>'tool','') !~* 'image'
   or original.spec ? 'manual_retry_of'
   or exists(select 1 from public.mwcp_media where job_id=original.job_id and status='ready') then
  raise exception 'manual_retry_unavailable';
 end if;
 key := 'manual-retry-' || original.job_id;
 retry := public.mwcp_execution(p_owner, 'prepare', jsonb_strip_nulls(jsonb_build_object(
  'project_id', original.project_id,
  'idempotency_key', key,
  'spec', original.spec || jsonb_build_object('manual_retry_of', original.job_id),
  'wave_id', original.wave_id,
  'item_key', original.item_key,
  'workspace_id', original.workspace_id,
  'output_key', original.output_key
  )));
 return retry;
end $$;

revoke all on function public.mwcp_execution_manual_retry(text,jsonb) from public,anon,authenticated;
grant execute on function public.mwcp_execution_manual_retry(text,jsonb) to service_role;
