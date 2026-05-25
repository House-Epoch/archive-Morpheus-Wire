import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { loadStripe, type Stripe } from '@stripe/stripe-js';
import { EmbeddedCheckoutProvider, EmbeddedCheckout } from '@stripe/react-stripe-js';
import { Check, Loader2, Sparkles, X, Zap } from 'lucide-react';

import { useMorpheusStore } from '../store';
import { getApiAccessToken } from '../services';
import {
  createPackCheckout,
  createSubscriptionCheckout,
  getBalance,
  getOrder,
  listCreditPacks,
  listSubscriptionTiers,
  type CreditPack,
  type SubscriptionTier,
  type WalletBalance,
} from '../lib/economyApi';

type Step = 'select' | 'pay' | 'done' | 'error';

// loadStripe must be called once per publishable key, not on every render.
const stripeCache = new Map<string, Promise<Stripe | null>>();
function stripeFor(key: string): Promise<Stripe | null> {
  let promise = stripeCache.get(key);
  if (!promise) {
    promise = loadStripe(key);
    stripeCache.set(key, promise);
  }
  return promise;
}

export default function StripeCheckoutModal() {
  const { checkoutModal, closeCheckout } = useMorpheusStore();
  const open = checkoutModal.open;

  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [tab, setTab] = useState<'credits' | 'plan'>(checkoutModal.tab);
  const [step, setStep] = useState<Step>('select');
  const [packs, setPacks] = useState<CreditPack[]>([]);
  const [tiers, setTiers] = useState<SubscriptionTier[]>([]);
  const [balance, setBalance] = useState<WalletBalance | null>(null);
  const [clientSecret, setClientSecret] = useState<string | null>(null);
  const [publishableKey, setPublishableKey] = useState<string | null>(null);
  const [orderId, setOrderId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const pollRef = useRef<number | null>(null);

  const opts = useMemo(() => ({ accessToken }), [accessToken]);

  const refreshBalance = useCallback(() => {
    if (!accessToken) return;
    getBalance(opts).then(setBalance).catch(() => undefined);
  }, [accessToken, opts]);

  // Load catalog + balance whenever the modal opens.
  useEffect(() => {
    if (!open) return;
    const token = getApiAccessToken();
    setAccessToken(token);
    setTab(checkoutModal.tab);
    setStep('select');
    setError(null);
    setClientSecret(null);
    setOrderId(null);
    const controller = new AbortController();
    const o = { accessToken: token, signal: controller.signal };
    listCreditPacks(o).then(setPacks).catch(() => undefined);
    listSubscriptionTiers(o)
      .then((rows) => setTiers(rows.filter((t) => t.monthly_price_usd > 0)))
      .catch(() => undefined);
    if (token) getBalance(o).then(setBalance).catch(() => undefined);
    return () => controller.abort();
  }, [open, checkoutModal.tab]);

  useEffect(() => () => {
    if (pollRef.current) window.clearTimeout(pollRef.current);
  }, []);

  const startCheckout = useCallback(
    async (kind: 'pack' | 'subscription', id: string) => {
      setBusy(true);
      setError(null);
      try {
        const session =
          kind === 'pack'
            ? await createPackCheckout(id, opts)
            : await createSubscriptionCheckout(id, opts);
        if (!session.client_secret || !session.publishable_key) {
          throw new Error('Checkout could not be started');
        }
        setClientSecret(session.client_secret);
        setPublishableKey(session.publishable_key);
        setOrderId(session.order_id);
        setStep('pay');
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Checkout failed');
        setStep('error');
      } finally {
        setBusy(false);
      }
    },
    [opts],
  );

  // After Stripe reports completion, poll the order until it settles. The
  // server reconciles with Stripe and fulfills on the GET, so this also works
  // without an inbound webhook.
  const onCheckoutComplete = useCallback(() => {
    if (!orderId) return;
    let attempts = 0;
    const poll = () => {
      attempts += 1;
      getOrder(orderId, opts)
        .then((order) => {
          if (order.status === 'succeeded') {
            setStep('done');
            refreshBalance();
            return;
          }
          if (order.status === 'failed' || order.status === 'cancelled') {
            setError(order.failure_reason || 'Payment was not completed');
            setStep('error');
            return;
          }
          if (attempts < 20) {
            pollRef.current = window.setTimeout(poll, 1200);
          } else {
            setError('Still processing — your balance will update shortly.');
            setStep('error');
          }
        })
        .catch(() => {
          if (attempts < 20) pollRef.current = window.setTimeout(poll, 1500);
        });
    };
    poll();
  }, [orderId, opts, refreshBalance]);

  if (!open) return null;

  const items = tab === 'credits' ? packs : tiers;

  return (
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="relative w-full max-w-lg rounded-xl border border-white/10 bg-[#0f0f12] text-white shadow-2xl">
        <button
          type="button"
          aria-label="Close"
          onClick={closeCheckout}
          className="absolute right-4 top-4 text-white/50 hover:text-white"
        >
          <X size={18} />
        </button>

        <div className="p-6">
          <h2 className="text-lg font-medium">
            {step === 'done' ? 'Purchase complete' : 'Morpheus Wire — get more credits'}
          </h2>
          {balance && step === 'select' ? (
            <p className="mt-1 text-sm text-white/50">
              Current balance: {balance.balance_credits.toFixed(2)} credits · {balance.tier_id.toUpperCase()} plan
            </p>
          ) : null}

          {step === 'select' ? (
            <>
              <div className="mt-4 flex gap-2">
                <button
                  type="button"
                  onClick={() => setTab('credits')}
                  className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm ${tab === 'credits' ? 'bg-white text-black' : 'bg-white/5 text-white/70 hover:bg-white/10'}`}
                >
                  <Zap size={14} /> Credit packs
                </button>
                <button
                  type="button"
                  onClick={() => setTab('plan')}
                  className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm ${tab === 'plan' ? 'bg-white text-black' : 'bg-white/5 text-white/70 hover:bg-white/10'}`}
                >
                  <Sparkles size={14} /> Upgrade plan
                </button>
              </div>

              {!accessToken ? (
                <p className="mt-6 text-sm text-amber-400">Sign in to purchase credits.</p>
              ) : (
                <div className="mt-4 space-y-2">
                  {items.length === 0 ? (
                    <p className="text-sm text-white/40">Loading options…</p>
                  ) : (
                    items.map((item) => {
                      const isPack = tab === 'credits';
                      const price = isPack
                        ? (item as CreditPack).price_usd
                        : (item as SubscriptionTier).monthly_price_usd;
                      const credits = isPack
                        ? (item as CreditPack).credits
                        : (item as SubscriptionTier).included_credits;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          disabled={busy}
                          onClick={() => startCheckout(isPack ? 'pack' : 'subscription', item.id)}
                          className="flex w-full items-center justify-between rounded-lg border border-white/10 bg-white/[0.03] px-4 py-3 text-left transition-colors hover:border-white/30 hover:bg-white/[0.06] disabled:opacity-50"
                        >
                          <div>
                            <div className="font-medium">{item.name}</div>
                            <div className="text-xs text-white/50">
                              {credits} credits{isPack ? '' : ' / month'}
                            </div>
                          </div>
                          <div className="text-right">
                            <div className="font-medium tabular-nums">${price.toFixed(2)}</div>
                            {!isPack ? <div className="text-xs text-white/40">per month</div> : null}
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
              )}
            </>
          ) : null}

          {step === 'pay' && clientSecret && publishableKey ? (
            <div className="mt-4 max-h-[70vh] overflow-y-auto">
              <EmbeddedCheckoutProvider
                stripe={stripeFor(publishableKey)}
                options={{ clientSecret, onComplete: onCheckoutComplete }}
              >
                <EmbeddedCheckout />
              </EmbeddedCheckoutProvider>
            </div>
          ) : null}

          {step === 'done' ? (
            <div className="mt-6 flex flex-col items-center gap-3 py-6 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-400">
                <Check size={24} />
              </div>
              <p className="text-sm text-white/70">
                Your credits have been added.
                {balance ? ` New balance: ${balance.balance_credits.toFixed(2)} credits.` : ''}
              </p>
              <button
                type="button"
                onClick={closeCheckout}
                className="mt-2 rounded-md bg-white px-4 py-2 text-sm font-medium text-black hover:bg-white/90"
              >
                Done
              </button>
            </div>
          ) : null}

          {step === 'error' ? (
            <div className="mt-6 flex flex-col items-center gap-3 py-6 text-center">
              <p className="text-sm text-red-400">{error || 'Something went wrong.'}</p>
              <button
                type="button"
                onClick={() => setStep('select')}
                className="rounded-md border border-white/20 px-4 py-2 text-sm hover:bg-white/10"
              >
                Back
              </button>
            </div>
          ) : null}

          {busy && step === 'select' ? (
            <div className="mt-3 flex items-center gap-2 text-sm text-white/50">
              <Loader2 size={14} className="animate-spin" /> Starting checkout…
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
