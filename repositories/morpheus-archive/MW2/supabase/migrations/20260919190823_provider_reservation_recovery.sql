begin;
create table mw2_private.provider_reservations (
 operation_id uuid primary key references public.operations(id),
 account_id uuid not null references public.accounts(id),
 held_usd numeric(14,6) not null check(held_usd>=0),
 accounted_estimate_usd numeric(14,6) not null default 0 check(accounted_estimate_usd>=0),
 updated_at timestamptz not null default now(),
 foreign key(account_id,operation_id) references public.operations(account_id,id)
);
alter table mw2_private.provider_reservations enable row level security;
create index on mw2_private.provider_reservations(account_id);
-- Reconcile already executed development operations without granting new funds.
insert into mw2_private.provider_reservations(operation_id,account_id,held_usd,accounted_estimate_usd)
select o.id,o.account_id,
 case when o.status in ('queued','running') or exists(select 1 from mw2_private.provider_calls c where c.operation_id=o.id and (c.status in ('dispatching','submission_unknown') or(c.status='completed' and c.estimated_cost_usd is null))) then (o.input_snapshot->>'max_cost_usd')::numeric else 0 end,
 case when o.status in ('succeeded','blocked','failed','cancelled') and not exists(select 1 from mw2_private.provider_calls c where c.operation_id=o.id and (c.status in ('dispatching','submission_unknown') or(c.status='completed' and c.estimated_cost_usd is null))) then (select coalesce(sum(c.estimated_cost_usd),0) from mw2_private.provider_calls c where c.operation_id=o.id) else 0 end
from public.operations o where o.operation_type='knowledge.analyze';
commit;
