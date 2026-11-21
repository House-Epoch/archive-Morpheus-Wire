begin;
create table public.rigging_plans(
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 representation_id uuid not null,representation_revision_id uuid not null,input jsonb not null,status text not null default 'proposed' check(status in('proposed','approved','cancelled')),actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 foreign key(account_id,project_id,representation_id) references public.representations(account_id,project_id,id)
);
create table public.rig_assets(
 id uuid primary key,revision_id uuid not null unique,account_id uuid not null,project_id uuid not null,source_representation_id uuid not null,source_representation_revision_id uuid not null,
 representation_id uuid not null,representation_revision_id uuid not null,artifact_id uuid not null,artifact_revision_id uuid not null,skeleton jsonb not null,provider_task_id text not null,operation_id uuid not null unique references public.operations(id),created_at timestamptz not null default now(),
 foreign key(account_id,project_id,representation_id) references public.representations(account_id,project_id,id),foreign key(account_id,project_id,source_representation_id) references public.representations(account_id,project_id,id),foreign key(account_id,project_id,artifact_id) references public.media_artifacts(account_id,project_id,id),unique(account_id,project_id,id)
);
create table public.rig_profiles(
 id uuid primary key default gen_random_uuid(),revision_id uuid not null unique default gen_random_uuid(),account_id uuid not null,project_id uuid not null,rig_asset_id uuid not null,rig_asset_revision_id uuid not null,
 representation_id uuid not null,representation_revision_id uuid not null,artifact_id uuid not null,artifact_revision_id uuid not null,profile jsonb not null,review jsonb not null,actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 foreign key(account_id,project_id,rig_asset_id) references public.rig_assets(account_id,project_id,id),foreign key(account_id,project_id,representation_id) references public.representations(account_id,project_id,id),foreign key(account_id,project_id,artifact_id) references public.media_artifacts(account_id,project_id,id),unique(account_id,project_id,id)
);
create function mw2_private.validate_rig_profile_binding() returns trigger language plpgsql set search_path='' as $$
begin
 if not exists(select 1 from public.rig_assets where id=new.rig_asset_id and revision_id=new.rig_asset_revision_id and account_id=new.account_id and project_id=new.project_id and representation_id=new.representation_id and representation_revision_id=new.representation_revision_id and artifact_id=new.artifact_id and artifact_revision_id=new.artifact_revision_id) then raise exception 'rig profile source pins mismatch';end if;
 return new;
end $$;
create trigger rig_profile_binding before insert on public.rig_profiles for each row execute function mw2_private.validate_rig_profile_binding();
create function mw2_private.validate_rig_asset_binding() returns trigger language plpgsql set search_path='' as $$
begin
 if not exists(select 1 from public.representations r join public.representations source on source.id=new.source_representation_id and source.revision_id=new.source_representation_revision_id and source.account_id=r.account_id and source.project_id=r.project_id and source.entity_id=r.entity_id and source.entity_revision_id=r.entity_revision_id where r.id=new.representation_id and r.revision_id=new.representation_revision_id and r.account_id=new.account_id and r.project_id=new.project_id and r.artifact_id=new.artifact_id and r.artifact_revision_id=new.artifact_revision_id and r.operation_id=new.operation_id and source.id<>r.id) then raise exception 'rig asset source pins mismatch';end if;
 return new;
end $$;
create trigger rig_asset_binding before insert on public.rig_assets for each row execute function mw2_private.validate_rig_asset_binding();
do $$declare t text;begin foreach t in array array['rigging_plans','rig_assets','rig_profiles'] loop
 execute format('alter table public.%I enable row level security',t);execute format('revoke all on public.%I from anon,authenticated',t);execute format('grant select on public.%I to authenticated',t);execute format('create policy owner_read on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);execute format('create index on public.%I(account_id,project_id)',t);
 if t<>'rigging_plans' then execute format('create trigger immutable_rig before update or delete on public.%I for each row execute function mw2_private.reject_mutation()',t);end if;
end loop;end $$;
create or replace function mw2_private.reconcile_native_provider_allowance(target_operation uuid) returns jsonb language plpgsql set search_path='' as $$
declare owner_id uuid;operation_kind text;reservation mw2_private.native_provider_reservations;provider_call mw2_private.provider_calls;credits integer;
begin
 select account_id,operation_type into owner_id,operation_kind from public.operations where id=target_operation;
 if owner_id is null then return jsonb_build_object('state','not_applicable');end if;
 perform 1 from public.accounts where id=owner_id for update;
 select * into reservation from mw2_private.native_provider_reservations where operation_id=target_operation for update;
 if not found then return jsonb_build_object('state','not_applicable');end if;
 if reservation.settled_credits is not null then return jsonb_build_object('state','recorded_native_credits_reconciled','reported_native_credits',reservation.settled_credits,'currency','meshy_credits');end if;
 select * into provider_call from mw2_private.provider_calls where operation_id=target_operation and stage=case when operation_kind='model.rig' then 'meshy_rig' else 'meshy_model' end;
 if not found then credits:=0;
 elsif provider_call.status='failed' and provider_call.provider_response_id is null then credits:=0;
 elsif provider_call.status in('failed','completed') and provider_call.usage->>'provider_credits' ~ '^[0-9]{1,8}$' then credits:=(provider_call.usage->>'provider_credits')::integer;
 else return jsonb_build_object('state','awaiting_provider_evidence','held_native_credits',reservation.reserved_credits,'currency','meshy_credits');end if;
 update mw2_private.native_provider_budgets set held_credits=held_credits-reservation.reserved_credits,spent_credits=spent_credits+credits,updated_at=now() where account_id=owner_id and provider=reservation.provider;
 update mw2_private.native_provider_reservations set settled_credits=credits where operation_id=target_operation;
 return jsonb_build_object('state','recorded_native_credits_reconciled','reported_native_credits',credits,'released_native_credits',reservation.reserved_credits,'currency','meshy_credits');
end $$;
create or replace function mw2_private.reconcile_native_terminal_operation() returns trigger language plpgsql set search_path='' as $$begin
 if new.operation_type in('model.generate','model.rig') and new.status in('succeeded','failed','blocked','cancelled') then perform mw2_private.reconcile_native_provider_allowance(new.id);end if;return new;end $$;
create or replace function mw2_private.reconcile_native_provider_evidence() returns trigger language plpgsql set search_path='' as $$begin
 if new.stage in('meshy_model','meshy_rig') and new.status in('completed','failed') then perform mw2_private.reconcile_native_provider_allowance(new.operation_id);end if;return new;end $$;
revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
