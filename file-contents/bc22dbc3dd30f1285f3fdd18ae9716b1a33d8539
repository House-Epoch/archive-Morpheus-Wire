-- STORY HOUSE OBSERVERS - docs/samo/08 section 11 + 12 HOST CONTRACT v0.2 section 11.
-- One row per call: time, host + tier, user / project id, tool, args size, latency, ok / error code,
-- widget opened, display mode asked vs granted, OAuth step. PRIVACY: never prompts, source text, images or tokens.
-- 30-day retention via sh_prune_observations(). Repeatable. NOT APPLIED TO ANY LIVE DATABASE by this build.

create table if not exists sh_observations (
  id                    bigint generated always as identity primary key,
  at                    timestamptz not null default now(),
  host                  text,                                   -- chatgpt | claude | gemini | grok | kimi | cli
  tier                  smallint check (tier between 1 and 3),
  user_id               text,                                   -- Story Atom user id (no FK: observing must never fail)
  project_id            text,                                   -- Story Atom project id
  service               text,                                   -- story_atom | morpheus_wire | web_home
  tool                  text,
  args_size             integer check (args_size >= 0),         -- bytes only, never the args
  latency_ms            integer check (latency_ms >= 0),
  ok                    boolean not null,
  error_code            text,
  widget_opened         text,
  display_mode_asked    text,
  display_mode_granted  text,
  oauth_step            text,
  canary                boolean not null default false
);
create index if not exists sh_observations_at_idx on sh_observations(at desc);
create index if not exists sh_observations_tool_idx on sh_observations(tool, at desc);

create or replace function sh_prune_observations() returns integer
language sql as $$
  with gone as (delete from sh_observations where at < now() - interval '30 days' returning 1)
  select count(*)::integer from gone
$$;

alter table sh_observations enable row level security;
