-- Story understanding harness, contract version 4: typed dossiers, state changes,
-- the agent notebook (vault), Astra edit proposals and Bible approval snapshots.
-- Additive. Existing text descriptors remain; an empty dossier means "not yet dissected".
begin;
alter table public.entities add column dossier jsonb not null default '{}' check(jsonb_typeof(dossier)='object');
alter table public.entities add column canon_origin text not null default 'analysis' check(canon_origin in ('analysis','incremental_analysis','review','edit_proposal','library_import'));
alter table public.events add column state_changes jsonb not null default '[]' check(jsonb_typeof(state_changes)='array');
alter table public.knowledge_runs drop constraint knowledge_runs_status_check;
alter table public.knowledge_runs add constraint knowledge_runs_status_check check(status in ('queued','analyzing','notebook','emitting','binding_dialogue','completed','blocked','failed','cancelled'));
alter table public.knowledge_runs add column mode text not null default 'initial' check(mode in ('initial','incremental'));
alter table public.knowledge_checkpoints drop constraint knowledge_checkpoints_phase_check;
alter table public.knowledge_checkpoints add constraint knowledge_checkpoints_phase_check check(phase in('manifest','notes','notebook','identities','section','dialogue','canon','proposal'));

-- The notebook is Astra's working knowledge: wiki pages revised across bounded iterations. Never canon.
create table public.knowledge_notebook_pages(
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,knowledge_run_id uuid not null,
 iteration integer not null check(iteration>=1),page_key text not null check(length(page_key) between 1 and 64),
 kind text not null check(kind in ('overview','cast','location','prop','chronology','open_questions','tone_and_style','theme','other')),
 title text not null check(length(title) between 1 and 200),body text not null check(length(body)>0),
 links jsonb not null default '[]' check(jsonb_typeof(links)='array'),anchor_ids jsonb not null default '[]' check(jsonb_typeof(anchor_ids)='array'),
 content_hash text not null check(length(content_hash)=64),created_at timestamptz not null default now(),
 unique(knowledge_run_id,iteration,page_key),
 foreign key(account_id,project_id,knowledge_run_id) references public.knowledge_runs(account_id,project_id,id)
);
create trigger knowledge_notebook_pages_immutable before update or delete on public.knowledge_notebook_pages for each row execute function mw2_private.reject_mutation();
create index knowledge_notebook_pages_run on public.knowledge_notebook_pages(account_id,project_id,knowledge_run_id,iteration desc);

-- Astra edit proposals: a drafted revision plus enumerated impact. Applying is a separate, approved step.
create table public.bible_edit_proposals(
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 entity_id uuid not null,entity_revision_id uuid not null,operation_id uuid not null unique references public.operations(id),
 instruction text not null check(length(instruction) between 3 and 4000),
 status text not null default 'drafting' check(status in ('drafting','proposed','applied','rejected','blocked')),
 proposal jsonb,changes jsonb not null default '[]' check(jsonb_typeof(changes)='array'),impact jsonb not null default '{}' check(jsonb_typeof(impact)='object'),
 error_code text,actor_user_id uuid not null references auth.users(id),decided_by uuid references auth.users(id),decision_reason text,
 applied_entity_revision_id uuid,created_at timestamptz not null default now(),decided_at timestamptz,
 check((status in ('drafting','blocked') and proposal is null) or (status in ('proposed','applied','rejected') and proposal is not null)),
 check((status in ('applied','rejected')) = (decided_at is not null and decided_by is not null)),
 check(status<>'applied' or applied_entity_revision_id is not null),
 unique(account_id,project_id,id),
 foreign key(account_id,project_id) references public.projects(account_id,id),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id)
);
create index bible_edit_proposals_scope on public.bible_edit_proposals(account_id,project_id,created_at desc);

-- Bible approval (gate G1) freezes an exact scope snapshot. A later canon revision makes it stale.
create table public.bible_approvals(
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,gate text not null default 'G1' check(gate='G1'),
 snapshot jsonb not null check(jsonb_typeof(snapshot)='object'),snapshot_hash text not null check(length(snapshot_hash)=64),
 acknowledged_open_items integer not null check(acknowledged_open_items>=0),note text not null default '',
 actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 unique(account_id,project_id,id),foreign key(account_id,project_id) references public.projects(account_id,id)
);
create trigger bible_approvals_immutable before update or delete on public.bible_approvals for each row execute function mw2_private.reject_mutation();
create index bible_approvals_scope on public.bible_approvals(account_id,project_id,created_at desc);

do $$ declare t text; begin
 foreach t in array array['knowledge_notebook_pages','bible_edit_proposals','bible_approvals'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
 end loop;
end $$;
commit;
