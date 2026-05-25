import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Calendar,
  Check,
  Crown,
  Loader2,
  RefreshCw,
  Sparkles,
  X,
} from 'lucide-react';

import { useMorpheusStore } from '../store';
import { getApiAccessToken } from '../services';
import {
  cancelSubscription,
  getBalance,
  getSubscription,
  listSubscriptionTiers,
  type ActiveSubscription,
  type SubscriptionTier,
  type WalletBalance,
} from '../lib/economyApi';

function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'long',
      day: 'numeric',
    });
  } catch {
    return iso;
  }
}

export default function SubscriptionManager() {
  const { economyPanel, closeEconomyPanel, openCheckout } = useMorpheusStore();
  const open = economyPanel.open && economyPanel.view === 'subscription';

  const [subscription, setSubscription] = useState<ActiveSubscription | null>(null);
  const [tiers, setTiers] = useState<SubscriptionTier[]>([]);
  const [balance, setBalance] = useState<WalletBalance | null>(null);
  const [loading, setLoading] = useState(true);
  const [cancelling, setCancelling] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cancelSuccess, setCancelSuccess] = useState(false);

  const accessToken = useMemo(() => getApiAccessToken(), []);
  const opts = useMemo(() => ({ accessToken }), [accessToken]);

  const refresh = useCallback(() => {
    if (!accessToken) return;
    setLoading(true);
    setError(null);
    setCancelSuccess(false);
    setConfirmCancel(false);
    Promise.all([
      getSubscription(opts),
      listSubscriptionTiers(opts),
      getBalance(opts),
    ])
      .then(([sub, t, b]) => {
        setSubscription(sub);
        setTiers(t);
        setBalance(b);
      })
      .catch(() => undefined)
      .finally(() => setLoading(false));
  }, [accessToken, opts]);

  useEffect(() => {
    if (open) refresh();
  }, [open, refresh]);

  const handleCancel = useCallback(async () => {
    setCancelling(true);
    setError(null);
    try {
      await cancelSubscription(opts);
      setCancelSuccess(true);
      setSubscription(null);
      setConfirmCancel(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel subscription');
    } finally {
      setCancelling(false);
    }
  }, [opts]);

  const currentTier = useMemo(
    () => tiers.find((t) => t.id === (subscription?.tier_id || balance?.tier_id)),
    [tiers, subscription, balance],
  );

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="relative w-full max-w-lg rounded-xl border border-white/10 bg-[#0f0f12] text-white shadow-2xl">
        <button
          type="button"
          aria-label="Close"
          onClick={closeEconomyPanel}
          className="absolute right-4 top-4 z-10 text-white/50 hover:text-white"
        >
          <X size={18} />
        </button>

        <div className="p-6">
          <div className="flex items-center gap-2">
            <Crown size={20} className="text-white/70" />
            <h2 className="text-lg font-medium">Subscription</h2>
            <button
              type="button"
              onClick={refresh}
              className="ml-auto text-white/40 hover:text-white transition-colors"
              aria-label="Refresh"
            >
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            </button>
          </div>

          {loading ? (
            <div className="mt-6 flex items-center gap-2 py-8 text-sm text-white/50">
              <Loader2 size={14} className="animate-spin" /> Loading subscription…
            </div>
          ) : subscription ? (
            <>
              {/* Active subscription details */}
              <div className="mt-4 rounded-lg border border-white/10 bg-white/[0.03] p-4">
                <div className="flex items-center gap-2">
                  <span className="flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-xs font-medium text-emerald-400">
                    <Check size={10} /> Active
                  </span>
                  <span className="text-sm font-medium">{currentTier?.name || subscription.tier_id}</span>
                </div>

                <div className="mt-3 space-y-2">
                  <div className="flex items-center gap-2 text-sm text-white/50">
                    <Calendar size={14} className="shrink-0" />
                    <span>
                      Current period: {formatDate(subscription.current_period_start)} –{' '}
                      {formatDate(subscription.current_period_end)}
                    </span>
                  </div>
                  {currentTier ? (
                    <>
                      <div className="text-sm text-white/50">
                        {currentTier.included_credits > 0
                          ? `${currentTier.included_credits} credits / month included`
                          : 'No included credits'}
                      </div>
                      <div className="text-sm text-white/50">
                        ${currentTier.monthly_price_usd.toFixed(2)} / month ·{' '}
                        {(currentTier.api_markup_rate * 100).toFixed(0)}% markup
                      </div>
                    </>
                  ) : null}
                </div>

                {/* Actions */}
                <div className="mt-4 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      closeEconomyPanel();
                      openCheckout('plan');
                    }}
                    className="flex items-center gap-1.5 rounded-md bg-white px-3 py-1.5 text-sm font-medium text-black hover:bg-white/90 transition-colors"
                  >
                    <Sparkles size={14} />
                    Change plan
                  </button>
                  {!confirmCancel ? (
                    <button
                      type="button"
                      onClick={() => setConfirmCancel(true)}
                      className="flex items-center gap-1.5 rounded-md border border-red-500/30 px-3 py-1.5 text-sm text-red-400 hover:bg-red-500/10 transition-colors"
                    >
                      Cancel subscription
                    </button>
                  ) : (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={handleCancel}
                        disabled={cancelling}
                        className="flex items-center gap-1.5 rounded-md bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50 transition-colors"
                      >
                        {cancelling ? (
                          <Loader2 size={14} className="animate-spin" />
                        ) : (
                          <AlertTriangle size={14} />
                        )}
                        Confirm cancel
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmCancel(false)}
                        className="rounded-md border border-white/10 px-3 py-1.5 text-sm text-white/50 hover:bg-white/5 transition-colors"
                      >
                        Keep
                      </button>
                    </div>
                  )}
                </div>
              </div>

              {error ? (
                <p className="mt-3 text-sm text-red-400">{error}</p>
              ) : null}
            </>
          ) : (
            /* No active subscription */
            <div className="mt-6 flex flex-col items-center py-8 text-center">
              {cancelSuccess ? (
                <>
                  <p className="text-sm text-emerald-400">Subscription cancelled successfully.</p>
                  <p className="mt-1 text-xs text-white/40">
                    You can resubscribe at any time from the shop.
                  </p>
                </>
              ) : (
                <>
                  <p className="text-sm text-white/50">
                    {balance?.tier_id === 'trial'
                      ? 'You are on the trial plan.'
                      : balance?.tier_id === 'payg'
                        ? 'You are on the Pay As You Go plan.'
                        : 'No active subscription.'}
                  </p>
                  <p className="mt-1 text-xs text-white/40">
                    Subscribe to a plan to unlock lower markup rates and monthly credits.
                  </p>
                </>
              )}
              <button
                type="button"
                onClick={() => {
                  closeEconomyPanel();
                  openCheckout('plan');
                }}
                className="mt-4 flex items-center gap-1.5 rounded-md bg-white px-4 py-2 text-sm font-medium text-black hover:bg-white/90 transition-colors"
              >
                <Sparkles size={14} />
                View plans
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
