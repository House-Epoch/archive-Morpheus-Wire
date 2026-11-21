begin;
create table public.media_artifacts (
 id uuid primary key,revision_id uuid not null unique,account_id uuid not null references public.accounts(id),
 project_id uuid,production_id uuid,media_kind text not null,media_type text not null,
 storage_bucket text not null default 'mw2-artifacts',storage_path text not null unique,
 content_hash text not null check(content_hash ~ '^[a-f0-9]{64}$'),byte_length bigint not null check(byte_length>0),
 width integer,height integer,metadata jsonb not null default '{}',provenance jsonb not null,
 operation_id uuid references public.operations(id),created_at timestamptz not null default now(),
 unique(account_id,project_id,id),unique(account_id,id),
 foreign key(account_id,project_id) references public.projects(account_id,id),
 foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id),
 check(production_id is null or project_id is not null),
 check(storage_path like 'accounts/'||account_id::text||'/artifacts/'||id::text||'/revisions/'||revision_id::text||'/%')
);
create trigger media_artifacts_immutable before update or delete on public.media_artifacts for each row execute function mw2_private.reject_mutation();
create table public.reference_plans (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 entity_id uuid not null,entity_revision_id uuid not null,style_revision_id uuid not null,
 input jsonb not null,prompt text not null,request_hash text not null,pricing_evidence jsonb not null,
 status text not null default 'proposed' check(status in ('proposed','approved','cancelled')),
 actor_user_id uuid not null references auth.users(id),approved_at timestamptz,created_at timestamptz not null default now(),
 unique(account_id,project_id,id),foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id)
);
create table public.reference_images (
 id uuid primary key,revision_id uuid not null unique,account_id uuid not null,project_id uuid not null,
 entity_id uuid not null,entity_revision_id uuid not null,style_revision_id uuid not null,
 kind text not null check(kind in ('root','age','state')),branch_label text not null,
 artifact_id uuid not null,root_reference_id uuid not null,parent_reference_id uuid,
 operation_id uuid not null unique references public.operations(id),plan_id uuid not null references public.reference_plans(id),
 validation jsonb not null,created_at timestamptz not null default now(),unique(account_id,project_id,id),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id),
 foreign key(account_id,project_id,artifact_id) references public.media_artifacts(account_id,project_id,id),
 foreign key(account_id,project_id,root_reference_id) references public.reference_images(account_id,project_id,id),
 foreign key(account_id,project_id,parent_reference_id) references public.reference_images(account_id,project_id,id),
 check((kind='root' and root_reference_id=id and parent_reference_id is null) or (kind<>'root' and parent_reference_id is not null)),
 check(kind<>'age' or parent_reference_id=root_reference_id)
);
create trigger reference_images_immutable before update or delete on public.reference_images for each row execute function mw2_private.reject_mutation();
create table public.reference_selections (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,entity_id uuid not null,
 kind text not null check(kind in ('root','age','state')),branch_label text not null,reference_id uuid not null,
 actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 unique(entity_id,kind,branch_label),foreign key(account_id,project_id,reference_id) references public.reference_images(account_id,project_id,id),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id)
);
create unique index reference_selected_root on public.reference_selections(entity_id) where kind='root';
create function mw2_private.validate_reference_lineage() returns trigger language plpgsql set search_path='' as $$
declare parent public.reference_images;
begin
 if new.kind<>'root' then
  select * into parent from public.reference_images where id=new.parent_reference_id and account_id=new.account_id and project_id=new.project_id and entity_id=new.entity_id;
  if not found or parent.root_reference_id<>new.root_reference_id or parent.kind not in ('root','age') or (new.kind='age' and parent.kind<>'root')
  then raise exception 'reference lineage requires same-entity selected root or age'; end if;
 end if;
 return new;
end $$;
revoke all on function mw2_private.validate_reference_lineage() from public,anon,authenticated;
create trigger reference_lineage_valid before insert on public.reference_images for each row execute function mw2_private.validate_reference_lineage();
create function mw2_private.validate_reference_selection() returns trigger language plpgsql set search_path='' as $$
begin
 if not exists(select 1 from public.reference_images r where r.id=new.reference_id and r.account_id=new.account_id and r.project_id=new.project_id and r.entity_id=new.entity_id and r.kind=new.kind and r.branch_label=new.branch_label)
 then raise exception 'reference selection must match its entity and branch'; end if;
 return new;
end $$;
revoke all on function mw2_private.validate_reference_selection() from public,anon,authenticated;
create trigger reference_selection_valid before insert or update on public.reference_selections for each row execute function mw2_private.validate_reference_selection();
do $$ declare t text;begin
 foreach t in array array['media_artifacts','reference_plans','reference_images','reference_selections'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
  execute format('create index on public.%I(account_id,project_id)',t);
 end loop;
end $$;
commit;
