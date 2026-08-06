-- Phase-completion email preference.
--
-- The pipeline worker emails the project owner when a phase completes so
-- they can come back and continue the project (core/email_notifications.py).
-- Unlike newsletter_opt_in (marketing consent, default off), this is a
-- product notification about the user's own in-flight work, so it defaults
-- ON and the profile page offers the opt-out. Purchase receipts are purely
-- transactional and have no preference column.
--
-- RLS needs no changes: the existing user_profiles policies already let
-- each user update their own row and service_role read everything.

alter table public.user_profiles
  add column if not exists phase_complete_email_opt_in boolean not null default true;
