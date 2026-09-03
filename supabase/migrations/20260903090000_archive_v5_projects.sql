-- 2026-09-03: the v5 narrative graph is retired with no read fallback
-- (docs/04-decisions/ADR-006). Projects whose only pipeline history is the
-- v5 entry job (skeleton_generation) can no longer open in the Studio; mark
-- them archived so the gateway hides them from the project list and answers
-- 410 on open. Rows are kept for accounting; nothing is deleted.
--
-- Story Atom projects are identified by an atom_outline job. The live census on
-- 2026-09-03 measured zero projects carrying both job keys.

UPDATE public.user_projects AS up
SET status = 'archived_v5',
    updated_at = now()
WHERE up.id IN (
    SELECT DISTINCT j.project_id
    FROM public.morpheuswire_pipeline_jobs AS j
    WHERE j.job_key = 'skeleton_generation'
)
AND up.id NOT IN (
    SELECT DISTINCT j.project_id
    FROM public.morpheuswire_pipeline_jobs AS j
    WHERE j.job_key = 'atom_outline'
)
AND up.status IS DISTINCT FROM 'archived_v5';

COMMENT ON COLUMN public.user_projects.status IS
  'Derived Studio status (see docs/02-redesign/Project Status Derivation.md); archived_v5 marks projects authored by the retired v5 engine that can no longer open.';
