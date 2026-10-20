-- Repair deployed legacy single-column keys to match the project-scoped store.
-- Preserve all rows, policies and grants; do not cascade dependent constraints.
set local lock_timeout = '5s';
do $$
declare t text; pk_name text; cols text[];
begin
  foreach t in array array['sa_sources','sa_flags'] loop
    select c.conname, array_agg(a.attname::text order by k.ord)
      into pk_name, cols
      from pg_constraint c
      cross join lateral unnest(c.conkey) with ordinality k(attnum,ord)
      join pg_attribute a on a.attrelid=c.conrelid and a.attnum=k.attnum
      where c.conrelid=format('public.%I',t)::regclass and c.contype='p'
      group by c.conname;
    if cols = array['project_id','id'] then continue; end if;
    if cols is distinct from array['id'] then
      raise exception 'Unexpected primary key for %: %',t,cols;
    end if;
    execute format('alter table public.%I drop constraint %I',t,pk_name);
    execute format('alter table public.%I add constraint %I primary key (project_id,id)',t,pk_name);
  end loop;
end $$;
notify pgrst, 'reload schema';
