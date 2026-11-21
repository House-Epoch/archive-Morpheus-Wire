begin;
create table public.video_plans(
 id uuid primary key,revision_id uuid not null unique,account_id uuid not null,project_id uuid not null,production_id uuid not null,
 master_artifact_id uuid not null,master_artifact_revision_id uuid not null,storyboard_revision_id uuid not null,style_revision_id uuid not null,
 input jsonb not null,manifest jsonb not null,operation_id uuid not null unique references public.operations(id),actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 unique(account_id,production_id,id),foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id),foreign key(account_id,project_id,master_artifact_id) references public.media_artifacts(account_id,project_id,id)
);
create table public.video_segments(
 id uuid primary key,revision_id uuid not null unique,account_id uuid not null,project_id uuid not null,production_id uuid not null,plan_id uuid not null,segment_index integer not null check(segment_index>=0),
 artifact_id uuid not null,artifact_revision_id uuid not null,manifest jsonb not null,prompt_components jsonb not null,prompt text not null,readiness_issues jsonb not null,created_at timestamptz not null default now(),
 foreign key(account_id,production_id,plan_id) references public.video_plans(account_id,production_id,id),foreign key(account_id,project_id,artifact_id) references public.media_artifacts(account_id,project_id,id),unique(plan_id,segment_index),unique(account_id,production_id,id)
);
create table public.video_preview_plans(
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,production_id uuid not null,segment_id uuid not null,
 mode text not null check(mode='reference_only_preview'),input jsonb not null,prompt text not null,estimated_cost_usd numeric not null check(estimated_cost_usd>=0),status text not null default 'proposed' check(status in('proposed','approved','cancelled')),actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 foreign key(account_id,production_id,segment_id) references public.video_segments(account_id,production_id,id)
);
create table public.video_outputs(
 id uuid primary key,revision_id uuid not null unique,account_id uuid not null,project_id uuid not null,production_id uuid not null,segment_id uuid not null,artifact_id uuid not null,artifact_revision_id uuid not null,
 mode text not null check(mode='reference_only_preview'),validation jsonb not null,operation_id uuid not null unique references public.operations(id),created_at timestamptz not null default now(),
 foreign key(account_id,production_id,segment_id) references public.video_segments(account_id,production_id,id),foreign key(account_id,project_id,artifact_id) references public.media_artifacts(account_id,project_id,id)
);
do $$declare t text;begin foreach t in array array['video_plans','video_segments','video_preview_plans','video_outputs'] loop
 execute format('alter table public.%I enable row level security',t);execute format('revoke all on public.%I from anon,authenticated',t);execute format('grant select on public.%I to authenticated',t);
 execute format('create policy owner_read on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);execute format('create index on public.%I(account_id,production_id)',t);
 if t<>'video_preview_plans' then execute format('create trigger immutable_video_record before update or delete on public.%I for each row execute function mw2_private.reject_mutation()',t);end if;
end loop;end $$;
commit;
