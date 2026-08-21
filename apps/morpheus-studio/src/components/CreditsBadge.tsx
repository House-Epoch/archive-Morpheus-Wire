import { useEffect, useState } from 'react';
import { Wallet } from 'lucide-react';
import { getEconomyBalance } from '../lib/economyApi';
import { formatCredits } from '../lib/projectSpend';

// Per-item media charges settle while a job is running. Keep the wallet close
// to those settlements without polling while the Studio tab is hidden.
const REFRESH_VISIBLE_MS = 10_000;
const LOW_BALANCE_THRESHOLD = 5;

interface CreditsBadgeProps {
  onClick?(): void;
}

/**
 * Top-bar wallet readout (project selection + studio chrome).
 * Read-only display of credits available in the wallet — not project spend.
 */
export function CreditsBadge({ onClick }: CreditsBadgeProps) {
  const [credits, setCredits] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();

    const tick = async () => {
      const balance = await getEconomyBalance(controller.signal);
      if (cancelled) return;
      // getEconomyBalance returns null on ANY failure (abort, network,
      // 5xx). Keep the last known balance instead of clobbering it —
      // otherwise a transient blip renders as "0 credits" and reads as
      // "you're out of credits".
      setCredits((prev) => (balance ? balance.credits : prev));
      setLoading(false);
    };

    void tick();
    const onFocus = () => void tick();
    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') void tick();
    };
    const interval = window.setInterval(() => {
      if (document.visibilityState === 'visible') void tick();
    }, REFRESH_VISIBLE_MS);
    window.addEventListener('focus', onFocus);
    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('morpheus:economy-refresh', onFocus);

    return () => {
      cancelled = true;
      controller.abort();
      window.clearInterval(interval);
      window.removeEventListener('focus', onFocus);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('morpheus:economy-refresh', onFocus);
    };
  }, []);

  const balance = credits ?? 0;
  const isLow = credits !== null && balance > 0 && balance < LOW_BALANCE_THRESHOLD;
  // Only style as empty when we have a confirmed zero — an unknown balance
  // (fetch never succeeded) must not look like an empty wallet.
  const isEmpty = credits !== null && balance <= 0;
  const balanceLabel =
    credits == null ? (loading ? '…' : '—') : formatCredits(balance);
  const title =
    credits == null
      ? 'Balance unavailable right now'
      : `${formatCredits(balance, 2)} credits in wallet`;

  const className = [
    'nav-credits-wallet',
    isLow ? 'is-low' : '',
    isEmpty ? 'is-empty' : '',
    loading ? 'is-loading' : '',
  ]
    .filter(Boolean)
    .join(' ');

  const content = (
    <>
      <Wallet size={14} aria-hidden="true" className="nav-credits-wallet-icon" />
      <span className="nav-credits-wallet-value" data-testid="nav-credits-balance">
        {balanceLabel}
      </span>
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        className={className}
        data-testid="nav-credits-badge"
        title={title}
        aria-label={`${title}. Open wallet and billing.`}
        onClick={onClick}
      >
        {content}
      </button>
    );
  }

  return (
    <span className={className} data-testid="nav-credits-badge" title={title} aria-label={title}>
      {content}
    </span>
  );
}
