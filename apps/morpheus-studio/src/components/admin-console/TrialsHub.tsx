import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Clock,
  Copy,
  Info,
  Link2,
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
  type TrialInviteToken,
} from '../../lib/adminConsoleApi';

interface TrialsHubProps {
  accessToken: string | null;
  canReviewTrials: boolean;
}

interface IssuedInvitePreview {
  email: string;
  expiresAt: string | null;
  token: string;
  link: string;
  redeemedAt: string | null;
}

function trialStatus(trial: TrialGrant): { label: string; bg: string; fg: string } {
  if (trial.revoked_at) return { label: 'Revoked', bg: 'rgba(239,68,68,0.12)', fg: '#f87171' };
  if (trial.expires_at && new Date(trial.expires_at) < new Date()) {
    return { label: 'Expired', bg: 'rgba(255,255,255,0.05)', fg: 'var(--text-secondary, #a4b5c8)' };
  }
  return { label: 'Active', bg: 'rgba(34,197,94,0.12)', fg: '#4ade80' };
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

function buildIssuedInvitePreview(trial: TrialGrant, invite: TrialInviteToken): IssuedInvitePreview {
  return {
    email: trial.email,
    expiresAt: invite.expires_at || trial.expires_at,
    token: invite.token,
    link: invite.url,
    redeemedAt: invite.redeemed_at,
  };
}

export function TrialsHub({ accessToken, canReviewTrials }: TrialsHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [trials, setTrials] = useState<TrialGrant[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [includeExpired, setIncludeExpired] = useState(false);
  const [issuedInvite, setIssuedInvite] = useState<IssuedInvitePreview | null>(null);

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
    if (!accessToken || !teamId || !canReviewTrials) return;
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
  }, [accessToken, teamId, includeExpired, canReviewTrials]);

  useEffect(() => {
    if (teamId && canReviewTrials) void loadTrials();
  }, [teamId, canReviewTrials, loadTrials]);

  const handleGrant = useCallback(async () => {
    if (!accessToken || !teamId || !grantEmail.trim()) return;
    setGranting(true);
    try {
      const result = await grantTrial(teamId, {
        email: grantEmail.trim(),
        hours: grantHours,
        note: grantNote.trim() || undefined,
      }, { accessToken });
      setIssuedInvite(buildIssuedInvitePreview(result.trial, result.invite));
      setGrantEmail('');
      setGrantNote('');
      setGrantHours(24);
      setShowGrantForm(false);
      if (canReviewTrials) {
        await loadTrials();
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setGranting(false);
    }
  }, [accessToken, teamId, grantEmail, grantHours, grantNote, loadTrials, canReviewTrials]);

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
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Sign in to manage trials.</p>
      </div>
    );
  }

  const activeTrials = trials.filter((t) => !t.revoked_at && (!t.expires_at || new Date(t.expires_at) > new Date()));
  const inactiveTrials = trials.filter((t) => t.revoked_at || (t.expires_at && new Date(t.expires_at) <= new Date()));

  return (
    <div className="admin-console-usage-hub">
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Promoter tools</p>
          <h3>{canReviewTrials ? 'Trial Management' : 'Trial Invite Creation'}</h3>
          <p>
            {canReviewTrials
              ? 'Time-boxed trial grants for demos and previews. Admins and super admins review the active trial roster.'
              : 'Promoters create one special trial invite at a time. No member lists, project activity, metrics, or request queues are visible in this lane.'}
          </p>
        </div>
        <div className="admin-console-usage-header-controls">
          {canReviewTrials ? (
            <>
              <label style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 13 }}>
                <input
                  type="checkbox"
                  checked={includeExpired}
                  onChange={(e) => setIncludeExpired(e.target.checked)}
                />
                Show expired
              </label>
              <button
                className="admin-console-usage-refresh"
                onClick={loadTrials}
                disabled={loading}
              >
                <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
                Refresh
              </button>
            </>
          ) : null}
          <button
            onClick={() => setShowGrantForm(!showGrantForm)}
            style={{
              display: 'flex', alignItems: 'center', gap: 6,
              padding: '8px 14px', borderRadius: 8, border: 'none',
              background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: '#fff', fontSize: 13,
              fontWeight: 600, cursor: 'pointer',
            }}
          >
            <Megaphone size={14} />
            Grant trial
          </button>
        </div>
      </div>

      {error && (
        <div className="admin-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      )}

      {issuedInvite ? (
        <section className="admin-console-card">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Special invite link</p>
              <h3>One-time trial link</h3>
              <p>
                Send this invite to {issuedInvite.email}. It is recorded server-side and can be redeemed once.
                After the trial window, the user should
                be routed to request BETA access for continued use.
              </p>
            </div>
            <span className="admin-console-badge is-public">Promoter safe</span>
          </div>
          <div className="admin-console-invite-link">
            <Link2 size={16} />
            <code>{issuedInvite.link}</code>
            <button
              type="button"
              onClick={() => {
                if (typeof navigator !== 'undefined' && navigator.clipboard) {
                  void navigator.clipboard.writeText(issuedInvite.link);
                }
              }}
            >
              <Copy size={14} />
              Copy
            </button>
          </div>
          <p className="admin-console-invite-meta">
            Token {issuedInvite.token} · Expires {issuedInvite.expiresAt ? new Date(issuedInvite.expiresAt).toLocaleString() : 'with the trial grant'}
            {issuedInvite.redeemedAt ? ` · Redeemed ${new Date(issuedInvite.redeemedAt).toLocaleString()}` : ''}
          </p>
        </section>
      ) : null}

      {showGrantForm && (
        <section className="admin-console-card" style={{ marginBottom: 16 }}>
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">New trial</p>
              <h3>Grant time-boxed access</h3>
            </div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, maxWidth: 480 }}>
            <input
              type="email"
              placeholder="user@example.com"
              value={grantEmail}
              onChange={(e) => setGrantEmail(e.target.value)}
              style={{ padding: '8px 12px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
            />
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <label style={{ fontSize: 13, display: 'flex', alignItems: 'center', gap: 4 }}>
                Duration:
                <select
                  value={grantHours}
                  onChange={(e) => setGrantHours(Number(e.target.value))}
                  style={{ padding: '6px 10px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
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
              style={{ padding: '8px 12px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
            />
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                onClick={handleGrant}
                disabled={granting || !grantEmail.trim()}
                style={{
                  display: 'flex', alignItems: 'center', gap: 6,
                  padding: '8px 16px', borderRadius: 8, border: 'none',
                  background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: '#fff', fontSize: 13,
                  fontWeight: 600, cursor: 'pointer', opacity: granting ? 0.6 : 1,
                }}
              >
                <Plus size={14} />
                {granting ? 'Granting…' : 'Grant trial access'}
              </button>
              <button
                onClick={() => setShowGrantForm(false)}
                style={{
                  padding: '8px 16px', borderRadius: 8, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                  background: 'transparent', fontSize: 13, cursor: 'pointer',
                }}
              >
                Cancel
              </button>
            </div>
          </div>
        </section>
      )}

      {canReviewTrials ? (
        <section className="admin-console-card">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Active trials</p>
              <h3>{activeTrials.length} active trial{activeTrials.length !== 1 ? 's' : ''}</h3>
            </div>
          </div>
          {activeTrials.length === 0 && !loading ? (
            <div className="admin-console-usage-empty">
              <Megaphone size={20} />
              <p>No active trials. Use &ldquo;Grant trial&rdquo; to create time-boxed access.</p>
            </div>
          ) : (
            <div className="admin-console-permission-table">
              {activeTrials.map((trial) => {
                const ts = trialStatus(trial);
                return (
                  <div className="admin-console-permission-row" key={trial.id}>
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
                      <span className="admin-console-badge" style={{ background: ts.bg, color: ts.fg }}>
                        {ts.label}
                      </span>
                      <button
                        onClick={() => handleRevoke(trial.id)}
                        title="Revoke trial"
                        style={{
                          padding: '4px', borderRadius: 4, border: 'none',
                          background: 'rgba(239,68,68,0.1)', color: '#f87171', cursor: 'pointer',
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
      ) : null}

      {canReviewTrials && inactiveTrials.length > 0 && (
        <section className="admin-console-card" style={{ marginTop: 16, opacity: 0.7 }}>
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Expired / Revoked</p>
              <h3>{inactiveTrials.length} inactive trial{inactiveTrials.length !== 1 ? 's' : ''}</h3>
            </div>
          </div>
          <div className="admin-console-permission-table">
            {inactiveTrials.map((trial) => {
              const ts = trialStatus(trial);
              return (
                <div className="admin-console-permission-row" key={trial.id}>
                  <div>
                    <strong style={{ textDecoration: 'line-through' }}>{trial.email}</strong>
                    <span className="block text-sm text-gray-500">
                      {trial.revoked_at
                        ? `Revoked ${new Date(trial.revoked_at).toLocaleDateString()}`
                        : `Expired ${trial.expires_at ? new Date(trial.expires_at).toLocaleDateString() : ''}`}
                    </span>
                  </div>
                  <span className="admin-console-badge" style={{ background: ts.bg, color: ts.fg }}>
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
