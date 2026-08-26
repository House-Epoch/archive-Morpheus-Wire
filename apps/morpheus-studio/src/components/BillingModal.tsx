import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { loadStripe, type Stripe } from '@stripe/stripe-js';
import { EmbeddedCheckoutProvider, EmbeddedCheckout } from '@stripe/react-stripe-js';
import {
  Activity,
  AlertTriangle,
  ArrowDownLeft,
  ArrowLeft,
  ArrowUpRight,
  Calendar,
  Check,
  Clapperboard,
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
  formatCr,
  getBalance,
  getOrder,
  getPaymentConfig,
  getSubscription,
  getUsageHistory,
  listCreditPacks,
  listSubscriptionTiers,
  listTransactions,
  type ActiveSubscription,
  type CreditPack,
  type CreditTransaction,
  type SubscriptionTier,
  type UsageHistory,
  type UsageJobEntry,
  type WalletBalance,
} from '../lib/economyApi';
import type { BillingTab } from '../store';
import './BillingModal.css';
import { useOverlayLock } from '../hooks/useOverlayLock';

type Tab = BillingTab;
type Phase = 'browse' | 'pay' | 'done';

// Featured plan — gold "Most popular" treatment. Mirrors config.ts where
// Creator is the featured pricing tier.
const FEATURED_TIER_ID = 'creator';

const TXN_LABELS: Record<string, string> = {
  pack_purchase: 'Credits bought',
  subscription_grant: 'Monthly credits',
  trial_grant: 'Trial credits',
  job_hold: 'Set aside for a render',
  job_settle: 'Render charge',
  job_refund: 'Refund',
  refund: 'Refund',
  hold_release: 'Returned to your balance',
  // Historical only. Opening a project now just checks the balance and moves
  // nothing (core/economy.require_project_open_balance), so no new rows of this
  // kind are written — but old reserves still sit in ledgers and need a label.
  project_open: 'Set aside for a project',
  expiry: 'Credits expired',
  manual_grant: 'Credits granted',
  admin_grant: 'Credits granted',
  admin_debit: 'Credits removed',
};

/** One human line under the kind label. Prefers the server's enrichment
 *  (stage + project name); falls back to the stored description, but never
 *  shows a raw machine job reference — those are derived into a stage name
 *  and the raw string moves to the row tooltip. */
function txnDetail(txn: CreditTransaction): string | null {
  const stage = (txn.stage_label || '').trim();
  const project = (txn.project_name || '').trim();
  if (stage || project) {
    return [stage, project].filter(Boolean).join(' · ');
  }
  const desc = (txn.description || '').trim();
  if (!desc) return null;
  // Legacy rows: "Pre-flight hold for job <proj_ulid>:<job_key>" etc.
  const rawJobRef = desc.match(/for job\s+(\S+)$/i);
  if (rawJobRef) {
    const jobKey = rawJobRef[1].split(':').pop() || '';
    const pretty = jobKey.replace(/[_-]+/g, ' ').trim();
    return pretty ? pretty.charAt(0).toUpperCase() + pretty.slice(1) : null;
  }
  return desc;
}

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

// Mirrors the pipeline phase vocabulary used by the worker's usage_jobs rows
// (phase = "phase_N"). Unknown phases fall back to a prettified job key.
const USAGE_PHASE_LABELS: Record<string, string> = {
  phase_1: 'Reading your script',
  phase_2: 'Filling in the shots',
  phase_3: 'Directing the shots',
  phase_4: 'Reference images',
  phase_5: 'Frame images',
  phase_6: 'Video',
};

// Worker job keys → human stage names (mirrors core/economy.py STAGE_LABELS).
const USAGE_JOB_KEY_LABELS: Record<string, string> = {
  reference_build: 'Reference renders',
  frame_generation: 'Frame renders',
  video_generation: 'Video renders',
  script_generation: 'Script',
  page_generation: 'Page renders',
  skeleton_generation: 'Outline',
  entity_generation: 'Cast & locations',
};

function usageJobLabel(job: UsageJobEntry): string {
  const phase = String(job.phase || '');
  if (USAGE_PHASE_LABELS[phase]) return USAGE_PHASE_LABELS[phase];
  const key = String(job.job_key || '');
  if (USAGE_JOB_KEY_LABELS[key]) return USAGE_JOB_KEY_LABELS[key];
  const pretty = key.replace(/[_-]+/g, ' ').trim();
  return pretty ? pretty.charAt(0).toUpperCase() + pretty.slice(1) : phase || 'Pipeline run';
}

function formatTokens(count: number): string {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M`;
  if (count >= 1_000) return `${(count / 1_000).toFixed(1)}k`;
  return String(count);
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
  const [usage, setUsage] = useState<UsageHistory | null>(null);
  const [usageLoading, setUsageLoading] = useState(false);
  const [usageLoadingMore, setUsageLoadingMore] = useState(false);
  const [packs, setPacks] = useState<CreditPack[]>([]);
  const [tiers, setTiers] = useState<SubscriptionTier[]>([]);
  const [subscription, setSubscription] = useState<ActiveSubscription | null>(null);
  const [loading, setLoading] = useState(true);

  const [checkout, setCheckout] = useState<{ clientSecret: string; publishableKey: string; orderId: string } | null>(null);
  // null = unknown (assume enabled so we never hide a working button);
  // false = provider not configured (alpha: Stripe deferred).
  const [paymentsEnabled, setPaymentsEnabled] = useState<boolean | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const pollRef = useRef<number | null>(null);
  const unmountedRef = useRef(false);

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
      getPaymentConfig(o).catch(() => null),
    ])
      .then(([b, p, t, sub, txns, config]) => {
        setBalance(b);
        setPacks(p);
        setTiers((t as SubscriptionTier[]).filter((tier) => tier.monthly_price_usd > 0));
        setSubscription(sub);
        setTransactions(txns);
        setHasMore(txns.length >= 25);
        setPaymentsEnabled(config ? Boolean(config.enabled) : null);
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
    setUsage(null);
    loadAll(token);
  }, [open, billing.tab, loadAll]);

  useEffect(() => {
    unmountedRef.current = false;
    return () => {
      // Also flag unmount: an order-status request in flight at unmount
      // would otherwise re-arm a fresh timer after this cleanup cleared
      // the current one, polling the API for the rest of the session.
      unmountedRef.current = true;
      if (pollRef.current) window.clearTimeout(pollRef.current);
    };
  }, []);

  const refreshBalance = useCallback(() => {
    if (!accessToken) return;
    Promise.all([
      getBalance(opts),
      getSubscription(opts),
      listTransactions(opts, { limit: 25 }),
      listCreditPacks(opts),
    ])
      .then(([b, sub, txns, quotedPacks]) => {
        setBalance(b);
        setSubscription(sub);
        setTransactions(txns);
        setPacks(quotedPacks);
        setHasMore(txns.length >= 25);
      })
      .catch(() => undefined);
  }, [accessToken, opts]);

  useEffect(() => {
    if (!open || !accessToken) return;
    let billingState = '';
    let orderId = '';
    try {
      const raw = window.sessionStorage.getItem('mw_billing_return');
      if (raw) {
        const parsed = JSON.parse(raw) as { billing?: string; orderId?: string };
        billingState = String(parsed.billing || '');
        orderId = String(parsed.orderId || '');
        window.sessionStorage.removeItem('mw_billing_return');
      }
    } catch {
      window.sessionStorage.removeItem('mw_billing_return');
    }
    if (billingState === 'cancelled') {
      setError('Checkout was cancelled. Your card was not charged.');
      return;
    }
    if (billingState !== 'success' || !orderId) return;
    let attempts = 0;
    const poll = () => {
      attempts += 1;
      getOrder(orderId, { accessToken })
        .then((order) => {
          if (unmountedRef.current) return;
          if (order.status === 'succeeded') {
            setPhase('done');
            refreshBalance();
          } else if (order.status === 'failed' || order.status === 'cancelled') {
            setError(order.failure_reason || 'That payment did not go through.');
          } else if (attempts < 20) {
            pollRef.current = window.setTimeout(poll, 1200);
          } else {
            setError('Still processing — your balance will update shortly.');
          }
        })
        .catch(() => {
          if (unmountedRef.current) return;
          if (attempts < 20) {
            pollRef.current = window.setTimeout(poll, 1500);
          } else {
            setError(
              'Payment received. Confirming is taking a moment — your balance will update on its own, so please do not pay again.',
            );
          }
        });
    };
    poll();
  }, [open, accessToken, refreshBalance]);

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

  // Usage loads lazily the first time the tab is shown (it joins three
  // tables server-side — no reason to pay for it when the user only wants
  // to buy credits).
  useEffect(() => {
    if (!open || tab !== 'usage' || !accessToken || usage || usageLoading) return;
    setUsageLoading(true);
    getUsageHistory(opts, { limit: 20 })
      .then(setUsage)
      .catch(() => setUsage(null))
      .finally(() => setUsageLoading(false));
  }, [open, tab, accessToken, usage, usageLoading, opts]);

  const loadMoreUsage = useCallback(() => {
    if (!accessToken || !usage?.has_more || usageLoadingMore) return;
    setUsageLoadingMore(true);
    getUsageHistory(opts, { limit: 20, offset: usage.jobs.length })
      .then((next) => {
        setUsage((prev) => prev ? { ...next, jobs: [...prev.jobs, ...next.jobs] } : next);
      })
      .catch(() => undefined)
      .finally(() => setUsageLoadingMore(false));
  }, [accessToken, opts, usage, usageLoadingMore]);

  const startCheckout = useCallback(
    async (kind: 'pack' | 'subscription', id: string) => {
      setBusyId(id);
      setError(null);
      try {
        const session = kind === 'pack'
          ? await createPackCheckout(id, opts)
          : await createSubscriptionCheckout(id, opts);
        if (session.checkout_url) {
          window.location.assign(session.checkout_url);
          return;
        }
        if (!session.client_secret || !session.publishable_key) {
          throw new Error("We couldn't open checkout. Try again.");
        }
        setCheckout({
          clientSecret: session.client_secret,
          publishableKey: session.publishable_key,
          orderId: session.order_id,
        });
        setPhase('pay');
      } catch (err) {
        setError(err instanceof Error ? err.message : "Checkout didn't go through. Try again.");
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
          if (unmountedRef.current) return;
          if (order.status === 'succeeded') {
            setPhase('done');
            refreshBalance();
          } else if (order.status === 'failed' || order.status === 'cancelled') {
            setError(order.failure_reason || 'That payment did not go through.');
            setPhase('browse');
          } else if (attempts < 20) {
            pollRef.current = window.setTimeout(poll, 1200);
          } else {
            setError('Still processing — your balance will update shortly.');
            setPhase('browse');
          }
        })
        .catch(() => {
          if (unmountedRef.current) return;
          if (attempts < 20) {
            pollRef.current = window.setTimeout(poll, 1500);
          } else {
            // The card may already be charged; going silent here parked the
            // UI on the checkout frame forever and invited a re-purchase.
            setError(
              'Payment received. Confirming is taking a moment — your balance will update on its own, so please do not pay again.',
            );
            setPhase('browse');
          }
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
      setError(err instanceof Error ? err.message : 'Could not cancel your plan. Try again.');
    } finally {
      setCancelling(false);
    }
  }, [opts, refreshBalance]);

  const currentTier = useMemo(
    () => tiers.find((t) => t.id === (subscription?.tier_id || balance?.tier_id)),
    [tiers, subscription, balance],
  );

  useOverlayLock('billing', open);

  if (!open) return null;

  const renderTab = () => {
    if (!accessToken) {
      return <p className="billing-muted" style={{ padding: '24px 0' }}>Sign in to see your billing and buy credits.</p>;
    }
    if (tab === 'usage') return renderUsage();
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
          {formatCr(balance?.balance_credits ?? 0)} <span>credits</span>
        </div>
        {balance?.usd_per_credit ? (
          <div className="billing-muted" style={{ marginTop: 4 }}>
            {`About $${((balance.balance_credits ?? 0) * balance.usd_per_credit).toFixed(2)} · $${
              balance.usd_per_credit >= 0.01
                ? balance.usd_per_credit.toFixed(2)
                : balance.usd_per_credit.toFixed(4)
            } per credit`}
          </div>
        ) : null}
        <div className="billing-lifetime">
          <div className="billing-stat">
            <span className="billing-stat-label">Purchased</span>
            <span className="billing-stat-value">{formatCr(balance?.lifetime_purchased ?? 0)}</span>
          </div>
          <div className="billing-stat">
            <span className="billing-stat-label">Spent</span>
            <span className="billing-stat-value">{formatCr(balance?.lifetime_spent ?? 0)}</span>
          </div>
          <div className="billing-stat">
            <span className="billing-stat-label">Granted</span>
            <span className="billing-stat-value">{formatCr(balance?.lifetime_granted ?? 0)}</span>
          </div>
        </div>
        <button type="button" className="billing-btn billing-btn-accent" style={{ marginTop: 16 }} onClick={() => setTab('credits')}>
          <CreditCard size={15} /> Add credits
        </button>
      </div>

      <div className="billing-section-label">History</div>
      {transactions.length === 0 ? (
        <p className="billing-muted">Nothing here yet.</p>
      ) : (
        <div>
          {transactions.map((txn) => {
            const isCredit = txn.credits > 0;
            return (
              <div key={txn.id} className="billing-txn">
                <div className={`billing-txn-icon ${isCredit ? 'is-credit' : 'is-debit'}`}>
                  {isCredit ? <ArrowDownLeft size={15} /> : <ArrowUpRight size={15} />}
                </div>
                <div className="billing-txn-main" title={txn.description || undefined}>
                  <div className="billing-txn-kind">{TXN_LABELS[txn.kind] || txn.kind.replace(/_/g, ' ')}</div>
                  <div className="billing-txn-meta">{formatTxnDate(txn.created_at)}</div>
                  {txnDetail(txn) ? <div className="billing-txn-desc">{txnDetail(txn)}</div> : null}
                </div>
                <div className={`billing-txn-amount ${isCredit ? 'is-credit' : 'is-debit'}`}>
                  {isCredit ? '+' : ''}{formatCr(txn.credits)}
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

  const renderUsage = () => {
    if ((loading || usageLoading) && !usage) {
      return <div className="billing-loading"><Loader2 size={15} className="billing-spin" /> Loading usage…</div>;
    }
    const summary = usage?.summary;
    return (
      <>
        <div className="billing-usage-summary">
          <div className="billing-usage-tile">
            <span className="billing-stat-label">This month</span>
            <span className="billing-usage-tile-value">{formatCr(summary?.month_credits ?? 0)}</span>
            <span className="billing-usage-tile-sub">credits · {summary?.month_jobs ?? 0} jobs</span>
          </div>
          <div className="billing-usage-tile">
            <span className="billing-stat-label">Render cost</span>
            <span className="billing-usage-tile-value">${(summary?.month_cost_usd ?? 0).toFixed(2)}</span>
            <span className="billing-usage-tile-sub">this month</span>
          </div>
          <div className="billing-usage-tile">
            <span className="billing-stat-label">On hold</span>
            <span className="billing-usage-tile-value">{formatCr(summary?.pending_credits ?? 0)}</span>
            <span className="billing-usage-tile-sub">running jobs</span>
          </div>
        </div>

        <div className="billing-section-label">What you spent it on</div>
        {!usage || usage.jobs.length === 0 ? (
          <p className="billing-muted">
            Nothing yet. Once you render something, what it cost shows up here.
          </p>
        ) : (
          <div>
            {usage.jobs.map((job) => {
              const credits = job.credits_charged;
              return (
                <div key={job.usage_job_id} className="billing-txn billing-usage-row">
                  <div className={`billing-txn-icon ${job.hold_status === 'released' ? 'is-credit' : 'is-debit'}`}>
                    {job.media_calls > 0 ? <Clapperboard size={15} /> : <Activity size={15} />}
                  </div>
                  <div className="billing-txn-main">
                    <div className="billing-txn-kind">
                      {job.project_name || 'Untitled project'}
                      <span className="billing-usage-phase">{usageJobLabel(job)}</span>
                    </div>
                    <div className="billing-txn-meta">
                      {job.started_at ? formatTxnDate(job.started_at) : '—'}
                      {' · '}{job.calls} calls
                      {job.total_tokens > 0 ? ` · ${formatTokens(job.total_tokens)} tokens` : ''}
                      {job.media_calls > 0 ? ` · ${job.media_calls} media` : ''}
                    </div>
                    <div className="billing-txn-desc">Render cost ${job.cost_usd.toFixed(3)}</div>
                  </div>
                  <div className="billing-usage-charge">
                    {job.hold_status === 'held' ? (
                      <>
                        <span className="billing-txn-amount is-debit">{formatCr(credits ?? 0)}</span>
                        <span className="billing-usage-badge is-pending">Held</span>
                      </>
                    ) : job.hold_status === 'released' ? (
                      <>
                        <span className="billing-txn-amount is-credit">0</span>
                        <span className="billing-usage-badge is-refunded">Refunded</span>
                      </>
                    ) : credits != null ? (
                      <span className="billing-txn-amount is-debit">-{formatCr(credits)}</span>
                    ) : (
                      <>
                        <span className="billing-txn-amount">{formatCr(job.estimated_credits)}</span>
                        <span className="billing-usage-badge">Est.</span>
                      </>
                    )}
                  </div>
                </div>
              );
            })}
            {usage.has_more ? (
              <button type="button" className="billing-btn billing-btn-ghost billing-btn-full" onClick={loadMoreUsage} disabled={usageLoadingMore}>
                {usageLoadingMore ? <Loader2 size={13} className="billing-spin" /> : null} Load more
              </button>
            ) : null}
          </div>
        )}
      </>
    );
  };

  const renderCredits = () => {
    if (packs.length === 0) {
      return (
        <>
          {error ? <div className="billing-error">{error}</div> : null}
          <p className="billing-muted">No credit packs right now.</p>
        </>
      );
    }

    const perCredit = (p: CreditPack) => p.price_usd / p.credits;
    const best = packs.reduce((a, b) => (perCredit(b) < perCredit(a) ? b : a), packs[0]);
    const worst = packs.reduce((a, b) => (perCredit(b) > perCredit(a) ? b : a), packs[0]);
    const savePct = Math.round((1 - perCredit(best) / perCredit(worst)) * 100);
    const rest = packs.filter((p) => p.id !== best.id);
    const subscriberDiscountPct = Math.round(
      Math.max(0, Number(best.subscriber_discount_pct || 0)) * 100,
    );
    const pricingTierName = tiers.find((tier) => tier.id === best.pricing_tier_id)?.name
      || best.pricing_tier_id;
    const creditLabel = (pack: CreditPack) => {
      const base = Number(pack.base_credits || 0);
      return base > 0 && pack.credits > base
        ? `${pack.credits} credits · ${base} at PAYG`
        : `${pack.credits} credits`;
    };

    const buyButton = (pack: CreditPack) => (
      <button
        type="button"
        className="billing-btn billing-btn-accent"
        disabled={busyId !== null || paymentsEnabled === false}
        title={paymentsEnabled === false ? 'Buying credits is temporarily unavailable.' : undefined}
        onClick={() => startCheckout('pack', pack.id)}
      >
        {busyId === pack.id ? <Loader2 size={14} className="billing-spin" /> : <Zap size={14} />} Buy
      </button>
    );

    return (
      <>
        {error ? <div className="billing-error">{error}</div> : null}
        {paymentsEnabled === false ? (
          <p className="billing-muted">
            Purchases open after alpha. Alpha testers receive credit grants from the team — the
            packs below show what will be available at launch.
          </p>
        ) : null}

        {subscriberDiscountPct > 0 ? (
          <p className="billing-muted">
            Your {pricingTierName} rate is applied automatically: packs cost
            {' '}<strong>{subscriberDiscountPct}% less per credit</strong>, while the
            minimum checkout remains $9.99.
          </p>
        ) : null}

        <div className="billing-feature">
          <div className="billing-feature-info">
            {subscriberDiscountPct > 0 ? (
              <div className="billing-feature-badge">
                <Sparkles size={11} /> {pricingTierName} subscriber rate
              </div>
            ) : null}
            {subscriberDiscountPct <= 0 && savePct > 0 ? (
              <div className="billing-feature-badge">
                <Sparkles size={11} /> Best value · save {savePct}%
              </div>
            ) : null}
            <div className="billing-feature-name">{best.name}</div>
            <div className="billing-feature-meta">
              {creditLabel(best)} · ${perCredit(best).toFixed(3)} per credit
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
              <div className="billing-offer-credits">{creditLabel(pack)}</div>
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
            ? 'You are on the free trial. Pick a plan for better rates and credits every month.'
            : 'You are not on a plan yet. Pick one for better rates and credits every month.'}
        </p>
      )}

      {tiers.length === 0 ? (
        <p className="billing-muted">No plans right now.</p>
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
                    disabled={busyId !== null || paymentsEnabled === false}
                    title={paymentsEnabled === false ? 'Plans are temporarily unavailable.' : undefined}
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
              Your credits have been added.{balance ? ` New balance: ${formatCr(balance.balance_credits)} credits.` : ''}
            </p>
            <button type="button" className="billing-btn billing-btn-accent" onClick={() => { setPhase('browse'); setTab('wallet'); }}>
              View wallet
            </button>
          </div>
        ) : (
          <>
            <div className="billing-header">
              <div className="billing-eyebrow">Morpheus Wire</div>
              <h2 className="billing-title">Billing</h2>
              {balance && tab !== 'wallet' ? (
                <div className="billing-balance-pill">
                  <Wallet size={14} />
                  <strong>{formatCr(balance.balance_credits)}</strong> credits
                  <span className="billing-tier-chip">{balance.tier_id}</span>
                </div>
              ) : null}
            </div>

            <div className="billing-tabs">
              <button type="button" className={`billing-tab ${tab === 'wallet' ? 'is-active' : ''}`} onClick={() => setTab('wallet')}>
                <Wallet size={14} /> Wallet
              </button>
              <button type="button" className={`billing-tab ${tab === 'usage' ? 'is-active' : ''}`} onClick={() => setTab('usage')}>
                <Activity size={14} /> Usage
              </button>
              <button type="button" className={`billing-tab ${tab === 'credits' ? 'is-active' : ''}`} onClick={() => setTab('credits')}>
                <Zap size={14} /> Buy credits
              </button>
              <button type="button" className={`billing-tab ${tab === 'plan' ? 'is-active' : ''}`} onClick={() => setTab('plan')}>
                <Sparkles size={14} /> Plan
              </button>
              {accessToken ? (
                <button type="button" className="billing-tab" style={{ marginLeft: 'auto' }} onClick={() => { setUsage(null); loadAll(accessToken); }} aria-label="Refresh">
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
