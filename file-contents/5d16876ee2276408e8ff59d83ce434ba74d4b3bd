import { useEffect, useState } from 'react';
import { api } from './config';

/**
 * The cloud services accept only Story Atom tokens, so the signed-in session is exchanged at /oauth/session for a
 * short-lived one, renewed a minute before it lapses. Null until the exchange answers; an error says why it failed.
 */
export function useCloudToken(session: string | null, accepted: boolean) {
  const [cloud, setCloud] = useState<{ token: string | null; error: string }>({ token: null, error: '' });
  useEffect(() => {
    if (!session || !accepted) { setCloud({ token: null, error: '' }); return; }
    let live = true;
    let timer: number | undefined;
    const exchange = async () => {
      try {
        const r = await api<{ access_token: string; expires_in: number }>('/oauth/session', { body: {}, token: session });
        if (!live) return;
        setCloud({ token: r.access_token, error: '' });
        timer = window.setTimeout(() => void exchange(), Math.max(30, r.expires_in - 60) * 1000);
      } catch (e) {
        if (live) setCloud({ token: null, error: e instanceof Error ? e.message : String(e) });
      }
    };
    void exchange();
    return () => { live = false; window.clearTimeout(timer); };
  }, [session, accepted]);
  return cloud;
}
