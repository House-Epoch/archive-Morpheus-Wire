begin;
-- Versioned commercial policy, worker cost class, library pin/fork, G3 timeline pin,
-- unlabeled stills, What's New targeting, and notification matrix. No sample accounts.

create table public.pricing_policies (
  id uuid primary key default gen_random_uuid(),
  revision int not null unique check(revision > 0),
  effective_at timestamptz not null,
  status text not null check(status in('draft','published','retired')),
  policy jsonb not null,
  created_at timestamptz not null default now(),
  check(status <> 'published' or effective_at is not null)
);
alter table public.pricing_policies enable row level security;
revoke all on public.pricing_policies from anon, authenticated;
grant select on public.pricing_policies to authenticated;
create policy published_pricing on public.pricing_policies for select to authenticated
  using(status='published' and effective_at<=now() and exists(select 1 from public.accounts where user_id=(select auth.uid()) and status='active'));

insert into public.pricing_policies(revision,effective_at,status,policy) values(
  1, '2026-09-20T00:00:00Z', 'published',
  '{
    "currency":"USD",
    "credit_list_usd":0.01,
    "note":"Pack prices are product policy. Internal ledger remains millicredits. One list-credit equals one US cent for cost-to-serve. Stripe stays a labelled stub and never grants credits.",
    "plans":[
      {"code":"creator","label":"Creator","price_usd":29,"credits":1000,"multiplier":1.20,"margin_floor":0.40},
      {"code":"pro","label":"Pro","price_usd":79,"credits":4000,"multiplier":1.08,"margin_floor":0.35},
      {"code":"studio","label":"Studio","price_usd":199,"credits":12000,"multiplier":1.00,"margin_floor":0.30}
    ],
    "cogs":{
      "railway_usd_per_month":0,
      "supabase_usd_per_month":0,
      "worker_classes":{
        "cpu_small":{"usd_per_hour":0.04},
        "cpu_medium":{"usd_per_hour":0.08},
        "gpu_render":{"usd_per_hour":0.35}
      }
    },
    "stripe":{"mode":"stub_labelled","grants_credits":false}
  }'::jsonb
);

alter table mw2_private.service_heartbeats add column if not exists resource_class text not null default 'cpu_small'
  check(resource_class in('cpu_small','cpu_medium','gpu_render'));
alter table mw2_private.worker_heartbeats add column if not exists resource_class text not null default 'cpu_small'
  check(resource_class in('cpu_small','cpu_medium','gpu_render'));

alter table public.library_imports add column if not exists mode text not null default 'fork' check(mode in('fork','pin'));

alter table public.product_updates add column if not exists revision int not null default 1;
alter table public.product_updates add column if not exists scheduled_at timestamptz;
alter table public.product_updates add column if not exists audience text not null default 'all' check(audience in('all','members','promoters','staff'));
alter table public.product_updates add column if not exists supersedes_id uuid references public.product_updates(id);

create table public.storyboard_approvals (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  project_id uuid not null,
  production_id uuid not null,
  storyboard_id uuid not null,
  storyboard_revision_id uuid not null,
  manifest_hash text not null check(manifest_hash ~ '^[a-f0-9]{64}$'),
  actor_user_id uuid not null references auth.users(id),
  created_at timestamptz not null default now(),
  foreign key(account_id, project_id) references public.projects(account_id,id)
);
alter table public.storyboard_approvals enable row level security;
revoke all on public.storyboard_approvals from anon, authenticated;
grant select on public.storyboard_approvals to authenticated;
create policy own_storyboard_approvals on public.storyboard_approvals for select to authenticated
  using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));

create table public.unlabeled_stills (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  project_id uuid not null,
  artifact_id uuid not null,
  artifact_revision_id uuid not null,
  status text not null default 'awaiting_identity' check(status in('awaiting_identity','bound','dismissed')),
  bound_entity_id uuid,
  question text not null default 'Who is this?',
  created_at timestamptz not null default now(),
  foreign key(account_id, project_id) references public.projects(account_id,id)
);
alter table public.unlabeled_stills enable row level security;
revoke all on public.unlabeled_stills from anon, authenticated;
grant select on public.unlabeled_stills to authenticated;
create policy own_unlabeled_stills on public.unlabeled_stills for select to authenticated
  using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));

create table public.stripe_stub_events (
  id uuid primary key default gen_random_uuid(),
  account_id uuid,
  kind text not null,
  payload jsonb not null,
  labelled text not null default 'stripe_sandbox_stub',
  created_at timestamptz not null default now()
);
alter table public.stripe_stub_events enable row level security;
revoke all on public.stripe_stub_events from anon, authenticated;

create table public.location_navigation_graphs (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  project_id uuid not null,
  entity_id uuid not null,
  entity_revision_id uuid not null,
  graph jsonb not null,
  created_at timestamptz not null default now(),
  unique(entity_id, entity_revision_id),
  foreign key(account_id, project_id) references public.projects(account_id,id)
);
alter table public.location_navigation_graphs enable row level security;
revoke all on public.location_navigation_graphs from anon, authenticated;
grant select on public.location_navigation_graphs to authenticated;
create policy own_nav_graphs on public.location_navigation_graphs for select to authenticated
  using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));
commit;
