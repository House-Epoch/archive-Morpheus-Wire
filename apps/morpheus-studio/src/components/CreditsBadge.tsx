import { useEffect, useState } from 'react';
import { getEconomyBalance } from '../lib/economyApi';

const REFRESH_VISIBLE_MS = 60_000;

interface CreditsBadgeProps {
  onClick?(): void;
}

/** Tiny wallet balance shown in the topbar. Falls back to zero when the
 *  economy endpoint is unavailable so the control keeps a stable footprint. */
export function CreditsBadge({ onClick }: CreditsBadgeProps) {
  const [credits, setCredits] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();

    const tick = async () => {
      const balance = await getEconomyBalance(controller.signal);
      if (cancelled) return;
      setCredits(balance ? balance.credits : null);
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

  const value = credits ?? 0;
  const shortLabel = `cr: ${value.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
  const title = `${value.toLocaleString('en-US', { maximumFractionDigits: 2 })} credits available`;
  const content = <span>{shortLabel}</span>;

  if (onClick) {
    return (
      <button
        type="button"
        className="nav-credits-badge"
        data-testid="nav-credits-badge"
        title={title}
        aria-label={`${title}. Open billing and credits.`}
        onClick={onClick}
      >
        {content}
      </button>
    );
  }

  return (
    <span
      className="nav-credits-badge"
      data-testid="nav-credits-badge"
      title={title}
      aria-label={title}
    >
      {content}
    </span>
  );
}
