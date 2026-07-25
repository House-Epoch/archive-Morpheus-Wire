-- Allow the 'pages' paid media stage in spend-authorization audit records.
-- pipeline/ensemble/spend.py and web/routes/media_spend.py both bill a
-- 'pages' stage, but the original check constraint only admitted
-- references/frames/clips — a pages authorization insert violated the
-- constraint and surfaced as HTTP 503 at gate approval.

alter table public.morpheuswire_media_spend_authorizations
  drop constraint if exists morpheuswire_media_spend_authorizations_stage_check;

alter table public.morpheuswire_media_spend_authorizations
  add constraint morpheuswire_media_spend_authorizations_stage_check
  check (stage in ('references', 'frames', 'clips', 'pages'));
