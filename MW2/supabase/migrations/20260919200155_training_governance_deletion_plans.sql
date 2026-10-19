-- Opt-in training contributions, immutable dataset lineage and deletion impact plans.
-- No legal terms, examples, datasets, evaluations or model outcomes are seeded.
begin;
alter table public.consent_events add constraint consent_account_identity unique(account_id,id);
create table public.training_examples (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,operation_id uuid not null,
 consent_event_id uuid not null,task_type text not null check(task_type='source_interpretation'),
 snapshot jsonb not null,snapshot_hash text not null check(snapshot_hash~'^[a-f0-9]{64}$'),source_hashes text[] not null,
 rights_note text not null,redaction_note text not null,redaction_manifest jsonb not null,
 eligibility_status text not null default 'eligible' check(eligibility_status in('eligible','withdrawn','project_retired')),
 created_at timestamptz not null default now(),unique(account_id,id),unique(id,revision_id),
 foreign key(account_id,project_id) references public.projects(account_id,id),
 foreign key(account_id,operation_id) references public.operations(account_id,id),
 foreign key(account_id,consent_event_id) references public.consent_events(account_id,id)
);
create table mw2_private.training_datasets (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),name text not null,
 manifest jsonb not null,checksum text not null check(checksum~'^[a-f0-9]{64}$'),
 status text not null default 'materialized' check(status in('materialized','invalidated')),
 created_by uuid not null references auth.users(id),created_at timestamptz not null default now(),unique(id,revision_id)
);
create table mw2_private.training_dataset_items (
 dataset_id uuid not null references mw2_private.training_datasets(id),example_id uuid not null,example_revision_id uuid not null,
 split text not null check(split in('train','evaluation')),primary key(dataset_id,example_id),
 foreign key(example_id,example_revision_id) references public.training_examples(id,revision_id)
);
create table mw2_private.training_evaluations (
 id uuid primary key default gen_random_uuid(),dataset_id uuid not null references mw2_private.training_datasets(id),
 suite text not null check(suite='dataset-governance-v1'),status text not null check(status in('passed','failed')),
 report jsonb not null,created_by uuid not null references auth.users(id),created_at timestamptz not null default now()
);
create table mw2_private.training_runs (
 id uuid primary key default gen_random_uuid(),dataset_id uuid not null references mw2_private.training_datasets(id),
 provider text not null,base_model text not null,max_cost_usd numeric(14,6) not null check(max_cost_usd>=0),
 status text not null check(status in('blocked','queued','running','completed','failed','invalidated')),
 error_code text,provider_run_id text,withdrawal_requested_at timestamptz,created_by uuid not null references auth.users(id),created_at timestamptz not null default now()
);
create table mw2_private.model_candidates (
 id uuid primary key default gen_random_uuid(),training_run_id uuid not null references mw2_private.training_runs(id),
 provider_model_id text not null,evaluation_report jsonb,
 status text not null check(status in('awaiting_evaluation','passed','rejected','withdrawal_review_required')),created_at timestamptz not null default now()
);
create table mw2_private.model_publications (
 id uuid primary key default gen_random_uuid(),candidate_id uuid not null references mw2_private.model_candidates(id),
 deployment_scope text not null,rollback_publication_id uuid references mw2_private.model_publications(id),
 status text not null check(status in('proposed','active','rolled_back','withdrawal_review_required')),
 published_by uuid not null references auth.users(id),created_at timestamptz not null default now()
);
create table public.training_withdrawal_impacts (
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),example_id uuid not null,
 dataset_ids uuid[] not null,run_ids uuid[] not null,candidate_ids uuid[] not null,
 reason text not null,remediation_status text not null default 'requires_governed_review',created_at timestamptz not null default now(),
 foreign key(account_id,example_id) references public.training_examples(account_id,id)
);
create table public.deletion_plans (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,project_revision_id uuid not null,
 manifest jsonb not null,manifest_hash text not null,token_hash text not null,
 expires_at timestamptz not null default now()+interval '10 minutes',used_at timestamptz,created_at timestamptz not null default now(),
 foreign key(account_id,project_id) references public.projects(account_id,id)
);
create table mw2_private.governance_publication_evidence (
 id uuid primary key default gen_random_uuid(),document_id uuid references public.legal_documents(id),update_id uuid references public.product_updates(id),
 actor_user_id uuid not null references auth.users(id),review_basis text not null,request_id uuid not null,created_at timestamptz not null default now(),
 check((document_id is not null)::int+(update_id is not null)::int=1)
);
do $$ declare t text;begin
 foreach t in array array['training_examples','training_withdrawal_impacts','deletion_plans'] loop
  execute format('alter table public.%I enable row level security',t);execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
  execute format('create index on public.%I(account_id)',t);
 end loop;
 foreach t in array array['training_datasets','training_dataset_items','training_evaluations','training_runs','model_candidates','model_publications','governance_publication_evidence'] loop
  execute format('alter table mw2_private.%I enable row level security',t);execute format('revoke all on mw2_private.%I from public,anon,authenticated',t);
 end loop;
 foreach t in array array['training_dataset_items','training_evaluations','governance_publication_evidence'] loop
  execute format('create trigger immutable_evidence before update or delete on mw2_private.%I for each row execute function mw2_private.reject_mutation()',t);
 end loop;
end $$;
create function mw2_private.training_example_eligible(example uuid) returns boolean language sql stable set search_path='' as $$
 select exists(select 1 from public.training_examples e join public.accounts a on a.id=e.account_id join public.projects p on p.id=e.project_id and p.account_id=e.account_id
 where e.id=example and e.eligibility_status='eligible' and a.status='active' and p.status in('active','archived')
 and e.consent_event_id=(select c.id from public.consent_events c where c.account_id=e.account_id and c.purpose='training' order by c.created_at desc,c.id desc limit 1)
 and exists(select 1 from public.consent_events c where c.id=e.consent_event_id and c.decision='granted'));
$$;
create function mw2_private.invalidate_training_examples(owner_id uuid,project uuid,reason_text text) returns void language plpgsql set search_path='' as $$
declare example public.training_examples;datasets uuid[];runs uuid[];candidates uuid[];
begin
 for example in select * from public.training_examples where account_id=owner_id and(project is null or project_id=project) and eligibility_status='eligible' for update loop
  select coalesce(array_agg(distinct dataset_id),'{}') into datasets from mw2_private.training_dataset_items where example_id=example.id;
  select coalesce(array_agg(id),'{}') into runs from mw2_private.training_runs where dataset_id=any(datasets);
  select coalesce(array_agg(id),'{}') into candidates from mw2_private.model_candidates where training_run_id=any(runs);
  update public.training_examples set eligibility_status=case when reason_text='project_deletion_requested' then 'project_retired' else 'withdrawn' end where id=example.id;
  update mw2_private.training_datasets set status='invalidated' where id=any(datasets);
  update mw2_private.training_runs set status='invalidated',error_code=reason_text where id=any(runs) and status in('blocked','queued');
  update mw2_private.training_runs set withdrawal_requested_at=coalesce(withdrawal_requested_at,now()) where id=any(runs);
  update mw2_private.model_candidates set status='withdrawal_review_required' where id=any(candidates);
  update mw2_private.model_publications set status='withdrawal_review_required' where candidate_id=any(candidates) and status in('active','proposed');
  insert into public.training_withdrawal_impacts(account_id,example_id,dataset_ids,run_ids,candidate_ids,reason) values(owner_id,example.id,datasets,runs,candidates,reason_text);
 end loop;
end $$;
create function mw2_private.training_consent_changed() returns trigger language plpgsql set search_path='' as $$
begin if new.purpose='training' and new.decision='withdrawn' then perform mw2_private.invalidate_training_examples(new.account_id,null,'training_consent_withdrawn');end if;return new;end $$;
create trigger training_consent_withdrawal after insert on public.consent_events for each row execute function mw2_private.training_consent_changed();
create function mw2_private.training_project_retired() returns trigger language plpgsql set search_path='' as $$
begin if new.status in('deletion_requested','deleted') and old.status is distinct from new.status then perform mw2_private.invalidate_training_examples(new.account_id,new.id,'project_deletion_requested');end if;return new;end $$;
create trigger training_project_deletion after update of status on public.projects for each row execute function mw2_private.training_project_retired();
create function mw2_private.training_account_closed() returns trigger language plpgsql set search_path='' as $$
begin if new.status<>'active' and old.status is distinct from new.status then perform mw2_private.invalidate_training_examples(new.id,null,'account_unavailable');end if;return new;end $$;
create trigger training_account_closure after update of status on public.accounts for each row execute function mw2_private.training_account_closed();
create function mw2_private.protect_training_snapshot() returns trigger language plpgsql set search_path='' as $$
begin if tg_op='DELETE' or (to_jsonb(new)-'eligibility_status') is distinct from (to_jsonb(old)-'eligibility_status') then raise exception 'training snapshot evidence is immutable';end if;return new;end $$;
create trigger training_snapshot_immutable before update or delete on public.training_examples for each row execute function mw2_private.protect_training_snapshot();
create function mw2_private.protect_training_dataset() returns trigger language plpgsql set search_path='' as $$
begin if tg_op='DELETE' or (to_jsonb(new)-'status') is distinct from (to_jsonb(old)-'status') then raise exception 'dataset manifest evidence is immutable';end if;return new;end $$;
create trigger training_dataset_immutable before update or delete on mw2_private.training_datasets for each row execute function mw2_private.protect_training_dataset();
revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
