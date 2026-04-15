-- Private Storage bucket holding every per-user media artifact: project cover,
-- entity reference images (cast / locations / props), composed storyboard
-- frames, and rendered video clips. The gateway issues short-lived signed URLs
-- so the browser can stream from Supabase CDN instead of the Railway origin.
--
-- Path layout: {owner_user_id}/{project_id}/{kind}/{filename}
--   kind ∈ { 'covers', 'cast', 'locations', 'props', 'frames', 'clips',
--           'exports', 'misc' }
--
-- RLS: users can only operate on objects whose first path segment matches their
-- auth.uid(). The service-role key bypasses RLS, so the backend uploader is
-- unaffected while browser-issued requests stay strictly scoped.

insert into storage.buckets (id, name, public)
values ('user-media', 'user-media', false)
on conflict (id) do nothing;

drop policy if exists "users can read their own media" on storage.objects;
create policy "users can read their own media"
  on storage.objects
  for select
  to authenticated
  using (
    bucket_id = 'user-media'
    and split_part(name, '/', 1) = auth.uid()::text
  );

drop policy if exists "users can upload their own media" on storage.objects;
create policy "users can upload their own media"
  on storage.objects
  for insert
  to authenticated
  with check (
    bucket_id = 'user-media'
    and split_part(name, '/', 1) = auth.uid()::text
  );

drop policy if exists "users can update their own media" on storage.objects;
create policy "users can update their own media"
  on storage.objects
  for update
  to authenticated
  using (
    bucket_id = 'user-media'
    and split_part(name, '/', 1) = auth.uid()::text
  )
  with check (
    bucket_id = 'user-media'
    and split_part(name, '/', 1) = auth.uid()::text
  );

drop policy if exists "users can delete their own media" on storage.objects;
create policy "users can delete their own media"
  on storage.objects
  for delete
  to authenticated
  using (
    bucket_id = 'user-media'
    and split_part(name, '/', 1) = auth.uid()::text
  );
