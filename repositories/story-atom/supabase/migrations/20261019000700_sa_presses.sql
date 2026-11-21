-- SA-3: the shared press contract. A paid action (APPROVE, frame regenerate, REBASE choice) is approved only by a
-- person's widget press. On that press Story Atom mints one press token, bound to who / where / what / exactly which
-- payload; Morpheus Wire verifies it once through /internal/verify_press (which sets used_at). Repeatable.
-- NOT APPLIED TO ANY LIVE DATABASE by this build.
create table if not exists sa_presses (
  id            text primary key check (id ~ '^press_[0-9a-f]{32}$'),
  user_id       text not null references sa_users(id) on delete cascade,
  project_id    text not null references sa_projects(id) on delete cascade,
  workspace_id  text not null check (sa_is_id(workspace_id)),
  action        text not null check (action in ('approve', 'frame_regenerate', 'rebase')),
  payload_hash  text not null check (payload_hash ~ '^[0-9a-f]{64}$'),   -- sha256 of the canonical forwarded body
  expires_at    timestamptz not null,                                     -- minted + 10 minutes
  used_at       timestamptz,                                              -- single use: set by verify_press
  created_at    timestamptz not null default now()
);
create index if not exists sa_presses_project_idx on sa_presses(project_id, created_at);
alter table sa_presses enable row level security;

-- what a model tool RECORDED for a widget (suggested REBASE answers, frame decisions); never a press, never paid
alter table sa_workspaces add column if not exists press_drafts jsonb not null default '{}'::jsonb;
