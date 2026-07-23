-- Match the API's nonblank idempotency-key invariant for every whitespace
-- class, not only ordinary spaces.  The prior btrim(text) constraint allowed
-- tab/newline-only values because its default trim set contains just spaces.

alter table public.morpheuswire_approval_events
  drop constraint if exists mw_approval_events_idempotency_key_check;

alter table public.morpheuswire_approval_events
  add constraint mw_approval_events_idempotency_key_check
  check (
    char_length(
      regexp_replace(
        idempotency_key,
        '^[[:space:]]+|[[:space:]]+$',
        '',
        'g'
      )
    ) between 1 and 200
  )
  not valid;

alter table public.morpheuswire_approval_events
  validate constraint mw_approval_events_idempotency_key_check;
