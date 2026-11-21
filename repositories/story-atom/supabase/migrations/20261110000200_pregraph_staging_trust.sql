-- Phase 4 of the Morpheus Wire Simplification Plan (2026-11-10): the pregraph trust gate.
-- A project built from ingested material is UNTRUSTED until promoted. Such a staging project is a
-- normal sa_projects row whose staging_of names the canonical project it feeds; its graph lives
-- under its own project id, so nothing in it is visible in the canonical graph. Promotion (the
-- single staging -> canonical copy, service/sa/pregraph_staging.mjs) stamps promoted_at.
-- Additive and safe to run twice.
alter table public.sa_projects
  add column if not exists staging_of text,
  add column if not exists promoted_at timestamptz;
