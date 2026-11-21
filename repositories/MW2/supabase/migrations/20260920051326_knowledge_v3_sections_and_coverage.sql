begin;
alter table public.sources add constraint sources_tenant_identity unique(account_id,project_id,id);
alter table public.dialogues add constraint dialogues_tenant_identity unique(account_id,project_id,id);
alter table public.knowledge_runs add column contract_version text not null default '2';
alter table public.knowledge_runs add column progress jsonb not null default '{}';
alter table public.events add column source_scope jsonb not null default '{}';
alter table public.events add column sequence_index integer;
alter table public.claims add column applicability jsonb not null default '{}';
alter table public.relationships add column applicability jsonb not null default '{}';
alter table public.conflicts add column related_entities jsonb not null default '[]';
alter table public.dialogues add column source_candidate_id text;
create unique index dialogue_source_candidate_once on public.dialogues(knowledge_run_id,source_candidate_id) where source_candidate_id is not null;

create table public.knowledge_checkpoints(
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,knowledge_run_id uuid not null,
 stage_key text not null,phase text not null check(phase in('manifest','notes','identities','section','dialogue','canon')),
 content_hash text not null check(length(content_hash)=64),payload jsonb not null,created_at timestamptz not null default now(),
 unique(knowledge_run_id,stage_key),
 foreign key(account_id,project_id,knowledge_run_id) references public.knowledge_runs(account_id,project_id,id)
);
create trigger knowledge_checkpoints_immutable before update or delete on public.knowledge_checkpoints for each row execute function mw2_private.reject_mutation();
create index knowledge_checkpoints_tenant_run on public.knowledge_checkpoints(account_id,project_id,knowledge_run_id);

create table public.knowledge_dialogue_coverage(
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,knowledge_run_id uuid not null,
 source_id uuid not null,source_revision_id uuid not null,candidate_id text not null,classification text not null check(classification in('speech','reported_speech','not_speech','uncertain')),
 source_anchor jsonb not null,literal_text text not null,decision jsonb not null,dialogue_id uuid,created_at timestamptz not null default now(),
 unique(knowledge_run_id,candidate_id),
 check((classification='not_speech' and dialogue_id is null) or (classification<>'not_speech' and dialogue_id is not null)),
 foreign key(account_id,project_id,knowledge_run_id) references public.knowledge_runs(account_id,project_id,id),
 foreign key(account_id,project_id,source_id) references public.sources(account_id,project_id,id),
 foreign key(account_id,project_id,dialogue_id) references public.dialogues(account_id,project_id,id)
);
create trigger knowledge_dialogue_coverage_immutable before update or delete on public.knowledge_dialogue_coverage for each row execute function mw2_private.reject_mutation();
create function mw2_private.validate_knowledge_coverage_binding() returns trigger language plpgsql set search_path='' as $$
begin
 if not exists(select 1 from public.sources s join public.knowledge_runs r on r.id=new.knowledge_run_id and r.account_id=new.account_id and r.project_id=new.project_id where s.id=new.source_id and s.account_id=new.account_id and s.project_id=new.project_id and s.revision_id=new.source_revision_id and r.source_refs @> jsonb_build_array(jsonb_build_object('id',new.source_id::text,'revision_id',new.source_revision_id::text))) then raise exception 'knowledge_coverage_source_pin_invalid';end if;
 if new.dialogue_id is not null and not exists(select 1 from public.dialogues d where d.id=new.dialogue_id and d.account_id=new.account_id and d.project_id=new.project_id and d.knowledge_run_id=new.knowledge_run_id and d.source_candidate_id=new.candidate_id and d.text=new.literal_text) then raise exception 'knowledge_coverage_dialogue_binding_invalid';end if;
 return new;
end $$;
create trigger knowledge_coverage_binding before insert on public.knowledge_dialogue_coverage for each row execute function mw2_private.validate_knowledge_coverage_binding();
create index knowledge_dialogue_coverage_tenant_run on public.knowledge_dialogue_coverage(account_id,project_id,knowledge_run_id);
do $$declare t text;begin
 foreach t in array array['knowledge_checkpoints','knowledge_dialogue_coverage'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
 end loop;
end $$;
commit;
