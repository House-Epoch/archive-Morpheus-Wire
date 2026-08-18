import { type MouseEvent, useEffect, useRef, useState } from 'react';
import { useMorpheusStore } from '../store';
import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronRight,
  Clock3,
  Copy,
  FileText,
  Film,
  Image,
  MapPin,
  X,
} from 'lucide-react';
import API, { type PipelineEvent } from '../services/api';
import type {
  WorkerCurrentActivity,
  WorkerLastCompleted,
  WorkerStatus,
  WorkerSubStage,
} from '../types';
import { getWorkerDisplayState } from './workerActivityState';
import { WorkerStopButton } from './WorkerActivity';
import { pipelineOperationCopy } from '../lib/pipelineDisplay';

const RECENT_EVENT_POLL_INTERVAL_MS = 10_000;
const RECENT_EVENT_LIMIT = 20;

// Log deep-link template injected at build time via vite.config.ts define.
// Falls back to the Grafana default when the define is absent (e.g. in Jest /
// Vitest environments that don't run through Vite).
declare const __LOG_DEEPLINK_TEMPLATE__: string | undefined;
const LOG_DEEPLINK_TEMPLATE: string =
  typeof __LOG_DEEPLINK_TEMPLATE__ !== 'undefined'
    ? __LOG_DEEPLINK_TEMPLATE__
    : 'https://grafana.internal/explore?cid={cid}';

function buildCidUrl(cid: string): string {
  return LOG_DEEPLINK_TEMPLATE.replace('{cid}', encodeURIComponent(cid));
}

function formatPipelineEventForCopy(event: PipelineEvent): string {
  const lines: string[] = [];
  lines.push(`[${event.level.toUpperCase()}] ${event.event}`);
  lines.push(`time: ${event.created_at}`);
  if (event.phase) lines.push(`phase: ${event.phase}`);
  if (event.stage) lines.push(`stage: ${event.stage}`);
  if (event.error_type) lines.push(`error_type: ${event.error_type}`);
  if (event.job_key) lines.push(`job_key: ${event.job_key}`);
  if (event.run_id) lines.push(`run_id: ${event.run_id}`);
  if (event.correlation_id) lines.push(`correlation_id: ${event.correlation_id}`);
  if (event.trace_id) lines.push(`trace_id: ${event.trace_id}`);
  if (event.message) lines.push('', event.message);
  if (event.details && Object.keys(event.details).length > 0) {
    lines.push('', 'details:', JSON.stringify(event.details, null, 2));
  }
  return lines.join('\n');
}

function PipelineEventItem({ event }: { event: PipelineEvent }) {
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);
  const hasDetails = event.details && Object.keys(event.details).length > 0;
  const message = event.message ?? '';
  const isLongMessage = message.length > 120 || message.includes('\n');
  const canExpand = hasDetails || isLongMessage;

  async function copyToClipboard(e: MouseEvent) {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(formatPipelineEventForCopy(event));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <li className={`worker-events-item is-${event.level}`}>
      <div className="worker-events-item-head">
        <span className="worker-events-item-event">{event.event}</span>
        {event.phase ? (
          <span className="worker-events-item-phase">{event.phase}</span>
        ) : null}
        <span className="worker-events-item-time">
          {new Date(event.created_at).toLocaleTimeString()}
        </span>
        <div className="worker-events-item-actions">
          {canExpand ? (
            <button
              type="button"
              className="worker-events-item-action"
              onClick={(e) => {
                e.stopPropagation();
                setExpanded((v) => !v);
              }}
              aria-expanded={expanded}
              title={expanded ? 'Collapse details' : 'Expand full message'}
            >
              {expanded ? <ChevronDown size={10} /> : <ChevronRight size={10} />}
              <span>{expanded ? 'Less' : 'More'}</span>
            </button>
          ) : null}
          <button
            type="button"
            className={`worker-events-item-action${copied ? ' is-copied' : ''}`}
            onClick={copyToClipboard}
            title="Copy full message to clipboard"
          >
            {copied ? <Check size={10} /> : <Copy size={10} />}
            <span>{copied ? 'Copied' : 'Copy'}</span>
          </button>
        </div>
      </div>
      {message && !expanded ? (
        <div className="worker-events-item-message worker-events-item-message-clamp">
          {message}
        </div>
      ) : null}
      {expanded ? (
        <>
          {message ? (
            <pre className="worker-events-item-fullmessage">{message}</pre>
          ) : null}
          {hasDetails ? (
            <pre className="worker-events-item-details">
              {JSON.stringify(event.details, null, 2)}
            </pre>
          ) : null}
        </>
      ) : null}
      {event.error_type ? (
        <div className="worker-events-item-subtle">{event.error_type}</div>
      ) : null}
      {event.correlation_id ? (
        <div className="worker-events-item-trace-row">
          <a
            href={buildCidUrl(event.correlation_id)}
            target="_blank"
            rel="noopener noreferrer"
            className="worker-events-cid-badge"
            title={`Open logs for correlation ID ${event.correlation_id}`}
            onClick={(e) => e.stopPropagation()}
          >
            cid:{event.correlation_id.slice(0, 8)}
          </a>
          {event.trace_id ? (
            <span
              className="worker-events-trace-pill"
              title={`OTel trace_id: ${event.trace_id}`}
            >
              trace:{event.trace_id.slice(0, 8)}
            </span>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function RecentFailuresPanel({ projectId }: { projectId: string }) {
  // Polls /api/projects/:id/events?level=warning for the latest structured
  // pipeline problems, hydrated from screenwire_pipeline_events. Renders
  // nothing when the migration is pending (supported=false) so the overlay
  // stays quiet until the SQL lands. Collapses to a single chip until the
  // user opens it — we don't want a distracting wall of red during a
  // healthy run.
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [supported, setSupported] = useState<boolean>(true);
  const [expanded, setExpanded] = useState<boolean>(false);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;

    async function tick() {
      try {
        const response = await API.workers.getEvents(projectId, {
          level: 'warning',
          limit: RECENT_EVENT_LIMIT,
        });
        if (cancelled) return;
        setSupported(response.supported);
        setEvents(response.items || []);
      } catch {
        // Silent — the panel is a secondary surface; the main overlay
        // will still render correctly.
      }
    }

    void tick();
    const timer = window.setInterval(() => void tick(), RECENT_EVENT_POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [projectId]);

  if (!supported) return null;
  if (!events.length) return null;

  const errorCount = events.filter((e) => e.level === 'error' || e.level === 'critical').length;
  const warningCount = events.length - errorCount;

  return (
    <div className="worker-events-panel" data-testid="worker-events-panel">
      <button
        type="button"
        className="worker-events-toggle"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
      >
        {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
        <span className="worker-events-toggle-label">Recent events</span>
        {errorCount > 0 ? (
          <span className="worker-events-badge is-error">
            {errorCount} {errorCount === 1 ? 'error' : 'errors'}
          </span>
        ) : null}
        {warningCount > 0 ? (
          <span className="worker-events-badge is-warning">
            {warningCount} {warningCount === 1 ? 'warning' : 'warnings'}
          </span>
        ) : null}
      </button>
      {expanded ? (
        <ul className="worker-events-list">
          {events.map((event) => (
            <PipelineEventItem key={event.id} event={event} />
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function humanizeAction(action: string | undefined): string {
  if (!action) return 'working on';
  return action.replace(/[_-]+/g, ' ').toLowerCase();
}

function formatDurationMs(durationMs: number | undefined): string {
  if (!durationMs || durationMs <= 0) return '';
  if (durationMs < 1000) return `${durationMs}ms`;
  const seconds = durationMs / 1000;
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)}s`;
  const minutes = Math.floor(seconds / 60);
  const remainder = Math.round(seconds - minutes * 60);
  return remainder ? `${minutes}m ${remainder}s` : `${minutes}m`;
}

function formatElapsedSince(iso: string | null | undefined): string {
  if (!iso) return '';
  const started = Date.parse(iso);
  if (Number.isNaN(started)) return '';
  return formatDurationMs(Date.now() - started);
}

function ActivityRow({ activity }: { activity: WorkerCurrentActivity }) {
  const target = activity.id || activity.kind || 'asset';
  const action = humanizeAction(activity.action);
  const elapsed = formatElapsedSince(activity.startedAt);
  return (
    <div className="worker-activity-row" data-testid="worker-activity-row">
      <span className="worker-activity-dot" aria-hidden />
      <span className="worker-activity-text">
        <span className="worker-activity-action">{action}</span>{' '}
        <span className="worker-activity-target">{target}</span>
        {activity.model ? (
          <span className="worker-activity-model"> · {activity.model}</span>
        ) : null}
        {elapsed ? <span className="worker-activity-elapsed"> · {elapsed}</span> : null}
      </span>
    </div>
  );
}

function LastCompletedRow({ entry }: { entry: WorkerLastCompleted }) {
  const target = entry.id || entry.kind || 'asset';
  const duration = formatDurationMs(entry.durationMs);
  return (
    <div className="worker-last-row" data-testid="worker-last-row">
      <Check size={11} />
      <span className="worker-last-text">
        Last: <span className="worker-last-target">{target}</span>
        {duration ? <span className="worker-last-duration"> · {duration}</span> : null}
      </span>
    </div>
  );
}

function SubStageRow({ subStage }: { subStage: WorkerSubStage }) {
  if (!subStage.label) return null;
  const elapsed = formatElapsedSince(subStage.startedAt);
  return (
    <div className="worker-substage-row" data-testid="worker-substage-row">
      <span className="worker-substage-chip">Step {subStage.stage || subStage.phase}</span>
      <span className="worker-substage-label">{pipelineOperationCopy(subStage.label)}</span>
      {elapsed ? <span className="worker-substage-elapsed">{elapsed}</span> : null}
    </div>
  );
}

function getWorkerIcon(worker: WorkerStatus, size = 14) {
  const id = worker.id.toLowerCase();
  const name = worker.name.toLowerCase();

  if (worker.status === 'complete') {
    return <Check size={size - 4} />;
  }
  if (worker.status === 'error') {
    return <AlertCircle size={size} />;
  }
  if (id.includes('frame') || name.includes('frame')) {
    return <Image size={size} />;
  }
  if (id.includes('location') || name.includes('location')) {
    return <MapPin size={size} />;
  }
  if (id.includes('video') || name.includes('video')) {
    return <Film size={size} />;
  }
  if (id.includes('cast') || name.includes('cast')) {
    return <Image size={size} />;
  }
  if (id.includes('wait') || name.includes('waiting')) {
    return <Clock3 size={size} />;
  }
  return <FileText size={size} />;
}

export function WorkerOverlay() {
  // Scoped selectors: this component animates displayProgress at up to
  // 60fps, so a whole-store subscription would re-render it (and re-run
  // getWorkerDisplayState) on every unrelated store mutation too.
  const currentProject = useMorpheusStore((s) => s.currentProject);
  const workers = useMorpheusStore((s) => s.workers);
  const pipelineBlocked = useMorpheusStore((s) => s.pipelineBlocked);
  const executionState = useMorpheusStore((s) => s.executionState);
  const [isVisible, setIsVisible] = useState(true);
  const [displayProgress, setDisplayProgress] = useState(0);
  const animationFrameRef = useRef<number | null>(null);
  const displayProgressRef = useRef(0);
  const projectKeyRef = useRef<string | null>(null);

  const {
    displayWorkers,
    activeWorkers,
    completedWorkers,
    primaryWorker,
    targetProgress,
    statusLabel,
    headline,
    supportingMessage,
    isQueuedOnly,
  } = getWorkerDisplayState(currentProject, workers, pipelineBlocked, executionState);
  const projectKey = currentProject?.id ?? 'no-project';

  useEffect(() => {
    displayProgressRef.current = displayProgress;
  }, [displayProgress]);

  useEffect(() => {
    if (projectKeyRef.current !== projectKey) {
      projectKeyRef.current = projectKey;
      if (animationFrameRef.current) {
        cancelAnimationFrame(animationFrameRef.current);
      }
      animationFrameRef.current = requestAnimationFrame(() => {
        displayProgressRef.current = targetProgress;
        setDisplayProgress(targetProgress);
        animationFrameRef.current = null;
      });
      // This branch needs the same cleanup as the easing branch below —
      // without it an unmount between schedule and frame leaves the RAF
      // to fire setDisplayProgress on a dead component.
      return () => {
        if (animationFrameRef.current) {
          cancelAnimationFrame(animationFrameRef.current);
          animationFrameRef.current = null;
        }
      };
    }

    const start = performance.now();
    const from = displayProgressRef.current;
    const to = targetProgress;
    const duration = Math.max(600, Math.min(1800, Math.abs(to - from) * 24));

    if (animationFrameRef.current) {
      cancelAnimationFrame(animationFrameRef.current);
    }

    const step = (timestamp: number) => {
      const elapsed = timestamp - start;
      const progress = Math.min(elapsed / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const nextProgress = from + (to - from) * eased;
      displayProgressRef.current = nextProgress;
      setDisplayProgress(nextProgress);

      if (progress < 1) {
        animationFrameRef.current = requestAnimationFrame(step);
      } else {
        animationFrameRef.current = null;
      }
    };

    animationFrameRef.current = requestAnimationFrame(step);

    return () => {
      if (animationFrameRef.current) {
        cancelAnimationFrame(animationFrameRef.current);
        animationFrameRef.current = null;
      }
    };
  }, [projectKey, targetProgress]);

  if (!displayWorkers.length) {
    return null;
  }

  if (!isVisible) {
    return (
      <button
        type="button"
        onClick={() => setIsVisible(true)}
        className="worker-overlay-toggle"
      >
        <div className="status-dot status-active" style={{ width: '6px', height: '6px' }} />
        {activeWorkers.length || displayWorkers.length} active
      </button>
    );
  }

  return (
    <div className="worker-overlay" data-testid="worker-overlay">
      <div className="worker-overlay-header">
        <div className="worker-overlay-title">
          <div className="worker-overlay-badge">
            <span style={{ fontSize: '10px', fontWeight: 600 }}>W</span>
          </div>
          <div>
            <h4>Workers</h4>
            <p>
              {completedWorkers.length}/{displayWorkers.length} done
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setIsVisible(false)}
          className="worker-close-btn"
        >
          <X size={14} />
        </button>
      </div>

      <div className="worker-summary">
        <div className="worker-summary-top">
          <div className="worker-summary-main">
            <div
              className={`worker-icon-wrap ${
                completedWorkers.length === displayWorkers.length
                  ? 'is-complete'
                  : primaryWorker?.status === 'running'
                    ? 'is-running'
                    : primaryWorker?.status === 'queued'
                      ? 'is-queued'
                      : 'is-idle'
              }`}
            >
              {primaryWorker ? getWorkerIcon(primaryWorker, 14) : <FileText size={14} />}
            </div>
            <div className="worker-summary-copy">
              <span className="worker-summary-name">{headline}</span>
              <p className="worker-summary-message">{pipelineOperationCopy(supportingMessage)}</p>
            </div>
          </div>
          <div className="worker-summary-stats">
            <span className="worker-summary-status">{statusLabel}</span>
            {/* Queued jobs have no meaningful percent — suppress the 0%
                number so it doesn't read as "stuck at 0%". Also suppress
                the fill below so we render a flat placeholder track with
                an animated stripe via CSS. */}
            {isQueuedOnly ? (
              (primaryWorker?.queuePosition ?? null) !== null && (primaryWorker?.queuePosition ?? 0) <= 0 ? (
                <span className="worker-row-progress">Slot open</span>
              ) : primaryWorker?.queuePosition && primaryWorker.queuePosition > 1 ? (
                <span className="worker-row-progress">
                  #{primaryWorker.queuePosition} in queue
                </span>
              ) : (
                <span className="worker-row-progress">Next up</span>
              )
            ) : (
              <span className="worker-row-progress">{Math.round(displayProgress)}%</span>
            )}
          </div>
        </div>

        <div
          className={`worker-progress-track is-large${isQueuedOnly ? ' is-queued' : ''}`}
        >
          <div
            className="worker-progress-fill"
            style={{
              // Queued: show an indeterminate-looking sliver instead of
              // a 0% filled bar. The CSS `is-queued` modifier on the
              // track draws a striped placeholder behind it. A 0-width
              // fill would read as "no progress" which is misleading
              // since the real answer is "waiting for a slot".
              width: isQueuedOnly ? '0%' : `${displayProgress}%`,
              background:
                completedWorkers.length === displayWorkers.length
                  ? 'var(--success)'
                  : 'var(--accent)',
            }}
          />
        </div>

        {/* Queued jobs scrub out prior in-run detail from the backend
            (subStage / currentActivity / lastCompleted are forced null
            once status flips to queued), so these rows naturally drop
            away. No frontend guard needed. */}
        {primaryWorker?.subStage ? <SubStageRow subStage={primaryWorker.subStage} /> : null}
        {primaryWorker?.currentActivity ? (
          <ActivityRow activity={primaryWorker.currentActivity} />
        ) : null}
        {primaryWorker?.lastCompleted ? (
          <LastCompletedRow entry={primaryWorker.lastCompleted} />
        ) : null}

        <div className="worker-summary-meta">
          <span className="worker-summary-chip">{activeWorkers.length} active</span>
          <span className="worker-summary-chip">{completedWorkers.length} complete</span>
          <span className="worker-summary-chip">{displayWorkers.length} total</span>
          {primaryWorker?.completedCount ? (
            <span className="worker-summary-chip">{primaryWorker.completedCount} items done</span>
          ) : null}
          {primaryWorker?.artifactProgress && primaryWorker.artifactProgress.expected > 0 ? (
            <span className="worker-summary-chip">
              {primaryWorker.artifactProgress.done}/{primaryWorker.artifactProgress.expected} artifacts
            </span>
          ) : null}
          {primaryWorker?.failedCount ? (
            <span className="worker-summary-chip is-warning">
              {primaryWorker.failedCount} failed
            </span>
          ) : null}
        </div>

        {currentProject?.id ? <RecentFailuresPanel projectId={currentProject.id} /> : null}

        <div className="worker-summary-actions">
          <WorkerStopButton />
        </div>
      </div>
    </div>
  );
}
