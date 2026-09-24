-- The service-role RPC wrapper invokes this SECURITY INVOKER core. The
-- automatic-policy migration revoked its EXECUTE grant from service_role,
-- which makes every newly authorized film run fail with SQLSTATE 42501.
-- Keep browser roles excluded and restore only the server's call chain.
begin;

revoke all on function public.morpheuswire_create_production_run_automatic_core(
  uuid,text,uuid,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_create_production_run_automatic_core(
  uuid,text,uuid,jsonb,jsonb,jsonb) to service_role;

commit;
