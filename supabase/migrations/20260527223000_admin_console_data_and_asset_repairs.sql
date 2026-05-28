-- Repair Admin Console data/asset drift found during the REP-Box pass.
--
-- This is intentionally data-focused: keep canonical morpheuswire labels visible
-- in live admin rows, and make the canonical project-assets relation exist even
-- if an environment missed the rename migration.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

DO $$
BEGIN
  IF to_regclass('public.morpheuswire_project_assets') IS NULL
     AND to_regclass('public.screenwire_project_assets') IS NOT NULL THEN
    EXECUTE 'ALTER TABLE public.screenwire_project_assets RENAME TO morpheuswire_project_assets';
  END IF;

  IF to_regclass('public.morpheuswire_project_assets') IS NULL
     AND to_regclass('public.morpheuswire_projects') IS NOT NULL THEN
    CREATE TABLE public.morpheuswire_project_assets (
      id uuid primary key default gen_random_uuid(),
      project_id text not null references public.morpheuswire_projects(id) on delete cascade,
      logical_path text not null,
      storage_bucket text not null,
      storage_object_path text not null,
      asset_kind text not null,
      file_name text not null,
      content_type text,
      byte_size bigint not null default 0,
      checksum_sha256 text,
      metadata jsonb not null default '{}'::jsonb,
      created_at timestamptz not null default timezone('utc', now()),
      updated_at timestamptz not null default timezone('utc', now()),
      unique(project_id, logical_path)
    );
  END IF;
END $$;

DO $$
BEGIN
  IF to_regclass('public.morpheuswire_project_assets') IS NOT NULL THEN
    CREATE INDEX IF NOT EXISTS idx_morpheuswire_project_assets_project_kind
      ON public.morpheuswire_project_assets(project_id, asset_kind);

    ALTER TABLE public.morpheuswire_project_assets ENABLE ROW LEVEL SECURITY;

    DROP POLICY IF EXISTS morpheuswire_project_assets_service_role_all
      ON public.morpheuswire_project_assets;
    CREATE POLICY morpheuswire_project_assets_service_role_all
      ON public.morpheuswire_project_assets
      FOR ALL
      TO service_role
      USING (true)
      WITH CHECK (true);

    IF to_regprocedure('public.is_screenwire_project_member(text,uuid)') IS NOT NULL THEN
      DROP POLICY IF EXISTS "morpheuswire project members can read assets"
        ON public.morpheuswire_project_assets;
      CREATE POLICY "morpheuswire project members can read assets"
        ON public.morpheuswire_project_assets
        FOR SELECT
        TO authenticated
        USING (public.is_screenwire_project_member(project_id, auth.uid()));
    END IF;
  END IF;
END $$;

DO $$
BEGIN
  IF to_regclass('public.morpheuswire_teams') IS NOT NULL THEN
    UPDATE public.morpheuswire_teams
    SET
      slug = regexp_replace(
        regexp_replace(slug, 'morpheuse', 'morpheuswire', 'gi'),
        'screenwire',
        'morpheuswire',
        'gi'
      ),
      name = regexp_replace(
        regexp_replace(name, 'morpheuse', 'Morpheus Wire', 'gi'),
        'screenwire',
        'Morpheus Wire',
        'gi'
      ),
      updated_at = timezone('utc', now())
    WHERE slug ~* '(morpheuse|screenwire)'
       OR name ~* '(morpheuse|screenwire)';
  END IF;

  IF to_regclass('public.alpha_feedback') IS NOT NULL THEN
    UPDATE public.alpha_feedback
    SET
      surface = regexp_replace(
        regexp_replace(surface, 'team-console', 'admin-console', 'gi'),
        'screenwire',
        'morpheuswire',
        'gi'
      ),
      note = regexp_replace(
        regexp_replace(note, 'Team Console', 'Admin Console', 'gi'),
        'screenwire',
        'morpheuswire',
        'gi'
      )
    WHERE coalesce(surface, '') ~* '(team-console|screenwire)'
       OR coalesce(note, '') ~* '(Team Console|screenwire)';
  END IF;

  IF to_regclass('public.contact_requests') IS NOT NULL THEN
    UPDATE public.contact_requests
    SET message = regexp_replace(
      regexp_replace(message, 'Team Console', 'Admin Console', 'gi'),
      'screenwire',
      'morpheuswire',
      'gi'
    )
    WHERE coalesce(message, '') ~* '(Team Console|screenwire)';
  END IF;

  IF to_regclass('public.beta_signups') IS NOT NULL THEN
    UPDATE public.beta_signups
    SET
      interest = regexp_replace(
        regexp_replace(interest, 'Team Console', 'Admin Console', 'gi'),
        'screenwire',
        'morpheuswire',
        'gi'
      ),
      source_role = regexp_replace(
        regexp_replace(
          regexp_replace(source_role, 'team_console', 'admin_console', 'gi'),
          'team-console',
          'admin-console',
          'gi'
        ),
        'screenwire',
        'morpheuswire',
        'gi'
      )
    WHERE coalesce(interest, '') ~* '(Team Console|screenwire)'
       OR coalesce(source_role, '') ~* '(team_console|team-console|screenwire)';
  END IF;
END $$;

COMMIT;
