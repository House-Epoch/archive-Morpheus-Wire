-- Fix RLS stack-depth recursion caused by is_screenwire_team_member
-- and is_screenwire_team_admin being security invoker while querying
-- tables whose own RLS policies invoke them.
--
-- PostgreSQL error 54001 (stack depth limit exceeded) was observed when
-- authenticated users called resolve_screenwire_team_quota via PostgREST.
-- Making the helpers security definer breaks the recursion because queries
-- inside a security-definer function called from an RLS policy bypass RLS.

-- Team membership helper

create or replace function public.is_screenwire_team_member(target_team_id uuid, target_user_id uuid)
returns boolean
language sql
stable
security definer
as $$
    select exists (
        select 1 from public.screenwire_team_members
        where team_id = target_team_id and user_id = target_user_id
    )
    or exists (
        select 1 from public.screenwire_teams
        where id = target_team_id and owner_user_id = target_user_id
    );
$$;

-- Team admin helper

create or replace function public.is_screenwire_team_admin(target_team_id uuid, target_user_id uuid)
returns boolean
language sql
stable
security definer
as $$
    select exists (
        select 1 from public.screenwire_team_members
        where team_id = target_team_id
          and user_id = target_user_id
          and role in ('owner', 'admin')
    )
    or exists (
        select 1 from public.screenwire_teams
        where id = target_team_id and owner_user_id = target_user_id
    );
$$;
