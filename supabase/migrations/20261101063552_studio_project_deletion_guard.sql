-- agent: Roxy. Reject late chat/run writes while project cleanup owns its lifecycle.
begin;
do $$ declare t text; begin
  for t in select table_name from information_schema.columns where table_schema='public' and column_name='project_id'
    and table_name like 'studio\_%' escape '\' loop
    execute format('create trigger studio_project_write_guard before insert or update on public.%I for each row execute function public.sa_project_write_guard()',t);
  end loop;
end $$;
commit;
