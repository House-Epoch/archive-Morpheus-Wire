-- Store generated pipeline report PDFs in Supabase Storage so Admin Console
-- downloads work across separate Railway worker and web filesystems.

alter table if exists public.morpheuswire_pipeline_reports
  add column if not exists storage_bucket text,
  add column if not exists storage_object_path text,
  add column if not exists pdf_size_bytes bigint,
  add column if not exists uploaded_at timestamptz;

create index if not exists idx_morpheuswire_pipeline_reports_storage
  on public.morpheuswire_pipeline_reports(storage_bucket, storage_object_path)
  where storage_bucket is not null and storage_object_path is not null;

comment on column public.morpheuswire_pipeline_reports.storage_bucket is
  'Supabase Storage bucket containing the generated PDF for durable Admin Console downloads.';

comment on column public.morpheuswire_pipeline_reports.storage_object_path is
  'Supabase Storage object path for the generated PDF.';
