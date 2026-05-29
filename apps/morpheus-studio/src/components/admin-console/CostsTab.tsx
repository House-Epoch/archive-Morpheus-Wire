import { useCallback, useEffect, useState } from 'react';
import { DollarSign } from 'lucide-react';
import { fetchCostsOverview, fetchInfraCostsMtd, type CostsOverviewResponse } from '../../lib/adminConsoleApi';

export function CostsTab({ teamId, accessToken }: { teamId: string; accessToken: string }) {
  const [overview, setOverview] = useState<CostsOverviewResponse | null>(null);
  const [period, setPeriod] = useState('');
  const [, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [o, i] = await Promise.all([
        fetchCostsOverview(teamId, { accessToken, period: period || undefined }).catch(() => null),
        fetchInfraCostsMtd(teamId, { accessToken }).catch(() => null),
      ]);
      setOverview(o);
      void i;
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [accessToken, period, teamId]);

  useEffect(() => {
    load();
  }, [load]);

  const formatUsd = (v: number) => `$${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const formatInt = (v: number) => v.toLocaleString();
  const formatBytes = (v: number) => {
    if (v >= 1024 * 1024) return `${(v / (1024 * 1024)).toFixed(1)} MB`;
    if (v >= 1024) return `${(v / 1024).toFixed(1)} KB`;
    return `${v.toLocaleString()} B`;
  };
  const mechanical = overview?.mechanical_totals;
  const mechanicalProjects = overview?.mechanical_breakdown ?? [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      {/* Period selector + totals */}
      <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <p className="admin-console-eyebrow">Costs</p>
          <h3>{overview?.period || 'Current period'}</h3>
        </div>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <input
            type="month"
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
            style={{ padding: '8px 12px', borderRadius: 10, border: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', fontSize: 13 }}
          />
          <span className="admin-console-badge" style={{ background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: 'var(--accent, #65d3ff)' }}>
            <DollarSign size={12} />
            {formatUsd(overview?.totals.grand_total || 0)}
          </span>
        </div>
      </div>

      {/* Source breakdown */}
      {overview && overview.source_breakdown.length > 0 && (
        <div className="admin-console-card-grid">
          <div className="admin-console-card">
            <p className="admin-console-eyebrow">External API spend by source</p>
            <div style={{ display: 'grid', gap: 8, marginTop: 8 }}>
              {overview.source_breakdown.map((s) => (
                <div key={s.source} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                  <span style={{ fontSize: 13, fontWeight: 500 }}>{s.source}</span>
                  <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
                    <span style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)' }}>{s.calls.toLocaleString()} calls</span>
                    <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--text-primary, #eff6ff)' }}>{formatUsd(s.cost)}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="admin-console-card">
            <p className="admin-console-eyebrow">Totals</p>
            <div style={{ display: 'grid', gap: 12, marginTop: 8 }}>
              <TotalRow label="External API" value={overview.totals.external_api} />
              <TotalRow label="Infrastructure" value={overview.totals.infra} />
              <TotalRow label="Project-attributed infra" value={overview.totals.project_attributed_infra ?? 0} />
              {(overview.totals.unattributed_infra ?? 0) > 0 && (
                <TotalRow label="Unattributed infra" value={overview.totals.unattributed_infra ?? 0} />
              )}
              <TotalRow label="Grand total" value={overview.totals.grand_total} highlight />
            </div>
            {overview.cost_reconciliation?.note && (
              <p style={{ margin: '10px 0 0', fontSize: 11, color: 'var(--text-secondary, #a4b5c8)', lineHeight: 1.4 }}>
                {overview.cost_reconciliation.note}
              </p>
            )}
          </div>
        </div>
      )}

      {mechanical && (
        <div className="admin-console-card-grid">
          <MetricCard label="LLM input tokens" value={formatInt(mechanical.input_tokens)} sub={`${formatInt(mechanical.llm_calls)} LLM calls`} />
          <MetricCard label="Media generations" value={formatInt(mechanical.media_generation_calls)} sub={`${formatInt(mechanical.image_generations)} images / ${formatInt(mechanical.video_generations)} videos`} />
          <MetricCard label="Onboarding + source text" value={formatBytes(mechanical.total_input_text_bytes)} sub={`${formatInt(mechanical.source_file_count)} source files`} />
          <MetricCard label="Observed prompt chars" value={formatInt(mechanical.observed_input_chars)} sub={`${formatInt(mechanical.request_messages)} request messages`} />
          <MetricCard label="Observability signals" value={formatInt(mechanical.pipeline_events)} sub={`${formatInt(mechanical.error_events)} errors / ${formatInt(mechanical.warning_events)} warnings`} />
        </div>
      )}

      {mechanicalProjects.length > 0 && (
        <div className="admin-console-card">
          <p className="admin-console-eyebrow">Mechanical project breakdown</p>
          <div style={{ display: 'grid', gap: 12, marginTop: 10 }}>
            {mechanicalProjects.slice(0, 12).map((project) => (
              <div key={project.project_id} style={{ borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', paddingBottom: 12 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'baseline', marginBottom: 8 }}>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 700, fontSize: 13, color: 'var(--text-primary, #eff6ff)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {project.project_name}
                    </div>
                    <div style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)', fontFamily: 'monospace' }}>{project.project_id.slice(0, 22)}</div>
                  </div>
                  <div style={{ textAlign: 'right', flexShrink: 0 }}>
                    <div style={{ fontWeight: 800, fontSize: 13, color: 'var(--text-primary, #eff6ff)' }}>{formatUsd(project.cost.total)}</div>
                    <div style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)' }}>{formatInt(project.usage.input_tokens)} input tokens</div>
                  </div>
                </div>
                <div style={{ display: 'grid', gap: 6 }}>
                  <BarRow label="Cost" percent={project.bars.cost_percent} value={formatUsd(project.cost.total)} color="var(--accent, #65d3ff)" />
                  <BarRow label="Input" percent={project.bars.input_percent} value={formatBytes(project.mechanics.total_input_text_bytes)} color="#34d399" />
                  <BarRow
                    label="Signals"
                    percent={project.bars.observability_percent}
                    value={`${project.observability.error_events}e / ${project.observability.warning_events}w`}
                    color="#f87171"
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Model breakdown */}
      {overview && overview.model_breakdown.length > 0 && (
        <div className="admin-console-card" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '22px 22px 0' }}>
            <p className="admin-console-eyebrow">Per-model breakdown</p>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ color: 'var(--text-secondary, #a4b5c8)', textAlign: 'left', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))' }}>
                  <th style={{ padding: '10px 14px' }}>Model</th>
                  <th style={{ padding: '10px 14px' }}>Source</th>
                  <th style={{ padding: '10px 14px' }}>Calls</th>
                  <th style={{ padding: '10px 14px' }}>Avg cost</th>
                  <th style={{ padding: '10px 14px' }}>Total</th>
                </tr>
              </thead>
              <tbody>
                {overview.model_breakdown.map((m) => (
                  <tr key={`${m.provider}:${m.model}`} style={{ borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                    <td style={{ padding: '8px 14px', fontWeight: 600 }}>{m.model}</td>
                    <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{m.source}</td>
                    <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{m.calls.toLocaleString()}</td>
                    <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{formatUsd(m.avg_cost)}</td>
                    <td style={{ padding: '8px 14px', fontWeight: 700 }}>{formatUsd(m.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Project costs */}
      {overview && overview.project_costs.length > 0 && (
        <div className="admin-console-card" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '22px 22px 0' }}>
            <p className="admin-console-eyebrow">Project-level costs</p>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ color: 'var(--text-secondary, #a4b5c8)', textAlign: 'left', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))' }}>
                  <th style={{ padding: '10px 14px' }}>Project</th>
                  <th style={{ padding: '10px 14px' }}>Jobs</th>
                  <th style={{ padding: '10px 14px' }}>Replicate</th>
                  <th style={{ padding: '10px 14px' }}>xAI</th>
                  <th style={{ padding: '10px 14px' }}>ElevenLabs</th>
                  <th style={{ padding: '10px 14px' }}>Infra</th>
                  <th style={{ padding: '10px 14px' }}>Total</th>
                </tr>
              </thead>
              <tbody>
                {overview.project_costs.map((p) => (
                  <tr key={p.project_id} style={{ borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                    <td style={{ padding: '8px 14px', fontWeight: 600, fontFamily: 'monospace', fontSize: 12 }}>{p.project_id.slice(0, 16)}…</td>
                    <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{p.jobs}</td>
                    <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{formatUsd(p.replicate)}</td>
                    <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{formatUsd(p.xai)}</td>
                    <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{formatUsd(p.elevenlabs)}</td>
                    <td style={{ padding: '8px 14px', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>{formatUsd(p.infra)}</td>
                    <td style={{ padding: '8px 14px', fontWeight: 700 }}>{formatUsd(p.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

function MetricCard({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="admin-console-card">
      <p className="admin-console-eyebrow">{label}</p>
      <div style={{ fontSize: 22, fontWeight: 850, color: 'var(--text-primary, #eff6ff)', lineHeight: 1.1 }}>{value}</div>
      <div style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)', marginTop: 6 }}>{sub}</div>
    </div>
  );
}

function BarRow({ label, percent, value, color }: { label: string; percent: number; value: string; color: string }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '64px minmax(120px, 1fr) 92px', gap: 10, alignItems: 'center', fontSize: 12 }}>
      <span style={{ color: 'var(--text-secondary, #a4b5c8)', fontWeight: 700 }}>{label}</span>
      <div style={{ height: 8, background: 'rgba(255,255,255,0.05)', borderRadius: 999, overflow: 'hidden' }}>
        <div style={{ width: `${Math.max(0, Math.min(100, percent))}%`, height: '100%', background: color }} />
      </div>
      <span style={{ color: 'var(--text-secondary, #a4b5c8)', fontWeight: 700, textAlign: 'right' }}>{value}</span>
    </div>
  );
}

function TotalRow({ label, value, highlight }: { label: string; value: number; highlight?: boolean }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 0', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
      <span style={{ fontSize: 13, fontWeight: highlight ? 700 : 500, color: highlight ? 'var(--text-primary, #eff6ff)' : 'var(--text-secondary, #a4b5c8)' }}>{label}</span>
      <span style={{ fontSize: 15, fontWeight: 800, color: highlight ? 'var(--accent, #65d3ff)' : 'var(--text-primary, #eff6ff)' }}>
        ${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
      </span>
    </div>
  );
}
