-- Replace the anonymous token-usage tier CHECK constraint with a named
-- constraint so future tier additions can be migrated predictably.

do $$
declare
    constraint_name text;
begin
    for constraint_name in
        select c.conname
        from pg_constraint c
        join pg_class t on t.oid = c.conrelid
        join pg_namespace n on n.oid = t.relnamespace
        where n.nspname = 'public'
          and t.relname = 'screenwire_token_usage'
          and c.contype = 'c'
          and pg_get_constraintdef(c.oid) ilike '%tier%'
          and c.conname <> 'screenwire_token_usage_tier_check'
    loop
        execute format('alter table public.screenwire_token_usage drop constraint %I', constraint_name);
    end loop;
end $$;

alter table public.screenwire_token_usage
    drop constraint if exists screenwire_token_usage_tier_check;

alter table public.screenwire_token_usage
    add constraint screenwire_token_usage_tier_check
    check (tier in ('conversate', 'execute'));
