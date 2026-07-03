import { useCallback, useEffect, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle, Clock, RefreshCw, XCircle } from 'lucide-react';
import {
  fetchSystemHealth,
  fetchWorkerFleet,
  fetchErrorReport,
  type SystemHealthResponse,
  type WorkerFleetResponse,
  type ErrorReportResponse,
} from '../../lib/adminConsoleApi';

export function SystemHealthTab({ teamId, accessToken }: { teamId: string; accessToken: string }) {
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [fleet, setFleet] = useState<WorkerFleetResponse | null>(null);
  const [errors, setErrors] = useState<ErrorReportResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [h, f, e] = await Promise.all([
        fetchSystemHealth(teamId, { accessToken }).catch(() => null),
        fetchWorkerFleet(teamId, { accessToken }).catch(() => null),
        fetchErrorReport(teamId, { accessToken, hours: 24, limit: 20, unresolvedOnly: false }).catch(() => null),
      ]);
      setHealth(h);
      setFleet(f);
      setErrors(e);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load');
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

  useEffect(() => {
    load();
    const id = setInterval(load, 10000);
    return () => clearInterval(id);
  }, [load]);

  const overallStatus = health?.overall_status || 'unknown';
  const statusColor = overallStatus === 'healthy' ? '#34d399' : overallStatus === 'warning' ? '#fbbf24' : '#f87171';
  const statusBg = overallStatus === 'healthy' ? 'rgba(52,211,153,0.12)' : overallStatus === 'warning' ? 'rgba(251,191,36,0.14)' : 'rgba(248,113,113,0.12)';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span className="admin-console-badge" style={{ background: statusBg, color: statusColor }}>
            {overallStatus === 'healthy' ? <CheckCircle size={12} /> : overallStatus === 'warning' ? <AlertTriangle size={12} /> : <XCircle size={12} />}
            {overallStatus}
          </span>
          <span style={{ color: 'var(--text-secondary, #a4b5c8)', fontSize: 13 }}>
            {fleet?.queue.running ?? 0} running · {fleet?.queue.queued ?? 0} queued · {fleet?.queue.stuck ?? 0} stuck
          </span>
        </div>
        <button className="admin-console-back" type="button" onClick={load} disabled={loading}>
          <RefreshCw size={14} />
          {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      {errorMsg && (
        <div className="admin-console-card" style={{ color: '#f87171', fontSize: 13 }}>{errorMsg}</div>
      )}

      <div className="admin-console-card-grid">
        {/* Services */}
        <div className="admin-console-card">
          <p className="admin-console-eyebrow">Services</p>
          <h3>Platform status</h3>
          <div className="admin-console-permission-table">
            <ServiceRow name="Web Gateway" status={health?.gateway?.supabaseStatus === 'ok' ? 'green' : 'red'} detail={health?.gateway?.supabaseStatus || 'unknown'} />
            <ServiceRow name="Supabase DB" status={health?.supabase_status === 'ok' ? 'green' : 'red'} detail={health?.supabase_status || 'unknown'} />
            <ServiceRow name="Worker Fleet" status={fleet && fleet.workers.some(w => w.status === 'error' || w.status === 'stale') ? 'yellow' : 'green'} detail={`${fleet?.workers.length ?? 0} workers`} />
          </div>
        </div>

        {/* Queue */}
        <div className="admin-console-card">
          <p className="admin-console-eyebrow">Queue</p>
          <h3>Pipeline jobs</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 12, marginTop: 8 }}>
            <MetricBox label="Running" value={fleet?.queue.running ?? 0} color="var(--accent, #65d3ff)" icon={<Activity size={16} />} />
            <MetricBox label="Queued" value={fleet?.queue.queued ?? 0} color="var(--text-secondary, #a4b5c8)" icon={<Clock size={16} />} />
            <MetricBox label="Stuck >10m" value={fleet?.queue.stuck ?? 0} color="#f87171" icon={<AlertTriangle size={16} />} />
          </div>
          {fleet && fleet.queue.running_jobs.length > 0 && (
            <div style={{ marginTop: 12, display: 'grid', gap: 6 }}>
              {fleet.queue.running_jobs.slice(0, 5).map((job, i) => (
                <div key={i} style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)', display: 'flex', justifyContent: 'space-between' }}>
                  <span>{job.job_key} · phase {job.phase ?? '?'}</span>
                  <span>{job.progress ?? 0}%</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Worker Fleet */}
      <div className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Worker Fleet</p>
            <h3>Active workers</h3>
          </div>
        </div>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ color: 'var(--text-secondary, #a4b5c8)', textAlign: 'left', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                <th style={{ padding: '8px 12px' }}>Worker</th>
                <th style={{ padding: '8px 12px' }}>Service</th>
                <th style={{ padding: '8px 12px' }}>Host</th>
                <th style={{ padding: '8px 12px' }}>Version</th>
                <th style={{ padding: '8px 12px' }}>Status</th>
                <th style={{ padding: '8px 12px' }}>Error Rate</th>
                <th style={{ padding: '8px 12px' }}>p99 Latency</th>
              </tr>
            </thead>
            <tbody>
              {(fleet?.workers ?? []).map((w) => (
                <tr key={w.worker_name} style={{ borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 600 }}>{w.worker_name}</td>
                  <td style={{ padding: '8px 12px', color: 'var(--text-secondary, #a4b5c8)' }}>{w.service_name}</td>
                  <td style={{ padding: '8px 12px', color: 'var(--text-secondary, #a4b5c8)', fontFamily: 'monospace', fontSize: 11 }}>{w.host_id?.slice(0, 8) ?? '—'}</td>
                  <td style={{ padding: '8px 12px', color: 'var(--text-secondary, #a4b5c8)', fontFamily: 'monospace', fontSize: 11 }}>{w.version?.slice(0, 7) ?? '—'}</td>
                  <td style={{ padding: '8px 12px' }}>
                    <StatusDot status={w.status} />
                  </td>
                  <td style={{ padding: '8px 12px', color: 'var(--text-secondary, #a4b5c8)' }}>{(w.error_rate_60s * 100).toFixed(1)}%</td>
                  <td style={{ padding: '8px 12px', color: 'var(--text-secondary, #a4b5c8)' }}>{w.p99_latency_ms.toFixed(0)}ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Error Rate by Phase */}
      <div className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Errors</p>
            <h3>Error rate (last 24h)</h3>
          </div>
          <span className="admin-console-badge" style={{ background: errors && errors.open_errors > 0 ? 'rgba(248,113,113,0.12)' : 'rgba(52,211,153,0.12)', color: errors && errors.open_errors > 0 ? '#f87171' : '#34d399' }}>
            {errors?.open_errors ?? 0} open
          </span>
        </div>
        {errors && errors.top_error_types.length > 0 ? (
          <div style={{ display: 'grid', gap: 8 }}>
            {errors.top_error_types.slice(0, 10).map((et) => (
              <div key={et.error_type} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                <span style={{ fontSize: 13, fontWeight: 500 }}>{et.error_type}</span>
                <span className="admin-console-badge" style={{ background: 'rgba(248,113,113,0.08)', color: '#f87171', minWidth: 'auto', padding: '2px 10px' }}>
                  {et.count}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p style={{ color: 'var(--text-secondary, #a4b5c8)', fontSize: 13 }}>No errors in the last 24 hours.</p>
        )}
      </div>
    </div>
  );
}

function ServiceRow({ name, status, detail }: { name: string; status: 'green' | 'yellow' | 'red'; detail: string }) {
  const color = status === 'green' ? '#34d399' : status === 'yellow' ? '#fbbf24' : '#f87171';
  return (
    <div className="admin-console-permission-row">
      <div>
        <strong>{name}</strong>
        <span>{detail}</span>
      </div>
      <span style={{ width: 10, height: 10, borderRadius: 999, background: color, flexShrink: 0 }} />
    </div>
  );
}

function MetricBox({ label, value, color, icon }: { label: string; value: number; color: string; icon: React.ReactNode }) {
  return (
    <div style={{ background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))', borderRadius: 12, padding: 14, display: 'grid', gap: 4, textAlign: 'center' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, color, fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
        {icon}
        {label}
      </div>
      <div style={{ fontSize: 28, fontWeight: 800, color: 'var(--text-primary, #eff6ff)' }}>{value}</div>
    </div>
  );
}

function StatusDot({ status }: { status: string }) {
  const color = status === 'healthy' ? '#34d399' : status === 'warning' ? '#fbbf24' : '#f87171';
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 700, color }}>
      <span style={{ width: 8, height: 8, borderRadius: 999, background: color }} />
      {status}
    </span>
  );
}
