-- Avatars storage bucket (PR E).
--
-- Public-read bucket so <img src=publicUrl> works without auth. Writes
-- happen exclusively via the gateway under the service-role key, which
-- enforces per-user path scoping (avatars/{user_id}/avatar.{ext}) — so
-- no end-user write policy is needed on storage.objects.

insert into storage.buckets (id, name, public)
values ('avatars', 'avatars', true)
on conflict (id) do update set public = excluded.public;
