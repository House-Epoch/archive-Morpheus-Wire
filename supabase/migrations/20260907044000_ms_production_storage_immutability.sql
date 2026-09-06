-- Browser/member policies must not mutate the worker's durable evidence.
-- Restrictive policies also constrain any overlapping permissive admin grants.
-- No read policy, unrelated key, bucket setting or service-role grant changes.
begin;

create policy "ms production evidence rejects client inserts"
on storage.objects as restrictive for insert to public
with check (
  not (bucket_id in ('project-assets', 'project-exports')
    and name ~ '^[^/]+/ms/production(/|$)')
);

create policy "ms production evidence rejects client updates"
on storage.objects as restrictive for update to public
using (
  not (bucket_id in ('project-assets', 'project-exports')
    and name ~ '^[^/]+/ms/production(/|$)')
)
with check (
  not (bucket_id in ('project-assets', 'project-exports')
    and name ~ '^[^/]+/ms/production(/|$)')
);

create policy "ms production evidence rejects client deletes"
on storage.objects as restrictive for delete to public
using (
  not (bucket_id in ('project-assets', 'project-exports')
    and name ~ '^[^/]+/ms/production(/|$)')
);

commit;
