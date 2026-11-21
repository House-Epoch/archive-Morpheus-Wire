import { useCallback, useEffect, useState } from 'react';
import { studio } from './api';
import { sanitizeMaskedConnection, type MaskedUserConnection } from './v2/vaultHelpers.mjs';
import './balances.css';

export const STUDIO_RETURN = 'mw:studio-return';
export const refreshWallet = () => window.dispatchEvent(new Event('studio:connections'));

/**
 * Top bar BYO Connections status pill (`T-17` / PLAN-022).
 * Displays masked provider status (`studio_private.user_connections` via `/v2/connections`)
 * with zero platform wallet, credit-balance, or top-up chrome.
 */
export function Balances({ token }: { token: string }) {
  const [connections, setConnections] = useState<MaskedUserConnection[]>([]);

  const load = useCallback(() => {
    studio<{ connections?: unknown[] }>(token, '/v2/connections')
      .then((res) => {
        const list = Array.isArray(res.connections) ? res.connections : [];
        setConnections(
          list
            .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
            .map(sanitizeMaskedConnection),
        );
      })
      .catch(() => undefined);
  }, [token]);

  useEffect(() => {
    load();
    window.addEventListener('studio:connections', load);
    return () => window.removeEventListener('studio:connections', load);
  }, [load]);

  const active = connections.filter((c) => c.connected);
  const summary =
    active.length === 0
      ? 'BYO Keys'
      : active.length === 1
        ? active[0].key_hint_last4
          ? `${active[0].provider.replace(/_/g, ' ')} · ••••${active[0].key_hint_last4}`
          : active[0].provider.replace(/_/g, ' ')
        : `${active.length} keys connected`;

  return (
    <div className="st-balances" data-testid="byo-connections-status">
      <span className="st-pill" aria-label={`Connections status: ${summary}`}>
        <span className={`st-dot ${active.length ? 'is-connected' : 'is-disconnected'}`} aria-hidden="true" />
        <span className="st-payer-name">{summary}</span>
      </span>
    </div>
  );
}
