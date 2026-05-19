-- Ensure event-log writes can omit repeat_count or send a defensive value.
-- Some deployed databases reached NOT NULL without retaining the column
-- default, causing ordinary event inserts to fail and pause sidecar logging.

alter table public.screenwire_pipeline_events
    add column if not exists repeat_count integer default 1;

alter table public.screenwire_pipeline_events
    alter column repeat_count set default 1;

update public.screenwire_pipeline_events
   set repeat_count = 1
 where repeat_count is null;

alter table public.screenwire_pipeline_events
    alter column repeat_count set not null;

alter table public.screenwire_pipeline_events
    drop constraint if exists screenwire_pipeline_events_repeat_count_positive;

alter table public.screenwire_pipeline_events
    add constraint screenwire_pipeline_events_repeat_count_positive
    check (repeat_count >= 1);
