import { useEffect, useRef, useState } from 'react';
import type { Services } from './CloudConnectors';
import { SCOPE_LABEL } from './hosts';

type Details = { client_name: string; scopes: string[]; redirect_host: string | null; prior_approval: boolean; issuer?: string };

/**
 * The OAuth consent step for both cloud services. An agent's /authorize sends people here with ?request=…&service=….
 * Early exit: when this person already approved this agent for the same access, it approves at once and returns them
 * to the agent without showing the screen again.
 */
export function Consent({ services, token, request, service, canGrant, termsRoute = 'connectors' }: {
  services: Services; token: string; request: string; service: string | null; canGrant: boolean; termsRoute?: string;
}) {
  const validResources = [services.mcp.mcpUrl, services.sdk?.mcpUrl, services.storyAtom?.mcpUrl].filter((value): value is string => Boolean(value));
  const origin = window.location.origin;
  const resourceIsKnown = service ? validResources.includes(service) : false;
  const [details, setDetails] = useState<Details | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const automatic = useRef(false);

  const call = async (path: string, body?: unknown) => {
    if (!resourceIsKnown) throw Error('This sign-in link names a service Morpheus Wire does not run.');
    const r = await fetch(origin + path, {
      method: body === undefined ? 'GET' : 'POST', cache: 'no-store', referrerPolicy: 'no-referrer',
      headers: { Authorization: 'Bearer ' + token, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(data.error === 'invalid_request' ? 'This sign-in request expired or was already used. Start again from your agent.' : data.error || 'Unable to connect.');
    return data;
  };

  const decide = async (decision: 'allow' | 'deny') => {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const { redirect } = await call('/oauth/consent', { request, decision });
      const url = new URL(redirect);
      // The redirect comes from the stored, validated request, never from this page's address.
      const loopback = url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
      if ((url.protocol !== 'https:' && !loopback) || url.username || url.password || url.hash || url.searchParams.get('iss') !== (details?.issuer || origin)) throw Error('Invalid authorization response.');
      window.location.assign(url.href);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); setBusy(false); }
  };

  useEffect(() => {
    let alive = true;
    void (async () => {
      try {
        if (!/^[A-Za-z0-9_-]{43}$/.test(request)) throw Error('Invalid authorization request.');
        const d = await call('/oauth/requests/' + request) as Details;
        if (!alive) return;
        setDetails(d);
        if (d.prior_approval && canGrant && !automatic.current) { automatic.current = true; void decide('allow'); }
      } catch (e) { if (alive) setError(e instanceof Error ? e.message : String(e)); }
    })();
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request, origin, token, service]);

  if (error) return <p role="alert" className="splash-error" data-testid="consent-error">{error}</p>;
  if (!details) return <p role="status" className="splash-hint">Loading the sign-in request…</p>;
  if (details.prior_approval && canGrant) return <p role="status" className="splash-hint" data-testid="consent-auto">You already approved <b>{details.client_name}</b>. Returning you to it…</p>;
  return (
    <div className="cc-consent" data-testid="consent">
      <p className="splash-hint">Allow <b>{details.client_name}</b> to use your Morpheus Wire account?</p>
      {details.redirect_host ? <p className="splash-hint is-quiet">After you choose, you return to <b>{details.redirect_host}</b>.</p> : null}
      {!canGrant ? <p className="splash-hint">To allow it, <a href={'#/' + termsRoute + '?request=' + encodeURIComponent(request) + '&review_terms=1'}>review the current beta terms</a>. You can deny without accepting them.</p> : null}
      <ul className="splash-terms">{details.scopes.map(s => <li key={s}>{SCOPE_LABEL[s] ?? s}</li>)}</ul>
      <p className="splash-hint is-quiet">You can revoke this on the Connectors page. Your projects stay yours.</p>
      <div className="splash-actions">
        <button type="button" className="splash-link" disabled={busy} onClick={() => void decide('deny')}>Deny</button>
        <button type="button" className="splash-button" disabled={busy || !canGrant} onClick={() => void decide('allow')} data-testid="consent-allow">{busy ? 'Connecting…' : 'Allow'}</button>
      </div>
    </div>
  );
}
