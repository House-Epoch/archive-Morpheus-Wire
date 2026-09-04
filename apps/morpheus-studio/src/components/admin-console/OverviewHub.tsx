import { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import {
  fetchErrorReport,
  fetchFinanceMargins,
  fetchOperationsSnapshot,
  fetchWorkerFleet,
  formatUsd,
  type ErrorReportResponse,
  type FinanceMarginsResponse,
  type OperationsSnapshot,
  type WorkerFleetResponse,
} from '../../lib/adminConsoleApi';

export type OverviewDestination = 'projects' | 'live_ops' | 'errors' | 'finance' | 'users';

function StatCard({
  label,
  value,
  detail,
  tone,
  onClick,
}: {
  label: string;
  value: string;
  detail?: string;
  tone?: 'ok' | 'warn' | 'err';
  onClick?: () => void;
}) {
  return (
    <button type="button" className="admin-console-card admin-console-overview-stat" onClick={onClick}>
      <p className="admin-console-eyebrow">{label}</p>
      <h3 className={tone ? `admin-console-overview-stat-${tone}` : ''}>{value}</h3>
      {detail ? <p>{detail}</p> : null}
    </button>
  );
}

/** Overview section — one screen answering "is the site healthy right now";
 * every stat links to its owning section (admin console redesign §2.1). */
export function OverviewHub({
  teamId,
  accessToken,
  canSeeAdminOnly,
  onNavigate,
}: {
  teamId: string;
  accessToken: string;
  canSeeAdminOnly: boolean;
  onNavigate: (destination: OverviewDestination) => void;
}) {
  const [snapshot, setSnapshot] = useState<OperationsSnapshot | null>(null);
  const [fleet, setFleet] = useState<WorkerFleetResponse | null>(null);
  const [errors, setErrors] = useState<ErrorReportResponse | null>(null);
  const [margins, setMargins] = useState<FinanceMarginsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // No synchronous setState here: the initial `loading` state covers the
  // first fetch, and interval refreshes update silently in place.
  const load = useCallback(async () => {
    const opts = { accessToken };
    const [snapshotResult, fleetResult, errorsResult, marginsResult] = await Promise.allSettled([
      fetchOperationsSnapshot(teamId, { ...opts, limitJobs: 25, limitEvents: 25 }),
      fetchWorkerFleet(teamId, opts),
      fetchErrorReport(teamId, { ...opts, hours: 24, limit: 10 }),
      canSeeAdminOnly
        ? fetchFinanceMargins(teamId, { ...opts, from: new Date(Date.now() - 6 * 86400_000).toISOString().slice(0, 10) })
        : Promise.reject(new Error('skipped')),
    ]);
    if (snapshotResult.status === 'fulfilled') setSnapshot(snapshotResult.value.snapshot);
    if (fleetResult.status === 'fulfilled') setFleet(fleetResult.value);
    if (errorsResult.status === 'fulfilled') setErrors(errorsResult.value);
    if (marginsResult.status === 'fulfilled') setMargins(marginsResult.value);
    if (snapshotResult.status === 'rejected' && errorsResult.status === 'rejected') {
      setError('Failed to load the operations snapshot.');
    } else {
      setError(null);
    }
    setLoading(false);
  }, [teamId, accessToken, canSeeAdminOnly]);

  useEffect(() => {
    // Deferred so the effect body itself never sets state synchronously.
    const initial = window.setTimeout(() => void load(), 0);
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return;
      void load();
    }, 15_000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(timer);
    };
  }, [load]);

  const summary = snapshot?.summary;
  const workers = fleet?.workers ?? [];
  const healthyWorkers = workers.filter((w) => w.status === 'healthy').length;
  const openBreakers = workers.filter((w) => w.breaker_state !== 'closed').length;
  const today = margins?.daily.length ? margins.daily[margins.daily.length - 1] : null;
  const runningProjects = (snapshot?.projects ?? []).filter(
    (p) => p.job_stats.running > 0 || p.job_stats.queued > 0,
  );

  return (
    <div className="admin-console-usage-hub">
      <header className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Overview</p>
          <h3>Is the site healthy right now?</h3>
          <p>Live jobs, errors, workers, and money — every stat links to its section.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <button type="button" className="admin-console-usage-refresh" onClick={() => void load()} title="Refresh">
            <RefreshCw size={14} />
          </button>
        </div>
      </header>

      {error ? <div className="admin-console-usage-error">{error}</div> : null}
      {loading && !snapshot && !errors ? <div className="admin-console-card">Loading overview…</div> : null}

      <div className="admin-console-card-grid">
        <StatCard
          label="Active jobs"
          value={summary ? String(summary.active_jobs) : '—'}
          detail={summary ? `${summary.queued_jobs} queued · ${summary.error_jobs} errored` : undefined}
          onClick={() => onNavigate('live_ops')}
        />
        <StatCard
          label="Errors · 24h"
          value={errors ? String(errors.total_errors) : '—'}
          detail={errors ? `${errors.open_errors} unresolved` : undefined}
          tone={errors && errors.open_errors > 0 ? 'err' : 'ok'}
          onClick={() => onNavigate('errors')}
        />
        <StatCard
          label="Workers"
          value={workers.length ? `${healthyWorkers} / ${workers.length}` : '—'}
          detail={
            workers.length
              ? openBreakers
                ? `${openBreakers} breaker(s) not closed`
                : 'all breakers closed'
              : undefined
          }
          tone={workers.length && healthyWorkers === workers.length ? 'ok' : workers.length ? 'warn' : undefined}
          onClick={() => onNavigate('live_ops')}
        />
        {canSeeAdminOnly ? (
          <>
            <StatCard
              label="API + infra today"
              value={today ? formatUsd(today.api_cost_usd + today.infra_cost_usd) : '—'}
              detail={today ? `api ${formatUsd(today.api_cost_usd)} · infra ${formatUsd(today.infra_cost_usd)}` : undefined}
              onClick={() => onNavigate('finance')}
            />
            <StatCard
              label="Revenue today"
              value={today ? formatUsd(today.revenue_usd) : '—'}
              detail={today?.margin_pct != null ? `margin ${today.margin_pct}%` : undefined}
              tone={today && today.margin_usd >= 0 ? 'ok' : today ? 'warn' : undefined}
              onClick={() => onNavigate('finance')}
            />
          </>
        ) : null}
        <StatCard
          label="Projects tracked"
          value={summary ? String(summary.total_projects) : '—'}
          detail={runningProjects.length ? `${runningProjects.length} running now` : undefined}
          onClick={() => onNavigate('projects')}
        />
      </div>

      {runningProjects.length ? (
        <div className="admin-console-card admin-console-card-wide" style={{ marginTop: 14 }}>
          <div className="admin-console-section-heading">
            <p className="admin-console-eyebrow">Projects running now</p>
          </div>
          <div className="admin-console-jobs-table-wrapper">
            <table className="admin-console-jobs-table">
              <thead>
                <tr><th>Project</th><th>Status</th><th>Jobs</th><th>Last error</th></tr>
              </thead>
              <tbody>
                {runningProjects.slice(0, 8).map((project) => (
                  <tr
                    key={project.id}
                    className="admin-console-row-clickable"
                    onClick={() => onNavigate('projects')}
                  >
                    <td><strong>{project.name}</strong></td>
                    <td>
                      <span className="admin-console-status admin-console-status-running">{project.status}</span>
                    </td>
                    <td>{project.job_stats.running} running · {project.job_stats.queued} queued</td>
                    <td>{project.last_error_at ? new Date(project.last_error_at).toLocaleString() : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {errors?.recent_errors?.length ? (
        <div className="admin-console-card admin-console-card-wide" style={{ marginTop: 14 }}>
          <div className="admin-console-section-heading">
            <p className="admin-console-eyebrow">Latest errors</p>
            <button type="button" className="admin-console-back" onClick={() => onNavigate('errors')}>
              Open Errors
            </button>
          </div>
          <div className="admin-console-permission-table">
            {errors.recent_errors.slice(0, 6).map((entry) => (
              <div key={entry.id} className="admin-console-permission-row">
                <div>
                  <strong>{entry.event}{entry.error_type ? ` · ${entry.error_type}` : ''}</strong>
                  <p>{entry.message || '—'}</p>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <span className={`admin-console-status admin-console-status-${entry.resolved_at ? 'succeeded' : 'failed'}`}>
                    {entry.resolved_at ? 'resolved' : 'open'}
                  </span>
                  <p className="admin-console-ledger-meta">{new Date(entry.created_at).toLocaleString()}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
