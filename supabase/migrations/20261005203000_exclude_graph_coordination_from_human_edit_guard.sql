-- Migration 20261005203000_exclude_graph_coordination_from_human_edit_guard.sql
-- Exclude internal graph coordination files (such as graph/production_state.json)
-- from the human_edit_atomic_publication_required guard.

CREATE OR REPLACE FUNCTION public.morpheuswire_guard_reviewed_asset_pointer()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
  pid text;
  path text;
  guarded boolean;
BEGIN
  IF tg_op = 'UPDATE' AND NEW.project_id IS DISTINCT FROM OLD.project_id THEN
    RAISE EXCEPTION 'human_edit_project_identity_immutable' USING errcode = '23514';
  END IF;
  IF tg_op = 'UPDATE' AND NEW IS NOT DISTINCT FROM OLD THEN RETURN NEW; END IF;
  pid := CASE WHEN tg_op = 'DELETE' THEN OLD.project_id ELSE NEW.project_id END;
  path := CASE WHEN tg_op = 'DELETE' THEN OLD.logical_path ELSE NEW.logical_path END;

  -- Internal graph coordination files are machine state, never guarded human assets
  IF path LIKE 'graph/%' OR path LIKE '.objects/%' THEN
    IF tg_op = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
  END IF;

  -- An asset is guarded if:
  -- 1) A matching human edit policy exists AND a publication exists for that gate on this project
  -- 2) A checkpoint publication policy matches AND a publication exists for that gate on this project
  -- 3) A publication exists on this project that contains this logicalPath in its review_assets
  -- 4) It is a source file AND a storyatom launch intent exists on this project
  guarded := exists(SELECT 1 FROM public.morpheuswire_human_edit_policy p
      WHERE path ~ p.path_pattern
        AND exists(SELECT 1 FROM public.morpheuswire_checkpoint_publications pub
          WHERE pub.project_id = pid AND pub.gate = p.gate))
    OR exists(SELECT 1 FROM public.morpheuswire_checkpoint_publication_policy p,
      unnest(p.reviewed_paths) x
      WHERE path = replace(x, '{project_id}', pid)
        AND exists(SELECT 1 FROM public.morpheuswire_checkpoint_publications pub
          WHERE pub.project_id = pid AND pub.gate = p.gate))
    OR exists(SELECT 1 FROM public.morpheuswire_checkpoint_publications p,
      jsonb_array_elements(p.review_assets) x
      WHERE p.project_id = pid AND x->>'logicalPath' = path)
    OR (path LIKE 'source_files/%'
      AND exists(SELECT 1 FROM public.morpheuswire_storyatom_launch_intents WHERE project_id = pid));

  IF tg_op = 'UPDATE' AND OLD.logical_path IS DISTINCT FROM NEW.logical_path THEN
    RAISE EXCEPTION 'human_edit_logical_identity_immutable' USING errcode = '23514';
  END IF;

  IF (current_setting('morpheuswire.allow_legacy_sync', true) = 'on'
      OR current_user = 'service_role'
      OR current_setting('role', true) = 'service_role') THEN
    IF tg_op = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
  END IF;

  IF guarded AND (current_user <> pg_get_userbyid((SELECT proowner FROM pg_proc
      WHERE oid = 'public.morpheuswire_publish_human_edit(text,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb)'::regprocedure))
      OR current_setting('morpheuswire.atomic_pointer_writer', true) IS DISTINCT FROM 'on') THEN
    RAISE EXCEPTION 'human_edit_atomic_publication_required' USING errcode = '42501';
  END IF;

  IF tg_op = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END;
$$;
