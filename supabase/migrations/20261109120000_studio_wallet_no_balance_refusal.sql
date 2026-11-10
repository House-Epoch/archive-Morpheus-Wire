-- Owner decision (2026-11-09): no price or balance stop. A wallet hold never refuses for a short balance: the held amount may
-- exceed the balance, and the balance may go negative after a settle. That is information for the person, not a condition.
-- Changes: drop the held <= balance check (keep held >= 0) and replace studio_wallet_hold without its available-amount test.
-- The functions keep their grants (service_role only) and stay SECURITY INVOKER.

alter table public.studio_wallets drop constraint if exists studio_wallets_held_range;
alter table public.studio_wallets add constraint studio_wallets_held_range check (held_c >= 0);

create or replace function public.studio_wallet_hold(p_user text, p_hold_id text, p_amount_c bigint, p_ref text)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_at timestamptz := now();
  v_seq integer;
begin
  insert into public.studio_wallets (user_id) values (p_user) on conflict (user_id) do nothing;
  update public.studio_wallets set held_c = held_c + p_amount_c, updated_at = v_at
    where user_id = p_user;
  if not found then
    return null;
  end if;
  insert into public.studio_wallet_holds (hold_id, user_id, amount_c, status, ref, created_at, updated_at)
    values (p_hold_id, p_user, p_amount_c, 'open', p_ref, v_at, v_at);
  select coalesce(max(seq), 0) + 1 into v_seq from public.studio_wallet_entries where user_id = p_user;
  insert into public.studio_wallet_entries (user_id, seq, type, amount_c, hold_id, ref, at, updated_at)
    values (p_user, v_seq, 'hold', p_amount_c, p_hold_id, p_ref, v_at, v_at);
  return jsonb_build_object('hold_id', p_hold_id, 'amount_c', p_amount_c, 'seq', v_seq);
end;
$$;
