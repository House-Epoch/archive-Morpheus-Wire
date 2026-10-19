begin;
-- Sequential segment generation (owner decision 2026-09-20: bytedance/seedance-2.0-fast on Replicate).
alter table public.video_outputs drop constraint if exists video_outputs_mode_check;
alter table public.video_outputs add constraint video_outputs_mode_check check(mode in('reference_only_preview','sequential_segment'));
-- Human review of a generated clip. Append-only; the latest decision per output is the review state.
create table public.video_output_reviews(
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,production_id uuid not null,output_id uuid not null,output_revision_id uuid not null,
 decision text not null check(decision in('accepted','rejected')),checks jsonb not null,note text not null default '',actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id),foreign key(output_revision_id) references public.video_outputs(revision_id)
);
alter table public.video_output_reviews enable row level security;revoke all on public.video_output_reviews from anon,authenticated;grant select on public.video_output_reviews to authenticated;
create policy owner_read on public.video_output_reviews for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));
create index on public.video_output_reviews(account_id,production_id,output_id,created_at desc);
create trigger immutable_video_output_review before update or delete on public.video_output_reviews for each row execute function mw2_private.reject_mutation();
commit;
