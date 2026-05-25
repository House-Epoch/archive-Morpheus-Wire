import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Check,
  CreditCard,
  Loader2,
  Sparkles,
  Store,
  X,
  Zap,
} from 'lucide-react';

import { useMorpheusStore } from '../store';
import { getApiAccessToken } from '../services';
import {
  getBalance,
  listCreditPacks,
  listSubscriptionTiers,
  type CreditPack,
  type SubscriptionTier,
  type WalletBalance,
} from '../lib/economyApi';

type Tab = 'packs' | 'plans';

const MARKUP_LABEL: Record<string, string> = {
  trial: '75% markup',
  payg: '75% markup',
  starter: '50% markup',
  creator: '35% markup',
  pro: '25% markup',
};

export default function ShopPage() {
  const { economyPanel, closeEconomyPanel, openCheckout } = useMorpheusStore();
  const open = economyPanel.open && economyPanel.view === 'shop';

  const [tab, setTab] = useState<Tab>('packs');
  const [packs, setPacks] = useState<CreditPack[]>([]);
  const [tiers, setTiers] = useState<SubscriptionTier[]>([]);
  const [balance, setBalance] = useState<WalletBalance | null>(null);
  const [loading, setLoading] = useState(true);

  const accessToken = useMemo(() => getApiAccessToken(), []);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    const controller = new AbortController();
    const o = { accessToken, signal: controller.signal };
    Promise.all([
      listCreditPacks(o),
      listSubscriptionTiers(o),
      accessToken ? getBalance(o) : Promise.resolve(null),
    ])
      .then(([p, t, b]) => {
        setPacks(p);
        setTiers(t);
        setBalance(b);
      })
      .catch(() => undefined)
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [open, accessToken]);

  const handleBuy = useCallback(
    (kind: 'credits' | 'plan') => {
      closeEconomyPanel();
      openCheckout(kind);
    },
    [closeEconomyPanel, openCheckout],
  );

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="relative w-full max-w-2xl max-h-[85vh] flex flex-col rounded-xl border border-white/10 bg-[#0f0f12] text-white shadow-2xl">
        <button
          type="button"
          aria-label="Close"
          onClick={closeEconomyPanel}
          className="absolute right-4 top-4 z-10 text-white/50 hover:text-white"
        >
          <X size={18} />
        </button>

        {/* Header */}
        <div className="shrink-0 p-6 pb-4">
          <div className="flex items-center gap-2">
            <Store size={20} className="text-white/70" />
            <h2 className="text-lg font-medium">Shop</h2>
          </div>
          {balance ? (
            <p className="mt-1 text-sm text-white/50">
              Balance: {balance.balance_credits.toFixed(2)} credits · {balance.tier_id.toUpperCase()}
            </p>
          ) : null}

          {/* Tab switcher */}
          <div className="mt-4 flex gap-2">
            <button
              type="button"
              onClick={() => setTab('packs')}
              className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm transition-colors ${
                tab === 'packs'
                  ? 'bg-white text-black'
                  : 'bg-white/5 text-white/70 hover:bg-white/10'
              }`}
            >
              <Zap size={14} /> Credit packs
            </button>
            <button
              type="button"
              onClick={() => setTab('plans')}
              className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm transition-colors ${
                tab === 'plans'
                  ? 'bg-white text-black'
                  : 'bg-white/5 text-white/70 hover:bg-white/10'
              }`}
            >
              <Sparkles size={14} /> Subscription plans
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto px-6 pb-6">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-12 text-sm text-white/50">
              <Loader2 size={14} className="animate-spin" /> Loading catalog…
            </div>
          ) : tab === 'packs' ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {packs.map((pack) => (
                <div
                  key={pack.id}
                  className="flex flex-col rounded-lg border border-white/10 bg-white/[0.03] p-4 transition-colors hover:border-white/20"
                >
                  <div className="flex items-center justify-between">
                    <h3 className="font-medium">{pack.name}</h3>
                    <span className="text-lg font-semibold tabular-nums">${pack.price_usd.toFixed(2)}</span>
                  </div>
                  <p className="mt-1 text-sm text-white/50">{pack.credits} credits</p>
                  <p className="mt-0.5 text-xs text-white/30">
                    ${(pack.price_usd / pack.credits).toFixed(3)} per credit
                  </p>
                  <button
                    type="button"
                    onClick={() => handleBuy('credits')}
                    className="mt-3 flex items-center justify-center gap-1.5 rounded-md bg-white px-3 py-2 text-sm font-medium text-black hover:bg-white/90 transition-colors"
                  >
                    <CreditCard size={14} />
                    Buy
                  </button>
                </div>
              ))}
              {packs.length === 0 ? (
                <p className="col-span-2 py-8 text-center text-sm text-white/40">
                  No credit packs available.
                </p>
              ) : null}
            </div>
          ) : (
            <div className="space-y-3">
              {tiers.map((tier) => {
                const isCurrent = balance?.tier_id === tier.id;
                const isFree = tier.monthly_price_usd <= 0;
                return (
                  <div
                    key={tier.id}
                    className={`rounded-lg border p-4 transition-colors ${
                      isCurrent
                        ? 'border-emerald-500/40 bg-emerald-500/5'
                        : 'border-white/10 bg-white/[0.03] hover:border-white/20'
                    }`}
                  >
                    <div className="flex items-start justify-between">
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="font-medium">{tier.name}</h3>
                          {isCurrent ? (
                            <span className="flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-medium text-emerald-400">
                              <Check size={10} /> Current
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-1 text-sm text-white/50">
                          {tier.included_credits > 0
                            ? `${tier.included_credits} credits included / month`
                            : 'No included credits'}
                        </p>
                        <p className="mt-0.5 text-xs text-white/30">
                          {MARKUP_LABEL[tier.id] || `${(tier.api_markup_rate * 100).toFixed(0)}% markup`}
                          {tier.priority_queue ? ' · Priority queue' : ''}
                        </p>
                      </div>
                      <div className="text-right">
                        <div className="text-lg font-semibold tabular-nums">
                          {isFree ? 'Free' : `$${tier.monthly_price_usd.toFixed(2)}`}
                        </div>
                        {!isFree ? <div className="text-xs text-white/40">per month</div> : null}
                      </div>
                    </div>
                    {!isCurrent && !isFree ? (
                      <button
                        type="button"
                        onClick={() => handleBuy('plan')}
                        className="mt-3 flex w-full items-center justify-center gap-1.5 rounded-md bg-white px-3 py-2 text-sm font-medium text-black hover:bg-white/90 transition-colors"
                      >
                        <Sparkles size={14} />
                        {balance && balance.tier_id !== 'payg' && balance.tier_id !== 'trial'
                          ? 'Change plan'
                          : 'Subscribe'}
                      </button>
                    ) : null}
                  </div>
                );
              })}
              {tiers.length === 0 ? (
                <p className="py-8 text-center text-sm text-white/40">
                  No subscription plans available.
                </p>
              ) : null}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
