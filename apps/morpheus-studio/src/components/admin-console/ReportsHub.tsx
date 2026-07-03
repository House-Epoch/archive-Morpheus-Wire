import { type CSSProperties, useCallback, useEffect, useState } from 'react';
import { FileText, AlertTriangle, CheckCircle, Info, Download, Receipt, RefreshCw, ShieldCheck } from 'lucide-react';
import {
  downloadPipelineReportArtifact,
  downloadPipelineReportPdf,
  fetchExpenseReportDownloadUrl,
  fetchExpenseReports,
  fetchTeamReports,
  formatUsd,
  triggerExpenseReportGeneration,
  type ExpenseReport,
  type PipelineReport,
} from '../../lib/adminConsoleApi';

interface ReportsHubProps {
  accessToken: string | null;
}

function severityIcon(summary: Record<string, unknown>) {
  const errors = Number(summary?.error_count ?? 0);
  const warns = Number(summary?.warn_count ?? 0);
  if (errors > 0) return <AlertTriangle size={16} className="text-red-500" />;
  if (warns > 0) return <AlertTriangle size={16} className="text-amber-500" />;
  return <CheckCircle size={16} className="text-emerald-500" />;
}

function severityLabel(summary: Record<string, unknown>) {
  const errors = Number(summary?.error_count ?? 0);
  const warns = Number(summary?.warn_count ?? 0);
  const infos = Number(summary?.info_count ?? 0);
  if (errors > 0) return `${errors} error${errors > 1 ? 's' : ''}`;
  if (warns > 0) return `${warns} warn${warns > 1 ? 's' : ''}`;
  if (infos > 0) return `${infos} info`;
  return 'Clean';
}

function pipelinePdfStatus(report: PipelineReport): string {
  const status = String(report.findings_summary?.pdf_status ?? '').trim();
  if (report.storage_object_path) return 'PDF captured';
  if (status === 'ok' && report.local_pdf_available) return 'PDF captured locally';
  if (status === 'ok') return 'PDF missing locally';
  if (status === 'failed') return 'PDF failed';
  if (status === 'timeout') return 'PDF timed out';
  if (status === 'exception') return 'PDF error';
  return 'PDF pending';
}

function isPhaseBoundaryReport(report: PipelineReport): boolean {
  const kind = String(report.report_kind || '').toLowerCase();
  const path = String(report.report_path || '').toLowerCase();
  return kind === 'phase_boundary_validation' || kind.includes('phase_boundary') || path.includes('_validation_');
}

function certificateStatus(report: PipelineReport): string {
  const status = String(report.findings_summary?.overall_status ?? report.findings_summary?.status ?? '').toLowerCase();
  if (status === 'pass' || status === 'warning' || status === 'fail') return status;
  const blocking = Number(report.findings_summary?.blocking_issues ?? 0);
  return blocking > 0 ? 'fail' : 'unknown';
}

function certificateStatusStyle(status: string): CSSProperties {
  switch (status) {
    case 'pass':
      return { background: 'rgba(74,222,128,0.12)', color: '#4ade80' };
    case 'warning':
      return { background: 'rgba(245,158,11,0.14)', color: '#fbbf24' };
    case 'fail':
      return { background: 'rgba(239,68,68,0.12)', color: '#f87171' };
    default:
      return { background: 'rgba(255,255,255,0.05)', color: 'var(--text-secondary, #a4b5c8)' };
  }
}

function certificateIcon(status: string) {
  if (status === 'pass') return <CheckCircle size={16} className="text-emerald-500" />;
  if (status === 'fail') return <AlertTriangle size={16} className="text-red-500" />;
  return <AlertTriangle size={16} className="text-amber-500" />;
}

function missingFieldCount(summary: Record<string, unknown>): number {
  const report = summary.missing_field_report;
  if (!report || typeof report !== 'object' || Array.isArray(report)) return 0;
  return Object.values(report as Record<string, unknown>).reduce<number>((total, value) => {
    if (Array.isArray(value)) return total + value.length;
    return total + (value ? 1 : 0);
  }, 0);
}

function certificateSummary(report: PipelineReport): string {
  const blocking = Number(report.findings_summary?.blocking_issues ?? 0);
  const missing = missingFieldCount(report.findings_summary);
  const duration = Number(report.findings_summary?.performance_metrics && typeof report.findings_summary.performance_metrics === 'object'
    ? (report.findings_summary.performance_metrics as Record<string, unknown>).validation_duration_ms
    : 0);
  const bits = [
    `${blocking} blocking`,
    `${missing} missing field${missing === 1 ? '' : 's'}`,
  ];
  if (duration > 0) bits.push(`${duration}ms`);
  return bits.join(' · ');
}

function artifactLabel(report: PipelineReport): string {
  const path = String(report.report_path || '').toLowerCase();
  if (path.endsWith('.json') || report.artifact_content_type === 'application/json') return 'JSON';
  if (path.endsWith('.pdf') || report.artifact_content_type === 'application/pdf') return 'PDF';
  return 'File';
}

export function ReportsHub({ accessToken }: ReportsHubProps) {
  const [reports, setReports] = useState<PipelineReport[]>([]);
  const [expenseReports, setExpenseReports] = useState<ExpenseReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [downloadingPipelineReportId, setDownloadingPipelineReportId] = useState<string | null>(null);
  const [downloadingArtifactReportId, setDownloadingArtifactReportId] = useState<string | null>(null);

  const [teamId, setTeamId] = useState<string | null>(null);

  useEffect(() => {
    if (!accessToken) {
      setLoading(false);
      return;
    }

    let cancelled = false;

    async function load() {
      try {
        setLoading(true);
        setError(null);
        const teamsRes = await fetch('/api/team/teams', {
          headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
        });
        if (!teamsRes.ok) throw new Error('Failed to load teams');
        const teamsPayload = await teamsRes.json();
        const teams = teamsPayload.teams || [];
        if (!teams.length) {
          if (!cancelled) setReports([]);
          return;
        }
        const tid = teams[0].id;
        if (!cancelled) setTeamId(tid);
        const [reportsResult, expenseResult] = await Promise.all([
          fetchTeamReports(tid, { accessToken: accessToken!, limit: 50 }),
          fetchExpenseReports(tid, { accessToken: accessToken!, limit: 24 }).catch(
            () => ({ reports: [] as ExpenseReport[], limit: 0 }),
          ),
        ]);
        if (!cancelled) {
          setReports(reportsResult.reports);
          setExpenseReports(expenseResult.reports);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();
    return () => { cancelled = true; };
  }, [accessToken]);

  // Reload expense reports only — used after triggering generation so
  // the new PDF surfaces in the list without re-pulling pipeline reports.
  const reloadExpenseReports = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      const expenseResult = await fetchExpenseReports(teamId, {
        accessToken,
        limit: 24,
      });
      setExpenseReports(expenseResult.reports);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const handleGenerate = useCallback(async () => {
    if (!accessToken || !teamId || generating) return;
    setGenerating(true);
    setError(null);
    try {
      await triggerExpenseReportGeneration(teamId, { accessToken });
      await reloadExpenseReports();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setGenerating(false);
    }
  }, [accessToken, teamId, generating, reloadExpenseReports]);

  const handleDownload = useCallback(async (reportId: string) => {
    if (!accessToken || !teamId) return;
    try {
      const result = await fetchExpenseReportDownloadUrl(teamId, reportId, { accessToken });
      window.open(result.download_url, '_blank', 'noopener,noreferrer');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const handlePipelineDownload = useCallback(async (report: PipelineReport) => {
    if (!accessToken || !teamId || downloadingPipelineReportId) return;
    setDownloadingPipelineReportId(report.id);
    setError(null);
    try {
      const blob = await downloadPipelineReportPdf(teamId, report.id, { accessToken });
      const objectUrl = URL.createObjectURL(blob);
      const filename = String(report.report_path || `${report.report_kind || 'pipeline-report'}.pdf`)
        .split(/[\\/]/)
        .pop()
        || 'pipeline-report.pdf';
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename.endsWith('.pdf') ? filename : `${filename}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setDownloadingPipelineReportId(null);
    }
  }, [accessToken, teamId, downloadingPipelineReportId]);

  const handleArtifactDownload = useCallback(async (report: PipelineReport) => {
    if (!accessToken || !teamId || downloadingArtifactReportId) return;
    setDownloadingArtifactReportId(report.id);
    setError(null);
    try {
      const blob = await downloadPipelineReportArtifact(teamId, report.id, { accessToken });
      const objectUrl = URL.createObjectURL(blob);
      const filename = String(report.report_path || `${report.report_kind || 'pipeline-report'}.json`)
        .split(/[\\/]/)
        .pop()
        || 'pipeline-report.json';
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setDownloadingArtifactReportId(null);
    }
  }, [accessToken, teamId, downloadingArtifactReportId]);

  const validationReports = reports.filter(isPhaseBoundaryReport);
  const auditReports = reports.filter((report) => !isPhaseBoundaryReport(report));

  if (!accessToken) {
    return (
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Sign in to view pipeline reports.</p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="admin-console-usage-empty">
        <p>Loading reports…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="admin-console-usage-empty">
        <AlertTriangle size={20} className="text-red-500" />
        <p>{error}</p>
      </div>
    );
  }

  return (
    <div className="admin-console-usage-hub">
      {/* ─────────── Monthly expense reports ─────────── */}
      <section className="admin-console-card" data-testid="admin-console-expense-reports">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Platform finance</p>
            <h3>Monthly expense reports</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              Itemized PDFs auto-generated on the 1st of each month — per-model AI spend, Railway compute, and platform totals.
            </p>
          </div>
          <button
            type="button"
            onClick={handleGenerate}
            disabled={generating || !teamId}
            className="admin-console-usage-refresh"
            title="Generate / regenerate the previous month's report"
          >
            <RefreshCw size={14} className={generating ? 'is-spinning' : ''} />
            {generating ? 'Generating…' : 'Generate latest'}
          </button>
        </div>
        {expenseReports.length === 0 ? (
          <div className="admin-console-usage-empty">
            <Receipt size={20} />
            <p>
              No expense reports yet. Click <em>Generate latest</em> to generate the previous calendar month's
              report, or wait for the scheduled job on the 1st.
            </p>
          </div>
        ) : (
          <div className="admin-console-permission-table">
            {expenseReports.map((report) => (
              <div className="admin-console-permission-row" key={report.id}>
                <div className="flex items-center gap-3">
                  <Receipt size={16} className="text-emerald-500" />
                  <div>
                    <strong>{report.period_label}</strong>
                    <span className="block text-sm text-gray-500">
                      Total {formatUsd(report.total_usd)}
                      {' · '}AI {formatUsd(report.ai_cost_usd)}
                      {' · '}Railway {formatUsd(report.infra_cost_usd)}
                    </span>
                    <span className="inline-flex items-center gap-1 text-xs text-gray-500 mt-1">
                      {(report.line_items || []).length} line item{(report.line_items || []).length === 1 ? '' : 's'}
                      {' · generated '}{new Date(report.generated_at).toLocaleString()}
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  className="admin-console-badge is-enabled inline-flex items-center gap-1"
                  onClick={() => handleDownload(report.id)}
                  disabled={!report.pdf_storage_path}
                  title={report.pdf_storage_path ? 'Download PDF' : 'PDF not yet uploaded'}
                  style={{ cursor: report.pdf_storage_path ? 'pointer' : 'not-allowed', border: 'none' }}
                >
                  <Download size={12} />
                  PDF
                </button>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* ─────────── Phase boundary validation reports ─────────── */}
      <section className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Structural health</p>
            <h3>Cross-Bracing inspection certificates</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              Machine-readable phase-boundary certificates generated after worker completion.
            </p>
          </div>
          <span className="admin-console-pill">
            <ShieldCheck size={12} />
            {validationReports.length} certificate{validationReports.length === 1 ? '' : 's'}
          </span>
        </div>

        {validationReports.length === 0 ? (
          <div className="admin-console-usage-empty">
            <ShieldCheck size={20} />
            <p>No cross-bracing certificates yet. They will appear here as phase boundary validation reports land.</p>
          </div>
        ) : (
          <div className="admin-console-permission-table">
            {validationReports.map((report) => {
              const status = certificateStatus(report);
              return (
                <div className="admin-console-permission-row" key={report.id}>
                  <div className="flex items-center gap-3">
                    {certificateIcon(status)}
                    <div>
                      <strong>{report.project_title}</strong>
                      <span className="block text-sm text-gray-500">
                        Job {report.job_key}
                        {report.phase_completed != null ? ` · Phase ${report.phase_completed}` : ''}
                        {' · '}
                        {new Date(report.created_at).toLocaleString()}
                      </span>
                      <span className="inline-flex items-center gap-1 text-xs text-gray-500 mt-1">
                        {certificateSummary(report)}
                        {report.report_path ? ` · ${report.report_path}` : ''}
                      </span>
                    </div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span className="admin-console-pill" style={certificateStatusStyle(status)}>
                      {status.toUpperCase()}
                    </span>
                    {report.artifact_available ? (
                      <button
                        type="button"
                        className="admin-console-badge is-enabled inline-flex items-center gap-1"
                        onClick={() => void handleArtifactDownload(report)}
                        disabled={downloadingArtifactReportId === report.id}
                        title={`Download ${artifactLabel(report)} certificate`}
                        style={{ cursor: 'pointer', border: 'none' }}
                      >
                        <Download size={12} />
                        {downloadingArtifactReportId === report.id ? 'Downloading...' : artifactLabel(report)}
                      </button>
                    ) : (
                      <span
                        className="admin-console-badge is-disabled inline-flex items-center gap-1"
                        title="Certificate artifact is not available locally or in storage"
                      >
                        <Download size={12} />
                        {artifactLabel(report)}
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* ─────────── Pipeline translation reports ─────────── */}
      {auditReports.length === 0 ? (
        <section className="admin-console-card">
          <div className="admin-console-usage-empty">
            <FileText size={20} />
            <p>No pipeline reports yet. Reports are generated automatically when pipeline jobs complete.</p>
          </div>
        </section>
      ) : (
        <section className="admin-console-card">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Platform audit</p>
              <h3>Recent translation reports across morpheuswire.io</h3>
            </div>
            <span className="admin-console-pill">
              {auditReports.length} report{auditReports.length > 1 ? 's' : ''}
            </span>
          </div>

          <div className="admin-console-permission-table">
            {auditReports.map((report) => (
              <div className="admin-console-permission-row" key={report.id}>
                <div className="flex items-center gap-3">
                  {severityIcon(report.findings_summary)}
                  <div>
                    <strong>{report.project_title}</strong>
                    <span className="block text-sm text-gray-500">
                      Job {report.job_key}
                      {report.phase_completed != null ? ` · Phase ${report.phase_completed}` : ''}
                      {' · '}
                      {new Date(report.created_at).toLocaleString()}
                    </span>
                    <span className="inline-flex items-center gap-1 text-xs text-gray-500 mt-1">
                      {severityLabel(report.findings_summary)}
                      {report.report_kind ? ` · ${report.report_kind}` : ''}
                      {` · ${pipelinePdfStatus(report)}`}
                    </span>
                  </div>
                </div>
                {report.pdf_available ? (
                  <button
                    type="button"
                    className="admin-console-badge is-enabled inline-flex items-center gap-1"
                    onClick={() => void handlePipelineDownload(report)}
                    disabled={downloadingPipelineReportId === report.id}
                    title="Download PDF"
                    style={{ cursor: 'pointer', border: 'none' }}
                  >
                    <Download size={12} />
                    {downloadingPipelineReportId === report.id ? 'Downloading...' : 'PDF'}
                  </button>
                ) : (
                  <span
                    className="admin-console-badge is-disabled inline-flex items-center gap-1"
                    title={pipelinePdfStatus(report)}
                  >
                    <Download size={12} />
                    PDF
                  </span>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
