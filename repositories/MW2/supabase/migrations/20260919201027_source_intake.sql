begin;
alter table public.sources drop constraint sources_origin_check;
alter table public.sources add constraint sources_origin_check check(origin in('authored','uploaded_text','uploaded_pdf','reviewed_image'));
create table public.source_uploads(
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null references public.accounts(id),project_id uuid not null,artifact_id uuid not null references public.media_artifacts(id),filename text not null check(length(filename) between 1 and 200),media_type text not null,status text not null check(status in('queued','extracting','extracted','needs_review','needs_ocr','failed')),error_code text,source_id uuid references public.sources(id),source_revision_id uuid,extraction jsonb,created_at timestamptz not null default now(),updated_at timestamptz not null default now(),unique(account_id,id),foreign key(account_id,project_id) references public.projects(account_id,id)
);
create table public.source_extractions(
 revision_id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),upload_id uuid not null,upload_revision_id uuid not null,parser text not null,content jsonb not null,operation_id uuid references public.operations(id),created_at timestamptz not null default now(),foreign key(account_id,upload_id) references public.source_uploads(account_id,id)
);
create table public.source_image_reviews(
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null references public.accounts(id),project_id uuid not null,upload_id uuid not null,upload_revision_id uuid not null,entity_id uuid references public.entities(id),role text not null,interpretation text not null,uncertainties text not null,actor_user_id uuid not null,source_id uuid not null references public.sources(id),created_at timestamptz not null default now(),foreign key(account_id,upload_id) references public.source_uploads(account_id,id),foreign key(account_id,project_id) references public.projects(account_id,id)
);
create trigger source_extraction_immutable before update or delete on public.source_extractions for each row execute function mw2_private.reject_mutation();
create trigger source_image_review_immutable before update or delete on public.source_image_reviews for each row execute function mw2_private.reject_mutation();
do $$ declare t text; begin foreach t in array array['source_uploads','source_extractions','source_image_reviews'] loop execute format('alter table public.%I enable row level security',t);execute format('create policy owner_read on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);execute format('grant select on public.%I to authenticated',t);end loop;end $$;

commit;
