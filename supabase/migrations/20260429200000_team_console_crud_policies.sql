-- Admin Console CRUD: RLS write policies + seed fix.
--
-- The admin_console/api.py endpoints for Members, Requests, Projects, and
-- Trials perform writes via the service-role key (bypasses RLS). This
-- migration adds the corresponding service-role write policies so PostgREST
-- doesn't reject the requests even when RLS is enabled, and adds admin-level
-- policies for potential direct auth-based access in the future.
--
-- Also fixes the screenwire_pipeline_reports RLS policy which referenced
-- two non-existent tables (screenwire_project_team_links, screenwire_team_memberships).
--
-- Finally updates the earljarred@gmail.com seed from 'basic' to 'admin'.

-- =========================================================================
-- 1. access_grants — service-role + admin write policies
-- =========================================================================

-- Service-role full access (used by admin_console_api writes).
drop policy if exists "service role manages access grants" on public.access_grants;
create policy "service role manages access grants"
  on public.access_grants
  for all
  to service_role
  using (true)
  with check (true);

-- Admins can insert new grants via RLS-authenticated path.
drop policy if exists "admins can insert access grants" on public.access_grants;
create policy "admins can insert access grants"
  on public.access_grants
  for insert
  to authenticated
  with check (public.current_app_role() in ('super_admin', 'admin'));

-- Admins can update existing grants (role changes, revocations, permission edits).
drop policy if exists "admins can update access grants" on public.access_grants;
create policy "admins can update access grants"
  on public.access_grants
  for update
  to authenticated
  using (public.current_app_role() in ('super_admin', 'admin'))
  with check (public.current_app_role() in ('super_admin', 'admin'));

-- =========================================================================
-- 2. contact_requests — service-role + admin update policy
-- =========================================================================

-- Service-role full access (used by admin_console_api resolve endpoint).
drop policy if exists "service role manages contact requests" on public.contact_requests;
create policy "service role manages contact requests"
  on public.contact_requests
  for all
  to service_role
  using (true)
  with check (true);

-- Admins can update status (approve/review/decline).
drop policy if exists "admins can update contact requests" on public.contact_requests;
create policy "admins can update contact requests"
  on public.contact_requests
  for update
  to authenticated
  using (public.current_app_role() in ('super_admin', 'admin'))
  with check (public.current_app_role() in ('super_admin', 'admin'));

-- =========================================================================
-- 3. beta_signups — service-role + admin update policy
-- =========================================================================

-- Service-role full access (used by admin_console_api resolve endpoint).
drop policy if exists "service role manages beta signups" on public.beta_signups;
create policy "service role manages beta signups"
  on public.beta_signups
  for all
  to service_role
  using (true)
  with check (true);

-- Admins can update status (approve/review/decline).
drop policy if exists "admins can update beta signups" on public.beta_signups;
create policy "admins can update beta signups"
  on public.beta_signups
  for update
  to authenticated
  using (public.current_app_role() in ('super_admin', 'admin'))
  with check (public.current_app_role() in ('super_admin', 'admin'));

-- =========================================================================
-- 4. projects — service-role + admin update policy
-- =========================================================================

-- Service-role full access (used by admin_console_api project edit endpoint).
drop policy if exists "service role manages projects" on public.projects;
create policy "service role manages projects"
  on public.projects
  for all
  to service_role
  using (true)
  with check (true);

-- Admins can update project metadata (title, tagline, summary, rank, status).
drop policy if exists "admins can update projects" on public.projects;
create policy "admins can update projects"
  on public.projects
  for update
  to authenticated
  using (public.current_app_role() in ('super_admin', 'admin'))
  with check (public.current_app_role() in ('super_admin', 'admin'));

-- =========================================================================
-- 5. Fix screenwire_pipeline_reports RLS policy
--    The original policy referenced non-existent tables:
--      screenwire_project_team_links  → use screenwire_projects.team_id
--      screenwire_team_memberships    → use screenwire_team_members
-- =========================================================================

drop policy if exists "Team members can view pipeline reports" on public.screenwire_pipeline_reports;
create policy "Team members can view pipeline reports"
  on public.screenwire_pipeline_reports
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.screenwire_projects sp
      join public.screenwire_team_members tm
        on sp.team_id = tm.team_id
      where sp.id = screenwire_pipeline_reports.project_id
        and tm.user_id = auth.uid()
    )
    or exists (
      select 1
      from public.screenwire_projects sp
      where sp.id = screenwire_pipeline_reports.project_id
        and sp.owner_user_id = auth.uid()
    )
  );

-- =========================================================================
-- 6. Update earljarred@gmail.com seed: basic → admin with admin permissions
-- =========================================================================

-- Delete the old basic-role grant so we can insert the admin one cleanly.
-- The unique index is on (email, role), so changing role requires a new row.
delete from public.access_grants
  where email = 'earljarred@gmail.com'
    and role = 'basic';

insert into public.access_grants (
  email,
  role,
  permissions,
  expires_at,
  granted_by_email,
  note,
  revoked_at
)
values (
  'earljarred@gmail.com',
  'admin',
  array[
    'view_directory',
    'view_beta_news',
    'manage_members',
    'front_house',
    'manage_projects',
    'review_requests',
    'advertising_trials'
  ],
  null,
  'system@morpheuswire.local',
  'direct grant via admin',
  null
)
on conflict (email, role) do update
set
  permissions = excluded.permissions,
  expires_at = excluded.expires_at,
  granted_by_email = excluded.granted_by_email,
  note = excluded.note,
  revoked_at = null,
  updated_at = timezone('utc', now());
