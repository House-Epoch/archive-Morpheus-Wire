begin;
alter table public.library_resources alter column source_project_id drop not null;
alter table public.library_resources drop constraint if exists library_resources_account_id_source_project_id_source_entity_id_fkey;
commit;
