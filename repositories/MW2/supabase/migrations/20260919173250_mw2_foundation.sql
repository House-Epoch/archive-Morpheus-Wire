-- MW2 additive foundation. Domain writes are server-only; client reads use RLS.
create schema if not exists mw2_private;
revoke all on schema mw2_private from public, anon, authenticated;

create table public.accounts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null unique references auth.users(id),
  display_name text not null check (length(display_name) between 1 and 120),
  status text not null default 'active' check (status in ('active','suspended','closing','closed')),
  created_at timestamptz not null default now()
);
create table public.projects (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null references public.accounts(id),
  revision_id uuid not null default gen_random_uuid(),
  schema_version text not null default '1.0',
  name text not null check (length(name) between 1 and 120),
  description text not null default '' check (length(description) <= 10000),
  status text not null default 'active' check (status in ('active','archived','deletion_requested','deleted')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (account_id,id)
);
create table public.productions (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  project_id uuid not null,
  revision_id uuid not null default gen_random_uuid(),
  schema_version text not null default '1.0',
  name text not null check (length(name) between 1 and 120),
  output_mode text not null check (output_mode in ('video','comic')),
  created_at timestamptz not null default now(),
  unique (account_id,project_id,id),
  foreign key (account_id,project_id) references public.projects(account_id,id)
);
create table public.sources (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  project_id uuid not null,
  revision_id uuid not null default gen_random_uuid(),
  schema_version text not null default '1.0',
  title text not null check (length(title) between 1 and 200),
  authored_text text not null check (octet_length(authored_text) <= 8388608),
  content_hash text not null check (content_hash ~ '^[a-f0-9]{64}$'),
  origin text not null default 'authored' check (origin in ('authored','uploaded_text')),
  created_at timestamptz not null default now(),
  foreign key (account_id,project_id) references public.projects(account_id,id)
);
create table public.operations (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null references public.accounts(id),
  operation_type text not null,
  idempotency_key text not null check (length(idempotency_key) between 8 and 200),
  request_hash text not null check (request_hash ~ '^[a-f0-9]{64}$'),
  status text not null check (status in ('queued','running','succeeded','failed','cancelled','blocked')),
  request_id uuid not null,
  result jsonb,
  created_at timestamptz not null default now(),
  unique (account_id,operation_type,idempotency_key),
  unique (account_id,id)
);
create table mw2_private.jobs (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  operation_id uuid not null unique,
  status text not null default 'queued' check (status in ('queued','running','succeeded','failed','cancelled')),
  available_at timestamptz not null default now(),
  lease_token uuid,
  lease_until timestamptz,
  attempts integer not null default 0 check (attempts >= 0),
  checkpoint jsonb not null default '{}',
  foreign key (account_id,operation_id) references public.operations(account_id,id)
);
create index jobs_claim on mw2_private.jobs(available_at) where status in ('queued','running');
create table mw2_private.audit_events (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null references public.accounts(id),
  actor_user_id uuid not null references auth.users(id),
  request_id uuid not null,
  operation_id uuid references public.operations(id),
  action text not null,
  target_id uuid not null,
  created_at timestamptz not null default now()
);
create index audit_account on mw2_private.audit_events(account_id,created_at);
create table mw2_private.project_revisions (
  revision_id uuid primary key,
  account_id uuid not null,
  project_id uuid not null,
  name text not null,
  description text not null,
  status text not null,
  created_at timestamptz not null default now(),
  foreign key (account_id,project_id) references public.projects(account_id,id)
);
create table public.ledger_entries (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null references public.accounts(id),
  amount_millicredits bigint not null check (amount_millicredits <> 0),
  basis text not null check (basis in ('payment','promotion','correction','usage','refund')),
  business_event_id text not null unique,
  created_at timestamptz not null default now()
);
create table public.credit_reservations (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  operation_id uuid not null unique,
  amount_millicredits bigint not null check (amount_millicredits > 0),
  status text not null default 'held' check (status in ('held','settled','released')),
  created_at timestamptz not null default now(),
  foreign key (account_id,operation_id) references public.operations(account_id,id)
);
create table mw2_private.payment_events (
  event_id text primary key,
  payload_hash text not null check (payload_hash ~ '^[a-f0-9]{64}$'),
  event_type text not null,
  status text not null default 'received' check (status in ('received','processed','failed')),
  received_at timestamptz not null default now()
);

-- No metadata-derived roles. Account closure immediately fences client reads.
alter table public.accounts enable row level security;
revoke all on public.accounts from anon,authenticated;
grant select on public.accounts to authenticated;
create policy own_account on public.accounts for select to authenticated
  using (user_id = (select auth.uid()) and status = 'active');
do $$ declare t text; begin
  foreach t in array array['projects','productions','sources','operations','ledger_entries','credit_reservations'] loop
    execute format('alter table public.%I enable row level security',t);
    execute format('revoke all on public.%I from anon,authenticated',t);
    execute format('grant select on public.%I to authenticated',t);
    execute format('create policy own_account on public.%I for select to authenticated using (account_id in (select id from public.accounts where user_id = (select auth.uid()) and status = ''active''))',t);
    execute format('create index on public.%I(account_id)',t);
  end loop;
  foreach t in array array['jobs','audit_events','project_revisions','payment_events'] loop
    execute format('alter table mw2_private.%I enable row level security',t);
  end loop;
end $$;

create function mw2_private.reject_mutation() returns trigger language plpgsql as $$
begin raise exception 'immutable evidence cannot be updated or deleted'; end $$;
create trigger ledger_immutable before update or delete on public.ledger_entries
  for each row execute function mw2_private.reject_mutation();
create trigger audit_immutable before update or delete on mw2_private.audit_events
  for each row execute function mw2_private.reject_mutation();
create trigger revisions_immutable before update or delete on mw2_private.project_revisions
  for each row execute function mw2_private.reject_mutation();

-- Caller must be an internal database role. Each claim has a fencing token.
create function mw2_private.claim_job() returns setof mw2_private.jobs language sql as $$
  update mw2_private.jobs set status='running',lease_token=gen_random_uuid(),
    lease_until=clock_timestamp()+interval '60 seconds',attempts=attempts+1
  where id=(select id from mw2_private.jobs
    where (status='queued' and available_at<=clock_timestamp())
       or (status='running' and lease_until<clock_timestamp())
    order by available_at,id for update skip locked limit 1)
  returning *;
$$;
create function mw2_private.finish_job(job_id uuid, token uuid, output jsonb) returns boolean language plpgsql as $$
declare op uuid; begin
  update mw2_private.jobs set status='succeeded',lease_until=null
    where id=job_id and lease_token=token and status='running' and lease_until>clock_timestamp()
    returning operation_id into op;
  if op is null then return false; end if;
  update public.operations set status='succeeded',result=output where id=op;
  return true;
end $$;
create function mw2_private.reserve_credit(account uuid, operation uuid, amount bigint) returns uuid language plpgsql as $$
declare available bigint; reservation uuid; prior public.credit_reservations; begin
  if amount<=0 then raise exception 'invalid amount'; end if;
  perform 1 from public.accounts where id=account and status='active' for update;
  if not found then raise exception 'account unavailable'; end if;
  select * into prior from public.credit_reservations where operation_id=operation;
  if found then
    if prior.account_id<>account or prior.amount_millicredits<>amount then raise exception 'reservation conflict'; end if;
    return prior.id;
  end if;
  select coalesce(sum(amount_millicredits),0) into available from public.ledger_entries where account_id=account;
  select available-coalesce(sum(amount_millicredits),0) into available from public.credit_reservations where account_id=account and status='held';
  if available<amount then raise exception 'insufficient credit'; end if;
  insert into public.credit_reservations(account_id,operation_id,amount_millicredits) values(account,operation,amount) returning id into reservation;
  return reservation;
end $$;
create function mw2_private.settle_credit(reservation_id uuid, actual bigint, event_id text) returns boolean language plpgsql as $$
declare r public.credit_reservations; a uuid; begin
  if actual<0 then raise exception 'invalid amount'; end if;
  select account_id into a from public.credit_reservations where id=reservation_id;
  if a is null then raise exception 'reservation unavailable'; end if;
  perform 1 from public.accounts where id=a for update;
  select * into r from public.credit_reservations where id=reservation_id for update;
  if r.status='settled' then
    if exists(select 1 from mw2_private.credit_settlements where reservation=reservation_id and actual_millicredits=actual and business_event_id=event_id) then return false; end if;
    raise exception 'settlement conflict';
  end if;
  if r.status<>'held' then raise exception 'reservation not held'; end if;
  if actual>r.amount_millicredits then raise exception 'approved reservation exceeded'; end if;
  insert into mw2_private.credit_settlements(reservation,actual_millicredits,business_event_id) values(reservation_id,actual,event_id);
  if actual>0 then
    insert into public.ledger_entries(account_id,amount_millicredits,basis,business_event_id) values(a,-actual,'usage',event_id);
  end if;
  update public.credit_reservations set status='settled' where id=reservation_id;
  return true;
end $$;
create table mw2_private.credit_settlements (
  reservation uuid primary key references public.credit_reservations(id),
  actual_millicredits bigint not null check (actual_millicredits>=0),
  business_event_id text not null unique,
  created_at timestamptz not null default now()
);
alter table mw2_private.credit_settlements enable row level security;
create trigger settlement_immutable before update or delete on mw2_private.credit_settlements
  for each row execute function mw2_private.reject_mutation();
revoke all on all functions in schema mw2_private from public,anon,authenticated;
