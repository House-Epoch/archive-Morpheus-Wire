insert into storage.buckets (id, name, public)
values
  ('project-assets', 'project-assets', false),
  ('project-exports', 'project-exports', false)
on conflict (id) do update set public = excluded.public;

drop policy if exists "project members can read stored project assets" on storage.objects;
create policy "project members can read stored project assets"
on storage.objects
for select
to authenticated
using (
  bucket_id in ('project-assets', 'project-exports')
  and public.is_screenwire_project_member((storage.foldername(name))[1], auth.uid())
);

drop policy if exists "project members can upload stored project assets" on storage.objects;
create policy "project members can upload stored project assets"
on storage.objects
for insert
to authenticated
with check (
  bucket_id in ('project-assets', 'project-exports')
  and public.is_screenwire_project_member((storage.foldername(name))[1], auth.uid())
);

drop policy if exists "project members can update stored project assets" on storage.objects;
create policy "project members can update stored project assets"
on storage.objects
for update
to authenticated
using (
  bucket_id in ('project-assets', 'project-exports')
  and public.is_screenwire_project_member((storage.foldername(name))[1], auth.uid())
)
with check (
  bucket_id in ('project-assets', 'project-exports')
  and public.is_screenwire_project_member((storage.foldername(name))[1], auth.uid())
);

drop policy if exists "project members can delete stored project assets" on storage.objects;
create policy "project members can delete stored project assets"
on storage.objects
for delete
to authenticated
using (
  bucket_id in ('project-assets', 'project-exports')
  and public.is_screenwire_project_member((storage.foldername(name))[1], auth.uid())
);
