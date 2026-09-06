-- Explicit service-only access to the append-only amendment journal.
-- Authenticated/browser roles retain no grants and no policy.
create policy ms_clip_replan_service_read on public.morpheuswire_production_clip_replans
  for select to service_role using (true);
create policy ms_clip_replan_service_append on public.morpheuswire_production_clip_replans
  for insert to service_role with check (true);
