import { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { studio } from '../cloud-studio/studio/api';

const POLL_MS = 3000;
const GIVE_UP_MS = 5 * 60 * 1000;
const TOKEN = 'local';

type ConnectorStatus = { connected: boolean };

/**
 * One-time Morpheus connection for the local shell. The operator runs the OAuth
 * flow (DCR + PKCE against morpheuswire.io) and opens the consent page in the
 * system browser itself; this button starts it and reflects the operator's status.
 */
export function ConnectMorpheusButton() {
  const [connected, setConnected] = useState<boolean | null>(null);
  const [pending, setPending] = useState(false);
  const startedAt = useRef(0);

  const read = useCallback(async () => {
    try {
      const status = await studio<ConnectorStatus>(TOKEN, '/connector/status');
      setConnected(Boolean(status.connected));
      if (status.connected) setPending(false);
    } catch { setConnected((prev) => prev ?? false); }
  }, []);

  useEffect(() => {
    let cancelled = false;
    studio<ConnectorStatus>(TOKEN, '/connector/status')
      .then((status) => { if (!cancelled) setConnected(Boolean(status.connected)); })
      .catch(() => { if (!cancelled) setConnected(false); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => {
      if (Date.now() - startedAt.current > GIVE_UP_MS) { setPending(false); return; }
      void read();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [pending, read]);

  const connect = async () => {
    try {
      await studio<{ authorize_url: string; service: string }>(TOKEN, '/connector/start', { method: 'POST', body: JSON.stringify({}) });
      startedAt.current = Date.now();
      setPending(true);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not start the Morpheus connection.');
    }
  };

  if (connected === null) return null;
  return (
    <button type="button" className="studio-pill" onClick={connected ? undefined : () => void connect()}
      disabled={pending && !connected}
      title={connected ? 'Morpheus is connected' : 'Connect this computer to Morpheus'} data-testid="topbar-morpheus">
      <span className={`studio-dot is-${connected ? 'good' : 'warn'}`} aria-hidden="true" />
      {connected ? 'Morpheus connected' : pending ? 'Waiting for Morpheus…' : 'Connect Morpheus'}
    </button>
  );
}
