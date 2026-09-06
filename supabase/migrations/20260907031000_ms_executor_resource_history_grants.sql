-- Hosted default privileges include service-role write access on new tables.
-- Keep this history append-only even when those defaults grant ALL.
begin;

revoke all on public.morpheuswire_executor_resource_amendments from service_role;
grant select,insert on public.morpheuswire_executor_resource_amendments to service_role;

commit;
