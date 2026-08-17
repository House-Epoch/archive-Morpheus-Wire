-- Renumber Story Atom pipeline jobs onto the true phase ladder.
--
-- CONTEXT: NarrativeGraphV5 is being retired entirely (docs/V5_RETIREMENT_AUDIT.md,
-- docs/Architecture/V5_RETIREMENT_INVENTORY.md, PR #450). Story Atom is the
-- first-class story service; Morpheus owns gates, media, storage, agent editing,
-- transactions and project management. The phase ladder should therefore express
-- the Story Atom pipeline, not the retiring v5 orchestrator's.
--
-- THE DEFECT
--
-- `target_phase` was a namespace shared by two pipelines with different stage
-- ORDERS, so the Story Atom ladder could not be expressed in it:
--
--   v5 orchestrator  1 outline -> 2 writer -> 3 graph -> 4 references
--                    -> 5 frames -> 6 video -> 7 export      (contiguous)
--
--   story atom       1 outline -> 3 preproduction -> 4 references
--                    -> 5 script AND 5 frames -> 6 video -> 7 export
--
-- Story Atom folded the v5 writer stage into its own script authoring, which
-- then had no number of its own and was jammed onto 5 beside frames. Hence a
-- permanent hole at rung 2 (reads to a user as a skipped phase) and a collision
-- at rung 5 (while Script Authoring runs, any label derived from the number
-- says "Story Atom Frame Images" -- live `Brandon`, 2026-08-17).
--
-- TRUE LADDER, declared in pipeline/phase_schedule.py and matching
-- web/workspace_progress_storyatom.derive_storyatom_status:
--
--   0 setup | 1 outline | 2 scene graph | 3 references | 4 script
--   5 frames | 6 render | 7 export
--
-- SCOPED TO STORY ATOM PROJECTS ONLY
--
-- Live census (read-only, 2026-08-17): 407 job rows across 103 projects.
--
--   legacy projects (skeleton_generation, no atom_outline) ... 72
--     last touched 2026-05-21 .. 2026-07-14
--   story atom projects (atom_outline) ....................... 31
--     last touched 2026-07-24 .. 2026-08-17
--   projects running both .................................... 0
--
-- A clean cutover with zero overlap. `preproduction_build` (x89) and
-- `reference_build` (x85) rows exist under BOTH pipelines, and 66 legacy
-- projects carry them -- so an unscoped renumber would rewrite dormant v5 rows
-- whose 3 and 4 still mean Graph and References to the v5 manifest contract
-- (phase_blocked / advance_phase / _manifest_phase_complete). Scoping to
-- projects that have an `atom_outline` job leaves that history internally
-- consistent and lets the v5 rows die with the v5 code.
--
-- REMAP -- keys on job_key, NOT on target_phase alone. Phase 5 maps to either 4
-- or 5 depending on which job holds it, so a number-only UPDATE would silently
-- move every frame_generation row to 4 and corrupt the ladder this repairs.
--
--   preproduction_build  3 -> 2
--   reference_build      4 -> 3
--   script_generation    5 -> 4
--   frame_generation     5 -> 5   (unchanged)
--   atom_outline         1 -> 1   (unchanged)
--   video_generation     6 -> 6   (unchanged)
--   export               7 -> 7   (unchanged)
--
-- ORDERING IS SAFE: each statement filters on its own job_key, so moving
-- reference_build into 3 cannot be re-caught by the preproduction_build rule.
--
-- IDEMPOTENT: every rule matches its OLD value, so a second run is a no-op.
--
-- DEPLOY ORDER: ship the code that reads the new numbers FIRST. Applying this
-- against code that still hardcodes 4 = references would strand running jobs.

begin;

create table if not exists public.screenwire_pipeline_phase_renumber_backup (
  id uuid primary key,
  project_id text not null,
  job_key text not null,
  old_target_phase integer,
  old_active_phase integer,
  captured_at timestamptz not null default timezone('utc', now())
);

create temporary table _story_atom_projects on commit drop as
select distinct project_id
  from public.screenwire_pipeline_jobs
 where job_key = 'atom_outline';

insert into public.screenwire_pipeline_phase_renumber_backup
  (id, project_id, job_key, old_target_phase, old_active_phase)
select id, project_id, job_key, target_phase, active_phase
  from public.screenwire_pipeline_jobs
 where job_key in ('preproduction_build', 'reference_build', 'script_generation')
   and project_id in (select project_id from _story_atom_projects)
on conflict (id) do nothing;

update public.screenwire_pipeline_jobs
   set target_phase = 2
 where job_key = 'preproduction_build'
   and target_phase = 3
   and project_id in (select project_id from _story_atom_projects);

update public.screenwire_pipeline_jobs
   set active_phase = 2
 where job_key = 'preproduction_build'
   and active_phase = 3
   and project_id in (select project_id from _story_atom_projects);

update public.screenwire_pipeline_jobs
   set target_phase = 3
 where job_key = 'reference_build'
   and target_phase = 4
   and project_id in (select project_id from _story_atom_projects);

update public.screenwire_pipeline_jobs
   set active_phase = 3
 where job_key = 'reference_build'
   and active_phase = 4
   and project_id in (select project_id from _story_atom_projects);

update public.screenwire_pipeline_jobs
   set target_phase = 4
 where job_key = 'script_generation'
   and target_phase = 5
   and project_id in (select project_id from _story_atom_projects);

update public.screenwire_pipeline_jobs
   set active_phase = 4
 where job_key = 'script_generation'
   and active_phase = 5
   and project_id in (select project_id from _story_atom_projects);

commit;

-- Verification (run manually):
--
--   select j.job_key, j.target_phase, count(*)
--     from public.screenwire_pipeline_jobs j
--    where j.project_id in (
--            select distinct project_id from public.screenwire_pipeline_jobs
--             where job_key = 'atom_outline')
--    group by 1, 2
--    order by 2, 1;
--
-- Expected: atom_outline 1, preproduction_build 2, reference_build 3,
-- script_generation 4, frame_generation 5, video_generation 6, export 7 --
-- one job_key per number, no gaps.
--
-- INVERSE:
--
--   update public.screenwire_pipeline_jobs j
--      set target_phase = b.old_target_phase,
--          active_phase = b.old_active_phase
--     from public.screenwire_pipeline_phase_renumber_backup b
--    where j.id = b.id;
--
-- STILL OUTSIDE THIS MIGRATION -- must move in the same deploy:
--   * workspace state `pipelineInvalidations` keys (`phase_1`..`phase_7`)
--   * project_manifest phase-completion flags
--   * MORPHEUSWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS_PHASE5 and the
--     worker's STUCK_PROGRESS_PHASES set (script authoring moves 5 -> 4)
