-- Local-development seed guard.
--
-- Production-like fixtures are created by isolated tests, not by `db reset`.
-- Keeping this seed data-free makes resets deterministic and prevents local
-- identities or access grants from being mistaken for deployable data.

do $$
begin
  if to_regclass('public.morpheuswire_pipeline_jobs') is null then
    raise exception 'Morpheus Wire migrations did not create the sentinel table';
  end if;
end;
$$;
