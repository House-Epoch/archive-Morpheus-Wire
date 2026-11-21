-- Time-point rows have carried `lane` since eb62689 (2026-11-08) and the time-point form also writes `staging`
-- (service/sa/time_points.mjs, service/sa/hybrid/writer.mjs), but no migration added the columns. On the live
-- database every commit batch holding either field was rejected, and the commit applier retried forever
-- (commit_apply_failed / STORE_ERROR), so new graphs stayed "persistence_pending". Additive and safe to run twice.
alter table public.sa_time_points
  add column if not exists lane text,
  add column if not exists staging text;
