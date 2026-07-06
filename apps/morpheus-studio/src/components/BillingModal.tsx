import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { loadStripe, type Stripe } from '@stripe/stripe-js';
import { EmbeddedCheckoutProvider, EmbeddedCheckout } from '@stripe/react-stripe-js';
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowLeft,
  ArrowUpRight,
  Calendar,
  Check,
  CreditCard,
  Loader2,
  RefreshCw,
  Sparkles,
  Wallet,
  X,
  Zap,
} from 'lucide-react';

import { useMorpheusStore } from '../store';
import { getApiAccessToken } from '../services';
import {
  cancelSubscription,
  createPackCheckout,
  createSubscriptionCheckout,
  getBalance,
  getOrder,
  getSubscription,
  listCreditPacks,
  listSubscriptionTiers,
  listTransactions,
  type ActiveSubscription,
  type CreditPack,
  type CreditTransaction,
  type SubscriptionTier,
  type WalletBalance,
} from '../lib/economyApi';
import './BillingModal.css';

type Tab = 'wallet' | 'credits' | 'plan';
type Phase = 'browse' | 'pay' | 'done';

// Featured plan — gold "Most popular" treatment. Mirrors config.ts where
// Creator is the featured pricing tier.
const FEATURED_TIER_ID = 'creator';

const TXN_LABELS: Record<string, string> = {
  pack_purchase: 'Credit pack',
  subscription_grant: 'Subscription',
  trial_grant: 'Trial grant',
  job_hold: 'Job hold',
  job_settle: 'Job settle',
  job_refund: 'Refund',
  manual_grant: 'Manual grant',
};

// loadStripe must run once per publishable key, not on every render.
const stripeCache = new Map<string, Promise<Stripe | null>>();
function stripeFor(key: string): Promise<Stripe | null> {
  let promise = stripeCache.get(key);
  if (!promise) {
    promise = loadStripe(key);
    stripeCache.set(key, promise);
  }
  return promise;
}

function formatTxnDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

function formatPeriodDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' });
  } catch {
    return iso;
  }
}

export default function BillingModal() {
  const { billing, closeBilling } = useMorpheusStore();
  const open = billing.open;

  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>(billing.tab);
  const [phase, setPhase] = useState<Phase>('browse');

  const [balance, setBalance] = useState<WalletBalance | null>(null);
  const [transactions, setTransactions] = useState<CreditTransaction[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [packs, setPacks] = useState<CreditPack[]>([]);
  const [tiers, setTiers] = useState<SubscriptionTier[]>([]);
  const [subscription, setSubscription] = useState<ActiveSubscription | null>(null);
  const [loading, setLoading] = useState(true);

  const [checkout, setCheckout] = useState<{ clientSecret: string; publishableKey: string; orderId: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const pollRef = useRef<number | null>(null);

  const opts = useMemo(() => ({ accessToken }), [accessToken]);

  const loadAll = useCallback((token: string | null) => {
    setLoading(true);
    const o = { accessToken: token };
    Promise.all([
      token ? getBalance(o).catch(() => null) : Promise.resolve(null),
      listCreditPacks(o).catch(() => []),
      listSubscriptionTiers(o).catch(() => []),
      token ? getSubscription(o).catch(() => null) : Promise.resolve(null),
      token ? listTransactions(o, { limit: 25 }).catch(() => []) : Promise.resolve([]),
    ])
      .then(([b, p, t, sub, txns]) => {
        setBalance(b);
        setPacks(p);
        setTiers((t as SubscriptionTier[]).filter((tier) => tier.monthly_price_usd > 0));
        setSubscription(sub);
        setTransactions(txns);
        setHasMore(txns.length >= 25);
      })
      .finally(() => setLoading(false));
  }, []);

  // Reset + load whenever the modal opens.
  useEffect(() => {
    if (!open) return;
    const token = getApiAccessToken();
    setAccessToken(token);
    setTab(billing.tab);
    setPhase('browse');
    setCheckout(null);
    setError(null);
    setBusyId(null);
    setConfirmCancel(false);
    loadAll(token);
  }, [open, billing.tab, loadAll]);

  useEffect(() => () => {
    if (pollRef.current) window.clearTimeout(pollRef.current);
  }, []);

  const refreshBalance = useCallback(() => {
    if (!accessToken) return;
    Promise.all([getBalance(opts), getSubscription(opts), listTransactions(opts, { limit: 25 })])
      .then(([b, sub, txns]) => {
        setBalance(b);
        setSubscription(sub);
        setTransactions(txns);
        setHasMore(txns.length >= 25);
      })
      .catch(() => undefined);
  }, [accessToken, opts]);

  const loadMore = useCallback(() => {
    if (!accessToken || loadingMore || !hasMore) return;
    setLoadingMore(true);
    listTransactions(opts, { limit: 25, offset: transactions.length })
      .then((txns) => {
        setTransactions((prev) => [...prev, ...txns]);
        setHasMore(txns.length >= 25);
      })
      .catch(() => undefined)
      .finally(() => setLoadingMore(false));
  }, [accessToken, opts, transactions.length, loadingMore, hasMore]);

  const startCheckout = useCallback(
    async (kind: 'pack' | 'subscription', id: string) => {
      setBusyId(id);
      setError(null);
      try {
        const session = kind === 'pack'
          ? await createPackCheckout(id, opts)
          : await createSubscriptionCheckout(id, opts);
        if (!session.client_secret || !session.publishable_key) {
          throw new Error('Checkout could not be started');
        }
        setCheckout({
          clientSecret: session.client_secret,
          publishableKey: session.publishable_key,
          orderId: session.order_id,
        });
        setPhase('pay');
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Checkout failed');
      } finally {
        setBusyId(null);
      }
    },
    [opts],
  );

  const onCheckoutComplete = useCallback(() => {
    if (!checkout) return;
    let attempts = 0;
    const poll = () => {
      attempts += 1;
      getOrder(checkout.orderId, opts)
        .then((order) => {
          if (order.status === 'succeeded') {
            setPhase('done');
            refreshBalance();
          } else if (order.status === 'failed' || order.status === 'cancelled') {
            setError(order.failure_reason || 'Payment was not completed');
            setPhase('browse');
          } else if (attempts < 20) {
            pollRef.current = window.setTimeout(poll, 1200);
          } else {
            setError('Still processing — your balance will update shortly.');
            setPhase('browse');
          }
        })
        .catch(() => {
          if (attempts < 20) pollRef.current = window.setTimeout(poll, 1500);
        });
    };
    poll();
  }, [checkout, opts, refreshBalance]);

  const handleCancelSubscription = useCallback(async () => {
    setCancelling(true);
    setError(null);
    try {
      await cancelSubscription(opts);
      setSubscription(null);
      setConfirmCancel(false);
      refreshBalance();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel subscription');
    } finally {
      setCancelling(false);
    }
  }, [opts, refreshBalance]);

  const currentTier = useMemo(
    () => tiers.find((t) => t.id === (subscription?.tier_id || balance?.tier_id)),
    [tiers, subscription, balance],
  );

  if (!open) return null;

  const renderTab = () => {
    if (!accessToken) {
      return <p className="billing-muted" style={{ padding: '24px 0' }}>Sign in to view billing and purchase credits.</p>;
    }
    if (loading) {
      return <div className="billing-loading"><Loader2 size={15} className="billing-spin" /> Loading…</div>;
    }
    if (tab === 'wallet') return renderWallet();
    if (tab === 'credits') return renderCredits();
    return renderPlan();
  };

  const renderWallet = () => (
    <>
      <div className="billing-card billing-wallet-card">
        <div className="billing-balance-label">Available balance</div>
        <div className="billing-balance-amount">
          {(balance?.balance_credits ?? 0).toFixed(2)} <span>credits</span>
        </div>
        <div className="billing-lifetime">
          <div className="billing-stat">
            <span className="billing-stat-label">Purchased</span>
            <span className="billing-stat-value">{(balance?.lifetime_purchased ?? 0).toFixed(2)}</span>
          </div>
          <div className="billing-stat">
            <span className="billing-stat-label">Spent</span>
            <span className="billing-stat-value">{(balance?.lifetime_spent ?? 0).toFixed(2)}</span>
          </div>
          <div className="billing-stat">
            <span className="billing-stat-label">Granted</span>
            <span className="billing-stat-value">{(balance?.lifetime_granted ?? 0).toFixed(2)}</span>
          </div>
        </div>
        <button type="button" className="billing-btn billing-btn-accent" style={{ marginTop: 16 }} onClick={() => setTab('credits')}>
          <CreditCard size={15} /> Add credits
        </button>
      </div>

      <div className="billing-section-label">Transaction history</div>
      {transactions.length === 0 ? (
        <p className="billing-muted">No transactions yet.</p>
      ) : (
        <div>
          {transactions.map((txn) => {
            const isCredit = txn.credits > 0;
            return (
              <div key={txn.id} className="billing-txn">
                <div className={`billing-txn-icon ${isCredit ? 'is-credit' : 'is-debit'}`}>
                  {isCredit ? <ArrowDownLeft size={15} /> : <ArrowUpRight size={15} />}
                </div>
                <div className="billing-txn-main">
                  <div className="billing-txn-kind">{TXN_LABELS[txn.kind] || txn.kind}</div>
                  <div className="billing-txn-meta">{formatTxnDate(txn.created_at)}</div>
                  {txn.description ? <div className="billing-txn-desc">{txn.description}</div> : null}
                </div>
                <div className={`billing-txn-amount ${isCredit ? 'is-credit' : 'is-debit'}`}>
                  {isCredit ? '+' : ''}{txn.credits.toFixed(2)}
                </div>
              </div>
            );
          })}
          {hasMore ? (
            <button type="button" className="billing-btn billing-btn-ghost billing-btn-full" onClick={loadMore} disabled={loadingMore}>
              {loadingMore ? <Loader2 size={13} className="billing-spin" /> : null} Load more
            </button>
          ) : null}
        </div>
      )}
    </>
  );

  const renderCredits = () => {
    if (packs.length === 0) {
      return (
        <>
          {error ? <div className="billing-error">{error}</div> : null}
          <p className="billing-muted">No credit packs available.</p>
        </>
      );
    }

    const perCredit = (p: CreditPack) => p.price_usd / p.credits;
    const best = packs.reduce((a, b) => (perCredit(b) < perCredit(a) ? b : a), packs[0]);
    const worst = packs.reduce((a, b) => (perCredit(b) > perCredit(a) ? b : a), packs[0]);
    const savePct = Math.round((1 - perCredit(best) / perCredit(worst)) * 100);
    const rest = packs.filter((p) => p.id !== best.id);

    const buyButton = (pack: CreditPack) => (
      <button
        type="button"
        className="billing-btn billing-btn-accent"
        disabled={busyId !== null}
        onClick={() => startCheckout('pack', pack.id)}
      >
        {busyId === pack.id ? <Loader2 size={14} className="billing-spin" /> : <Zap size={14} />} Buy
      </button>
    );

    return (
      <>
        {error ? <div className="billing-error">{error}</div> : null}

        <div className="billing-feature">
          <div className="billing-feature-info">
            {savePct > 0 ? (
              <div className="billing-feature-badge">
                <Sparkles size={11} /> Best value · save {savePct}%
              </div>
            ) : null}
            <div className="billing-feature-name">{best.name}</div>
            <div className="billing-feature-meta">
              {best.credits} credits · ${perCredit(best).toFixed(3)} per credit
            </div>
          </div>
          <div className="billing-feature-action">
            <div className="billing-offer-price">${best.price_usd.toFixed(2)}</div>
            {buyButton(best)}
          </div>
        </div>

        <div className="billing-grid billing-grid--packs">
          {rest.map((pack) => (
            <div key={pack.id} className="billing-offer">
              <div className="billing-offer-head">
                <span className="billing-offer-name">{pack.name}</span>
                <span className="billing-offer-price">${pack.price_usd.toFixed(2)}</span>
              </div>
              <div className="billing-offer-credits">{pack.credits} credits</div>
              <div className="billing-offer-sub">${perCredit(pack).toFixed(3)} per credit</div>
              <div className="billing-offer-spacer" />
              {buyButton(pack)}
            </div>
          ))}
        </div>
      </>
    );
  };

  const renderPlan = () => (
    <>
      {error ? <div className="billing-error">{error}</div> : null}

      {subscription ? (
        <div className="billing-card" style={{ padding: 18, marginBottom: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span className="billing-current-badge"><Check size={11} /> Active</span>
            <span className="billing-offer-name">{currentTier?.name || subscription.tier_id}</span>
          </div>
          <div className="billing-sub-row">
            <Calendar size={14} />
            {formatPeriodDate(subscription.current_period_start)} – {formatPeriodDate(subscription.current_period_end)}
          </div>
          {currentTier ? (
            <div className="billing-offer-sub" style={{ marginTop: 8 }}>
              ${currentTier.monthly_price_usd.toFixed(2)} / month · {(currentTier.api_markup_rate * 100).toFixed(0)}% markup
            </div>
          ) : null}
          <div className="billing-actions">
            {!confirmCancel ? (
              <button type="button" className="billing-btn billing-btn-danger" onClick={() => setConfirmCancel(true)}>
                Cancel subscription
              </button>
            ) : (
              <>
                <button type="button" className="billing-btn billing-btn-danger" onClick={handleCancelSubscription} disabled={cancelling}>
                  {cancelling ? <Loader2 size={14} className="billing-spin" /> : <AlertTriangle size={14} />} Confirm cancel
                </button>
                <button type="button" className="billing-btn billing-btn-ghost" onClick={() => setConfirmCancel(false)}>Keep plan</button>
              </>
            )}
          </div>
        </div>
      ) : (
        <p className="billing-muted" style={{ marginBottom: 14 }}>
          {balance?.tier_id === 'trial'
            ? 'You are on the trial plan. Subscribe to unlock lower markup and monthly credits.'
            : 'No active subscription. Subscribe to unlock lower markup rates and monthly credits.'}
        </p>
      )}

      {tiers.length === 0 ? (
        <p className="billing-muted">No subscription plans available.</p>
      ) : (
        <div className="billing-grid">
          {tiers.map((tier) => {
            const isCurrent = (subscription?.tier_id || balance?.tier_id) === tier.id;
            const isFeatured = tier.id === FEATURED_TIER_ID && !isCurrent;
            return (
              <div
                key={tier.id}
                className={`billing-offer ${isCurrent ? 'is-current' : ''} ${isFeatured ? 'billing-offer--feature' : ''}`.trim()}
              >
                {isFeatured ? (
                  <div className="billing-feature-badge"><Sparkles size={11} /> Most popular</div>
                ) : null}
                <div className="billing-offer-head">
                  <span className="billing-offer-name">
                    {tier.name}
                    {isCurrent ? <span className="billing-current-badge" style={{ marginLeft: 8 }}><Check size={11} /> Current</span> : null}
                  </span>
                  <span className="billing-offer-price">${tier.monthly_price_usd.toFixed(2)}<span>per month</span></span>
                </div>
                <div className="billing-offer-credits">{tier.included_credits} credits / month</div>
                <div className="billing-offer-sub">
                  {(tier.api_markup_rate * 100).toFixed(0)}% markup{tier.priority_queue ? ' · Priority queue' : ''}
                </div>
                <div className="billing-offer-spacer" />
                {!isCurrent ? (
                  <button
                    type="button"
                    className={`billing-btn ${isFeatured ? 'billing-btn-accent' : 'billing-btn-ghost'}`}
                    disabled={busyId !== null}
                    onClick={() => startCheckout('subscription', tier.id)}
                  >
                    {busyId === tier.id ? <Loader2 size={14} className="billing-spin" /> : <Sparkles size={14} />}
                    {subscription ? 'Change plan' : 'Subscribe'}
                  </button>
                ) : null}
              </div>
            );
          })}
        </div>
      )}
    </>
  );

  return (
    <div className="modal-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) closeBilling(); }}>
      <div className="billing-modal" role="dialog" aria-modal="true" aria-label="Billing and credits">
        <button type="button" className="billing-close" aria-label="Close" onClick={closeBilling}>
          <X size={16} />
        </button>

        {phase === 'pay' && checkout ? (
          <>
            <button type="button" className="billing-back" onClick={() => { setPhase('browse'); setCheckout(null); }}>
              <ArrowLeft size={14} /> Back
            </button>
            <div className="billing-header" style={{ paddingTop: 8 }}>
              <div className="billing-eyebrow">Secure checkout</div>
              <h2 className="billing-title">Complete your purchase</h2>
            </div>
            <div className="billing-checkout">
              <div className="billing-checkout-frame">
                <EmbeddedCheckoutProvider
                  stripe={stripeFor(checkout.publishableKey)}
                  options={{ clientSecret: checkout.clientSecret, onComplete: onCheckoutComplete }}
                >
                  <EmbeddedCheckout />
                </EmbeddedCheckoutProvider>
              </div>
            </div>
          </>
        ) : phase === 'done' ? (
          <div className="billing-centered">
            <div className="billing-success-mark"><Check size={28} /></div>
            <div className="billing-success-title">Purchase complete</div>
            <p className="billing-muted">
              Your credits have been added.{balance ? ` New balance: ${balance.balance_credits.toFixed(2)} credits.` : ''}
            </p>
            <button type="button" className="billing-btn billing-btn-accent" onClick={() => { setPhase('browse'); setTab('wallet'); }}>
              View wallet
            </button>
          </div>
        ) : (
          <>
            <div className="billing-header">
              <div className="billing-eyebrow">Morpheus Wire</div>
              <h2 className="billing-title">Billing &amp; Credits</h2>
              {balance && tab !== 'wallet' ? (
                <div className="billing-balance-pill">
                  <Wallet size={14} />
                  <strong>{balance.balance_credits.toFixed(2)}</strong> credits
                  <span className="billing-tier-chip">{balance.tier_id}</span>
                </div>
              ) : null}
            </div>

            <div className="billing-tabs">
              <button type="button" className={`billing-tab ${tab === 'wallet' ? 'is-active' : ''}`} onClick={() => setTab('wallet')}>
                <Wallet size={14} /> Wallet
              </button>
              <button type="button" className={`billing-tab ${tab === 'credits' ? 'is-active' : ''}`} onClick={() => setTab('credits')}>
                <Zap size={14} /> Buy credits
              </button>
              <button type="button" className={`billing-tab ${tab === 'plan' ? 'is-active' : ''}`} onClick={() => setTab('plan')}>
                <Sparkles size={14} /> Plan
              </button>
              {accessToken ? (
                <button type="button" className="billing-tab" style={{ marginLeft: 'auto' }} onClick={() => loadAll(accessToken)} aria-label="Refresh">
                  <RefreshCw size={14} className={loading ? 'billing-spin' : ''} />
                </button>
              ) : null}
            </div>

            <div className="billing-body">{renderTab()}</div>
          </>
        )}
      </div>
    </div>
  );
}
