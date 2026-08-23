import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  Activity,
  AlertTriangle,
  Box,
  Camera,
  CheckCircle2,
  Database,
  Download,
  FileCheck2,
  GitBranch,
  Loader2,
  RefreshCw,
  ScanSearch,
  ShieldCheck,
  X,
} from 'lucide-react';
import API from '../services/api';
import type {
  WorkflowObservabilityAnomaly,
  WorkflowObservabilityArtifact,
  WorkflowObservabilityReport,
  WorkflowObservabilityStage,
  WorkerStatus,
} from '../types';
import { errorMessageFromUnknown } from '../lib/errorToast';
import { humanizeWorkerFailure } from '../lib/pipelineDisplay';
import { useMorpheusStore } from '../store';
import { WorkerRetryButton } from './WorkerActivity';
import { getWorkerDisplayState } from './workerActivityState';

interface WorkflowDiagnosticsButtonProps {
  projectId: string;
}

const LIVE_REFRESH_MS = 4_000;

function retryFailureGenerationKey(worker: WorkerStatus): string | null {
  const statusAsOf = worker.statusAsOf?.trim() || null;
  const phaseStartedAt = worker.phaseStartedAt?.trim() || null;
  // A default zero is not an attempt marker. Older/local payloads commonly
  // emit failedCount=0 for every attempt, which would otherwise suppress a
  // same-id re-failure indefinitely when timestamps are unavailable.
  const failedCount = Number.isFinite(worker.failedCount) && Number(worker.failedCount) > 0
    ? Number(worker.failedCount)
    : null;
  if (statusAsOf === null && phaseStartedAt === null && failedCount === null) return null;
  return JSON.stringify([worker.id, statusAsOf, phaseStartedAt, failedCount]);
}

function formatDuration(value?: number | null): string {
  const seconds = Number(value ?? 0);
  if (!Number.isFinite(seconds) || seconds <= 0) return '—';
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const minutes = Math.floor(seconds / 60);
  const remainder = Math.round(seconds % 60);
  if (minutes < 60) return `${minutes}m ${remainder}s`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

function formatBytes(value?: number | null): string {
  const bytes = Number(value ?? 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

function formatTimestamp(value?: string | null): string {
  if (!value) return '—';
  const timestamp = Date.parse(value);
  if (!Number.isFinite(timestamp)) return value;
  return new Date(timestamp).toLocaleString();
}

function stageStatusClass(stage: WorkflowObservabilityStage): string {
  const status = stage.status.toLowerCase();
  if (status === 'completed' || status === 'complete' || status === 'skipped') return 'is-complete';
  if (status === 'running' || status === 'queued') return 'is-running';
  if (status === 'failed' || status === 'blocked' || status === 'cancelled') return 'is-error';
  return 'is-idle';
}

function StageTimeline({ stages }: { stages: WorkflowObservabilityStage[] }) {
  return (
    <div className="workflow-diag-stage-list" data-testid="workflow-diag-stages">
      {stages.map((stage) => (
        <article className={`workflow-diag-stage ${stageStatusClass(stage)}`} key={`${stage.phaseNumber}:${stage.stageKey}`}>
          <div className="workflow-diag-stage-rail" aria-hidden="true">
            <span>{stage.phaseNumber}</span>
          </div>
          <div className="workflow-diag-stage-copy">
            <div className="workflow-diag-stage-title">
              <strong>{stage.label || stage.stageKey}</strong>
              <em>{stage.status.replace(/_/g, ' ')}</em>
            </div>
            <div className="workflow-diag-stage-meta">
              <span>{formatDuration(stage.durationSeconds)}</span>
              <span>{stage.inputArtifactCount ?? 0} inputs</span>
              <span>{stage.outputArtifactCount ?? 0} outputs</span>
              {stage.issues?.length ? <span className="is-error">{stage.issues.length} gate issue(s)</span> : null}
            </div>
            {stage.errorMessage ? (
              <p className="workflow-diag-inline-error">
                {humanizeWorkerFailure(stage.errorMessage)}
              </p>
            ) : null}
          </div>
        </article>
      ))}
    </div>
  );
}

function Finding({ finding }: { finding: WorkflowObservabilityAnomaly }) {
  return (
    <article className={`workflow-diag-finding is-${finding.severity}`} data-anomaly-code={finding.code}>
      <div className="workflow-diag-finding-icon">
        {finding.severity === 'critical' ? <AlertTriangle size={16} /> : <Activity size={16} />}
      </div>
      <div>
        <div className="workflow-diag-finding-title">
          <strong>{finding.title}</strong>
          <code>{finding.code}</code>
        </div>
        <p>{humanizeWorkerFailure(finding.message)}</p>
        {finding.evidence && Object.keys(finding.evidence).length > 0 ? (
          <details>
            <summary>Evidence</summary>
            <pre>{JSON.stringify(finding.evidence, null, 2)}</pre>
          </details>
        ) : null}
      </div>
    </article>
  );
}

function ArtifactTable({ artifacts, totalCount }: { artifacts: WorkflowObservabilityArtifact[]; totalCount: number }) {
  const [filter, setFilter] = useState('');
  const filtered = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    const rows = needle
      ? artifacts.filter((artifact) =>
          `${artifact.relPath} ${artifact.artifactKind} ${artifact.stageKey} ${artifact.role}`.toLowerCase().includes(needle),
        )
      : artifacts;
    return rows.slice(0, 150);
  }, [artifacts, filter]);

  return (
    <div>
      <label className="workflow-diag-filter">
        <span>Filter evidence</span>
        <input
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
          placeholder="ActFrame, grounding, frame id, path…"
          data-testid="workflow-diag-artifact-filter"
        />
      </label>
      <div className="workflow-diag-table-wrap">
        <table className="workflow-diag-table">
          <thead>
            <tr><th>Artifact</th><th>Kind</th><th>Stage / role</th><th>Size</th><th>Integrity</th></tr>
          </thead>
          <tbody>
            {filtered.map((artifact) => (
              <tr key={`${artifact.artifactId}:${artifact.role}`}>
                <td title={artifact.relPath}>{artifact.relPath}</td>
                <td>{artifact.artifactKind.replace(/_/g, ' ')}</td>
                <td>{artifact.stageKey.replace(/^phase_/, 'P').replace(/_/g, ' ')} · {artifact.role}</td>
                <td>{formatBytes(artifact.sizeBytes)}</td>
                <td>
                  <span className={`workflow-diag-integrity ${artifact.existsNow ? 'is-ok' : 'is-error'}`}>
                    {artifact.existsNow ? (artifact.contentSha256 ? artifact.contentSha256.slice(0, 10) : artifact.hashState || 'observed') : 'missing'}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {totalCount > filtered.length ? (
        <p className="workflow-diag-table-note">Showing {filtered.length} of {totalCount} recorded artifacts. Refine the filter to inspect a specific handoff.</p>
      ) : null}
    </div>
  );
}

function StoryAtomDecisionTable({ report }: { report: WorkflowObservabilityReport }) {
  const execution = report.storyAtomExecution;
  if (!execution) return null;
  const decisions = execution.decisions.slice(0, 200);
  return (
    <section className="workflow-diag-card workflow-diag-artifacts" data-testid="workflow-diag-storyatom">
      <div className="workflow-diag-section-heading">
        <div><GitBranch size={17} /><h3>Story revision alignment</h3></div>
        <span>
          {execution.summary.aligned} aligned · {execution.summary.mismatched} mismatched · {execution.summary.unknown} unknown
        </span>
      </div>
      <p className="workflow-diag-table-note">
        Current authoring revision: {execution.currentAuthoringRevision || 'not recorded'}.
        Package readiness and queue transport are reported independently.
      </p>
      {decisions.length ? (
        <div className="workflow-diag-table-wrap">
          <table className="workflow-diag-table">
            <thead>
              <tr><th>Package</th><th>Readiness</th><th>Lane</th><th>Revision</th><th>Decision</th></tr>
            </thead>
            <tbody>
              {decisions.map((decision) => {
                const match = decision.revisions.match;
                return (
                  <tr key={`${decision.packageId}:${decision.itemId}`}>
                    <td title={decision.itemId}>
                      {decision.packageId}
                      {decision.authoritative === false ? (
                        <small>Lookup alias · not completion evidence</small>
                      ) : null}
                    </td>
                    <td>{decision.readiness.replace(/_/g, ' ')}</td>
                    <td>{decision.selectedLane || 'not recorded'}</td>
                    <td>
                      <span className={`workflow-diag-integrity ${match === false ? 'is-error' : match === true ? 'is-ok' : ''}`}>
                        {match === false ? 'mismatch' : match === true ? 'aligned' : 'unknown'}
                      </span>
                    </td>
                    <td>
                      <span>{decision.displayMessage}</span>
                      <details>
                        <summary>Evidence</summary>
                        <pre>{JSON.stringify({
                          reasonCode: decision.reasonCode,
                          artifactAliasOf: decision.artifactAliasOf,
                          authoritative: decision.authoritative,
                          revisions: decision.revisions,
                          fingerprints: decision.fingerprints,
                          jobKey: decision.jobKey,
                          runId: decision.runId,
                          retryId: decision.retryId,
                          timestamps: decision.timestamps,
                        }, null, 2)}</pre>
                      </details>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="workflow-diag-empty">
          <Activity size={20} />
          <strong>No package decisions recorded</strong>
          <span>Package revision evidence will appear after a package-native generation pass.</span>
        </div>
      )}
    </section>
  );
}

function WorkflowDiagnosticsModal({
  projectId,
  report,
  loading,
  scanning,
  error,
  failedWorker,
  onClose,
  onRefresh,
  onScan,
  onRetrySuccess,
}: {
  projectId: string;
  report: WorkflowObservabilityReport | null;
  loading: boolean;
  scanning: boolean;
  error: string | null;
  failedWorker: {
    id: string;
    message: string | null;
    failureCause?: string | null;
    failureExcerpt?: string | null;
  } | null;
  onClose(): void;
  onRefresh(): void;
  onScan(): void;
  onRetrySuccess(): void;
}) {
  const native = report?.native3d;
  const frames = native?.frames;
  const prompts = native?.image_prompts;
  const running = report?.run?.status === 'running';
  const health = report?.health;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return createPortal(
    <div className="workflow-diag-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="workflow-diag-modal" role="dialog" aria-modal="true" aria-label="Pipeline ledger and integrity diagnostics" data-testid="workflow-diagnostics-modal">
        <header className="workflow-diag-header">
          <div>
            <span className="workflow-diag-kicker"><Database size={13} /> Local workflow ledger</span>
            <h2>Pipeline integrity</h2>
            <p>Run → stage → attempt → artifact evidence, with native 3D handoff checks.</p>
          </div>
          <div className="workflow-diag-header-actions">
            {report?.links?.json ? <a href={report.links.json} target="_blank" rel="noreferrer" title="Open JSON report"><Download size={15} /> JSON</a> : null}
            {report?.links?.markdown ? <a href={report.links.markdown} target="_blank" rel="noreferrer" title="Open Markdown report"><FileCheck2 size={15} /> Report</a> : null}
            <button type="button" onClick={onClose} aria-label="Close diagnostics"><X size={18} /></button>
          </div>
        </header>

        <div className="workflow-diag-toolbar">
          <div className="workflow-diag-live-state">
            <span className={`workflow-diag-health-dot is-${health?.status || 'unavailable'}`} />
            <strong>{health ? `${health.score}/100 · ${health.status}` : 'Loading health'}</strong>
            <em>{report?.recording.enabled ? `${report.recording.mode} recorder` : 'inventory scan'} · {report?.recording.claimAuthority || 'jobs'} authority</em>
            {running ? <span className="workflow-diag-live"><Loader2 size={12} /> Live</span> : null}
          </div>
          <div className="workflow-diag-toolbar-actions">
            {/* Recovery affordance in-context: the nav strip's Retry sits
                behind this modal, so a failed run must be retryable from the
                surface the user is actually reading (2026-07-14 drive found
                the occluded-Retry dead end). */}
            {failedWorker ? (
              <WorkerRetryButton
                workerId={failedWorker.id}
                failureMessage={failedWorker.message}
                onRetrySuccess={onRetrySuccess}
                testId="workflow-diag-retry-btn"
              />
            ) : null}
            <button type="button" onClick={onRefresh} disabled={loading || scanning}><RefreshCw size={14} className={loading ? 'btn-spinner' : ''} /> Refresh</button>
            <button type="button" className="is-primary" onClick={onScan} disabled={loading || scanning} data-testid="workflow-diag-scan">
              {scanning ? <Loader2 size={14} className="btn-spinner" /> : <ScanSearch size={14} />}
              {running ? 'Scan live evidence' : 'Verify integrity'}
            </button>
          </div>
        </div>

        {error ? <div className="workflow-diag-error"><AlertTriangle size={16} /> {error}</div> : null}

        {/* The worker's typed copy for an unclassified failure is
            "This step stopped before it finished." — true, and useless. The
            real text is already persisted as a redacted excerpt for exactly
            this reason; it just had no reader. A live export failure showed
            the generic line through three retries while the job row said
            `missing complete clips: <10 ids>`. Diagnostics is where someone
            has already come looking, so it is served here rather than in the
            member-facing status line. */}
        {failedWorker?.failureExcerpt ? (
          <div className="workflow-diag-failure" data-testid="workflow-diag-failure-excerpt">
            <div className="workflow-diag-failure-head">
              <AlertTriangle size={15} />
              <strong>{failedWorker.id} failed</strong>
              {failedWorker.failureCause ? <code>{failedWorker.failureCause}</code> : null}
            </div>
            <pre>{failedWorker.failureExcerpt}</pre>
          </div>
        ) : null}
        {!report && loading ? <div className="workflow-diag-loading"><Loader2 size={22} className="btn-spinner" /> Reading ledger and project artifacts…</div> : null}

        {report ? (
          <div className="workflow-diag-body">
            <div className="workflow-diag-summary-grid">
              <article><Activity size={16} /><span>Run</span><strong>{report.run?.status || 'inventory'}</strong><em>{formatDuration(report.run?.durationSeconds)}</em></article>
              <article><GitBranch size={16} /><span>Stages</span><strong>{report.counts.completedStages ?? 0}/{report.counts.stages ?? 0}</strong><em>{report.counts.attempts ?? 0} attempt(s)</em></article>
              <article><Box size={16} /><span>Artifacts</span><strong>{report.counts.artifacts ?? 0}</strong><em>{formatBytes(report.counts.artifactBytes)}</em></article>
              <article className={(report.health.critical || report.health.warning) ? 'is-warning' : 'is-ok'}><ShieldCheck size={16} /><span>Findings</span><strong>{report.counts.anomalies ?? 0}</strong><em>{report.health.critical} critical · {report.health.warning} warning</em></article>
            </div>

            <section className={`workflow-diag-native ${native?.ready ? 'is-ready' : 'is-attention'}`} data-testid="workflow-diag-native3d">
              <div className="workflow-diag-section-heading">
                <div><Camera size={17} /><h3>Native 3D handoff</h3></div>
                <span>{native ? (native.ready ? <><CheckCircle2 size={13} /> Complete</> : <><AlertTriangle size={13} /> Needs attention</>) : 'Awaiting graph'}</span>
              </div>
              <div className="workflow-diag-native-grid">
                <div><span>ActFrames</span><strong>{frames?.with_act_frame ?? 0}/{frames?.total ?? 0}</strong></div>
                <div><span>Spatial grounding</span><strong>{frames?.with_spatial_grounding ?? 0}/{frames?.total ?? 0}</strong></div>
                <div><span>Camera mismatches</span><strong>{native?.camera_facing?.mismatch_count ?? 0}</strong></div>
                <div><span>Prompts with previs</span><strong>{prompts?.with_native_previs ?? 0}/{prompts?.found ?? 0}</strong></div>
              </div>
              {!native ? <p>The graph has not been authored yet. This panel will begin checking camera, placement, construct, ActFrame, grounding, and prompt lineage after graphing.</p> : null}
            </section>

            <StoryAtomDecisionTable report={report} />

            <div className="workflow-diag-columns">
              <section className="workflow-diag-card">
                <div className="workflow-diag-section-heading"><div><GitBranch size={17} /><h3>Stage ledger</h3></div><span>{formatTimestamp(report.generatedAt)}</span></div>
                <StageTimeline stages={report.stages} />
              </section>
              <section className="workflow-diag-card">
                <div className="workflow-diag-section-heading"><div><AlertTriangle size={17} /><h3>Integrity findings</h3></div><span>{report.anomalies.length}</span></div>
                <div className="workflow-diag-findings" data-testid="workflow-diag-findings">
                  {report.anomalies.length ? report.anomalies.map((finding) => <Finding key={finding.anomalyId} finding={finding} />) : (
                    <div className="workflow-diag-empty"><CheckCircle2 size={20} /><strong>No mismatches detected</strong><span>Recorded lifecycle, artifacts, manifest, and handoff evidence agree.</span></div>
                  )}
                </div>
              </section>
            </div>

            <section className="workflow-diag-card workflow-diag-artifacts">
              <div className="workflow-diag-section-heading"><div><Database size={17} /><h3>Artifact and lineage evidence</h3></div><span>{report.counts.edges ?? 0} edge(s)</span></div>
              <ArtifactTable artifacts={report.artifacts} totalCount={report.counts.artifacts ?? report.artifacts.length} />
            </section>

            <footer className="workflow-diag-footer">
              <span>Project {projectId}</span>
              <span>Run {report.run?.runId ? report.run.runId.slice(0, 12) : 'inventory'}</span>
              <span>Generated {formatTimestamp(report.generatedAt)}</span>
            </footer>
          </div>
        ) : null}
      </section>
    </div>,
    document.body,
  );
}

export function WorkflowDiagnosticsButton({ projectId }: WorkflowDiagnosticsButtonProps) {
  const { currentProject, workers, pipelineBlocked, executionState } = useMorpheusStore();
  const [open, setOpen] = useState(false);
  const [report, setReport] = useState<WorkflowObservabilityReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [suppressedRetryFailureKey, setSuppressedRetryFailureKey] = useState<string | null>(null);
  const generationRef = useRef(0);
  const reportHasTerminalFailure = useMemo(() => {
    if (report?.run?.status?.toLowerCase() === 'failed') return true;
    return Boolean(
      report?.stages.some((stage) =>
        ['failed', 'blocked', 'cancelled'].includes(stage.status.toLowerCase()),
      ),
    );
  }, [report]);

  // Inventory reports may have no failed run row even though a stage is
  // terminally blocked. Use the same derived state as the visible worker
  // strip: the durable queue row can still say "running" while ledger and
  // pipeline-block evidence correctly expose a retryable failure.
  const retryableFailure = useMemo(() => {
    if (!open || !reportHasTerminalFailure || currentProject?.id !== projectId) return null;
    const { primaryWorker } = getWorkerDisplayState(
      currentProject,
      workers,
      pipelineBlocked,
      executionState,
    );
    if (
      primaryWorker?.status !== 'error'
      || primaryWorker.subProgress?.retryable === false
    ) {
      return null;
    }
    // primaryWorker may be synthesized from execution or pipeline-blocked
    // state, and those carry no excerpt. Only the durable queue row does, so
    // prefer the matching entry in `workers` and fall back to the derived one.
    const durable = workers.find((worker) => worker.id === primaryWorker.id) ?? null;
    return {
      id: primaryWorker.id,
      message: primaryWorker.subProgress?.lastFailureMessage ?? primaryWorker.message ?? null,
      failureCause: durable?.failureCause ?? primaryWorker.failureCause ?? null,
      failureExcerpt: durable?.failureExcerpt ?? primaryWorker.failureExcerpt ?? null,
      generationKey: retryFailureGenerationKey(primaryWorker),
    };
  }, [
    open,
    reportHasTerminalFailure,
    currentProject,
    workers,
    pipelineBlocked,
    executionState,
    projectId,
  ]);

  // Suppress only the exact failure generation that the user retried. The
  // backend can reuse a worker id across attempts, so id-only suppression can
  // hide an immediate re-failure forever. Untimestamped failures fail open:
  // keeping Retry visible is safer than masking a new operator action.
  const failedWorker = retryableFailure !== null
    && retryableFailure.generationKey !== null
    && retryableFailure.generationKey === suppressedRetryFailureKey
    ? null
    : retryableFailure;

  useEffect(() => {
    setSuppressedRetryFailureKey(null);
  }, [projectId, open]);

  useEffect(() => {
    if (retryableFailure === null) setSuppressedRetryFailureKey(null);
  }, [retryableFailure]);

  const load = useCallback(async (scan = false) => {
    const generation = ++generationRef.current;
    if (scan) {
      setScanning(true);
    } else {
      setLoading(true);
    }
    setError(null);
    try {
      const next = scan
        ? await API.observability.scan(projectId, report?.run?.status !== 'running')
        : await API.observability.get(projectId, false);
      if (generation === generationRef.current) setReport(next);
    } catch (loadError) {
      if (generation === generationRef.current) {
        setError(errorMessageFromUnknown(loadError, 'Could not read the workflow ledger.'));
      }
    } finally {
      if (generation === generationRef.current) {
        setLoading(false);
        setScanning(false);
      }
    }
  }, [projectId, report?.run?.status]);

  useEffect(() => {
    setReport(null);
    setError(null);
    generationRef.current += 1;
  }, [projectId]);

  useEffect(() => {
    if (!open) return;
    void load(false);
  }, [open, load]);

  useEffect(() => {
    if (!open || report?.run?.status !== 'running') return;
    const id = window.setInterval(() => void load(false), LIVE_REFRESH_MS);
    return () => window.clearInterval(id);
  }, [open, report?.run?.status, load]);

  const anomalyCount = report?.health.critical || report?.health.warning
    ? report.health.critical + report.health.warning
    : 0;

  return (
    <>
      <button
        type="button"
        className={`nav-observability-btn ${anomalyCount ? 'has-findings' : report ? 'is-healthy' : ''}`.trim()}
        onClick={() => setOpen(true)}
        aria-label="Open pipeline integrity diagnostics"
        title="Pipeline integrity: lifecycle, artifacts, native 3D handoff, and silent-error checks"
        data-testid="workflow-diagnostics-open"
      >
        <Activity size={16} />
        <span className="nav-observability-label">Integrity</span>
        {anomalyCount ? <em>{anomalyCount > 99 ? '99+' : anomalyCount}</em> : null}
      </button>
      {open ? (
        <WorkflowDiagnosticsModal
          projectId={projectId}
          report={report}
          loading={loading}
          scanning={scanning}
          error={error}
          failedWorker={failedWorker}
          onClose={() => setOpen(false)}
          onRefresh={() => void load(false)}
          onScan={() => void load(true)}
          onRetrySuccess={() => {
            setSuppressedRetryFailureKey(failedWorker?.generationKey ?? null);
            void load(false);
          }}
        />
      ) : null}
    </>
  );
}
