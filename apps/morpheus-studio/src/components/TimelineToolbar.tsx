// TimelineToolbar — inline Mass-edit pill that sits inside the timeline's
// media-type pill group, left of the IMAGE / PROMPT / VIDEO toggles.
// Renders no wrapper of its own; the parent .timeline-media-toggle
// container provides spacing and the pill row.

import { Layers, MousePointer2, TextCursor } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

import {
  getOperationStatus,
  runMassEdit,
  type OperationStatusResponse,
} from '../services/mediaTools';
import { useMorpheusStore } from '../store';


const POLL_INTERVAL_MS = 2000;
const AUTO_DISMISS_MS = 6000;
// Mass-edit operation is wired end-to-end but the per-chunk loop has
// open issues that need a separate pass. Hide the pill from the
// toolbar until the operation is reliable. Backend routes stay live
// for testing; flipping this constant back to true re-enables the UI.
const MASS_EDIT_UI_ENABLED = false;

interface JobState {
  jobId: string;
  status: OperationStatusResponse['status'];
  progress: number;
  message: string;
  result: OperationStatusResponse['result'] | null;
  error: string | null;
}


export function TimelineToolbar() {
  const {
    currentProject,
    selectedItems,
    clearSelection,
    timelineToolMode,
    setTimelineToolMode,
    isObserver,
  } = useMorpheusStore();
  const [job, setJob] = useState<JobState | null>(null);
  const pollTimer = useRef<number | null>(null);
  const dismissTimer = useRef<number | null>(null);
  const unmountedRef = useRef(false);

  const selectedFrameIds = selectedItems
    .filter((item) => item.type === 'frame')
    .map((item) => item.id);
  const selectionCount = selectedFrameIds.length;

  const isJobActive = job !== null && (job.status === 'queued' || job.status === 'running');
  const isJobTerminal = job !== null && (job.status === 'complete' || job.status === 'error');

  useEffect(() => {
    unmountedRef.current = false;
    return () => {
      // The unmounted flag also stops an in-flight pollOnce from re-arming
      // a fresh timer after this cleanup already cleared the current one.
      unmountedRef.current = true;
      if (pollTimer.current !== null) window.clearTimeout(pollTimer.current);
      if (dismissTimer.current !== null) window.clearTimeout(dismissTimer.current);
    };
  }, []);

  useEffect(() => {
    if (job?.status === 'complete') {
      if (dismissTimer.current !== null) window.clearTimeout(dismissTimer.current);
      dismissTimer.current = window.setTimeout(() => {
        setJob(null);
        dismissTimer.current = null;
      }, AUTO_DISMISS_MS);
    }
    return () => {
      if (dismissTimer.current !== null) {
        window.clearTimeout(dismissTimer.current);
        dismissTimer.current = null;
      }
    };
  }, [job?.status]);

  const pollOnce = useCallback(
    async (projectId: string, jobId: string) => {
      try {
        const snapshot = await getOperationStatus(projectId, jobId);
        if (unmountedRef.current) return;
        setJob({
          jobId,
          status: snapshot.status,
          progress: snapshot.progress ?? 0,
          message: snapshot.message ?? '',
          result: snapshot.result ?? null,
          error: null,
        });
        if (snapshot.status === 'queued' || snapshot.status === 'running') {
          pollTimer.current = window.setTimeout(
            () => { void pollOnce(projectId, jobId); },
            POLL_INTERVAL_MS,
          );
        }
      } catch (err) {
        if (unmountedRef.current) return;
        setJob((prev) =>
          prev
            ? { ...prev, status: 'error', error: err instanceof Error ? err.message : String(err) }
            : null,
        );
      }
    },
    [],
  );

  const handleRun = useCallback(async () => {
    if (!currentProject || selectionCount === 0 || isJobActive) return;
    setJob({
      jobId: '',
      status: 'queued',
      progress: 0,
      message: 'dispatching…',
      result: null,
      error: null,
    });
    try {
      const resp = await runMassEdit(currentProject.id, {
        scope: { frame_ids: selectedFrameIds },
        chunk_size: 8,
      });
      setJob({
        jobId: resp.job_id,
        status: 'queued',
        progress: 0,
        message: 'queued',
        result: null,
        error: null,
      });
      void pollOnce(currentProject.id, resp.job_id);
    } catch (err) {
      setJob({
        jobId: '',
        status: 'error',
        progress: 0,
        message: '',
        result: null,
        error: err instanceof Error ? err.message : String(err),
      });
    }
  }, [currentProject, selectionCount, selectedFrameIds, isJobActive, pollOnce]);

  const handleDismiss = useCallback(() => {
    if (pollTimer.current !== null) window.clearTimeout(pollTimer.current);
    if (dismissTimer.current !== null) window.clearTimeout(dismissTimer.current);
    setJob(null);
  }, []);

  if (!currentProject) return null;
  // Observers can't run mass edits or place gap insertions — hide the whole
  // editing toolbar (the gateway rejects the writes anyway).
  if (isObserver) return null;

  const toolPills: Array<{ mode: 'select' | 'gap'; title: string; aria: string; Icon: typeof MousePointer2 }> = [
    { mode: 'select', title: 'Select tool',                 aria: 'Select tool',                 Icon: MousePointer2 },
    { mode: 'gap',    title: 'Gap tool (between frames)',   aria: 'Gap tool — insert between frames', Icon: TextCursor    },
  ];

  const editedCount =
    job?.result && typeof job.result === 'object' && 'total_frames_edited' in job.result
      ? Number((job.result as { total_frames_edited?: number }).total_frames_edited ?? 0)
      : 0;

  const pillLabel = isJobActive
    ? `Mass edit · ${job?.progress ?? 0}%`
    : selectionCount > 0
      ? `Mass edit (${selectionCount})`
      : 'Mass edit';

  return (
    <>
      {toolPills.map(({ mode, title, aria, Icon }) => (
        <button
          key={mode}
          type="button"
          data-testid={`timeline-toolbar-tool-${mode}`}
          // Anchors for the timeline tour's dedicated Select-tool and
          // Gap-tool steps (each walks through that tool's context menu).
          data-tour={`timeline-tool-${mode}`}
          onClick={() => setTimelineToolMode(mode)}
          className={`timeline-media-pill timeline-tool-mode-pill timeline-tool-mode-pill-icon ${
            timelineToolMode === mode ? 'active' : ''
          }`}
          title={title}
          aria-label={aria}
        >
          <Icon size={14} />
        </button>
      ))}
      {MASS_EDIT_UI_ENABLED ? (
        <>
          <button
            type="button"
            data-testid="timeline-toolbar-mass-edit"
            data-job-status={job?.status ?? 'idle'}
            onClick={handleRun}
            disabled={selectionCount === 0 || isJobActive}
            className={`timeline-media-pill timeline-mass-edit-pill ${
              selectionCount > 0 || isJobActive ? 'active' : ''
            }`}
          >
            <Layers size={12} />
            {pillLabel}
          </button>
          {selectionCount > 0 && !isJobActive && !isJobTerminal ? (
            <button
              type="button"
              data-testid="timeline-toolbar-clear-selection"
              onClick={clearSelection}
              className="timeline-media-pill timeline-mass-edit-clear"
            >
              Clear
            </button>
          ) : null}
          {isJobTerminal ? (
            <button
              type="button"
              data-testid="timeline-toolbar-status"
              data-status={job?.status}
              onClick={handleDismiss}
              className={`timeline-media-pill timeline-mass-edit-status timeline-mass-edit-status-${job?.status}`}
              title={job?.error || job?.message || ''}
            >
              {job?.status === 'complete'
                ? `Done · ${editedCount} edited`
                : `Error · ${job?.error || job?.message || 'failed'}`}
            </button>
          ) : null}
        </>
      ) : null}
    </>
  );
}
