import { useEffect, useState } from 'react';
import { Wallet } from 'lucide-react';
import { getEconomyBalance } from '../lib/economyApi';
import { formatCredits } from '../lib/projectSpend';

const REFRESH_VISIBLE_MS = 45_000;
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
      setCredits(balance ? balance.credits : null);
      setLoading(false);
    };

    void tick();
    const onFocus = () => void tick();
    const interval = window.setInterval(() => void tick(), REFRESH_VISIBLE_MS);
    window.addEventListener('focus', onFocus);
    window.addEventListener('morpheus:economy-refresh', onFocus);

    return () => {
      cancelled = true;
      controller.abort();
      window.clearInterval(interval);
      window.removeEventListener('focus', onFocus);
      window.removeEventListener('morpheus:economy-refresh', onFocus);
    };
  }, []);

  const balance = credits ?? 0;
  const isLow = balance > 0 && balance < LOW_BALANCE_THRESHOLD;
  const isEmpty = balance <= 0;
  const balanceLabel = loading && credits == null ? '…' : formatCredits(balance);
  const title = `${formatCredits(balance, 2)} credits in wallet`;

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
