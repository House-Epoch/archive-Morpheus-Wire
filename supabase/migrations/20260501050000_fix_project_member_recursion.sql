-- Convert is_screenwire_project_member to SECURITY DEFINER so the
-- screenwire_projects RLS policy that calls it stops blowing the
-- Postgres stack.
--
-- Symptom (still observed after dropping my own policies in
-- 20260501040000): every Admin Console hit to screenwire_projects
-- returns 500 with code 54001 'stack depth limit exceeded' from
-- max_stack_depth=2048kB, even though only the original
-- 20260415180000 policy "screenwire project members can read
-- projects" remains on the table.
--
-- Root cause: the original 20260415180000_screenwire_persistence
-- migration defined is_screenwire_project_member as
--   language sql stable
-- WITHOUT security definer. The RLS policy on screenwire_projects
-- USING ( public.is_screenwire_project_member(id, auth.uid()) )
-- invokes the function, the function body queries
--   ... or exists (
--     select 1 from public.screenwire_projects
--     where project.id = target_project_id ...
--   )
-- and that inner SELECT runs under the caller's RLS context — which
-- re-evaluates the same policy → re-calls the helper → re-runs the
-- inner SELECT → ... PostgreSQL recurses through this loop until
-- max_stack_depth aborts the query.
--
-- The 20260429230000_fix_rls_stack_depth.sql migration applied the
-- same SECURITY DEFINER trick to is_screenwire_team_member and
-- is_screenwire_team_admin, which broke the team-side recursion.
-- It missed is_screenwire_project_member — this commit closes that
-- gap by redefining it with security definer so the inner SELECT
-- runs as the function owner (postgres) bypassing RLS.
--
-- Pure fix; no schema change, no data move. Restating the function
-- body verbatim from the original migration so call sites are 100%
-- compatible.

create or replace function public.is_screenwire_project_member(
    target_project_id text,
    target_user_id uuid
)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
    select 1
    from public.screenwire_project_memberships membership
    where membership.project_id = target_project_id
      and membership.user_id = target_user_id
  )
  or exists (
    select 1
    from public.screenwire_projects project
    where project.id = target_project_id
      and project.owner_user_id = target_user_id
  );
$$;

-- Verification (run manually):
--   SELECT prosecdef FROM pg_proc
--   WHERE proname = 'is_screenwire_project_member';
-- Expected: t (true) — function is now security definer.
