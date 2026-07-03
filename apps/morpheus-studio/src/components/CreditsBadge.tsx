import { useEffect, useState } from 'react';
import { formatCredits, getEconomyBalance } from '../lib/economyApi';

const REFRESH_VISIBLE_MS = 60_000;

/** Small green "X,XXX credits" label rendered under the user avatar
 *  trigger. Hides itself when the economy endpoint isn't available so
 *  pre-economy deployments don't see a stale "0 credits" pill. */
export function CreditsBadge() {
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

  if (credits == null) return null;

  return (
    <span className="nav-credits-badge" data-testid="nav-credits-badge" title="Available credits">
      {formatCredits(credits)}
    </span>
  );
}
