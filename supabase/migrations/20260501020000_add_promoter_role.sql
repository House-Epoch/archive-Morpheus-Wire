-- Add 'promoter' to the app_role enum so internal-staff Admin Console
-- access can be granted to operators who aren't full admins but still
-- need to see usage / costs / requests for community + outreach work.
--
-- Per the architectural clarification on 2026-05-01:
--   - The Morpheus Wire Dev Team is the SOLE owning team / internal org.
--   - All studio + Admin Console features are role-gated.
--   - Internal staff roles: super_admin, admin, promoter.
--   - External user roles: premium, basic, member, beta_user, trial,
--     locked — these get news + updates + build visibility only,
--     NEVER Admin Console access.
--
-- This migration is the SCHEMA side of that policy. The runtime gate
-- in admin_console/api.py:_fetch_viewer reads from this enum via the
-- access_grants table.
--
-- Non-destructive: ADD VALUE IF NOT EXISTS is a no-op when re-applied,
-- and Postgres enums never lose existing values via ADD VALUE.

ALTER TYPE public.app_role ADD VALUE IF NOT EXISTS 'promoter';

-- The role's default permissions are seeded into the application-level
-- ROLE_PERMISSIONS map in web_gateway.py rather than the database
-- (where access_grants.permissions is a free-form text array). The
-- runtime resolves effective permissions by union of role-default +
-- per-grant overrides, so seeding the default in code is sufficient.
