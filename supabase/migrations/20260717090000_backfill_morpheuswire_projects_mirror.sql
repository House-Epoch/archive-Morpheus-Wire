-- Backfill morpheuswire_projects for studio projects that only landed in
-- user_projects. The admin-mirror path historically skipped solo users
-- (no team membership), which left graph-snapshot / pipeline-job /
-- asset rows failing with FK 409 (23503) against morpheuswire_projects.
--
-- Safe to re-run: inserts only missing ids; never overwrites existing
-- admin-mirror rows (which may already carry team_id / continuity fields).

insert into public.morpheuswire_projects (
  id,
  slug,
  name,
  manifest_project_id,
  owner_user_id,
  status,
  storage_prefix,
  metadata,
  ulid
)
select
  up.id,
  up.id as slug,
  coalesce(nullif(btrim(up.name), ''), up.id) as name,
  up.id as manifest_project_id,
  up.owner_user_id,
  coalesce(nullif(btrim(up.status), ''), 'draft') as status,
  coalesce(
    nullif(btrim(up.storage_prefix), ''),
    up.owner_user_id::text || '/' || up.id
  ) as storage_prefix,
  '{}'::jsonb as metadata,
  up.ulid
from public.user_projects up
where not exists (
  select 1
  from public.morpheuswire_projects mp
  where mp.id = up.id
)
on conflict (id) do nothing;

-- Best-effort team stamp for freshly backfilled (or previously solo) rows
-- that still lack team_id. Prefer the owner's first team membership.
update public.morpheuswire_projects mp
set team_id = membership.team_id
from (
  select distinct on (tm.user_id)
    tm.user_id,
    tm.team_id
  from public.morpheuswire_team_members tm
  where tm.team_id is not null
  order by tm.user_id, tm.created_at nulls last, tm.team_id
) as membership
where mp.owner_user_id = membership.user_id
  and mp.team_id is null;
