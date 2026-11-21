-- Allow catalogued ops:observe on durable MCP grants. Prior check omitted the scope
-- so staff/member observe grants could not be stored.
begin;
alter table public.mcp_grants drop constraint if exists mcp_grants_scopes_check;
do $$
declare r record;
begin
  for r in
    select c.conname
    from pg_constraint c
    join pg_class t on t.oid=c.conrelid
    join pg_namespace n on n.oid=t.relnamespace
    where n.nspname='public' and t.relname='mcp_grants' and c.contype='c'
      and pg_get_constraintdef(c.oid) like '%wallet:read%'
      and pg_get_constraintdef(c.oid) not like '%ops:observe%'
  loop
    execute format('alter table public.mcp_grants drop constraint %I', r.conname);
  end loop;
end $$;
alter table public.mcp_grants drop constraint if exists mcp_grants_scopes_allowed;
alter table public.mcp_grants drop constraint if exists mcp_grants_scopes_present;
alter table public.mcp_grants add constraint mcp_grants_scopes_present check (cardinality(scopes)>0);
alter table public.mcp_grants add constraint mcp_grants_scopes_allowed check (
  scopes <@ array['account:read','projects:read','bible:read','sources:read','sources:write','productions:write','wallet:read','ops:observe']::text[]
);
commit;
