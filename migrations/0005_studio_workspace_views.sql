-- Scope Studio's materialized workspace view to the verified owner.
CREATE TABLE IF NOT EXISTS studio_private.workspace_views (
  owner_auth_id uuid NOT NULL,
  project_id text NOT NULL,
  revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
  document jsonb NOT NULL CHECK (document->>'project_id' = project_id),
  PRIMARY KEY (owner_auth_id, project_id)
);
ALTER TABLE studio_private.workspace_views ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON studio_private.workspace_views FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON studio_private.workspace_views TO role_studio_app;
DROP POLICY IF EXISTS workspace_view_owner ON studio_private.workspace_views;
CREATE POLICY workspace_view_owner ON studio_private.workspace_views FOR ALL TO role_studio_app
  USING (owner_auth_id::text = NULLIF(current_setting('request.jwt.claims', true),'')::jsonb->>'sub')
  WITH CHECK (owner_auth_id::text = NULLIF(current_setting('request.jwt.claims', true),'')::jsonb->>'sub');
