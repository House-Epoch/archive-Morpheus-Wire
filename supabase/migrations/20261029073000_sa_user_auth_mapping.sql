-- Keep the canonical Supabase auth user separate from legacy display-name and OAuth-subject aliases.
-- No existing rows are backfilled or reassigned by this migration.
alter table public.sa_users add column if not exists auth_user_id uuid;

create unique index if not exists sa_users_auth_user_id_uidx
  on public.sa_users (auth_user_id)
  where auth_user_id is not null;
