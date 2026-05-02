import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Clock,
  Info,
  Megaphone,
  Plus,
  RefreshCw,
  Trash2,
  X,
} from 'lucide-react';
import {
  fetchTrials,
  grantTrial,
  listTeams,
  revokeTrial,
  type TrialGrant,
} from '../../lib/teamConsoleApi';

interface TrialsHubProps {
  accessToken: string | null;
}

function trialStatus(trial: TrialGrant): { label: string; bg: string; fg: string } {
  if (trial.revoked_at) return { label: 'Revoked', bg: 'rgba(239,68,68,0.12)', fg: '#b91c1c' };
  if (trial.expires_at && new Date(trial.expires_at) < new Date()) {
    return { label: 'Expired', bg: 'rgba(100,116,139,0.12)', fg: '#475569' };
  }
  return { label: 'Active', bg: 'rgba(34,197,94,0.12)', fg: '#15803d' };
}

function timeRemaining(expiresAt: string | null): string {
  if (!expiresAt) return 'No expiration';
  const diff = new Date(expiresAt).getTime() - Date.now();
  if (diff <= 0) return 'Expired';
  const hours = Math.floor(diff / 3600000);
  const days = Math.floor(hours / 24);
  if (days > 0) return `${days}d ${hours % 24}h remaining`;
  if (hours > 0) return `${hours}h remaining`;
  const mins = Math.floor(diff / 60000);
  return `${mins}m remaining`;
}

export function TrialsHub({ accessToken }: TrialsHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [trials, setTrials] = useState<TrialGrant[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [includeExpired, setIncludeExpired] = useState(false);

  const [showGrantForm, setShowGrantForm] = useState(false);
  const [grantEmail, setGrantEmail] = useState('');
  const [grantHours, setGrantHours] = useState(24);
  const [grantNote, setGrantNote] = useState('');
  const [granting, setGranting] = useState(false);

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    (async () => {
      try {
        const list = await listTeams({ accessToken });
        if (cancelled) return;
        if (list.length > 0) setTeamId(list[0].id);
      } catch (err) {
        if (!cancelled) setError((err as Error).message);
      }
    })();
    return () => { cancelled = true; };
  }, [accessToken]);

  const loadTrials = useCallback(async () => {
    if (!accessToken || !teamId) return;
    setLoading(true);
    setError(null);
    try {
      const result = await fetchTrials(teamId, {
        accessToken,
        includeExpired,
        limit: 100,
      });
      setTrials(result.trials);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId, includeExpired]);

  useEffect(() => {
    if (teamId) void loadTrials();
  }, [teamId, loadTrials]);

  const handleGrant = useCallback(async () => {
    if (!accessToken || !teamId || !grantEmail.trim()) return;
    setGranting(true);
    try {
      await grantTrial(teamId, {
        email: grantEmail.trim(),
        hours: grantHours,
        note: grantNote.trim() || undefined,
      }, { accessToken });
      setGrantEmail('');
      setGrantNote('');
      setGrantHours(24);
      setShowGrantForm(false);
      await loadTrials();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setGranting(false);
    }
  }, [accessToken, teamId, grantEmail, grantHours, grantNote, loadTrials]);

  const handleRevoke = useCallback(async (grantId: string) => {
    if (!accessToken || !teamId) return;
    try {
      await revokeTrial(teamId, grantId, { accessToken });
      await loadTrials();
    } catch (err) {
      setError((err as Error).message);
    }
  }, [accessToken, teamId, loadTrials]);

  if (!accessToken) {
    return (
      <div className="team-console-usage-empty">
        <Info size={20} />
        <p>Sign in to manage trials.</p>
      </div>
    );
  }

  const activeTrials = trials.filter((t) => !t.revoked_at && (!t.expires_at || new Date(t.expires_at) > new Date()));
  const inactiveTrials = trials.filter((t) => t.revoked_at || (t.expires_at && new Date(t.expires_at) <= new Date()));

  return (
    <div className="team-console-usage-hub">
      <div className="team-console-usage-header">
        <div>
          <p className="team-console-eyebrow">Promoter tools</p>
          <h3>Trial Management</h3>
          <p>Time-boxed trial grants for demos and promoter-issued previews. Promoters and admins issue; super_admin reviews.</p>
        </div>
        <div className="team-console-usage-header-controls">
          <label style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 13 }}>
            <input
              type="checkbox"
              checked={includeExpired}
              onChange={(e) => setIncludeExpired(e.target.checked)}
            />
            Show expired
          </label>
          <button
            className="team-console-usage-refresh"
            onClick={loadTrials}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
          <button
            onClick={() => setShowGrantForm(!showGrantForm)}
            style={{
              display: 'flex', alignItems: 'center', gap: 6,
              padding: '8px 14px', borderRadius: 8, border: 'none',
              background: '#0f62fe', color: '#fff', fontSize: 13,
              fontWeight: 600, cursor: 'pointer',
            }}
          >
            <Megaphone size={14} />
            Grant trial
          </button>
        </div>
      </div>

      {error && (
        <div className="team-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      )}

      {showGrantForm && (
        <section className="team-console-card" style={{ marginBottom: 16 }}>
          <div className="team-console-section-heading">
            <div>
              <p className="team-console-eyebrow">New trial</p>
              <h3>Grant time-boxed access</h3>
            </div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, maxWidth: 480 }}>
            <input
              type="email"
              placeholder="user@example.com"
              value={grantEmail}
              onChange={(e) => setGrantEmail(e.target.value)}
              style={{ padding: '8px 12px', borderRadius: 6, border: '1px solid rgba(15,23,42,0.15)', fontSize: 13 }}
            />
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <label style={{ fontSize: 13, display: 'flex', alignItems: 'center', gap: 4 }}>
                Duration:
                <select
                  value={grantHours}
                  onChange={(e) => setGrantHours(Number(e.target.value))}
                  style={{ padding: '6px 10px', borderRadius: 6, border: '1px solid rgba(15,23,42,0.15)', fontSize: 13 }}
                >
                  <option value={1}>1 hour</option>
                  <option value={4}>4 hours</option>
                  <option value={12}>12 hours</option>
                  <option value={24}>24 hours</option>
                  <option value={48}>48 hours</option>
                  <option value={72}>72 hours (3 days)</option>
                  <option value={168}>168 hours (7 days)</option>
                  <option value={720}>720 hours (30 days)</option>
                </select>
              </label>
            </div>
            <input
              type="text"
              placeholder="Note (optional — e.g. 'Demo for client X')"
              value={grantNote}
              onChange={(e) => setGrantNote(e.target.value)}
              style={{ padding: '8px 12px', borderRadius: 6, border: '1px solid rgba(15,23,42,0.15)', fontSize: 13 }}
            />
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                onClick={handleGrant}
                disabled={granting || !grantEmail.trim()}
                style={{
                  display: 'flex', alignItems: 'center', gap: 6,
                  padding: '8px 16px', borderRadius: 8, border: 'none',
                  background: '#0f62fe', color: '#fff', fontSize: 13,
                  fontWeight: 600, cursor: 'pointer', opacity: granting ? 0.6 : 1,
                }}
              >
                <Plus size={14} />
                {granting ? 'Granting…' : 'Grant trial access'}
              </button>
              <button
                onClick={() => setShowGrantForm(false)}
                style={{
                  padding: '8px 16px', borderRadius: 8, border: '1px solid rgba(15,23,42,0.12)',
                  background: 'transparent', fontSize: 13, cursor: 'pointer',
                }}
              >
                Cancel
              </button>
            </div>
          </div>
        </section>
      )}

      <section className="team-console-card">
        <div className="team-console-section-heading">
          <div>
            <p className="team-console-eyebrow">Active trials</p>
            <h3>{activeTrials.length} active trial{activeTrials.length !== 1 ? 's' : ''}</h3>
          </div>
        </div>
        {activeTrials.length === 0 && !loading ? (
          <div className="team-console-usage-empty">
            <Megaphone size={20} />
            <p>No active trials. Use &ldquo;Grant trial&rdquo; to create time-boxed access.</p>
          </div>
        ) : (
          <div className="team-console-permission-table">
            {activeTrials.map((trial) => {
              const ts = trialStatus(trial);
              return (
                <div className="team-console-permission-row" key={trial.id}>
                  <div>
                    <strong>{trial.email}</strong>
                    <span className="block text-sm text-gray-500">
                      Granted by {trial.granted_by_email} · {new Date(trial.created_at).toLocaleDateString()}
                    </span>
                    <span className="block text-xs text-gray-400" style={{ marginTop: 2 }}>
                      <Clock size={10} style={{ display: 'inline', verticalAlign: 'middle' }} />{' '}
                      {timeRemaining(trial.expires_at)}
                    </span>
                    {trial.note && (
                      <span className="block text-xs text-gray-400" style={{ marginTop: 2 }}>{trial.note}</span>
                    )}
                  </div>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                    <span className="team-console-badge" style={{ background: ts.bg, color: ts.fg }}>
                      {ts.label}
                    </span>
                    <button
                      onClick={() => handleRevoke(trial.id)}
                      title="Revoke trial"
                      style={{
                        padding: '4px', borderRadius: 4, border: 'none',
                        background: 'rgba(239,68,68,0.1)', color: '#dc2626', cursor: 'pointer',
                      }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {inactiveTrials.length > 0 && (
        <section className="team-console-card" style={{ marginTop: 16, opacity: 0.7 }}>
          <div className="team-console-section-heading">
            <div>
              <p className="team-console-eyebrow">Expired / Revoked</p>
              <h3>{inactiveTrials.length} inactive trial{inactiveTrials.length !== 1 ? 's' : ''}</h3>
            </div>
          </div>
          <div className="team-console-permission-table">
            {inactiveTrials.map((trial) => {
              const ts = trialStatus(trial);
              return (
                <div className="team-console-permission-row" key={trial.id}>
                  <div>
                    <strong style={{ textDecoration: 'line-through' }}>{trial.email}</strong>
                    <span className="block text-sm text-gray-500">
                      {trial.revoked_at
                        ? `Revoked ${new Date(trial.revoked_at).toLocaleDateString()}`
                        : `Expired ${trial.expires_at ? new Date(trial.expires_at).toLocaleDateString() : ''}`}
                    </span>
                  </div>
                  <span className="team-console-badge" style={{ background: ts.bg, color: ts.fg }}>
                    {ts.label}
                  </span>
                </div>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
