-- SA-2: the ONE shared token (DEPLOYMENT v0.2). Story Atom owns users and issues the token web-home hands to both
-- connectors (and the Claude fallback API key). Only a sha256 of each secret is stored. Repeatable.
-- NOT APPLIED TO ANY LIVE DATABASE by this build.
create table if not exists sa_tokens (
  id          text primary key check (id ~ '^token_[0-9a-f]{32}$'),
  kind        text not null check (kind in ('access', 'refresh', 'api_key')),
  user_id     text not null references sa_users(id) on delete cascade,     -- user_<name>, authoritative for both services
  client_id   text not null check (sa_is_id(client_id)),                  -- web_home, api_key, ...
  scopes      text[] not null default '{}',
  token_hash  text not null unique check (token_hash ~ '^[0-9a-f]{64}$'),
  name        text,                                                        -- API key label
  parent_id   text references sa_tokens(id) on delete cascade,            -- refresh token -> its access token
  expires_at  timestamptz,                                                 -- null = API key (until revoked)
  revoked_at  timestamptz,
  created_at  timestamptz not null default now()
);
create index if not exists sa_tokens_user_idx on sa_tokens(user_id, kind) where revoked_at is null;
alter table sa_tokens enable row level security;
