-- Insert-after placement (story_atom_add_source after_time_point): time points between two existing ones need
-- orders strictly between them (e.g. 140.25), so "order" widens from integer to numeric. Every existing integer
-- row keeps its exact value and id; the unique (project_id, "order") constraint is kept. Nothing is renumbered.
-- Not applied to the shared database by the code change: apply deliberately, once, with the service stopped or
-- quiet. The lock is short; the rewrite is a table rewrite of sa_time_points (one row per 25 words).
set local lock_timeout = '5s';
alter table public.sa_time_points alter column "order" type numeric using "order"::numeric;
notify pgrst, 'reload schema';
