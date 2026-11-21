-- SA-2 review fixes (review_sa1.md findings 3 and 5). Repeatable. NOT APPLIED TO ANY LIVE DATABASE by this build.

-- FLAG FORM (file 12): id · kind(enum) · node · message · status. The column is `node` on both sides of raise_flag.
do $$ begin
  if exists (select 1 from information_schema.columns where table_name = 'sa_flags' and column_name = 'target') then
    alter table sa_flags rename column target to node;
  end if;
end $$;

-- a time point belongs to one source span; segmentation of the same source twice is refused by the database too
create unique index if not exists sa_time_points_source_word_idx
  on sa_time_points (project_id, (source_span->>'source_id'), ((source_span->>'word_start')::integer))
  where source_span ? 'source_id';
