-- Keep the canonical Supabase auth user separate from legacy display-name and OAuth-subject aliases.
-- No existing rows are backfilled or reassigned by this migration.
alter table public.sa_users add column if not exists auth_user_id uuid;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.sa_users'::regclass
      and conname = 'sa_users_auth_user_id_fkey'
  ) then
    alter table public.sa_users
      add constraint sa_users_auth_user_id_fkey
      foreign key (auth_user_id) references auth.users(id) on delete set null;
  end if;

  if not exists (
    select 1
    from pg_index i
    join pg_attribute a on a.attrelid = i.indrelid
    where i.indrelid = 'public.sa_users'::regclass
      and i.indisunique
      and i.indnkeyatts = 1
      and a.attname = 'auth_user_id'
      and i.indkey[0] = a.attnum
  ) then
    create unique index sa_users_auth_user_id_uidx
      on public.sa_users (auth_user_id);
  end if;
end
$$;
