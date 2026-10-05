-- Migration 20261005150000_fix_guard_reviewed_asset_pointer_scaffold_sync.sql
-- Fix morpheuswire_guard_reviewed_asset_pointer trigger to permit initial scaffold
-- and pre-publication asset sync.
--
-- Root Cause:
-- The previous trigger guarded any path appearing in morpheuswire_checkpoint_publication_policy.reviewed_paths
-- unconditionally for all projects, regardless of whether a publication actually existed for that gate.
-- When a fresh project was created, standard background synchronization of initial template files
-- (such as graph/production_state.json) was blocked with 403 human_edit_atomic_publication_required,
-- preventing project onboarding and outline generation from starting.
--
-- Solution:
-- 1. Ensure paths registered in morpheuswire_checkpoint_publication_policy or morpheuswire_human_edit_policy
--    are only guarded if an actual publication for that gate exists for the project.
-- 2. Allow administrative / service_role sync when morpheuswire.allow_legacy_sync is enabled.

create or replace function public.morpheuswire_guard_reviewed_asset_pointer()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare pid text; path text; guarded boolean;
begin
  if tg_op='UPDATE' and new.project_id is distinct from old.project_id then
    raise exception 'human_edit_project_identity_immutable' using errcode='23514';
  end if;
  if tg_op='UPDATE' and new is not distinct from old then return new; end if;
  pid:=case when tg_op='DELETE' then old.project_id else new.project_id end;
  path:=case when tg_op='DELETE' then old.logical_path else new.logical_path end;

  -- An asset is guarded if:
  -- 1) A matching human edit policy exists AND a publication exists for that gate on this project
  -- 2) A checkpoint publication policy matches AND a publication exists for that gate on this project
  -- 3) A publication exists on this project that contains this logicalPath in its review_assets
  -- 4) It is a source file AND a storyatom launch intent exists on this project
  guarded:=exists(select 1 from public.morpheuswire_human_edit_policy p
      where path~p.path_pattern
        and exists(select 1 from public.morpheuswire_checkpoint_publications pub
          where pub.project_id=pid and pub.gate=p.gate))
    or exists(select 1 from public.morpheuswire_checkpoint_publication_policy p,
      unnest(p.reviewed_paths) x
      where path=replace(x,'{project_id}',pid)
        and exists(select 1 from public.morpheuswire_checkpoint_publications pub
          where pub.project_id=pid and pub.gate=p.gate))
    or exists(select 1 from public.morpheuswire_checkpoint_publications p,
      jsonb_array_elements(p.review_assets) x
      where p.project_id=pid and x->>'logicalPath'=path)
    or (path like 'source_files/%'
      and exists(select 1 from public.morpheuswire_storyatom_launch_intents where project_id=pid));

  if tg_op='UPDATE' and old.logical_path is distinct from new.logical_path then
    raise exception 'human_edit_logical_identity_immutable' using errcode='23514';
  end if;

  if current_setting('morpheuswire.allow_legacy_sync',true)='on' and (current_user='service_role' or current_setting('role',true)='service_role') then
    if tg_op='DELETE' then return old; end if;
    return new;
  end if;

  if guarded and (current_user <> pg_get_userbyid((select proowner from pg_proc
      where oid='public.morpheuswire_publish_human_edit(text,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb)'::regprocedure))
      or current_setting('morpheuswire.atomic_pointer_writer',true) is distinct from 'on') then
    raise exception 'human_edit_atomic_publication_required' using errcode='42501';
  end if;

  if tg_op='DELETE' then return old; end if;
  return new;
end; $$;
