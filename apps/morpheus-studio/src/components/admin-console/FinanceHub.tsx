import { useEffect, useState } from 'react';
import { Download, RefreshCw, TrendingUp } from 'lucide-react';
import {
  downloadFinanceCsv,
  fetchFinanceMargins,
  formatUsd,
  type FinanceMarginsResponse,
  type FinanceReportKind,
} from '../../lib/adminConsoleApi';
import { UsageHub } from './UsageHub';
import { FinancialsTab } from './FinancialsTab';
import { ChargeRatesTab } from './ChargeRatesTab';

type FinanceTab = 'margins' | 'usage' | 'model' | 'rates';

const WINDOWS: { label: string; days: number }[] = [
  { label: '7d', days: 7 },
  { label: '30d', days: 30 },
  { label: '90d', days: 90 },
];

function isoDaysAgo(days: number): string {
  const d = new Date(Date.now() - days * 86400_000);
  return d.toISOString().slice(0, 10);
}

function MarginsPanel({ teamId, accessToken }: { teamId: string; accessToken: string }) {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<FinanceMarginsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<FinanceReportKind | null>(null);

  const load = async (windowDays: number) => {
    setLoading(true);
    try {
      const response = await fetchFinanceMargins(teamId, {
        accessToken,
        from: isoDaysAgo(windowDays),
      });
      setData(response);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load margins');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(days);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teamId, accessToken, days]);

  const exportCsv = async (report: FinanceReportKind) => {
    setExporting(report);
    try {
      await downloadFinanceCsv(teamId, report, { accessToken, from: isoDaysAgo(days) });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Export failed');
    } finally {
      setExporting(null);
    }
  };

  const totals = data?.totals;
  return (
    <div>
      <div className="admin-console-usage-header-controls" style={{ marginBottom: 12, flexWrap: 'wrap' }}>
        <div className="admin-console-usage-window">
          {WINDOWS.map((w) => (
            <button
              key={w.days}
              type="button"
              className={`admin-console-usage-window-btn ${days === w.days ? 'is-active' : ''}`.trim()}
              onClick={() => setDays(w.days)}
            >
              {w.label}
            </button>
          ))}
        </div>
        {(['costs', 'revenue', 'margins', 'usage'] as FinanceReportKind[]).map((report) => (
          <button
            key={report}
            type="button"
            className="admin-console-back"
            onClick={() => void exportCsv(report)}
            disabled={exporting != null}
          >
            <Download size={13} /> {exporting === report ? 'Exporting…' : `${report} CSV`}
          </button>
        ))}
        <button
          type="button"
          className="admin-console-usage-refresh"
          onClick={() => void load(days)}
          title="Refresh"
        >
          <RefreshCw size={14} />
        </button>
      </div>

      {error ? <div className="admin-console-usage-error">{error}</div> : null}

      {totals ? (
        <div className="admin-console-card-grid" style={{ marginBottom: 14 }}>
          <div className="admin-console-card">
            <p className="admin-console-eyebrow">Revenue · {days}d</p>
            <h3>{formatUsd(totals.revenue_usd)}</h3>
            <p>{totals.orders} succeeded orders</p>
          </div>
          <div className="admin-console-card">
            <p className="admin-console-eyebrow">API costs</p>
            <h3>{formatUsd(totals.api_cost_usd)}</h3>
            <p>model + media spend</p>
          </div>
          <div className="admin-console-card">
            <p className="admin-console-eyebrow">Infra costs</p>
            <h3>{formatUsd(totals.infra_cost_usd)}</h3>
            <p>compute · network · storage</p>
          </div>
          <div className="admin-console-card">
            <p className="admin-console-eyebrow">Margin</p>
            <h3>{formatUsd(totals.margin_usd)}</h3>
            <p>{totals.margin_pct != null ? `${totals.margin_pct}% of revenue` : 'no revenue in window'}</p>
          </div>
        </div>
      ) : null}

      {loading && !data ? (
        <div className="admin-console-card">Loading margins…</div>
      ) : data ? (
        <>
          <div className="admin-console-jobs-table-wrapper">
            <table className="admin-console-jobs-table">
              <thead>
                <tr>
                  <th>Day</th><th>Revenue</th><th>Orders</th><th>API</th>
                  <th>Infra</th><th>Margin $</th><th>Margin %</th>
                </tr>
              </thead>
              <tbody>
                {[...data.daily].reverse().map((row) => (
                  <tr key={row.day}>
                    <td>{row.day}</td>
                    <td>{formatUsd(row.revenue_usd)}</td>
                    <td>{row.orders}</td>
                    <td>{formatUsd(row.api_cost_usd)}</td>
                    <td>{formatUsd(row.infra_cost_usd)}</td>
                    <td className={row.margin_usd >= 0 ? '' : 'admin-console-ledger-error'}>
                      {formatUsd(row.margin_usd)}
                    </td>
                    <td>{row.margin_pct != null ? `${row.margin_pct}%` : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {data.projects.length ? (
            <div className="admin-console-card admin-console-card-wide" style={{ marginTop: 14 }}>
              <div className="admin-console-section-heading">
                <p className="admin-console-eyebrow">Top projects by API cost · {days}d</p>
              </div>
              <div className="admin-console-jobs-table-wrapper">
                <table className="admin-console-jobs-table">
                  <thead>
                    <tr><th>Project</th><th>Jobs</th><th>Tokens</th><th>API cost</th></tr>
                  </thead>
                  <tbody>
                    {data.projects.slice(0, 15).map((project) => (
                      <tr key={project.project_id}>
                        <td>{project.project_id}</td>
                        <td>{project.jobs_count}</td>
                        <td>{project.total_tokens.toLocaleString()}</td>
                        <td>{formatUsd(project.api_cost_usd, 4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

/** Finance section — merges Usage & Costs, the financial model, and the new
 * margins + CSV export panel into one sidebar entry (redesign §2.6). */
export function FinanceHub({
  teamId,
  accessToken,
  canSeeAdminOnly,
  isSuperAdmin = false,
}: {
  teamId: string;
  accessToken: string;
  canSeeAdminOnly: boolean;
  isSuperAdmin?: boolean;
}) {
  const [tab, setTab] = useState<FinanceTab>(canSeeAdminOnly ? 'margins' : 'usage');
  const tabs: { id: FinanceTab; label: string; adminOnly?: boolean; superAdminOnly?: boolean }[] = [
    { id: 'margins', label: 'Margins & exports', adminOnly: true },
    { id: 'usage', label: 'Usage & costs' },
    { id: 'model', label: 'Financial model', adminOnly: true },
    { id: 'rates', label: 'Charge rates', superAdminOnly: true },
  ];
  const visible = tabs.filter((t) => {
    if (t.superAdminOnly) return isSuperAdmin;
    if (t.adminOnly) return canSeeAdminOnly;
    return true;
  });
  const active = visible.some((t) => t.id === tab) ? tab : visible[0].id;
  return (
    <div>
      <div className="admin-console-section-tabs">
        {visible.map((t) => (
          <button
            key={t.id}
            type="button"
            className={active === t.id ? 'is-active' : ''}
            onClick={() => setTab(t.id)}
          >
            {t.id === 'margins' ? <TrendingUp size={13} /> : null} {t.label}
          </button>
        ))}
      </div>
      {active === 'margins' ? <MarginsPanel teamId={teamId} accessToken={accessToken} /> : null}
      {active === 'usage' ? <UsageHub accessToken={accessToken} /> : null}
      {active === 'model' ? <FinancialsTab teamId={teamId} accessToken={accessToken} /> : null}
      {active === 'rates' && isSuperAdmin ? (
        <ChargeRatesTab teamId={teamId} accessToken={accessToken} />
      ) : null}
    </div>
  );
}
