begin;
alter table public.sources drop constraint sources_origin_check;
alter table public.sources add constraint sources_origin_check check(origin in('authored','uploaded_text','uploaded_pdf','uploaded_docx','reviewed_image'));
commit;
