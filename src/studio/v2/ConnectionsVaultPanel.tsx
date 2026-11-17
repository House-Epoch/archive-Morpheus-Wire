import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { studio } from '../api';
import {
  BYO_PROVIDERS,
  BYO_PROVIDER_META,
  buildVaultWritePayload,
  formatMaskedHint,
  sanitizeMaskedConnection,
  scanForForbiddenVaultOrWalletData,
  type ByoProviderId,
  type MaskedUserConnection,
} from './vaultHelpers.mjs';

export type VaultActivityEntry = {
  id: string;
  at: string;
  provider: ByoProviderId;
  action: 'added' | 'rotated' | 'removed' | 'verified';
  summary: string;
};

type Props = {
  token: string;
  initialConnections?: MaskedUserConnection[];
  onConnectionsChange?: (connections: MaskedUserConnection[]) => void;
};

/**
 * 100% BYO Connections & Keys vault UI (`studio_private.user_connections`).
 * Write-only secret entry; readback displays masked `keyHintLast4` and status only.
 * Zero credit-budget, wallet, or billing-ledger chrome.
 */
export function ConnectionsVaultPanel({ token, initialConnections, onConnectionsChange }: Props) {
  const [connections, setConnections] = useState<MaskedUserConnection[]>(() =>
    (initialConnections ?? []).map(sanitizeMaskedConnection),
  );
  const [loading, setLoading] = useState(!initialConnections);
  const [busyProvider, setBusyProvider] = useState<ByoProviderId | null>(null);
  const [editingProvider, setEditingProvider] = useState<ByoProviderId | null>(null);
  const [secretInput, setSecretInput] = useState('');
  const [cliRefInput, setCliRefInput] = useState('');
  const [labelInput, setLabelInput] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [activity, setActivity] = useState<VaultActivityEntry[]>([]);

  const applyConnections = useCallback(
    (rawList: unknown[]) => {
      const scan = scanForForbiddenVaultOrWalletData(rawList);
      if (!scan.valid) {
        setError('Blocked unsafe connection response.');
        return;
      }
      const next = rawList
        .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
        .map(sanitizeMaskedConnection);
      setConnections(next);
      onConnectionsChange?.(next);
    },
    [onConnectionsChange],
  );

  const loadConnections = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await studio<{ connections?: unknown[] }>(token, '/v2/connections');
      applyConnections(Array.isArray(res.connections) ? res.connections : []);
    } catch {
      // Offline/unconfigured endpoint falls back to current masked state without clearing user view.
      setError('Connections vault service is currently unreachable.');
    } finally {
      setLoading(false);
    }
  }, [token, applyConnections]);

  useEffect(() => {
    if (initialConnections) return;
    void loadConnections();
  }, [initialConnections, loadConnections]);

  const recordActivity = (provider: ByoProviderId, action: VaultActivityEntry['action'], summary: string) => {
    const safeScan = scanForForbiddenVaultOrWalletData({ summary });
    if (!safeScan.valid) return;
    setActivity((prev) => [
      { id: `${provider}_${Date.now()}`, at: new Date().toISOString(), provider, action, summary },
      ...prev.slice(0, 19),
    ]);
  };

  const openEditor = (provider: ByoProviderId) => {
    setEditingProvider(provider);
    setSecretInput('');
    setCliRefInput('');
    setLabelInput('');
    setError(null);
    setNotice(null);
  };

  const saveConnection = async (e: FormEvent, provider: ByoProviderId) => {
    e.preventDefault();
    setError(null);
    setNotice(null);

    let writePayload: Record<string, unknown>;
    try {
      writePayload = buildVaultWritePayload({
        provider,
        plaintextSecret: secretInput,
        cliCommandRef: cliRefInput,
        label: labelInput,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid connection input.');
      return;
    }

    const existing = connections.find((c) => c.provider === provider);
    setBusyProvider(provider);
    // Clear sensitive input immediately so no plaintext secret lingers in component state.
    setSecretInput('');

    try {
      const res = await studio<{ connection?: Record<string, unknown>; connections?: unknown[] }>(
        token,
        '/v2/connections',
        { method: 'PUT', body: JSON.stringify(writePayload) },
      );
      if (Array.isArray(res.connections)) {
        applyConnections(res.connections);
      } else if (res.connection) {
        const masked = sanitizeMaskedConnection(res.connection);
        const scan = scanForForbiddenVaultOrWalletData(masked);
        if (!scan.valid) throw new Error('Blocked unsafe connection response.');
        const merged = [...connections.filter((c) => c.provider !== provider), masked];
        setConnections(merged);
        onConnectionsChange?.(merged);
      }
      const action = existing?.connected ? 'rotated' : 'added';
      recordActivity(provider, action, `${BYO_PROVIDER_META[provider].label} ${action}.`);
      setNotice(`${BYO_PROVIDER_META[provider].label} saved.`);
      setEditingProvider(null);
      setCliRefInput('');
      setLabelInput('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save connection.');
    } finally {
      setBusyProvider(null);
    }
  };

  const removeConnection = async (provider: ByoProviderId) => {
    setBusyProvider(provider);
    setError(null);
    setNotice(null);
    try {
      await studio<{ removed?: boolean }>(token, '/v2/connections/' + encodeURIComponent(provider), {
        method: 'DELETE',
      });
      const next = connections.filter((c) => c.provider !== provider);
      setConnections(next);
      onConnectionsChange?.(next);
      recordActivity(provider, 'removed', `${BYO_PROVIDER_META[provider].label} removed.`);
      setNotice(`${BYO_PROVIDER_META[provider].label} removed.`);
      if (editingProvider === provider) setEditingProvider(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not remove connection.');
    } finally {
      setBusyProvider(null);
    }
  };

  return (
    <section className="splash-panel" aria-label="Connections & Keys" data-testid="connections-vault-panel">
      <div className="st-card-head" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
        <div>
          <h2>Connections &amp; Keys</h2>
          <p className="splash-hint">
            Enter your own API keys, Higgsfield connector, or CLI subscription profile. Keys are encrypted write-only; only masked hints are readable.
          </p>
        </div>
        <button
          type="button"
          className="cc-btn-quiet"
          aria-expanded={detailsOpen}
          data-testid="vault-activity-toggle"
          onClick={() => setDetailsOpen((o) => !o)}
        >
          {detailsOpen ? 'Hide activity' : 'Activity & details'}
        </button>
      </div>

      {loading ? <p className="splash-hint" role="status">Loading connections…</p> : null}
      {error ? <p className="splash-error" role="alert" data-testid="vault-error">{error}</p> : null}
      {notice ? <p className="splash-hint" role="status" data-testid="vault-notice">{notice}</p> : null}

      <ul style={{ listStyle: 'none', padding: 0, margin: '12px 0', display: 'grid', gap: 10 }}>
        {BYO_PROVIDERS.map((provider) => {
          const meta = BYO_PROVIDER_META[provider];
          const conn = connections.find((c) => c.provider === provider) ?? null;
          const isEditing = editingProvider === provider;
          const isBusy = busyProvider === provider;
          const isCli = meta.authMode === 'cli_subscription';

          return (
            <li
              key={provider}
              data-testid={`vault-row-${provider}`}
              style={{ border: '1px solid rgba(255,255,255,0.1)', borderRadius: 10, padding: 12, display: 'grid', gap: 8 }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <div>
                  <strong>{meta.label}</strong>
                  <div className="splash-hint" style={{ marginTop: 2 }}>{meta.description}</div>
                  <div style={{ fontSize: 12, marginTop: 4 }} data-testid={`vault-status-${provider}`}>
                    <span>{conn?.connected ? 'Connected' : 'Disconnected'}</span>
                    {' · '}
                    <span>{formatMaskedHint(conn)}</span>
                    {conn?.label ? <span> · {conn.label}</span> : null}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    type="button"
                    className="cc-btn-quiet"
                    disabled={isBusy}
                    data-testid={`vault-edit-${provider}`}
                    onClick={() => (isEditing ? setEditingProvider(null) : openEditor(provider))}
                  >
                    {isEditing ? 'Cancel' : conn?.connected ? 'Rotate' : 'Add'}
                  </button>
                  {conn?.connected ? (
                    <button
                      type="button"
                      className="cc-btn-quiet"
                      disabled={isBusy}
                      data-testid={`vault-remove-${provider}`}
                      onClick={() => void removeConnection(provider)}
                    >
                      Remove
                    </button>
                  ) : null}
                </div>
              </div>

              {isEditing ? (
                <form
                  onSubmit={(e) => void saveConnection(e, provider)}
                  data-testid={`vault-form-${provider}`}
                  style={{ display: 'grid', gap: 8, paddingTop: 8, borderTop: '1px solid rgba(255,255,255,0.08)' }}
                >
                  {isCli ? (
                    <label style={{ display: 'grid', gap: 4 }}>
                      <span>CLI profile command</span>
                      <input
                        type="text"
                        required
                        value={cliRefInput}
                        placeholder={meta.placeholder}
                        autoComplete="off"
                        data-testid={`vault-cli-input-${provider}`}
                        onChange={(e) => setCliRefInput(e.target.value)}
                      />
                    </label>
                  ) : (
                    <label style={{ display: 'grid', gap: 4 }}>
                      <span>{conn?.connected ? 'New key (write-only)' : 'API key / token (write-only)'}</span>
                      <input
                        type="password"
                        required
                        value={secretInput}
                        placeholder={meta.placeholder}
                        autoComplete="new-password"
                        spellCheck={false}
                        data-testid={`vault-secret-input-${provider}`}
                        onChange={(e) => setSecretInput(e.target.value)}
                      />
                    </label>
                  )}
                  <label style={{ display: 'grid', gap: 4 }}>
                    <span>Label (optional)</span>
                    <input
                      type="text"
                      value={labelInput}
                      placeholder="Personal or team key"
                      maxLength={80}
                      data-testid={`vault-label-input-${provider}`}
                      onChange={(e) => setLabelInput(e.target.value)}
                    />
                  </label>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      type="submit"
                      className="splash-button"
                      disabled={isBusy}
                      data-testid={`vault-save-${provider}`}
                    >
                      {isBusy ? 'Saving…' : conn?.connected ? 'Save rotated key' : 'Save key'}
                    </button>
                  </div>
                </form>
              ) : null}
            </li>
          );
        })}
      </ul>

      {detailsOpen ? (
        <div
          data-testid="vault-activity-panel"
          style={{ borderTop: '1px solid rgba(255,255,255,0.1)', paddingTop: 10, marginTop: 8, fontSize: 13 }}
        >
          <h3>Activity &amp; technical details</h3>
          <p className="splash-hint">Storage: studio_private.user_connections (AES-256-GCM encrypted, masked readback only).</p>
          {activity.length ? (
            <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
              {activity.map((item) => (
                <li key={item.id}>
                  <span>{item.summary}</span>{' '}
                  <small className="splash-hint">({item.at})</small>
                </li>
              ))}
            </ul>
          ) : (
            <p className="splash-hint">No credential updates recorded in this session.</p>
          )}
        </div>
      ) : null}
    </section>
  );
}
