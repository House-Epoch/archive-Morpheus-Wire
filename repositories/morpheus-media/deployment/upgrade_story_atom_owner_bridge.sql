-- Bridge canonical Story Atom owners (user_<name>) to the auth uuid that keys the existing OAuth and provider rows.
-- Run after upgrade_legacy_media.sql (and after 20261022000000_mwcp_shared_oauth_resource_binding.sql if present).
-- Idempotent. Story Atom records the Supabase auth uuid in sa_users.auth_subject; sa_users.auth_user_id is not
-- populated for accounts Story Atom created itself, so fall back to auth_subject when it is a uuid. If sa_users has
-- no auth_subject column the function reads auth_user_id only.
begin;
do $bridge$
declare lookup text;
begin
 if exists(select 1 from information_schema.columns where table_schema='public' and table_name='sa_users' and column_name='auth_subject') then
  lookup:='coalesce(auth_user_id,case when auth_subject ~ ''^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'' then auth_subject::uuid end)';
 else
  lookup:='auth_user_id';
 end if;
 execute 'create or replace function public.sa_provider_auth_owner(p_owner text) returns uuid
language plpgsql stable security invoker set search_path=pg_catalog as $f$
declare u uuid;
begin
 if p_owner ~ ''^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'' then return p_owner::uuid; end if;
 select '||lookup||' into u from public.sa_users where id=p_owner;
 if u is null then raise exception ''provider account not linked'' using errcode=''28000''; end if;
 return u;
end $f$';
end $bridge$;
revoke all on function public.sa_provider_auth_owner(text) from public,anon,authenticated;
grant execute on function public.sa_provider_auth_owner(text) to service_role;

-- mwcp_oauth keeps the uuid cast on legacy-upgraded databases. Give it the same owner bridge as mwcp_provider.
do $oauth$
declare definition text;
begin
 definition:=pg_get_functiondef('public.mwcp_oauth(text,jsonb)'::regprocedure);
 if position('(p->>''owner'')::uuid' in definition)>0 then
  execute replace(definition,'(p->>''owner'')::uuid','public.sa_provider_auth_owner(p->>''owner'')');
 elsif position('sa_provider_auth_owner' in definition)=0 then
  raise exception 'unexpected oauth contract; inspect before upgrading';
 end if;
end $oauth$;
grant execute on function public.mwcp_oauth(text,jsonb) to service_role;
commit;
