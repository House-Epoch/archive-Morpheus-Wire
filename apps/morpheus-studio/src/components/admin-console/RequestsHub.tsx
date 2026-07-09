import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bug,
  CheckCircle2,
  Clock,
  Inbox,
  Info,
  Lightbulb,
  Mail,
  MessageSquarePlus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import {
  addMember,
  fetchRequests,
  listTeams,
  resolveRequest,
  type InboundRequest,
  type InboundRequestType,
} from '../../lib/adminConsoleApi';

interface RequestsHubProps {
  accessToken: string | null;
}

function typeColor(type: InboundRequestType) {
  if (type === 'contact') return { bg: 'rgba(14,165,233,0.12)', fg: '#38bdf8' };
  if (type === 'beta') return { bg: 'rgba(139,92,246,0.12)', fg: '#a78bfa' };
  // feedback
  return { bg: 'rgba(245,158,11,0.14)', fg: '#fbbf24' };
}

function typeLabel(type: InboundRequestType) {
  if (type === 'contact') return 'Contact';
  if (type === 'beta') return 'Beta interest';
  return 'Alpha note';
}

function typeIcon(type: InboundRequestType) {
  if (type === 'contact') return <Mail size={14} />;
  if (type === 'beta') return <Sparkles size={14} />;
  return <MessageSquarePlus size={14} />;
}

function severityChip(severity: InboundRequest['severity']) {
  switch (severity) {
    case 'blocker':
      return { bg: 'rgba(239,68,68,0.16)', fg: '#f87171', label: 'Blocker', Icon: ShieldAlert };
    case 'bug':
      return { bg: 'rgba(245,158,11,0.18)', fg: '#fbbf24', label: 'Bug', Icon: Bug };
    case 'suggestion':
      return { bg: 'rgba(14,165,233,0.16)', fg: '#38bdf8', label: 'Suggestion', Icon: Lightbulb };
    case 'info':
      return { bg: 'rgba(139,92,246,0.14)', fg: '#a78bfa', label: 'Info', Icon: Sparkles };
    default:
      return null;
  }
}

function statusBadge(status: string) {
  if (status === 'new') return { bg: 'rgba(14,165,233,0.12)', fg: '#38bdf8', label: 'New' };
  if (status === 'open') return { bg: 'rgba(14,165,233,0.12)', fg: '#38bdf8', label: 'Open' };
  if (status === 'reviewed') return { bg: 'rgba(34,197,94,0.12)', fg: '#4ade80', label: 'Reviewed' };
  if (status === 'resolved') return { bg: 'rgba(34,197,94,0.12)', fg: '#4ade80', label: 'Resolved' };
  if (status === 'approved') return { bg: 'rgba(34,197,94,0.12)', fg: '#4ade80', label: 'Approved' };
  if (status === 'declined') return { bg: 'rgba(239,68,68,0.12)', fg: '#f87171', label: 'Declined' };
  return { bg: 'rgba(255,255,255,0.05)', fg: 'var(--text-secondary, #a4b5c8)', label: status };
}

export function RequestsHub({ accessToken }: RequestsHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [requests, setRequests] = useState<InboundRequest[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [resolving, setResolving] = useState<string | null>(null);
  const [promoted, setPromoted] = useState<Set<string>>(new Set());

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

  const loadRequests = useCallback(async () => {
    if (!accessToken || !teamId) return;
    setLoading(true);
    setError(null);
    try {
      const result = await fetchRequests(teamId, {
        accessToken,
        status: statusFilter || undefined,
        limit: 100,
      });
      setRequests(result.requests);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId, statusFilter]);

  useEffect(() => {
    if (teamId) void loadRequests();
  }, [teamId, loadRequests]);

  const handleResolve = useCallback(async (id: string, requestType: InboundRequestType, status: string) => {
    if (!accessToken || !teamId) return;
    setResolving(id);
    try {
      await resolveRequest(teamId, id, { status, request_type: requestType }, { accessToken });
      await loadRequests();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setResolving(null);
    }
  }, [accessToken, teamId, loadRequests]);

  // One-click waitlist conversion: grants beta_user access to the requester
  // and approves the request, without retyping the email in Members.
  const handlePromoteToBeta = useCallback(async (req: InboundRequest) => {
    if (!accessToken || !teamId || !req.requester_email) return;
    setResolving(req.id);
    try {
      await addMember(
        teamId,
        {
          email: req.requester_email,
          role: 'beta_user',
          note: `Promoted from ${req.request_type} request${req.name ? ` (${req.name})` : ''}`,
        },
        { accessToken },
      );
      setPromoted((current) => new Set(current).add(req.id));
      await resolveRequest(teamId, req.id, { status: 'approved', request_type: req.request_type }, { accessToken });
      await loadRequests();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setResolving(null);
    }
  }, [accessToken, teamId, loadRequests]);

  if (!accessToken) {
    return (
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Sign in to review requests.</p>
      </div>
    );
  }

  // 'open' is the alpha_feedback equivalent of contact/beta 'new' — both
  // mean "untriaged, awaiting staff review", so they share the pending bin.
  const isPending = (status: string) => status === 'new' || status === 'open';
  const newRequests = requests.filter((r) => isPending(r.status));
  const processedRequests = requests.filter((r) => !isPending(r.status));

  return (
    <div className="admin-console-usage-hub">
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Operator inbox</p>
          <h3>Inbound Requests</h3>
          <p>Contact form, beta access interest, and alpha tester notes — every visitor request to morpheuswire.io across the platform.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            style={{ padding: '6px 10px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
          >
            <option value="">All statuses</option>
            <option value="new">New</option>
            <option value="reviewed">Reviewed</option>
            <option value="approved">Approved</option>
            <option value="declined">Declined</option>
          </select>
          <button
            className="admin-console-usage-refresh"
            onClick={loadRequests}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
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

      {newRequests.length > 0 && (
        <section className="admin-console-card" style={{ marginBottom: 16 }}>
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Pending review</p>
              <h3>{newRequests.length} new request{newRequests.length !== 1 ? 's' : ''}</h3>
            </div>
          </div>
          <div className="admin-console-permission-table">
            {newRequests.map((req) => {
              const tc = typeColor(req.request_type);
              const isFeedback = req.request_type === 'feedback';
              const sevChip = isFeedback ? severityChip(req.severity) : null;
              return (
                <div className="admin-console-permission-row" key={`${req.request_type}-${req.id}`}>
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4, flexWrap: 'wrap' }}>
                      {typeIcon(req.request_type)}
                      <strong>{req.name || req.requester_email || 'Anonymous'}</strong>
                      <span style={{
                        fontSize: 10, padding: '1px 6px', borderRadius: 4,
                        background: tc.bg, color: tc.fg,
                      }}>
                        {typeLabel(req.request_type)}
                      </span>
                      {sevChip && (
                        <span style={{
                          display: 'inline-flex', alignItems: 'center', gap: 3,
                          fontSize: 10, padding: '1px 6px', borderRadius: 4,
                          background: sevChip.bg, color: sevChip.fg, fontWeight: 600,
                        }}>
                          <sevChip.Icon size={10} />
                          {sevChip.label}
                        </span>
                      )}
                    </div>
                    <span className="block text-sm text-gray-500">
                      {req.requester_email || '(no email)'}
                      {req.company && <> · {req.company}</>}
                      {isFeedback && req.surface && <> · <code>{req.surface}</code></>}
                      {isFeedback && req.project_id && <> · <code>{req.project_id}</code></>}
                      {' · '}
                      {new Date(req.created_at).toLocaleString()}
                    </span>
                    <p style={{ fontSize: 13, color: 'var(--text-secondary, #a4b5c8)', marginTop: 6, lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>
                      {req.message}
                    </p>
                  </div>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'flex-start', flexShrink: 0 }}>
                    {isFeedback ? (
                      <button
                        onClick={() => handleResolve(req.id, req.request_type, 'resolved')}
                        disabled={resolving === req.id}
                        style={{
                          display: 'flex', alignItems: 'center', gap: 4,
                          padding: '6px 12px', borderRadius: 6, border: 'none',
                          background: 'rgba(34,197,94,0.12)', color: '#4ade80',
                          fontSize: 12, fontWeight: 600, cursor: 'pointer',
                        }}
                      >
                        <CheckCircle2 size={12} />
                        Mark resolved
                      </button>
                    ) : (
                      <>
                        {req.requester_email ? (
                          <button
                            onClick={() => handlePromoteToBeta(req)}
                            disabled={resolving === req.id || promoted.has(req.id)}
                            title={`Grant beta_user access to ${req.requester_email} and approve this request`}
                            style={{
                              display: 'flex', alignItems: 'center', gap: 4,
                              padding: '6px 12px', borderRadius: 6, border: 'none',
                              background: 'rgba(139,92,246,0.14)', color: '#a78bfa',
                              fontSize: 12, fontWeight: 600, cursor: 'pointer',
                            }}
                          >
                            <Sparkles size={12} />
                            {promoted.has(req.id) ? 'Promoted' : 'Promote to beta'}
                          </button>
                        ) : null}
                        <button
                          onClick={() => handleResolve(req.id, req.request_type, 'approved')}
                          disabled={resolving === req.id}
                          style={{
                            display: 'flex', alignItems: 'center', gap: 4,
                            padding: '6px 12px', borderRadius: 6, border: 'none',
                            background: 'rgba(34,197,94,0.12)', color: '#4ade80',
                            fontSize: 12, fontWeight: 600, cursor: 'pointer',
                          }}
                        >
                          <CheckCircle2 size={12} />
                          Approve
                        </button>
                        <button
                          onClick={() => handleResolve(req.id, req.request_type, 'reviewed')}
                          disabled={resolving === req.id}
                          style={{
                            display: 'flex', alignItems: 'center', gap: 4,
                            padding: '6px 12px', borderRadius: 6, border: 'none',
                            background: 'rgba(255,255,255,0.05)', color: 'var(--text-secondary, #a4b5c8)',
                            fontSize: 12, fontWeight: 600, cursor: 'pointer',
                          }}
                        >
                          <Clock size={12} />
                          Review
                        </button>
                        <button
                          onClick={() => handleResolve(req.id, req.request_type, 'declined')}
                          disabled={resolving === req.id}
                          style={{
                            padding: '6px 12px', borderRadius: 6, border: 'none',
                            background: 'rgba(239,68,68,0.08)', color: '#f87171',
                            fontSize: 12, fontWeight: 600, cursor: 'pointer',
                          }}
                        >
                          Decline
                        </button>
                      </>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      <section className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">All requests</p>
            <h3>{processedRequests.length > 0 ? `${processedRequests.length} processed` : 'Request history'}</h3>
          </div>
        </div>
        {requests.length === 0 && !loading ? (
          <div className="admin-console-usage-empty">
            <Inbox size={20} />
            <p>No inbound requests yet. Contact form and beta signups will appear here.</p>
          </div>
        ) : (
          <div className="admin-console-permission-table">
            {processedRequests.map((req) => {
              const tc = typeColor(req.request_type);
              const sb = statusBadge(req.status);
              const isFeedback = req.request_type === 'feedback';
              const sevChip = isFeedback ? severityChip(req.severity) : null;
              return (
                <div className="admin-console-permission-row" key={`${req.request_type}-${req.id}`}>
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <strong>{req.name || req.requester_email || 'Anonymous'}</strong>
                      <span style={{
                        fontSize: 10, padding: '1px 6px', borderRadius: 4,
                        background: tc.bg, color: tc.fg,
                      }}>
                        {typeLabel(req.request_type)}
                      </span>
                      {sevChip && (
                        <span style={{
                          display: 'inline-flex', alignItems: 'center', gap: 3,
                          fontSize: 10, padding: '1px 6px', borderRadius: 4,
                          background: sevChip.bg, color: sevChip.fg, fontWeight: 600,
                        }}>
                          <sevChip.Icon size={10} />
                          {sevChip.label}
                        </span>
                      )}
                    </div>
                    <span className="block text-sm text-gray-500">
                      {req.requester_email || '(no email)'} · {new Date(req.created_at).toLocaleString()}
                      {isFeedback && req.surface && <> · <code>{req.surface}</code></>}
                    </span>
                  </div>
                  <span className="admin-console-badge" style={{ background: sb.bg, color: sb.fg }}>
                    {sb.label}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
