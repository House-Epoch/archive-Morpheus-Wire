-- v0.16 acceptance reset (01 §8 step 9, 07 "Acceptance test reset", 12 BUILD STEPS 12): after the end-to-end acceptance
-- test, the test project is deleted so the test can be rerun clean. Story Atom deletes its own side (nodes, runs, flags);
-- this deletes Morpheus Wire's rows for that Story Atom project id: media (clean and tagged), links, jobs with their events,
-- inputs and dialogue checks, waves, held handoffs (links, flags and frame decisions waiting in the outbox), rebase
-- choices, workspace audio and selections. It returns the storage paths so the caller removes the stored files through
-- the Storage API. dry_run counts without deleting. Service role only; never reachable from a tool.
begin;

create function public.mwcp_reset_project(p_project text,p_owner text,p_dry_run boolean) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
declare counts jsonb; paths jsonb;
begin
 if not public.mwcp_valid_id(p_project) then raise exception 'invalid_request'; end if;
 if p_owner is not null and not public.mwcp_valid_user(p_owner) then raise exception 'invalid_request'; end if;
 select coalesce(jsonb_agg(object_path order by object_path),'[]') into paths from public.mwcp_media
  where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
 counts := jsonb_build_object(
  'media',(select count(*) from public.mwcp_media where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'links',(select count(*) from public.mwcp_node_media where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'jobs',(select count(*) from public.mwcp_execution_jobs where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'waves',(select count(*) from public.mwcp_waves where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'held_handoffs',(select count(*) from public.mwcp_outbox where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'held_flags',(select count(*) from public.mwcp_outbox where project_id=p_project and kind='raise_flag' and (p_owner is null or owner_user_id=p_owner)),
  'rebase_choices',(select count(*) from public.mwcp_rebase_choices where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'workspace_audio',(select count(*) from public.mwcp_workspace_audio where project_id=p_project and (p_owner is null or owner_user_id=p_owner)));
 if not coalesce(p_dry_run,true) then
  delete from public.mwcp_outbox where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_dialogue_checks where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_execution_inputs where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_execution_events where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_execution_jobs where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_waves where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_node_media where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_selections where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_media where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_rebase_choices where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_workspace_audio where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
 end if;
 return jsonb_build_object('project_id',p_project,'owner_user_id',p_owner,'dry_run',coalesce(p_dry_run,true),'counts',counts,'storage_paths',paths);
end $$;
revoke all on function public.mwcp_reset_project(text,text,boolean) from public,anon,authenticated;
grant execute on function public.mwcp_reset_project(text,text,boolean) to service_role;

commit;
