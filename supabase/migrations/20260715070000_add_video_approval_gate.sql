-- Keep persisted approval events aligned with the five-rung product ladder
-- and fail closed on the identifiers that fence an approval to a graph/run.
-- This is forward-only hardening for the additive 20260712100000 foundation.

alter table public.morpheuswire_approval_events
  drop constraint if exists morpheuswire_approval_events_gate_check;

alter table public.morpheuswire_approval_events
  add constraint morpheuswire_approval_events_gate_check
  check (gate in ('skeleton', 'entity', 'references', 'timeline', 'video'))
  not valid;

alter table public.morpheuswire_approval_events
  validate constraint morpheuswire_approval_events_gate_check;

alter table public.morpheuswire_approval_events
  drop constraint if exists morpheuswire_approval_events_decision_check;

alter table public.morpheuswire_approval_events
  add constraint morpheuswire_approval_events_decision_check
  check (decision in ('approved', 'changes_requested', 'revoked'))
  not valid;

alter table public.morpheuswire_approval_events
  validate constraint morpheuswire_approval_events_decision_check;

alter table public.morpheuswire_approval_events
  add constraint mw_approval_events_graph_hash_check
  check (
    graph_content_hash is null
    or graph_content_hash ~ '^[a-f0-9]{64}$'
  )
  not valid;

alter table public.morpheuswire_approval_events
  validate constraint mw_approval_events_graph_hash_check;

alter table public.morpheuswire_approval_events
  add constraint mw_approval_events_idempotency_key_check
  check (char_length(btrim(idempotency_key)) between 1 and 200)
  not valid;

alter table public.morpheuswire_approval_events
  validate constraint mw_approval_events_idempotency_key_check;

alter table public.morpheuswire_approval_events
  add constraint mw_approval_events_metadata_object_check
  check (jsonb_typeof(metadata) = 'object')
  not valid;

alter table public.morpheuswire_approval_events
  validate constraint mw_approval_events_metadata_object_check;

alter table public.morpheuswire_graph_revisions
  add constraint mw_graph_revisions_metadata_object_check
  check (jsonb_typeof(metadata) = 'object')
  not valid;

alter table public.morpheuswire_graph_revisions
  validate constraint mw_graph_revisions_metadata_object_check;

alter table public.morpheuswire_timeline_selections
  add constraint mw_timeline_selections_graph_hash_check
  check (
    graph_content_hash is null
    or graph_content_hash ~ '^[a-f0-9]{64}$'
  )
  not valid;

alter table public.morpheuswire_timeline_selections
  validate constraint mw_timeline_selections_graph_hash_check;

alter table public.morpheuswire_timeline_selections
  add constraint mw_timeline_selections_metadata_object_check
  check (jsonb_typeof(metadata) = 'object')
  not valid;

alter table public.morpheuswire_timeline_selections
  validate constraint mw_timeline_selections_metadata_object_check;
