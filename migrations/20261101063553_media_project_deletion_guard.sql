-- agent: Roxy. Stop late provider jobs and media writes during lifecycle deletion.
begin;
do $$ declare t text; begin
  for t in select table_name from information_schema.columns where table_schema='public' and column_name='project_id'
    and table_name like 'mwcp\_%' escape '\' loop
    execute format('create trigger mwcp_project_write_guard before insert or update on public.%I for each row execute function public.sa_project_write_guard()',t);
  end loop;
end $$;
commit;
