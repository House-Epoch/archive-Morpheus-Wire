-- v0.15 Story Atom users (12 DEPLOYMENT v0.2 + CLAUDE OCT 19: Story Atom owns projects AND users).
-- A user id is Story Atom's full-word lowercase snake_case string (user_<name>), never a Supabase auth uuid. The v14 media
-- layer already keys owners this way; this converts what came before it: the local OAuth connections and receipts and the
-- media provider connections. Supabase is pre-approved for wipe-and-rebuild (test data only, 07): their rows are dropped.
begin;

truncate public.mwcp_tokens, public.mwcp_codes, public.mwcp_connections, public.mwcp_receipts,
 public.mwcp_provider_auth, public.mwcp_provider_connections cascade;

-- No row points at auth.users any more, and no owner policy compares auth.uid() (a uuid) with a Story Atom user id.
do $$
declare r record;
begin
 for r in select c.conrelid::regclass as tbl, c.conname from pg_constraint c
  where c.contype='f' and c.confrelid='auth.users'::regclass and c.conrelid::regclass::text like 'mwcp\_%' loop
  execute format('alter table %s drop constraint %I',r.tbl,r.conname);
 end loop;
 for r in select tablename from pg_policies where schemaname='public' and tablename like 'mwcp\_%' and policyname='mwcp_owner' loop
  execute format('drop policy mwcp_owner on public.%I',r.tablename);
 end loop;
end $$;

do $$
declare t text;
begin
 foreach t in array array['connections','receipts','provider_auth','provider_connections'] loop
  execute format('alter table public.mwcp_%I alter column owner_user_id type text using owner_user_id::text',t);
  execute format('alter table public.mwcp_%I add constraint mwcp_%s_owner_is_user check (public.mwcp_valid_user(owner_user_id))',t,t);
  execute format('revoke all on public.mwcp_%I from public,anon,authenticated',t);
 end loop;
end $$;

-- The token → owner check now answers a Story Atom user id.
drop function public.mwcp_owner(text,text,text);
create function public.mwcp_owner(p_hash text,p_scope text,p_resource text) returns text language plpgsql security invoker set search_path=pg_catalog as $$
declare u text; connection uuid;
begin
 select connection_id into connection from public.mwcp_tokens where hash=p_hash;
 perform 1 from public.mwcp_connections where id=connection for share;
 select c.owner_user_id into u from public.mwcp_tokens t join public.mwcp_connections c on c.id=t.connection_id
 where t.hash=p_hash and t.kind='access' and t.expires_at>now() and t.revoked_at is null and c.revoked_at is null
 and c.resource=p_resource and (p_scope is null or p_scope=any(c.scopes));
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 return u;
end $$;
revoke all on function public.mwcp_owner(text,text,text) from public,anon,authenticated;
grant execute on function public.mwcp_owner(text,text,text) to service_role;

-- mwcp_oauth and mwcp_provider read the owner from p->>'owner': the same functions, without the uuid cast.
do $$
declare f text; def text;
begin
 foreach f in array array['public.mwcp_oauth(text,jsonb)','public.mwcp_provider(text,jsonb)'] loop
  def := pg_get_functiondef(f::regprocedure);
  if position('(p->>''owner'')::uuid' in def)=0 then raise exception 'mwcp_v15: % has no owner cast to replace',f; end if;
  execute replace(def,'(p->>''owner'')::uuid','(p->>''owner'')');
 end loop;
end $$;

commit;
