-- Run on a disposable PostgreSQL/Supabase database with 0001 and 0002 applied.
-- Synthetic grants and objects disappear at rollback.
BEGIN;
INSERT INTO story_private.projects (project_id, owner_auth_id, title)
VALUES
  ('test_member_project_a', '11111111-1111-4111-8111-111111111111', 'Project A'),
  ('test_member_project_b', '22222222-2222-4222-8222-222222222222', 'Project B');

SET LOCAL ROLE role_story_app;
SELECT set_config('request.jwt.claims', '{"sub":"11111111-1111-4111-8111-111111111111","role":"authenticated"}', true);

DO $$
BEGIN
  IF (SELECT access_role FROM story_private.resolve_project_access('test_member_project_a'))
      IS DISTINCT FROM 'owner' THEN
    RAISE EXCEPTION 'Owner could not resolve their project';
  END IF;
  IF EXISTS (SELECT FROM story_private.resolve_project_access('test_member_project_b')) THEN
    RAISE EXCEPTION 'An unrelated project was visible';
  END IF;
END $$;

INSERT INTO story_private.project_members (project_id, owner_auth_id, principal_id, access_role)
VALUES (
  'test_member_project_a',
  '11111111-1111-4111-8111-111111111111',
  '22222222-2222-4222-8222-222222222222',
  'viewer'
);

SELECT set_config('request.jwt.claims', '{"sub":"22222222-2222-4222-8222-222222222222","role":"authenticated"}', true);

DO $$
BEGIN
  IF (SELECT access_role FROM story_private.resolve_project_access('test_member_project_a'))
      IS DISTINCT FROM 'viewer' THEN
    RAISE EXCEPTION 'Granted viewer could not resolve project';
  END IF;
  UPDATE story_private.projects SET title = 'Viewer changed ownership scope'
    WHERE project_id = 'test_member_project_a';
  IF FOUND THEN RAISE EXCEPTION 'Viewer modified the project'; END IF;
  UPDATE story_private.project_members SET access_role = 'editor'
    WHERE project_id = 'test_member_project_a';
  IF FOUND THEN RAISE EXCEPTION 'Viewer modified the grant'; END IF;
END $$;

SELECT set_config('request.jwt.claims', '{"sub":"11111111-1111-4111-8111-111111111111","role":"authenticated"}', true);
DELETE FROM story_private.project_members WHERE project_id = 'test_member_project_a';
SELECT set_config('request.jwt.claims', '{"sub":"22222222-2222-4222-8222-222222222222","role":"authenticated"}', true);

DO $$
BEGIN
  IF EXISTS (SELECT FROM story_private.resolve_project_access('test_member_project_a')) THEN
    RAISE EXCEPTION 'Revoked membership retained access';
  END IF;
END $$;

SELECT set_config('request.jwt.claims', '', true);

DO $$
BEGIN
  IF EXISTS (SELECT FROM story_private.resolve_project_access('test_member_project_a')) THEN
    RAISE EXCEPTION 'Unverified identity could resolve a project';
  END IF;
END $$;

RESET ROLE;

-- Simulate a broad policy from a separate feature to assert that it cannot
-- override private capability-only access to the v2 buckets.
CREATE POLICY conformance_permissive_fixture ON storage.objects
  FOR ALL TO anon, authenticated USING (true) WITH CHECK (true);
GRANT SELECT, INSERT ON storage.objects TO anon, authenticated;
INSERT INTO storage.buckets (id, name, public)
VALUES ('conformance-unrelated-bucket', 'conformance-unrelated-bucket', false);
INSERT INTO storage.objects (bucket_id, name)
VALUES ('morpheus-assets', 'conformance-object'), ('conformance-unrelated-bucket', 'conformance-object');

SET LOCAL ROLE authenticated;
DO $$
BEGIN
  IF EXISTS (SELECT FROM storage.objects WHERE bucket_id = 'morpheus-assets') THEN
    RAISE EXCEPTION 'Unqualified browser role could list private assets';
  END IF;
  IF NOT EXISTS (SELECT FROM storage.objects WHERE bucket_id = 'conformance-unrelated-bucket') THEN
    RAISE EXCEPTION 'Storage policy changed unrelated buckets';
  END IF;

  BEGIN
    INSERT INTO storage.objects (bucket_id, name) VALUES ('morpheus-shadow', 'conformance-browser-write');
    RAISE EXCEPTION 'Unqualified browser role could write private assets';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;
END $$;

SET LOCAL ROLE anon;
DO $$
BEGIN
  IF EXISTS (SELECT FROM storage.objects WHERE bucket_id = 'morpheus-assets') THEN
    RAISE EXCEPTION 'Anonymous role could list private assets';
  END IF;
END $$;

ROLLBACK;
