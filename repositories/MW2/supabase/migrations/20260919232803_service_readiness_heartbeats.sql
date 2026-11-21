begin;
create table mw2_private.service_heartbeats (
 service_id uuid primary key,service_kind text not null check(service_kind in('api','worker','render-worker')),
 status text not null check(status in('ready','degraded','draining')),capabilities text[] not null,
 dependency_checks jsonb not null,schema_hash text not null,release text not null,
 started_at timestamptz not null default now(),seen_at timestamptz not null default now()
);
alter table mw2_private.service_heartbeats enable row level security;
revoke all on mw2_private.service_heartbeats from public,anon,authenticated;
create index service_heartbeat_freshness on mw2_private.service_heartbeats(service_kind,seen_at desc);
commit;
