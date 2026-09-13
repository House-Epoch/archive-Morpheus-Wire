-- Backend RPCs use the service client. Their caller-supplied owner/lease fields
-- are not authentication for public PostgREST clients. Hosted default privileges
-- granted anon/authenticated EXECUTE explicitly; revoking PUBLIC alone was not
-- sufficient. Preserve function bodies, definer ownership and billing history.
revoke all on function public.economy_reserve_media_item(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb) from public, anon, authenticated;
revoke all on function public.economy_settle_media_item(uuid,uuid,numeric,numeric,text,text,jsonb) from public, anon, authenticated;
revoke all on function public.economy_release_media_item(uuid,uuid,text,jsonb) from public, anon, authenticated;
revoke all on function public.economy_settle_postpaid_meter(uuid,numeric,numeric,boolean,text,jsonb) from public, anon, authenticated;
revoke all on function public.morpheuswire_prune_telemetry() from public, anon, authenticated;
revoke all on function public.morpheuswire_publish_staff_outbox_event(uuid) from public, anon, authenticated;

grant execute on function public.economy_reserve_media_item(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb) to service_role;
grant execute on function public.economy_settle_media_item(uuid,uuid,numeric,numeric,text,text,jsonb) to service_role;
grant execute on function public.economy_release_media_item(uuid,uuid,text,jsonb) to service_role;
grant execute on function public.economy_settle_postpaid_meter(uuid,numeric,numeric,boolean,text,jsonb) to service_role;
grant execute on function public.morpheuswire_prune_telemetry() to service_role;
grant execute on function public.morpheuswire_publish_staff_outbox_event(uuid) to service_role;

-- Retain the phase-renumber audit for supported historical recovery. No public
-- policies: this is maintenance evidence, not a browser-facing project table.
alter table public.screenwire_pipeline_phase_renumber_backup enable row level security;
revoke all on table public.screenwire_pipeline_phase_renumber_backup from public, anon, authenticated;
grant select on table public.screenwire_pipeline_phase_renumber_backup to service_role;

-- Forward repair only. Application rollback must not restore client grants.
