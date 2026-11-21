-- ============================================================================
-- Morpheus v2 Clean-Slate 5-Schema Supabase Baseline (0001_v2_baseline.sql)
-- Idempotent baseline across:
--   story_private, spatial_private, media_private, runtime_private, studio_private
-- Plus 4 private storage buckets in storage.buckets.
-- SAFETY: Never drops or modifies existing public schema tables.
-- ============================================================================

-- 1. Five Private Domain Schemas
CREATE SCHEMA IF NOT EXISTS story_private;
CREATE SCHEMA IF NOT EXISTS spatial_private;
CREATE SCHEMA IF NOT EXISTS media_private;
CREATE SCHEMA IF NOT EXISTS runtime_private;
CREATE SCHEMA IF NOT EXISTS studio_private;

-- 2. Dedicated Least-Privilege Application Roles (NOLOGIN, NOBYPASSRLS)
DO $$
DECLARE
  r text;
BEGIN
  FOREACH r IN ARRAY ARRAY[
    'role_story_app',
    'role_spatial_app',
    'role_media_app',
    'role_runtime_app',
    'role_studio_app'
  ] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS', r);
    END IF;
    EXECUTE format('GRANT %I TO %I WITH INHERIT FALSE, SET TRUE', r, current_user);
  END LOOP;
END $$;

REVOKE ALL ON SCHEMA story_private, spatial_private, media_private, runtime_private, studio_private FROM PUBLIC;
DO $$
DECLARE
  r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('REVOKE ALL ON SCHEMA story_private, spatial_private, media_private, runtime_private, studio_private FROM %I', r);
    END IF;
  END LOOP;
END $$;

GRANT USAGE ON SCHEMA story_private   TO role_story_app;
GRANT USAGE ON SCHEMA spatial_private TO role_spatial_app;
GRANT USAGE ON SCHEMA media_private   TO role_media_app;
GRANT USAGE ON SCHEMA runtime_private TO role_runtime_app;
GRANT USAGE ON SCHEMA studio_private  TO role_studio_app;

-- 3. Four Private Storage Buckets (signed expiring URLs only; shadow isolated)
INSERT INTO storage.buckets (id, name, public) VALUES
  ('morpheus-sources',    'morpheus-sources',    false),
  ('morpheus-assets',     'morpheus-assets',     false),
  ('morpheus-deliveries', 'morpheus-deliveries', false),
  ('morpheus-shadow',     'morpheus-shadow',     false)
ON CONFLICT (id) DO NOTHING;

-- ============================================================================
-- SCHEMA 1: STORY_PRIVATE
-- ============================================================================
CREATE TABLE IF NOT EXISTS story_private.projects (
  project_id     text PRIMARY KEY,
  owner_auth_id  uuid NOT NULL,
  title          text NOT NULL,
  brief          jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS story_private.sources (
  source_id      text PRIMARY KEY,
  project_id     text NOT NULL REFERENCES story_private.projects(project_id) ON DELETE CASCADE,
  source_sha256  text NOT NULL,
  asset_id       text NOT NULL,
  tokenizer_ver  text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS story_private.class_lexicon (
  entity_id        text PRIMARY KEY CHECK (entity_id LIKE 'ent_%' AND length(entity_id) > 4),
  project_id       text NOT NULL REFERENCES story_private.projects(project_id) ON DELETE CASCADE,
  canonical_name   text NOT NULL,
  display_label    text NOT NULL,
  entity_class     text NOT NULL CHECK (entity_class IN ('character','location','prop','creature','faction_cohort','other')),
  scoped_aliases   jsonb NOT NULL DEFAULT '[]'::jsonb,
  base_appearance  text NOT NULL DEFAULT '',
  evidence_tps     text[] NOT NULL DEFAULT '{}',
  authorship       text NOT NULL DEFAULT 'authored' CHECK (authorship IN ('proposal','authored','retired')),
  revision         bigint NOT NULL DEFAULT 1,
  UNIQUE (project_id, canonical_name)
);

CREATE TABLE IF NOT EXISTS story_private.known_facts (
  fact_id             text PRIMARY KEY,
  project_id          text NOT NULL REFERENCES story_private.projects(project_id) ON DELETE CASCADE,
  subject_entity_id   text NOT NULL REFERENCES story_private.class_lexicon(entity_id) ON DELETE CASCADE,
  predicate           text NOT NULL,
  object_kind         text NOT NULL CHECK (object_kind IN ('entity','card','literal')),
  object_ref_or_value text NOT NULL,
  temporal_scope      text NOT NULL,
  uncertainty         text,
  evidence_tps        text[] NOT NULL DEFAULT '{}',
  authorship          text NOT NULL DEFAULT 'authored' CHECK (authorship IN ('proposal','authored','retired')),
  revision            bigint NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS story_private.time_points (
  project_id             text NOT NULL REFERENCES story_private.projects(project_id) ON DELETE CASCADE,
  source_id              text NOT NULL REFERENCES story_private.sources(source_id) ON DELETE CASCADE,
  tp_id                  text NOT NULL CHECK (tp_id ~ '^tp_[0-9]{4,}$'),
  ordinal                integer NOT NULL CHECK (ordinal >= 1),
  token_count            integer NOT NULL DEFAULT 25 CHECK (token_count > 0),
  source_text            text NOT NULL,
  duration_seconds       double precision NOT NULL CHECK (duration_seconds > 0),
  duration_source        text NOT NULL CHECK (duration_source IN ('model_estimate','user_edit','workspace_override','measured_audio','media_observed')),
  time_anchor_mode       text NOT NULL DEFAULT 'model_estimate' CHECK (time_anchor_mode IN ('model_estimate','audio_anchor','user_edit','media_observed')),
  audio_anchor_asset_id  text,
  timing_group_ref       text,
  sequence_ref           text,
  sequence_boundary      text NOT NULL DEFAULT 'unknown' CHECK (sequence_boundary IN ('starts','continues','ends','complete','unknown')),
  location_entity_id     text,
  present_entity_ids     text[] NOT NULL DEFAULT '{}',
  mentioned_entity_ids   text[] NOT NULL DEFAULT '{}',
  action_summary         text NOT NULL DEFAULT '',
  dialogue               jsonb NOT NULL DEFAULT '[]'::jsonb,
  continuity             jsonb NOT NULL DEFAULT '{}'::jsonb,
  revision               bigint NOT NULL DEFAULT 1,
  PRIMARY KEY (project_id, source_id, tp_id)
);

CREATE TABLE IF NOT EXISTS story_private.workspace_tp_overrides (
  project_id                text NOT NULL REFERENCES story_private.projects(project_id) ON DELETE CASCADE,
  output_workspace_id       text NOT NULL,
  tp_id                     text NOT NULL CHECK (tp_id ~ '^tp_[0-9]{4,}$'),
  override_duration_seconds double precision NOT NULL CHECK (override_duration_seconds > 0),
  updated_at                timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, output_workspace_id, tp_id)
);

CREATE TABLE IF NOT EXISTS story_private.cards (
  card_id       text PRIMARY KEY,
  project_id    text NOT NULL REFERENCES story_private.projects(project_id) ON DELETE CASCADE,
  card_type     text NOT NULL,
  natural_key   text NOT NULL,
  facets        jsonb NOT NULL DEFAULT '{}'::jsonb,
  authorship    text NOT NULL DEFAULT 'authored' CHECK (authorship IN ('proposal','authored','retired')),
  revision      bigint NOT NULL DEFAULT 1,
  UNIQUE (project_id, card_type, natural_key)
);

CREATE TABLE IF NOT EXISTS story_private.advisory_notices (
  notice_id     text PRIMARY KEY,
  project_id    text NOT NULL REFERENCES story_private.projects(project_id) ON DELETE CASCADE,
  notice_kind   text NOT NULL,
  severity      text NOT NULL DEFAULT 'info' CHECK (severity IN ('info','warning','blocking')),
  target_ref    text,
  message       text NOT NULL,
  metadata      jsonb NOT NULL DEFAULT '{}'::jsonb,
  resolved_at   timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS story_private.presentation_plans (
  plan_id             text PRIMARY KEY,
  project_id          text NOT NULL REFERENCES story_private.projects(project_id) ON DELETE CASCADE,
  output_workspace_id text NOT NULL,
  medium              text NOT NULL CHECK (medium IN ('film_cut','trailer','comic_book','storyboard','music_video')),
  revision            bigint NOT NULL DEFAULT 1,
  plan_payload        jsonb NOT NULL DEFAULT '{}'::jsonb,
  style_digest        text,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, output_workspace_id, medium, revision)
);

CREATE TABLE IF NOT EXISTS story_private.domain_write_fences (
  project_id            text NOT NULL,
  owner_auth_id         uuid NOT NULL,
  boundary_id           text NOT NULL,
  active_implementation text NOT NULL CHECK (active_implementation IN ('v2_primary','candidate')),
  store_generation      integer NOT NULL DEFAULT 1,
  epoch                 bigint NOT NULL DEFAULT 1 CHECK (epoch >= 1),
  lifecycle_state       text NOT NULL DEFAULT 'active' CHECK (lifecycle_state IN ('active','quiescing','deleting','deleted')),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, boundary_id)
);

CREATE TABLE IF NOT EXISTS story_private.domain_command_receipts (
  owner_namespace       text NOT NULL,
  principal_id          text NOT NULL,
  project_id            text NOT NULL,
  owner_auth_id         uuid NOT NULL,
  request_id            text NOT NULL,
  request_digest_sha256 text NOT NULL,
  result_payload        jsonb NOT NULL,
  owner_epoch           bigint NOT NULL,
  committed_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_namespace, principal_id, project_id, request_id)
);

CREATE TABLE IF NOT EXISTS story_private.domain_outbox (
  event_id       uuid PRIMARY KEY,
  project_id     text NOT NULL,
  owner_auth_id  uuid NOT NULL,
  aggregate_id   text NOT NULL,
  aggregate_rev  bigint NOT NULL,
  owner_epoch    bigint NOT NULL,
  payload_digest text NOT NULL,
  payload        jsonb NOT NULL,
  delivered_at   timestamptz
);

CREATE TABLE IF NOT EXISTS story_private.domain_inbox (
  producer_domain text NOT NULL,
  event_id        uuid NOT NULL,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  payload_digest  text NOT NULL,
  status          text NOT NULL CHECK (status IN ('applied','quarantined_conflict')),
  applied_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (producer_domain, event_id)
);

CREATE OR REPLACE FUNCTION story_private.assert_domain_writer_epoch(
  p_project_id text, p_boundary_id text, p_caller_impl text, p_expected_epoch bigint
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_row story_private.domain_write_fences%ROWTYPE;
BEGIN
  SELECT * INTO v_row FROM story_private.domain_write_fences
  WHERE project_id = p_project_id AND boundary_id = p_boundary_id FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'fence_missing' USING ERRCODE = 'P0001'; END IF;
  IF v_row.lifecycle_state <> 'active' THEN RAISE EXCEPTION 'fence_lifecycle_blocked:%', v_row.lifecycle_state USING ERRCODE = 'P0001'; END IF;
  IF v_row.active_implementation <> p_caller_impl OR v_row.epoch <> p_expected_epoch THEN
    RAISE EXCEPTION 'stale_authority_epoch' USING ERRCODE = '40001';
  END IF;
END $$;

-- ============================================================================
-- SCHEMA 2: SPATIAL_PRIVATE
-- ============================================================================
CREATE TABLE IF NOT EXISTS spatial_private.worlds (
  world_id           text PRIMARY KEY,
  project_id         text NOT NULL,
  owner_auth_id      uuid NOT NULL,
  title              text NOT NULL,
  location_entity_id text,
  status             text NOT NULL DEFAULT 'draft',
  revision           bigint NOT NULL DEFAULT 1,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS spatial_private.world_bundles (
  bundle_id       text PRIMARY KEY,
  world_id        text NOT NULL REFERENCES spatial_private.worlds(world_id) ON DELETE CASCADE,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  bundle_version  integer NOT NULL DEFAULT 1,
  manifest        jsonb NOT NULL DEFAULT '{}'::jsonb,
  bundle_asset_id text NOT NULL,
  bundle_sha256   text NOT NULL,
  is_current      boolean NOT NULL DEFAULT false,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS spatial_private.staged_scenes (
  staged_scene_id text PRIMARY KEY,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  world_id        text NOT NULL REFERENCES spatial_private.worlds(world_id) ON DELETE CASCADE,
  bundle_id       text REFERENCES spatial_private.world_bundles(bundle_id) ON DELETE SET NULL,
  tp_span         text[] NOT NULL DEFAULT '{}',
  scene_payload   jsonb NOT NULL DEFAULT '{}'::jsonb,
  revision        bigint NOT NULL DEFAULT 1,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS spatial_private.check_reports (
  report_id               text PRIMARY KEY,
  project_id              text NOT NULL,
  owner_auth_id           uuid NOT NULL,
  world_id                text REFERENCES spatial_private.worlds(world_id) ON DELETE CASCADE,
  staged_scene_id         text REFERENCES spatial_private.staged_scenes(staged_scene_id) ON DELETE CASCADE,
  check_stage             text NOT NULL CHECK (check_stage IN ('static','sampled_state','rendered')),
  status                  text NOT NULL CHECK (status IN ('passed','failed','not_run','unsupported','inconclusive')),
  fps_measured            double precision,
  zero_dead_frames_passed boolean,
  report_payload          jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at              timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS spatial_private.capture_receipts (
  capture_id      text PRIMARY KEY,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  staged_scene_id text REFERENCES spatial_private.staged_scenes(staged_scene_id) ON DELETE CASCADE,
  bundle_id       text REFERENCES spatial_private.world_bundles(bundle_id) ON DELETE SET NULL,
  capture_kind    text NOT NULL,
  asset_id        text NOT NULL,
  capture_sha256  text NOT NULL,
  camera_pose     jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS spatial_private.domain_write_fences (
  project_id            text NOT NULL,
  owner_auth_id         uuid NOT NULL,
  boundary_id           text NOT NULL,
  active_implementation text NOT NULL CHECK (active_implementation IN ('v2_primary','candidate')),
  store_generation      integer NOT NULL DEFAULT 1,
  epoch                 bigint NOT NULL DEFAULT 1 CHECK (epoch >= 1),
  lifecycle_state       text NOT NULL DEFAULT 'active' CHECK (lifecycle_state IN ('active','quiescing','deleting','deleted')),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, boundary_id)
);

CREATE TABLE IF NOT EXISTS spatial_private.domain_command_receipts (
  owner_namespace       text NOT NULL,
  principal_id          text NOT NULL,
  project_id            text NOT NULL,
  owner_auth_id         uuid NOT NULL,
  request_id            text NOT NULL,
  request_digest_sha256 text NOT NULL,
  result_payload        jsonb NOT NULL,
  owner_epoch           bigint NOT NULL,
  committed_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_namespace, principal_id, project_id, request_id)
);

CREATE TABLE IF NOT EXISTS spatial_private.domain_outbox (
  event_id       uuid PRIMARY KEY,
  project_id     text NOT NULL,
  owner_auth_id  uuid NOT NULL,
  aggregate_id   text NOT NULL,
  aggregate_rev  bigint NOT NULL,
  owner_epoch    bigint NOT NULL,
  payload_digest text NOT NULL,
  payload        jsonb NOT NULL,
  delivered_at   timestamptz
);

CREATE TABLE IF NOT EXISTS spatial_private.domain_inbox (
  producer_domain text NOT NULL,
  event_id        uuid NOT NULL,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  payload_digest  text NOT NULL,
  status          text NOT NULL CHECK (status IN ('applied','quarantined_conflict')),
  applied_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (producer_domain, event_id)
);

CREATE OR REPLACE FUNCTION spatial_private.assert_domain_writer_epoch(
  p_project_id text, p_boundary_id text, p_caller_impl text, p_expected_epoch bigint
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_row spatial_private.domain_write_fences%ROWTYPE;
BEGIN
  SELECT * INTO v_row FROM spatial_private.domain_write_fences
  WHERE project_id = p_project_id AND boundary_id = p_boundary_id FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'fence_missing' USING ERRCODE = 'P0001'; END IF;
  IF v_row.lifecycle_state <> 'active' THEN RAISE EXCEPTION 'fence_lifecycle_blocked:%', v_row.lifecycle_state USING ERRCODE = 'P0001'; END IF;
  IF v_row.active_implementation <> p_caller_impl OR v_row.epoch <> p_expected_epoch THEN
    RAISE EXCEPTION 'stale_authority_epoch' USING ERRCODE = '40001';
  END IF;
END $$;

-- ============================================================================
-- SCHEMA 3: MEDIA_PRIVATE
-- ============================================================================
CREATE TABLE IF NOT EXISTS media_private.assets (
  asset_id         text PRIMARY KEY,
  project_id       text NOT NULL,
  owner_auth_id    uuid NOT NULL,
  asset_role       text NOT NULL CHECK (asset_role IN ('CleanOriginal','DeliveryDerivative','SourceUpload','WorldBundle','SpatialCapture','AudioMaster','FinalDelivery','ShadowArtifact')),
  bucket_id        text NOT NULL,
  object_path      text NOT NULL,
  sha256           text NOT NULL,
  mime_type        text NOT NULL,
  byte_size        bigint NOT NULL CHECK (byte_size >= 0),
  exif_normalized  boolean NOT NULL DEFAULT false,
  width            integer,
  height           integer,
  duration_seconds double precision,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.references (
  reference_id   text PRIMARY KEY,
  project_id     text NOT NULL,
  owner_auth_id  uuid NOT NULL,
  entity_id      text,
  reference_kind text NOT NULL,
  asset_id       text NOT NULL REFERENCES media_private.assets(asset_id) ON DELETE RESTRICT,
  exclusions     jsonb NOT NULL DEFAULT '[]'::jsonb,
  inclusions     jsonb NOT NULL DEFAULT '[]'::jsonb,
  metadata       jsonb NOT NULL DEFAULT '{}'::jsonb,
  revision       bigint NOT NULL DEFAULT 1,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.shot_packets (
  shot_packet_id             text PRIMARY KEY,
  project_id                 text NOT NULL,
  owner_auth_id              uuid NOT NULL,
  output_workspace_id        text NOT NULL,
  shot_id                    text NOT NULL,
  presentation_plan_revision bigint NOT NULL,
  method                     text NOT NULL CHECK (method IN ('storyboard_guided','previs_video_guided','reference_guided')),
  tp_span                    text[] NOT NULL,
  derived_duration_seconds   double precision NOT NULL CHECK (derived_duration_seconds > 0),
  timing_mode                text NOT NULL CHECK (timing_mode IN ('native_audio','audio_driven')),
  style_digest               text NOT NULL,
  ordered_slots              jsonb NOT NULL DEFAULT '[]'::jsonb,
  compiled_prompt_text       text NOT NULL,
  dependency_digest          text NOT NULL,
  created_at                 timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.comic_balloon_patches (
  patch_id          text PRIMARY KEY,
  project_id        text NOT NULL,
  owner_auth_id     uuid NOT NULL,
  page_asset_id     text NOT NULL REFERENCES media_private.assets(asset_id) ON DELETE CASCADE,
  panel_id          text NOT NULL,
  balloon_id        text NOT NULL,
  speaker_entity_id text,
  original_text     text NOT NULL DEFAULT '',
  corrected_text    text NOT NULL,
  svg_overlay_spec  jsonb NOT NULL DEFAULT '{}'::jsonb,
  font_family       text NOT NULL DEFAULT 'sans-serif',
  font_size_px      double precision NOT NULL DEFAULT 14 CHECK (font_size_px > 0),
  bounds            jsonb NOT NULL DEFAULT '{}'::jsonb,
  tail_target       jsonb NOT NULL DEFAULT '{}'::jsonb,
  layer_order       integer NOT NULL DEFAULT 1,
  revision          bigint NOT NULL DEFAULT 1,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.assembly_recipes (
  recipe_id              text PRIMARY KEY,
  project_id             text NOT NULL,
  owner_auth_id          uuid NOT NULL,
  output_workspace_id    text NOT NULL,
  medium                 text NOT NULL CHECK (medium IN ('film_cut','trailer','comic_book','storyboard','music_video')),
  recipe_kind            text NOT NULL CHECK (recipe_kind IN ('video_timeline','comic_flipbook','comic_pages','storyboard_deck','audio_mix')),
  audio_overlay_asset_id text REFERENCES media_private.assets(asset_id) ON DELETE SET NULL,
  recipe_payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
  revision               bigint NOT NULL DEFAULT 1,
  created_at             timestamptz NOT NULL DEFAULT now(),
  updated_at             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.jobs (
  job_id            text PRIMARY KEY,
  project_id        text NOT NULL,
  owner_auth_id     uuid NOT NULL,
  provider          text NOT NULL DEFAULT 'higgsfield',
  model_id          text NOT NULL,
  medium            text NOT NULL,
  shot_packet_id    text REFERENCES media_private.shot_packets(shot_packet_id) ON DELETE SET NULL,
  input_fingerprint text NOT NULL,
  status            text NOT NULL,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.job_attempts (
  attempt_id         uuid PRIMARY KEY,
  project_id         text NOT NULL,
  owner_auth_id      uuid NOT NULL,
  job_id             text NOT NULL REFERENCES media_private.jobs(job_id) ON DELETE CASCADE,
  lease_token        uuid,
  lease_expires_at   timestamptz,
  provider_job_id    text,
  needs_check_at     timestamptz,
  uncertainty_reason text,
  status             text NOT NULL,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.retry_episodes (
  episode_id    uuid PRIMARY KEY,
  project_id    text NOT NULL,
  owner_auth_id uuid NOT NULL,
  job_id        text NOT NULL REFERENCES media_private.jobs(job_id) ON DELETE CASCADE,
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0 AND attempt_count <= 2),
  max_retries   integer NOT NULL DEFAULT 2 CHECK (max_retries = 2),
  status        text NOT NULL,
  last_reason   text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.reviews (
  review_id         text PRIMARY KEY,
  project_id        text NOT NULL,
  owner_auth_id     uuid NOT NULL,
  target_type       text NOT NULL,
  target_id         text NOT NULL,
  input_fingerprint text NOT NULL,
  output_sha256     text NOT NULL,
  verdict           text NOT NULL CHECK (verdict IN ('pass','flag')),
  dimensions        jsonb NOT NULL CHECK (
    dimensions ?& ARRAY[
      'structure',
      'identity_state',
      'blocking',
      'acting',
      'style',
      'speech',
      'composition',
      'continuity',
      'technical_quality'
    ]
  ),
  notes             text NOT NULL DEFAULT '',
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.corrections (
  correction_id        text PRIMARY KEY,
  project_id           text NOT NULL,
  owner_auth_id        uuid NOT NULL,
  target               text NOT NULL,
  time_range           text NOT NULL,
  issue_type           text NOT NULL,
  subject              text NOT NULL,
  dedupe_key           text NOT NULL,
  blast_radius         text NOT NULL CHECK (blast_radius IN ('overlay_only','single_shot','scene_cascade','full_medium')),
  suggested_correction jsonb NOT NULL DEFAULT '{}'::jsonb,
  status               text NOT NULL DEFAULT 'open' CHECK (status IN ('open','applied','dismissed')),
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, target, time_range, issue_type, subject),
  UNIQUE (project_id, dedupe_key)
);

CREATE TABLE IF NOT EXISTS media_private.deliveries (
  delivery_id         text PRIMARY KEY,
  project_id          text NOT NULL,
  owner_auth_id       uuid NOT NULL,
  output_workspace_id text NOT NULL,
  medium              text NOT NULL,
  status              text NOT NULL CHECK (status IN ('complete','delivered_with_gaps')),
  asset_id            text NOT NULL REFERENCES media_private.assets(asset_id) ON DELETE RESTRICT,
  output_sha256       text NOT NULL,
  review_id           text REFERENCES media_private.reviews(review_id) ON DELETE SET NULL,
  created_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_private.domain_write_fences (
  project_id            text NOT NULL,
  owner_auth_id         uuid NOT NULL,
  boundary_id           text NOT NULL,
  active_implementation text NOT NULL CHECK (active_implementation IN ('v2_primary','candidate')),
  store_generation      integer NOT NULL DEFAULT 1,
  epoch                 bigint NOT NULL DEFAULT 1 CHECK (epoch >= 1),
  lifecycle_state       text NOT NULL DEFAULT 'active' CHECK (lifecycle_state IN ('active','quiescing','deleting','deleted')),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, boundary_id)
);

CREATE TABLE IF NOT EXISTS media_private.domain_effect_permits (
  permit_id       uuid PRIMARY KEY,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  boundary_id     text NOT NULL,
  job_id          text NOT NULL,
  attempt_id      uuid NOT NULL,
  owner_epoch     bigint NOT NULL,
  dispatcher_gen  bigint NOT NULL,
  request_id      text NOT NULL,
  status          text NOT NULL CHECK (status IN ('issued','dispatching','submitted','dispatch_uncertain','revoked_unsent')),
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION media_private.enforce_effect_permit_transition()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  END IF;
  IF OLD.status = 'issued' AND NEW.status IN ('dispatching', 'revoked_unsent') THEN
    RETURN NEW;
  ELSIF OLD.status = 'dispatching' AND NEW.status IN ('submitted', 'dispatch_uncertain', 'revoked_unsent') THEN
    RETURN NEW;
  ELSIF OLD.status = 'dispatch_uncertain' AND NEW.status = 'submitted' THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'invalid_effect_permit_transition:%->%', OLD.status, NEW.status USING ERRCODE = 'P0001';
END $$;

DROP TRIGGER IF EXISTS trg_enforce_effect_permit_transition ON media_private.domain_effect_permits;
CREATE TRIGGER trg_enforce_effect_permit_transition
  BEFORE UPDATE OF status ON media_private.domain_effect_permits
  FOR EACH ROW
  EXECUTE FUNCTION media_private.enforce_effect_permit_transition();

CREATE TABLE IF NOT EXISTS media_private.domain_command_receipts (
  owner_namespace       text NOT NULL,
  principal_id          text NOT NULL,
  project_id            text NOT NULL,
  owner_auth_id         uuid NOT NULL,
  request_id            text NOT NULL,
  request_digest_sha256 text NOT NULL,
  result_payload        jsonb NOT NULL,
  owner_epoch           bigint NOT NULL,
  committed_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_namespace, principal_id, project_id, request_id)
);

CREATE TABLE IF NOT EXISTS media_private.domain_outbox (
  event_id       uuid PRIMARY KEY,
  project_id     text NOT NULL,
  owner_auth_id  uuid NOT NULL,
  aggregate_id   text NOT NULL,
  aggregate_rev  bigint NOT NULL,
  owner_epoch    bigint NOT NULL,
  payload_digest text NOT NULL,
  payload        jsonb NOT NULL,
  delivered_at   timestamptz
);

CREATE TABLE IF NOT EXISTS media_private.domain_inbox (
  producer_domain text NOT NULL,
  event_id        uuid NOT NULL,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  payload_digest  text NOT NULL,
  status          text NOT NULL CHECK (status IN ('applied','quarantined_conflict')),
  applied_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (producer_domain, event_id)
);

CREATE OR REPLACE FUNCTION media_private.assert_domain_writer_epoch(
  p_project_id text, p_boundary_id text, p_caller_impl text, p_expected_epoch bigint
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_row media_private.domain_write_fences%ROWTYPE;
BEGIN
  SELECT * INTO v_row FROM media_private.domain_write_fences
  WHERE project_id = p_project_id AND boundary_id = p_boundary_id FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'fence_missing' USING ERRCODE = 'P0001'; END IF;
  IF v_row.lifecycle_state <> 'active' THEN RAISE EXCEPTION 'fence_lifecycle_blocked:%', v_row.lifecycle_state USING ERRCODE = 'P0001'; END IF;
  IF v_row.active_implementation <> p_caller_impl OR v_row.epoch <> p_expected_epoch THEN
    RAISE EXCEPTION 'stale_authority_epoch' USING ERRCODE = '40001';
  END IF;
END $$;

-- ============================================================================
-- SCHEMA 4: RUNTIME_PRIVATE
-- ============================================================================
CREATE TABLE IF NOT EXISTS runtime_private.policy_snapshots (
  snapshot_id                     text PRIMARY KEY,
  project_id                      text NOT NULL,
  owner_auth_id                   uuid NOT NULL,
  policy_revision                 bigint NOT NULL,
  policy_digest                   text NOT NULL,
  candidate_engine_enabled        boolean NOT NULL DEFAULT false,
  dark_launch                     boolean NOT NULL DEFAULT true,
  story_atom_two_step_enabled     boolean NOT NULL DEFAULT false,
  callmesh_engine_enabled         boolean NOT NULL DEFAULT false,
  agent_session_execution_enabled boolean NOT NULL DEFAULT false,
  candidate_preview_enabled       boolean NOT NULL DEFAULT false,
  shadow_replay_enabled           boolean NOT NULL DEFAULT false,
  candidate_emergency_stop        boolean NOT NULL DEFAULT true,
  execution_mode                  text NOT NULL CHECK (execution_mode IN ('offline','preview','shadow','authoritative')),
  created_at                      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.runs (
  run_id             text PRIMARY KEY,
  project_id         text NOT NULL,
  owner_auth_id      uuid NOT NULL,
  mode               text NOT NULL CHECK (mode IN ('offline','preview','shadow','authoritative')),
  status             text NOT NULL,
  policy_snapshot_id text NOT NULL REFERENCES runtime_private.policy_snapshots(snapshot_id) ON DELETE RESTRICT,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.steps (
  step_id       text PRIMARY KEY,
  run_id        text NOT NULL REFERENCES runtime_private.runs(run_id) ON DELETE CASCADE,
  project_id    text NOT NULL,
  owner_auth_id uuid NOT NULL,
  step_name     text NOT NULL,
  ordinal       integer NOT NULL,
  status        text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.attempts (
  attempt_id     text PRIMARY KEY,
  step_id        text NOT NULL REFERENCES runtime_private.steps(step_id) ON DELETE CASCADE,
  run_id         text NOT NULL REFERENCES runtime_private.runs(run_id) ON DELETE CASCADE,
  project_id     text NOT NULL,
  owner_auth_id  uuid NOT NULL,
  attempt_number integer NOT NULL,
  status         text NOT NULL,
  error_detail   text,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.agent_sessions (
  session_id      text PRIMARY KEY,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  run_id          text REFERENCES runtime_private.runs(run_id) ON DELETE SET NULL,
  agent_name      text NOT NULL,
  provider        text NOT NULL,
  host_generation bigint NOT NULL DEFAULT 1,
  status          text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.checkpoints (
  checkpoint_id text PRIMARY KEY,
  run_id        text NOT NULL REFERENCES runtime_private.runs(run_id) ON DELETE CASCADE,
  step_id       text REFERENCES runtime_private.steps(step_id) ON DELETE CASCADE,
  project_id    text NOT NULL,
  owner_auth_id uuid NOT NULL,
  payload       jsonb NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.handoffs (
  handoff_id    text PRIMARY KEY,
  project_id    text NOT NULL,
  owner_auth_id uuid NOT NULL,
  run_id        text REFERENCES runtime_private.runs(run_id) ON DELETE CASCADE,
  from_agent    text NOT NULL,
  to_agent      text NOT NULL,
  payload       jsonb NOT NULL,
  status        text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.hook_receipts (
  receipt_id    text PRIMARY KEY,
  project_id    text NOT NULL,
  owner_auth_id uuid NOT NULL,
  hook_name     text NOT NULL,
  event_key     text NOT NULL,
  payload       jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.desired_routes (
  project_id     text NOT NULL,
  owner_auth_id  uuid NOT NULL,
  boundary_id    text NOT NULL,
  desired_impl   text NOT NULL CHECK (desired_impl IN ('v2_primary','candidate')),
  route_revision bigint NOT NULL DEFAULT 1,
  updated_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, boundary_id)
);

CREATE TABLE IF NOT EXISTS runtime_private.observed_owner_epochs (
  project_id     text NOT NULL,
  owner_auth_id  uuid NOT NULL,
  boundary_id    text NOT NULL,
  observed_impl  text NOT NULL CHECK (observed_impl IN ('v2_primary','candidate')),
  observed_epoch bigint NOT NULL CHECK (observed_epoch >= 1),
  observed_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, boundary_id)
);

CREATE TABLE IF NOT EXISTS runtime_private.outbox_delivery_cursors (
  consumer_name     text NOT NULL,
  producer_domain   text NOT NULL,
  owner_auth_id     uuid NOT NULL,
  last_event_id     uuid,
  last_delivered_at timestamptz,
  updated_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (consumer_name, producer_domain)
);

CREATE TABLE IF NOT EXISTS runtime_private.handoff_traces (
  trace_id      text PRIMARY KEY,
  handoff_id    text NOT NULL REFERENCES runtime_private.handoffs(handoff_id) ON DELETE CASCADE,
  project_id    text NOT NULL,
  owner_auth_id uuid NOT NULL,
  event_type    text NOT NULL,
  detail        jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runtime_private.test_credit_guard (
  guard_id          text PRIMARY KEY,
  harness_name      text NOT NULL,
  project_id        text NOT NULL,
  owner_auth_id     uuid NOT NULL,
  max_test_credits  integer NOT NULL DEFAULT 300 CHECK (max_test_credits > 0 AND max_test_credits <= 300),
  used_test_credits integer NOT NULL DEFAULT 0 CHECK (used_test_credits >= 0 AND used_test_credits <= max_test_credits),
  scope             text NOT NULL DEFAULT 'qualification_harness_only' CHECK (scope = 'qualification_harness_only'),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

-- ============================================================================
-- SCHEMA 5: STUDIO_PRIVATE (100% BYO Encrypted Vault & UI Presentation State)
-- ============================================================================
CREATE TABLE IF NOT EXISTS studio_private.conversations (
  conversation_id text PRIMARY KEY,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  title           text NOT NULL DEFAULT '',
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS studio_private.conversation_messages (
  message_id      text PRIMARY KEY,
  conversation_id text NOT NULL REFERENCES studio_private.conversations(conversation_id) ON DELETE CASCADE,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  role            text NOT NULL CHECK (role IN ('user','assistant','system','tool')),
  content         text NOT NULL,
  metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS studio_private.user_preferences (
  owner_auth_id       uuid PRIMARY KEY,
  preferred_payer_ref text,
  ui_preferences      jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS studio_private.user_connections (
  connection_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_auth_id    uuid NOT NULL,
  provider         text NOT NULL CHECK (provider IN ('higgsfield_api_key','higgsfield_connector','anthropic_api_key','openai_api_key','cli_subscription')),
  auth_mode        text NOT NULL CHECK (auth_mode IN ('api_key','oauth_connector','cli_subscription')),
  ciphertext_b64   text,
  iv_b64           text,
  auth_tag_b64     text,
  key_version      integer NOT NULL DEFAULT 1 CHECK (key_version >= 1),
  key_hint_last4   text CHECK (key_hint_last4 IS NULL OR length(key_hint_last4) <= 4),
  cli_command_ref  text,
  status           text NOT NULL DEFAULT 'connected' CHECK (status IN ('connected','disconnected','invalid','revoked')),
  last_verified_at timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_auth_id, provider)
);

CREATE TABLE IF NOT EXISTS studio_private.project_locations (
  location_id   text PRIMARY KEY,
  project_id    text NOT NULL,
  owner_auth_id uuid NOT NULL,
  surface       text NOT NULL,
  route_state   jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_auth_id, project_id, surface)
);

CREATE TABLE IF NOT EXISTS studio_private.intake_attachments (
  attachment_id text PRIMARY KEY,
  project_id    text NOT NULL,
  owner_auth_id uuid NOT NULL,
  filename      text NOT NULL,
  mime_type     text NOT NULL,
  bucket_id     text NOT NULL,
  object_path   text NOT NULL,
  sha256        text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS studio_private.domain_write_fences (
  project_id            text NOT NULL,
  owner_auth_id         uuid NOT NULL,
  boundary_id           text NOT NULL,
  active_implementation text NOT NULL CHECK (active_implementation IN ('v2_primary','candidate')),
  store_generation      integer NOT NULL DEFAULT 1,
  epoch                 bigint NOT NULL DEFAULT 1 CHECK (epoch >= 1),
  lifecycle_state       text NOT NULL DEFAULT 'active' CHECK (lifecycle_state IN ('active','quiescing','deleting','deleted')),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, boundary_id)
);

CREATE TABLE IF NOT EXISTS studio_private.domain_command_receipts (
  owner_namespace       text NOT NULL,
  principal_id          text NOT NULL,
  project_id            text NOT NULL,
  owner_auth_id         uuid NOT NULL,
  request_id            text NOT NULL,
  request_digest_sha256 text NOT NULL,
  result_payload        jsonb NOT NULL,
  owner_epoch           bigint NOT NULL,
  committed_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_namespace, principal_id, project_id, request_id)
);

CREATE TABLE IF NOT EXISTS studio_private.domain_outbox (
  event_id       uuid PRIMARY KEY,
  project_id     text NOT NULL,
  owner_auth_id  uuid NOT NULL,
  aggregate_id   text NOT NULL,
  aggregate_rev  bigint NOT NULL,
  owner_epoch    bigint NOT NULL,
  payload_digest text NOT NULL,
  payload        jsonb NOT NULL,
  delivered_at   timestamptz
);

CREATE TABLE IF NOT EXISTS studio_private.domain_inbox (
  producer_domain text NOT NULL,
  event_id        uuid NOT NULL,
  project_id      text NOT NULL,
  owner_auth_id   uuid NOT NULL,
  payload_digest  text NOT NULL,
  status          text NOT NULL CHECK (status IN ('applied','quarantined_conflict')),
  applied_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (producer_domain, event_id)
);

CREATE OR REPLACE FUNCTION studio_private.assert_domain_writer_epoch(
  p_project_id text, p_boundary_id text, p_caller_impl text, p_expected_epoch bigint
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_row studio_private.domain_write_fences%ROWTYPE;
BEGIN
  SELECT * INTO v_row FROM studio_private.domain_write_fences
  WHERE project_id = p_project_id AND boundary_id = p_boundary_id FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'fence_missing' USING ERRCODE = 'P0001'; END IF;
  IF v_row.lifecycle_state <> 'active' THEN RAISE EXCEPTION 'fence_lifecycle_blocked:%', v_row.lifecycle_state USING ERRCODE = 'P0001'; END IF;
  IF v_row.active_implementation <> p_caller_impl OR v_row.epoch <> p_expected_epoch THEN
    RAISE EXCEPTION 'stale_authority_epoch' USING ERRCODE = '40001';
  END IF;
END $$;

-- ============================================================================
-- 4. GRANTS & STRICT ROW-LEVEL SECURITY (RLS) ACROSS ALL 5 PRIVATE SCHEMAS
-- ============================================================================
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA story_private   TO role_story_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA spatial_private TO role_spatial_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA media_private   TO role_media_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA runtime_private TO role_runtime_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA studio_private  TO role_studio_app;

GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA story_private   TO role_story_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA spatial_private TO role_spatial_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA media_private   TO role_media_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA studio_private  TO role_studio_app;

-- Enable RLS & attach fail-closed JWT sub owner policies uniformly across all tables
DO $$
DECLARE
  rec record;
  jwt_sub_expr text := $expr$NULLIF(NULLIF(current_setting('request.jwt.claims', true), '')::jsonb->>'sub', '')::uuid$expr$;
  pol_cond text;
BEGIN
  FOR rec IN
    SELECT
      t.table_schema,
      t.table_name,
      EXISTS (
        SELECT 1 FROM information_schema.columns c
        WHERE c.table_schema = t.table_schema
          AND c.table_name = t.table_name
          AND c.column_name = 'owner_auth_id'
      ) AS has_owner_col
    FROM information_schema.tables t
    WHERE t.table_schema IN ('story_private','spatial_private','media_private','runtime_private','studio_private')
      AND t.table_type = 'BASE TABLE'
    ORDER BY t.table_schema, t.table_name
  LOOP
    EXECUTE format('ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY', rec.table_schema, rec.table_name);
    EXECUTE format('DROP POLICY IF EXISTS tenant_owner_isolation ON %I.%I', rec.table_schema, rec.table_name);

    IF rec.has_owner_col THEN
      pol_cond := format('owner_auth_id = %s', jwt_sub_expr);
    ELSIF rec.table_schema = 'story_private' THEN
      pol_cond := format(
        'EXISTS (SELECT 1 FROM story_private.projects p WHERE p.project_id = %I.project_id AND p.owner_auth_id = %s)',
        rec.table_name,
        jwt_sub_expr
      );
    ELSE
      RAISE EXCEPTION 'Missing owner_auth_id column on %.%', rec.table_schema, rec.table_name;
    END IF;

    EXECUTE format(
      'CREATE POLICY tenant_owner_isolation ON %I.%I FOR ALL USING (%s) WITH CHECK (%s)',
      rec.table_schema,
      rec.table_name,
      pol_cond,
      pol_cond
    );
  END LOOP;
END $$;
