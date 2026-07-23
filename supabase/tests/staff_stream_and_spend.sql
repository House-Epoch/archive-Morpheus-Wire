begin;
create extension if not exists pgtap with schema extensions;
select plan(10);

select has_table(
  'public',
  'morpheuswire_media_spend_authorizations',
  'media spend authorizations are persisted'
);
select ok(
  (select relrowsecurity from pg_class where oid = 'public.morpheuswire_media_spend_authorizations'::regclass),
  'media spend authorizations have RLS enabled'
);
select ok(
  not has_table_privilege('authenticated', 'public.morpheuswire_media_spend_authorizations', 'select'),
  'authenticated browsers cannot read spend authorization audit rows directly'
);
select has_function(
  'public',
  'morpheuswire_publish_staff_outbox_event',
  array['uuid'],
  'staff outbox publisher RPC exists'
);
select has_trigger(
  'public',
  'morpheuswire_pipeline_jobs',
  'mw_broadcast_pipeline_job_invalidation',
  'pipeline job invalidation trigger exists'
);
select has_trigger(
  'public',
  'morpheuswire_pipeline_events',
  'mw_broadcast_pipeline_event_invalidation',
  'pipeline event invalidation trigger exists'
);
select ok(
  exists (
    select 1 from pg_policies
    where schemaname = 'realtime'
      and tablename = 'messages'
      and policyname = 'mw_staff_pipeline_broadcast_read'
      and roles = array['authenticated']::name[]
  ),
  'private broadcast has an authenticated staff read policy'
);
select ok(
  pg_get_functiondef('public.broadcast_mw_pipeline_job_invalidation()'::regprocedure)
    like '%staff:pipeline%',
  'job invalidations target the staff pipeline topic'
);
select ok(
  pg_get_functiondef('public.broadcast_mw_pipeline_event_invalidation()'::regprocedure)
    not like '%to_jsonb(new)%',
  'event invalidations do not broadcast raw rows'
);
select ok(
  not has_function_privilege(
    'authenticated',
    'public.morpheuswire_publish_staff_outbox_event(uuid)',
    'execute'
  ),
  'browser sessions cannot invoke the outbox publisher'
);

select * from finish();
rollback;
