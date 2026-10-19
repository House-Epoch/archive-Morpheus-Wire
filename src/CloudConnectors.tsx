import './cloud-connectors.css';
import { useCallback, useEffect, useState } from 'react';
import type { CloudService } from './config';

export type Services = { story_atom: CloudService; morpheus_wire: CloudService; authorizationOrigin: string };
type Connection = { id: string; client_name: string; scopes: string[]; revoked_at: string | null; resources: string[] };

/** The gateway lists the two connectors; Story Atom owns their shared authorizations. */
export function CloudConnectors({ services, token }: { services: Services; token: string }) {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [copied, setCopied] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const call = useCallback(async (path: string, body?: unknown) => {
    const response = await fetch(path, {
      method: body === undefined ? 'GET' : 'POST', cache: 'no-store', referrerPolicy: 'no-referrer',
      headers: { Authorization: 'Bearer ' + token, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || 'Unable to read authorizations.');
    return result;
  }, [token]);
  const refresh = useCallback(async () => {
    const result = await call('/oauth/connections');
    setConnections(result.connections);
  }, [call]);
  useEffect(() => { void refresh().catch(e => setError(e.message)); }, [refresh]);
  const copy = async (value: string, name: string) => {
    try { await navigator.clipboard.writeText(value); setCopied(name); } catch { setError('Select the address and copy it.'); }
  };
  const revoke = async (id: string) => {
    if (busy) return;
    setBusy(true); setError('');
    try { await call('/oauth/connections/revoke', { id }); await refresh(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Unable to revoke authorization.'); }
    finally { setBusy(false); }
  };
  return <div className="cloud-connectors" data-testid="cloud-connectors">
    <section className="cc-panel">
      <h3>Connect your agent</h3>
      <p className="cc-note">Add Story Atom and Morpheus Wire as separate MCP connectors. Both sign in here.</p>
      {[services.story_atom, services.morpheus_wire].map(service => <div key={service.name} className="cc-panel">
        <h3>{service.name}</h3>
        <div className="cc-copy">
          <input aria-label={service.name + ' MCP address'} value={service.mcpUrl} readOnly onFocus={event => event.currentTarget.select()} />
          <button className="splash-button" onClick={() => void copy(service.mcpUrl, service.name)}>{copied === service.name ? 'Copied' : 'Copy address'}</button>
        </div>
      </div>)}
    </section>
    <section className="cc-panel">
      <h3>Authorizations</h3>
      {connections.filter(connection => !connection.revoked_at).map(connection => <div key={connection.id} className="cc-row">
        <span>{connection.client_name}</span>
        <button className="splash-link" disabled={busy} onClick={() => void revoke(connection.id)}>Revoke</button>
      </div>)}
      {!connections.some(connection => !connection.revoked_at) && <p className="cc-note">No active authorizations.</p>}
    </section>
    {error && <p role="alert" className="splash-error">{error}</p>}
  </div>;
}
