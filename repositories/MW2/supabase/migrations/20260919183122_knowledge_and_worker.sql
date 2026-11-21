-- Additive knowledge, provider execution evidence, and durable job extensions.
begin;
alter table public.operations add column project_id uuid;
alter table public.operations add constraint operations_project_scope foreign key(account_id,project_id) references public.projects(account_id,id);
alter table public.operations add column input_snapshot jsonb not null default '{}';
alter table public.operations add column error_code text;
alter table public.operations add column updated_at timestamptz not null default now();
alter table public.operations drop constraint operations_status_check;
alter table public.operations add constraint operations_status_check check(status in ('requested','planning','blocked','awaiting_approval','ready','queued','running','collecting','validating','publishing','succeeded','failed','cancelled','paused','superseded','recovering'));
alter table mw2_private.jobs add column kind text not null default 'unspecified';
alter table mw2_private.jobs add column max_attempts integer not null default 3 check(max_attempts between 1 and 20);
alter table mw2_private.jobs add column cancelled_at timestamptz;
alter table mw2_private.jobs add column last_error_code text;
alter table mw2_private.jobs add column created_at timestamptz not null default now();
alter table mw2_private.jobs drop constraint jobs_status_check;
alter table mw2_private.jobs add constraint jobs_status_check check(status in ('queued','running','succeeded','failed','cancelled','blocked'));

create table public.knowledge_runs (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 operation_id uuid not null unique references public.operations(id),revision_id uuid not null default gen_random_uuid(),
 status text not null default 'queued' check(status in ('queued','analyzing','emitting','binding_dialogue','completed','blocked','failed','cancelled')),
 source_refs jsonb not null check(jsonb_typeof(source_refs)='array'),
 notes text,created_at timestamptz not null default now(),
 unique(account_id,project_id,id),foreign key(account_id,project_id) references public.projects(account_id,id)
);
create table public.entities (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 revision_id uuid not null default gen_random_uuid(),schema_version text not null default '1.0',
 entity_kind text not null check(entity_kind in ('cast','location','prop','vehicle','animal','other')),
 tag text not null,display_name text not null check(length(display_name) between 1 and 160),aliases text[] not null default '{}',
 summary text not null default '',appearance text not null default '',psychology text not null default '',voice text not null default '',
 evidence jsonb not null check(jsonb_typeof(evidence)='array'),knowledge_run_id uuid not null,
 created_at timestamptz not null default now(),unique(project_id,tag),unique(account_id,project_id,id),
 foreign key(account_id,project_id) references public.projects(account_id,id),
 foreign key(account_id,project_id,knowledge_run_id) references public.knowledge_runs(account_id,project_id,id)
);
create table public.events (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 revision_id uuid not null default gen_random_uuid(),schema_version text not null default '1.0',
 title text not null,description text not null,time_description text not null,
 time_certainty text not null check(time_certainty in ('established','inferred','unknown')),
 location_entity_id uuid,knowledge_run_id uuid not null,evidence jsonb not null check(jsonb_typeof(evidence)='array'),
 created_at timestamptz not null default now(),unique(account_id,project_id,id),
 foreign key(account_id,project_id) references public.projects(account_id,id),
 foreign key(account_id,project_id,knowledge_run_id) references public.knowledge_runs(account_id,project_id,id),
 foreign key(account_id,project_id,location_entity_id) references public.entities(account_id,project_id,id)
);
create table public.event_participants (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,event_id uuid not null,entity_id uuid not null,
 unique(event_id,entity_id),
 foreign key(account_id,project_id,event_id) references public.events(account_id,project_id,id),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id)
);
create table public.claims (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,entity_id uuid not null,
 revision_id uuid not null default gen_random_uuid(),predicate text not null,value text not null,
 certainty text not null check(certainty in ('established','inferred','disputed','unknown')),
 evidence jsonb not null check(jsonb_typeof(evidence)='array'),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id)
);
create table public.relationships (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 revision_id uuid not null default gen_random_uuid(),from_entity_id uuid not null,to_entity_id uuid not null,
 relationship_type text not null,description text not null,evidence jsonb not null check(jsonb_typeof(evidence)='array'),
 foreign key(account_id,project_id,from_entity_id) references public.entities(account_id,project_id,id),
 foreign key(account_id,project_id,to_entity_id) references public.entities(account_id,project_id,id)
);
create table public.conflicts (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,knowledge_run_id uuid not null,
 revision_id uuid not null default gen_random_uuid(),description text not null,evidence jsonb not null check(jsonb_typeof(evidence)='array'),
 status text not null default 'unresolved' check(status in ('unresolved','resolved')),resolution text,resolved_by uuid references auth.users(id),resolved_at timestamptz,
 check((status='unresolved' and resolution is null and resolved_by is null and resolved_at is null) or (status='resolved' and length(resolution)>0 and resolved_by is not null and resolved_at is not null)),
 foreign key(account_id,project_id,knowledge_run_id) references public.knowledge_runs(account_id,project_id,id)
);
create table public.dialogues (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 revision_id uuid not null default gen_random_uuid(),schema_version text not null default '1.0',
 speaker_kind text not null check(speaker_kind in ('cast','narrator','unknown')),speaker_entity_id uuid,event_id uuid,
 candidate boolean not null,text text not null check(length(text)>0),language text not null,delivery_intent text not null default '',
 evidence jsonb not null check(jsonb_typeof(evidence)='array'),knowledge_run_id uuid not null,
 check((speaker_kind='cast' and speaker_entity_id is not null) or (speaker_kind in ('narrator','unknown') and speaker_entity_id is null)),
 check(candidate or (speaker_kind<>'unknown' and event_id is not null)),
 foreign key(account_id,project_id,speaker_entity_id) references public.entities(account_id,project_id,id),
 foreign key(account_id,project_id,event_id) references public.events(account_id,project_id,id),
 foreign key(account_id,project_id,knowledge_run_id) references public.knowledge_runs(account_id,project_id,id)
);
create table mw2_private.canon_revisions (
 revision_id uuid primary key,account_id uuid not null references public.accounts(id),project_id uuid not null,
 record_type text not null check(record_type in ('Entity','Event','Claim','Relationship','Conflict','Dialogue')),
 record_id uuid not null,content jsonb not null,created_at timestamptz not null default now(),
 foreign key(account_id,project_id) references public.projects(account_id,id)
);
create trigger canon_revisions_immutable before update or delete on mw2_private.canon_revisions for each row execute function mw2_private.reject_mutation();
create table mw2_private.provider_budgets (
 account_id uuid primary key references public.accounts(id),authorized_usd numeric(14,6) not null check(authorized_usd>=0),
 spent_usd numeric(14,6) not null default 0 check(spent_usd>=0),held_usd numeric(14,6) not null default 0 check(held_usd>=0),
 authorization_note text not null,updated_at timestamptz not null default now()
);
create table mw2_private.provider_calls (
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),operation_id uuid not null references public.operations(id),
 stage text not null,provider text not null,model text not null,request_hash text not null,
 status text not null check(status in ('dispatching','completed','failed','submission_unknown')),
 provider_request_id text,provider_response_id text,response jsonb,usage jsonb,actual_cost_usd numeric(14,6),
 estimated_cost_usd numeric(14,6),pricing_evidence jsonb,
 created_at timestamptz not null default now(),unique(operation_id,stage)
);
create table mw2_private.worker_heartbeats(worker_id uuid primary key,seen_at timestamptz not null default now(),current_job_id uuid);
do $$ declare t text; begin
 foreach t in array array['knowledge_runs','entities','events','event_participants','claims','relationships','conflicts','dialogues'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
  execute format('create index on public.%I(account_id,project_id)',t);
 end loop;
 foreach t in array array['canon_revisions','provider_budgets','provider_calls','worker_heartbeats'] loop
  execute format('alter table mw2_private.%I enable row level security',t);
 end loop;
end $$;
create index on mw2_private.provider_calls(account_id,operation_id);
create index on mw2_private.canon_revisions(account_id,project_id,record_id);
create index on public.operations(account_id,project_id,created_at);
-- Current text sources are append-only; later source editing must append revisions.
create trigger source_revision_immutable before update or delete on public.sources
 for each row execute function mw2_private.reject_mutation();
create or replace function mw2_private.claim_job() returns setof mw2_private.jobs
 language sql set search_path='' as $$
 update mw2_private.jobs set status='running',lease_token=gen_random_uuid(),
 lease_until=clock_timestamp()+interval '60 seconds',attempts=attempts+1
 where id=(select j.id from mw2_private.jobs j
 where j.cancelled_at is null and j.attempts<j.max_attempts and
 ((j.status='queued' and j.available_at<=clock_timestamp()) or (j.status='running' and j.lease_until<clock_timestamp()))
 order by j.available_at,j.id for update skip locked limit 1) returning *;
$$;
commit;
