-- Drop the bucket-wide read policy on project-assets.
--
-- 20260414113000_queue_rate_limits_and_delivery.sql:212-219 created
--
--   create policy "approved users can read project assets bucket"
--   on storage.objects for select to authenticated
--   using (bucket_id = 'project-assets'
--          and public.current_app_role() in
--              ('super_admin','admin','premium','basic','member','beta_user','trial'));
--
-- That predicate carries no per-project term. `current_app_role()` returns the
-- caller's strongest non-revoked access_grants role, and holding one of those
-- roles is exactly what it means to be a user of this product -- so every
-- signed-in account could list and download every other tenant's frames,
-- clips, graphs and scripts straight from Supabase Storage with their own JWT.
--
-- 20260523010000_project_storage_write_policies.sql:8-15 later added the
-- correct member-scoped read:
--
--   create policy "project members can read stored project assets"
--   on storage.objects for select to authenticated
--   using (bucket_id in ('project-assets','project-exports')
--          and public.is_screenwire_project_member(
--                (storage.foldername(name))[1], auth.uid()));
--
-- but PostgreSQL ORs permissive policies together, so adding the scoped one
-- changed nothing: the 2026-04-14 policy kept granting the whole bucket. This
-- drops it and leaves the scoped policy as the only SELECT grant.
--
-- Deliberately NOT touched here:
--   * The same-named policy on the `public.project_assets` TABLE (created two
--     lines earlier in that migration). It leaks asset metadata rather than
--     asset bytes, and no member-scoped replacement exists for the table, so
--     dropping it blind would break reads instead of narrowing them. It needs
--     its own migration that adds the scoped policy first.
--   * Writes. The insert/update/delete policies on this bucket are already
--     member-scoped by 20260523010000.
--
-- Server-side access is unaffected: the gateway and worker talk to Storage
-- with the service-role key, which bypasses RLS entirely. This only removes
-- the ability of an end user's own JWT to read outside their projects.

BEGIN;

DROP POLICY IF EXISTS "approved users can read project assets bucket" ON storage.objects;

COMMIT;
