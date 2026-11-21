begin;
-- Postgres truncates the original constraint name; drop every observed form.
alter table public.library_resources drop constraint if exists library_resources_account_id_source_project_id_source_enti_fkey;
alter table public.library_resources drop constraint if exists library_resources_account_id_source_project_id_source_entity_id_fkey;
alter table public.library_resources drop constraint if exists library_resources_account_id_source_project_id_source_entity_id;
commit;
