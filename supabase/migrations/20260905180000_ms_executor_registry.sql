-- Capability/tariff/canary evidence is installed by an operator, never by an
-- owner budget approval or an LLM decision. The record remains cloud authority.
create table if not exists public.morpheuswire_director_executor_configs (
    revision text primary key,
    config jsonb not null check (config->>'format' = 'ms.executor_config/v1' and config->>'revision' = revision),
    sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
    active boolean not null default false,
    created_at timestamptz not null default now()
);
alter table public.morpheuswire_director_executor_configs enable row level security;
revoke all on public.morpheuswire_director_executor_configs from public, anon, authenticated;
grant select, insert, update on public.morpheuswire_director_executor_configs to service_role;
create policy mw_executor_config_service on public.morpheuswire_director_executor_configs
    for all to service_role using (true) with check (true);
