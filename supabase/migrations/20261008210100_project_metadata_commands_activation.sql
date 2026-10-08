-- PROPOSAL: stage 2 of the project metadata command cutover.
-- First deploy stage 1, then all revised compatibility/website writers and
-- clients. They must preserve existing names on creation retry and use command
-- ID + observed metadata_revision for a rename. Enable MCP writes only after
-- this activation and the deployed endpoint smoke checks succeed.
--
-- Both guards become visible at the same commit. The RPC remains fail-closed if
-- either guard is absent/disabled/incorrectly bound; it must never fall back to
-- direct PATCH. An old browser name-only PATCH is rejected by the new endpoint.

begin;

create trigger project_metadata_guard
  before insert or update on public.user_projects
  for each row execute function public.morpheuswire_guard_project_metadata();

create trigger project_metadata_mirror_guard
  before insert or update on public.morpheuswire_projects
  for each row execute function public.morpheuswire_guard_project_metadata_mirror();

commit;
