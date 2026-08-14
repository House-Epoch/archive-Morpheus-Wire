-- "Tell me when it needs me" — per-project gate notifications with a reminder.
--
-- A phase-completion email already goes out (core/email_notifications.py, gated
-- on user_profiles.phase_complete_email_opt_in). Two things were missing.
--
-- 1. THE PREFERENCE WAS GLOBAL, THE CONTROL IS PER PROJECT.
--    The bell sits on a project, so it has to mean "this project". A single
--    account-wide flag rendered on a project surface reads as per-project and
--    silences every other project when you turn it off — a control that lies
--    about its own scope. `gate_notify_opt_in` is therefore per project, and
--    NULL means "follow my account default" so an existing project inherits
--    rather than being force-set at migration time.
--
-- 2. ONE EMAIL IS NOT A REMINDER.
--    A project parked at a gate is waiting on a person, and the one mail that
--    announced it scrolls away. `gate_waiting_since` records when the project
--    started waiting and `gate_last_reminded_at` when it last nudged, which is
--    all a sweep needs to re-send every five days without a scheduler.
--
--    Both columns are cleared when the gate is approved, so the reminder chain
--    ends the moment the user does the thing it was asking for.

begin;

alter table public.morpheuswire_projects
    -- NULL = inherit user_profiles.phase_complete_email_opt_in.
    add column if not exists gate_notify_opt_in boolean,
    add column if not exists gate_waiting_since timestamptz,
    add column if not exists gate_last_reminded_at timestamptz;

comment on column public.morpheuswire_projects.gate_notify_opt_in is
    'Per-project bell. NULL inherits the account default '
    '(user_profiles.phase_complete_email_opt_in).';

comment on column public.morpheuswire_projects.gate_waiting_since is
    'When this project began waiting at a human gate. Cleared on approval.';

comment on column public.morpheuswire_projects.gate_last_reminded_at is
    'When the waiting reminder was last sent. Cleared on approval so the chain '
    'stops as soon as the user acts.';

-- The sweep asks one question — "which projects have been waiting long enough
-- to nudge?" — so index exactly that. Partial: a project that is not waiting is
-- not a candidate and does not belong in the index.
create index if not exists ix_projects_gate_waiting
    on public.morpheuswire_projects(gate_waiting_since, gate_last_reminded_at)
    where gate_waiting_since is not null;

commit;
