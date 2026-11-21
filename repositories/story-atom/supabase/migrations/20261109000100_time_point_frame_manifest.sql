-- WP2 (spec 2026-11-09): a stored frame manifest per time point (source agent or spatial) that replaces the staging-derived one.
-- Not applied by the change that added it; the owner applies it with the other migrations.
alter table public.sa_time_points add column if not exists frame_manifest jsonb;
