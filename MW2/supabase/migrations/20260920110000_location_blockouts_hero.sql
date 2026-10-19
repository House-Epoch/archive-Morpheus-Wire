-- Locations are spatial-first: a Bible-owned blockout is the spatial truth, the hero camera is persisted,
-- and the hero image is derived from that exact view. Additive.
begin;
create table public.location_blockouts (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 entity_id uuid not null,entity_revision_id uuid not null,schema_version text not null default '1.0',
 state jsonb not null check(jsonb_typeof(state)='object'),recipe jsonb,origin text not null default 'authored' check(origin in ('authored','astra_recipe')),
 operation_id uuid references public.operations(id),created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 unique(entity_id),unique(account_id,project_id,id),
 foreign key(account_id,project_id) references public.projects(account_id,id),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id)
);
create table mw2_private.location_blockout_revisions (
 revision_id uuid primary key,account_id uuid not null,project_id uuid not null,blockout_id uuid not null,entity_revision_id uuid not null,
 content jsonb not null,recipe jsonb,origin text not null,created_at timestamptz not null default now(),
 foreign key(account_id,project_id) references public.projects(account_id,id)
);
alter table mw2_private.location_blockout_revisions enable row level security;
create trigger immutable_location_blockout_revisions before update or delete on mw2_private.location_blockout_revisions for each row execute function mw2_private.reject_mutation();
create index location_blockouts_scope on public.location_blockouts(account_id,project_id);
alter table public.location_blockouts enable row level security;
revoke all on public.location_blockouts from anon,authenticated;
grant select on public.location_blockouts to authenticated;
create policy own_account on public.location_blockouts for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));

-- Hero references: derived from a captured blockout view (image input) rather than from another reference.
alter table public.reference_images drop constraint reference_images_kind_check;
alter table public.reference_images add constraint reference_images_kind_check check(kind in ('root','age','state','hero'));
alter table public.reference_images drop constraint reference_images_check;
alter table public.reference_images add constraint reference_images_check check(
 (kind in ('root','hero') and root_reference_id=id and parent_reference_id is null) or (kind in ('age','state') and parent_reference_id is not null));
alter table public.reference_selections drop constraint reference_selections_kind_check;
alter table public.reference_selections add constraint reference_selections_kind_check check(kind in ('root','age','state','hero'));
create or replace function mw2_private.validate_reference_lineage() returns trigger language plpgsql set search_path='' as $$
declare parent public.reference_images;
begin
 if new.kind in ('age','state') then
  select * into parent from public.reference_images where id=new.parent_reference_id and account_id=new.account_id and project_id=new.project_id and entity_id=new.entity_id;
  if not found or parent.root_reference_id<>new.root_reference_id or parent.kind not in ('root','age') or (new.kind='age' and parent.kind<>'root')
  then raise exception 'reference lineage requires same-entity selected root or age'; end if;
 end if;
 return new;
end $$;
commit;
