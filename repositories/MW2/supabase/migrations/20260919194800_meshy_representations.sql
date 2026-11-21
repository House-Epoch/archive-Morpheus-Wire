begin;
create table mw2_private.native_provider_budgets (
 account_id uuid not null references public.accounts(id),provider text not null check(provider='meshy'),
 authorized_credits integer not null check(authorized_credits>=0),spent_credits integer not null default 0 check(spent_credits>=0),held_credits integer not null default 0 check(held_credits>=0),
 authorization_note text not null,updated_at timestamptz not null default now(),primary key(account_id,provider)
);
create table mw2_private.native_provider_reservations (
 operation_id uuid primary key references public.operations(id),account_id uuid not null,provider text not null,
 reserved_credits integer not null check(reserved_credits>=0),settled_credits integer check(settled_credits>=0),
 created_at timestamptz not null default now(),foreign key(account_id,provider) references mw2_private.native_provider_budgets(account_id,provider)
);
alter table mw2_private.native_provider_budgets enable row level security;
alter table mw2_private.native_provider_reservations enable row level security;
create table public.model_plans (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 entity_id uuid not null,entity_revision_id uuid not null,reference_id uuid not null,reference_revision_id uuid not null,
 input jsonb not null,status text not null default 'proposed' check(status in ('proposed','approved','cancelled')),
 actor_user_id uuid not null references auth.users(id),approved_at timestamptz,created_at timestamptz not null default now(),
 foreign key(account_id,project_id,reference_id) references public.reference_images(account_id,project_id,id),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id)
);
create table public.representations (
 id uuid primary key,revision_id uuid not null unique,account_id uuid not null,project_id uuid not null,
 entity_id uuid not null,entity_revision_id uuid not null,reference_id uuid not null,reference_revision_id uuid not null,
 artifact_id uuid not null,artifact_revision_id uuid not null,original_artifact_id uuid not null,texture_artifact_ids uuid[] not null,
 provider text not null,provider_model text not null,provider_task_id text not null,
 bounds jsonb not null,readiness jsonb not null,validation jsonb not null,
 operation_id uuid not null unique references public.operations(id),created_at timestamptz not null default now(),
 unique(account_id,project_id,id),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id),
 foreign key(account_id,project_id,reference_id) references public.reference_images(account_id,project_id,id),
 foreign key(account_id,project_id,artifact_id) references public.media_artifacts(account_id,project_id,id),
 foreign key(account_id,project_id,original_artifact_id) references public.media_artifacts(account_id,project_id,id)
);
create trigger representations_immutable before update or delete on public.representations for each row execute function mw2_private.reject_mutation();
create function mw2_private.validate_representation_bindings() returns trigger language plpgsql set search_path='' as $$
begin
 if new.provider<>'meshy' or new.provider_model<>'meshy-7' then raise exception 'unsupported representation provider model';end if;
 if not exists(select 1 from public.reference_images where id=new.reference_id and revision_id=new.reference_revision_id and account_id=new.account_id and project_id=new.project_id and entity_id=new.entity_id and entity_revision_id=new.entity_revision_id) then raise exception 'representation reference revision mismatch';end if;
 if not exists(select 1 from public.media_artifacts where id=new.artifact_id and revision_id=new.artifact_revision_id and account_id=new.account_id and project_id=new.project_id and media_type='model/gltf-binary') then raise exception 'representation artifact revision mismatch';end if;
 if cardinality(new.texture_artifact_ids)=0 or (select count(*) from public.media_artifacts where id=any(new.texture_artifact_ids) and account_id=new.account_id and project_id=new.project_id and media_kind='image')<>cardinality(new.texture_artifact_ids) then raise exception 'representation textures unavailable';end if;
 return new;
end $$;
create trigger representation_bindings before insert on public.representations for each row execute function mw2_private.validate_representation_bindings();

-- Native provider spend authorization is separate from USD estimates and customer credits.
create function mw2_private.reconcile_native_provider_allowance(target_operation uuid) returns jsonb language plpgsql set search_path='' as $$
declare owner_id uuid;reservation mw2_private.native_provider_reservations;provider_call mw2_private.provider_calls;credits integer;
begin
 select account_id into owner_id from public.operations where id=target_operation;
 if owner_id is null then return jsonb_build_object('state','not_applicable');end if;
 perform 1 from public.accounts where id=owner_id for update;
 select * into reservation from mw2_private.native_provider_reservations where operation_id=target_operation for update;
 if not found then return jsonb_build_object('state','not_applicable');end if;
 if reservation.settled_credits is not null then return jsonb_build_object('state','recorded_native_credits_reconciled','reported_native_credits',reservation.settled_credits,'currency','meshy_credits');end if;
 select * into provider_call from mw2_private.provider_calls where operation_id=target_operation and stage='meshy_model';
 if not found then credits:=0;
 elsif provider_call.status='failed' and provider_call.provider_response_id is null then credits:=0;
 elsif provider_call.status in('failed','completed') and provider_call.usage->>'provider_credits' ~ '^[0-9]{1,8}$' then credits:=(provider_call.usage->>'provider_credits')::integer;
 else return jsonb_build_object('state','awaiting_provider_evidence','held_native_credits',reservation.reserved_credits,'currency','meshy_credits');end if;
 update mw2_private.native_provider_budgets set held_credits=held_credits-reservation.reserved_credits,spent_credits=spent_credits+credits,updated_at=now() where account_id=owner_id and provider=reservation.provider;
 update mw2_private.native_provider_reservations set settled_credits=credits where operation_id=target_operation;
 return jsonb_build_object('state','recorded_native_credits_reconciled','reported_native_credits',credits,'released_native_credits',reservation.reserved_credits,'currency','meshy_credits');
end $$;
create function mw2_private.reconcile_native_terminal_operation() returns trigger language plpgsql set search_path='' as $$
begin
 if new.operation_type='model.generate' and new.status in('succeeded','failed','blocked','cancelled') then perform mw2_private.reconcile_native_provider_allowance(new.id);end if;
 return new;
end $$;
create trigger native_terminal_accounting after update of status on public.operations for each row execute function mw2_private.reconcile_native_terminal_operation();
create function mw2_private.reconcile_native_provider_evidence() returns trigger language plpgsql set search_path='' as $$
begin
 if new.stage='meshy_model' and new.status in('completed','failed') then perform mw2_private.reconcile_native_provider_allowance(new.operation_id);end if;
 return new;
end $$;
create trigger native_evidence_accounting after update of status,usage on mw2_private.provider_calls for each row execute function mw2_private.reconcile_native_provider_evidence();
do $$ declare t text;begin foreach t in array array['model_plans','representations'] loop
 execute format('alter table public.%I enable row level security',t);
 execute format('revoke all on public.%I from anon,authenticated',t);
 execute format('grant select on public.%I to authenticated',t);
 execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
 execute format('create index on public.%I(account_id,project_id)',t);
end loop;end $$;
revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
