-- Promoter trial links and their redemptions. A trial is a recorded, time-bound access window on the redeeming
-- account; rewards to promoters are recorded as status only until commercial policy is configured. Additive.
begin;
create table public.promotion_links (
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),
 code text not null unique check(code ~ '^[A-Z2-9]{10}$'),label text not null check(length(label) between 1 and 120),
 trial_days integer not null check(trial_days between 1 and 90),max_uses integer not null check(max_uses between 1 and 500),
 status text not null default 'active' check(status in ('active','revoked')),revoked_reason text,
 actor_user_id uuid not null references auth.users(id),
 created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 unique(account_id,id)
);
create index promotion_links_owner on public.promotion_links(account_id,created_at desc);
alter table public.promotion_links enable row level security;
revoke all on public.promotion_links from anon,authenticated;
grant select on public.promotion_links to authenticated;
create policy own_account on public.promotion_links for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));

create table public.promotion_redemptions (
 id uuid primary key default gen_random_uuid(),link_id uuid not null,promoter_account_id uuid not null references public.accounts(id),
 redeemed_account_id uuid not null unique references public.accounts(id),
 trial_starts_at timestamptz not null default now(),trial_ends_at timestamptz not null,
 reward_status text not null default 'pending_policy' check(reward_status in ('pending_policy','granted','withheld')),reward_note text,
 reward_actor_user_id uuid references auth.users(id),reward_decided_at timestamptz,
 created_at timestamptz not null default now(),
 check(trial_ends_at>trial_starts_at),check(promoter_account_id<>redeemed_account_id),
 foreign key(promoter_account_id,link_id) references public.promotion_links(account_id,id)
);
create index promotion_redemptions_link on public.promotion_redemptions(link_id,created_at desc);
create index promotion_redemptions_promoter on public.promotion_redemptions(promoter_account_id,created_at desc);
alter table public.promotion_redemptions enable row level security;
revoke all on public.promotion_redemptions from anon,authenticated;
grant select on public.promotion_redemptions to authenticated;
create policy own_account on public.promotion_redemptions for select to authenticated using(
 promoter_account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active')
 or redeemed_account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));
create function mw2_private.promotion_redemption_guard() returns trigger language plpgsql set search_path='' as $$
begin
 if tg_op='DELETE' then raise exception 'promotion redemptions are immutable'; end if;
 if new.link_id<>old.link_id or new.promoter_account_id<>old.promoter_account_id or new.redeemed_account_id<>old.redeemed_account_id or new.trial_starts_at<>old.trial_starts_at or new.trial_ends_at<>old.trial_ends_at or new.created_at<>old.created_at then
  raise exception 'only the reward decision of a promotion redemption may change';
 end if;
 return new;
end $$;
revoke all on function mw2_private.promotion_redemption_guard() from public,anon,authenticated;
create trigger promotion_redemptions_guard before update or delete on public.promotion_redemptions for each row execute function mw2_private.promotion_redemption_guard();
commit;
