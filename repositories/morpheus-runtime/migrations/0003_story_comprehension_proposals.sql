-- Private owner-side evidence and reviewable drafts for the two-step Story reader.
CREATE UNIQUE INDEX IF NOT EXISTS story_sources_project_source_key
  ON story_private.sources (project_id, source_id);

CREATE TABLE IF NOT EXISTS story_private.comprehension_proposals (
  proposal_id text PRIMARY KEY,
  project_id text NOT NULL,
  owner_auth_id uuid NOT NULL,
  source_id text NOT NULL,
  source_sha256 text NOT NULL,
  status text NOT NULL DEFAULT 'preparing'
    CHECK (status IN ('preparing', 'completed', 'partial', 'failed', 'adopted')),
  base_revisions jsonb NOT NULL,
  result jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  adopted_at timestamptz,
  FOREIGN KEY (project_id, owner_auth_id)
    REFERENCES story_private.projects (project_id, owner_auth_id) ON DELETE CASCADE,
  FOREIGN KEY (project_id, source_id)
    REFERENCES story_private.sources (project_id, source_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS story_private.comprehension_attempts (
  proposal_id text NOT NULL REFERENCES story_private.comprehension_proposals (proposal_id) ON DELETE CASCADE,
  attempt_number integer NOT NULL CHECK (attempt_number > 0),
  request jsonb NOT NULL,
  result jsonb,
  started_at timestamptz NOT NULL DEFAULT now(),
  recorded_at timestamptz,
  PRIMARY KEY (proposal_id, attempt_number)
);

ALTER TABLE story_private.comprehension_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE story_private.comprehension_attempts ENABLE ROW LEVEL SECURITY;
GRANT SELECT, INSERT, UPDATE ON story_private.comprehension_proposals, story_private.comprehension_attempts TO role_story_app;

DROP POLICY IF EXISTS comprehension_proposal_owner ON story_private.comprehension_proposals;
CREATE POLICY comprehension_proposal_owner ON story_private.comprehension_proposals
  FOR ALL TO role_story_app USING (
    NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'sub' = owner_auth_id::text
  );
DROP POLICY IF EXISTS comprehension_attempt_owner ON story_private.comprehension_attempts;
CREATE POLICY comprehension_attempt_owner ON story_private.comprehension_attempts
  FOR ALL TO role_story_app USING (
    EXISTS (
      SELECT FROM story_private.comprehension_proposals AS p
      WHERE p.proposal_id = comprehension_attempts.proposal_id
    )
  );
