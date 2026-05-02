import { useEffect, useState } from 'react';
import { FileText, AlertTriangle, CheckCircle, Info, Download } from 'lucide-react';
import { fetchTeamReports, type PipelineReport } from '../../lib/teamConsoleApi';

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

export function ReportsHub({ accessToken }: ReportsHubProps) {
  const [reports, setReports] = useState<PipelineReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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
        const payload = await fetchTeamReports(tid, { accessToken: accessToken!, limit: 50 });
        if (!cancelled) setReports(payload.reports);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();
    return () => { cancelled = true; };
  }, [accessToken]);

  if (!accessToken) {
    return (
      <div className="team-console-usage-empty">
        <Info size={20} />
        <p>Sign in to view pipeline reports.</p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="team-console-usage-empty">
        <p>Loading reports…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="team-console-usage-empty">
        <AlertTriangle size={20} className="text-red-500" />
        <p>{error}</p>
      </div>
    );
  }

  if (reports.length === 0) {
    return (
      <div className="team-console-usage-empty">
        <FileText size={20} />
        <p>No pipeline reports yet. Reports are generated automatically when pipeline jobs complete.</p>
      </div>
    );
  }

  return (
    <section className="team-console-card">
      <div className="team-console-section-heading">
        <div>
          <p className="team-console-eyebrow">Platform audit</p>
          <h3>Recent translation reports across morpheuswire.io</h3>
        </div>
        <span className="team-console-pill">
          {reports.length} report{reports.length > 1 ? 's' : ''}
        </span>
      </div>

      <div className="team-console-permission-table">
        {reports.map((report) => (
          <div className="team-console-permission-row" key={report.id}>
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
                </span>
              </div>
            </div>
            <a
              className="team-console-badge is-enabled inline-flex items-center gap-1"
              href={teamId ? `/api/team/${encodeURIComponent(teamId)}/reports/${encodeURIComponent(report.id)}/download` : '#'}
              target="_blank"
              rel="noopener noreferrer"
            >
              <Download size={12} />
              PDF
            </a>
          </div>
        ))}
      </div>
    </section>
  );
}
