-- Owner-supplied reference plates: a member may upload the base reference for an identity at any time.
-- Uploaded plates keep the same lineage, selection and pinning rules as generated ones. Additive.
begin;
alter table public.reference_plans drop constraint reference_plans_status_check;
alter table public.reference_plans add constraint reference_plans_status_check check(status in ('proposed','approved','cancelled','uploaded'));
alter table public.reference_images add column origin text not null default 'generated' check(origin in ('generated','uploaded'));
commit;
