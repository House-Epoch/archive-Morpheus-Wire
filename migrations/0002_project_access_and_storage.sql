-- Add project access grants and signed-only storage protection to the v2 baseline.
-- Apply after 0001 on new installations and to already-cut-over installations.
CREATE UNIQUE INDEX IF NOT EXISTS projects_project_owner_key
  ON story_private.projects (project_id, owner_auth_id);

CREATE TABLE IF NOT EXISTS story_private.project_members (
  project_id text NOT NULL,
  owner_auth_id uuid NOT NULL,
  principal_id uuid NOT NULL,
  access_role text NOT NULL CHECK (access_role IN ('editor', 'viewer')),
  granted_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, principal_id),
  FOREIGN KEY (project_id, owner_auth_id)
    REFERENCES story_private.projects (project_id, owner_auth_id) ON DELETE CASCADE,
  CHECK (principal_id <> owner_auth_id)
);

ALTER TABLE story_private.project_members ENABLE ROW LEVEL SECURITY;
GRANT SELECT, INSERT, UPDATE, DELETE ON story_private.project_members TO role_story_app;

DROP POLICY IF EXISTS project_members_read ON story_private.project_members;
CREATE POLICY project_members_read ON story_private.project_members
  FOR SELECT TO role_story_app
  USING (
    NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'sub'
    IN (owner_auth_id::text, principal_id::text)
  );

DROP POLICY IF EXISTS project_members_owner ON story_private.project_members;
CREATE POLICY project_members_owner ON story_private.project_members
  FOR ALL TO role_story_app
  USING (owner_auth_id::text = NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'sub')
  WITH CHECK (owner_auth_id::text = NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'sub');

DROP POLICY IF EXISTS project_read_by_member ON story_private.projects;
CREATE POLICY project_read_by_member ON story_private.projects
  FOR SELECT TO role_story_app
  USING (
    EXISTS (
      SELECT FROM story_private.project_members AS m
      WHERE m.project_id = projects.project_id
        AND m.principal_id::text = NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'sub'
    )
  );

-- Resolve using the authenticated principal already established in this transaction.
-- Member metadata access does not grant writes through any domain port.
CREATE OR REPLACE FUNCTION story_private.resolve_project_access(p_project_id text)
RETURNS TABLE (project_id text, owner_auth_id uuid, access_role text)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog
AS $$
  SELECT p.project_id, p.owner_auth_id,
         CASE WHEN p.owner_auth_id::text = ctx.principal THEN 'owner' ELSE m.access_role END
    FROM story_private.projects AS p
    CROSS JOIN (
      SELECT NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'sub' AS principal
    ) AS ctx
    LEFT JOIN story_private.project_members AS m
      ON m.project_id = p.project_id AND m.principal_id::text = ctx.principal
   WHERE p.project_id = p_project_id
     AND (p.owner_auth_id::text = ctx.principal OR m.access_role IS NOT NULL);
$$;

REVOKE EXECUTE ON FUNCTION story_private.resolve_project_access(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION story_private.resolve_project_access(text) TO role_story_app;

-- Object bytes are delivered by the owner-authorized service through expiring
-- capabilities. Restrictive policies also constrain pre-existing permissive ones.
INSERT INTO storage.buckets AS buckets (id, name, public)
VALUES
  ('morpheus-sources', 'morpheus-sources', false),
  ('morpheus-assets', 'morpheus-assets', false),
  ('morpheus-deliveries', 'morpheus-deliveries', false),
  ('morpheus-shadow', 'morpheus-shadow', false)
ON CONFLICT (id) DO UPDATE SET public = false
WHERE buckets.public IS DISTINCT FROM false;

-- Supabase Storage owns this table and enables RLS during its bootstrap.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT FROM pg_catalog.pg_class
    WHERE oid = 'storage.objects'::regclass AND relrowsecurity
  ) THEN
    RAISE EXCEPTION 'Storage bootstrap must enable row-level security before this migration';
  END IF;
END $$;
DROP POLICY IF EXISTS morpheus_v2_capability_only ON storage.objects;
CREATE POLICY morpheus_v2_capability_only ON storage.objects
  AS RESTRICTIVE FOR ALL TO anon, authenticated
  USING (bucket_id NOT IN ('morpheus-sources', 'morpheus-assets', 'morpheus-deliveries', 'morpheus-shadow'))
  WITH CHECK (bucket_id NOT IN ('morpheus-sources', 'morpheus-assets', 'morpheus-deliveries', 'morpheus-shadow'));
