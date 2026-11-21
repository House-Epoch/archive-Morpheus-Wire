begin;
revoke all on public.source_uploads,public.source_extractions,public.source_image_reviews from anon,authenticated;
grant select on public.source_uploads,public.source_extractions,public.source_image_reviews to authenticated;
alter table public.source_uploads add constraint source_upload_artifact_scope foreign key(account_id,project_id,artifact_id) references public.media_artifacts(account_id,project_id,id);
create index source_upload_scope on public.source_uploads(account_id,project_id,created_at desc);
create index source_extraction_upload on public.source_extractions(account_id,upload_id,created_at desc);
create index source_review_upload on public.source_image_reviews(account_id,upload_id,created_at desc);
create unique index source_operation_extraction_once on public.source_extractions(operation_id) where operation_id is not null;
create function mw2_private.validate_source_intake_binding() returns trigger language plpgsql set search_path='' as $$
declare upload public.source_uploads;
begin
 if tg_table_name='source_uploads' then
  if new.source_id is not null and not exists(select 1 from public.sources s where s.id=new.source_id and s.revision_id=new.source_revision_id and s.account_id=new.account_id and s.project_id=new.project_id) then raise exception 'source upload source pins mismatch';end if;
 else
  select * into upload from public.source_uploads where id=new.upload_id and revision_id=new.upload_revision_id and account_id=new.account_id;
  if not found then raise exception 'source intake upload pins mismatch';end if;
  if tg_table_name='source_image_reviews' then
   if upload.project_id<>new.project_id or not exists(select 1 from public.sources s where s.id=new.source_id and s.account_id=new.account_id and s.project_id=new.project_id) then raise exception 'source review scope mismatch';end if;
   if new.entity_id is not null and not exists(select 1 from public.entities e where e.id=new.entity_id and e.account_id=new.account_id and e.project_id=new.project_id) then raise exception 'source review entity scope mismatch';end if;
  elsif new.operation_id is not null and not exists(select 1 from public.operations o where o.id=new.operation_id and o.account_id=new.account_id and o.project_id=upload.project_id and o.input_snapshot->>'upload_id'=new.upload_id::text and o.input_snapshot->>'upload_revision_id'=new.upload_revision_id::text) then raise exception 'source extraction operation pins mismatch';end if;
 end if;
 return new;
end $$;
create trigger source_upload_binding before insert or update on public.source_uploads for each row execute function mw2_private.validate_source_intake_binding();
create trigger source_extraction_binding before insert on public.source_extractions for each row execute function mw2_private.validate_source_intake_binding();
create trigger source_review_binding before insert on public.source_image_reviews for each row execute function mw2_private.validate_source_intake_binding();
revoke all on function mw2_private.validate_source_intake_binding() from public,anon,authenticated;
commit;
