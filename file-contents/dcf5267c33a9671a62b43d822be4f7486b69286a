-- SA-2: the graph pass progress per project (extract -> cleanup -> L5 pass -> living stage / rehydrate).
-- {extract_through, cleanup_through, l5_through, rehydrate}: the highest time point order each stage has covered.
-- Repeatable. NOT APPLIED TO ANY LIVE DATABASE by this build.
alter table sa_projects add column if not exists graph_pass jsonb not null default '{}'::jsonb;
