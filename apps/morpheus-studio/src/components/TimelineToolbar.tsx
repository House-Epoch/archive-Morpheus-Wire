// TimelineToolbar — surface for one-click multi-frame operations.
// v1 surfaces a single action: Mass edit. The button is enabled when ≥1
// timeline frame is multi-selected (Shift-click in TimelineBar). On click,
// it POSTs the operation and polls status every 2s until terminal, showing
// per-chunk progress inline next to the button.

import { useCallback, useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import {
  getOperationStatus,
  runMassEdit,
  type OperationStatusResponse,
} from '../services/mediaTools';
import { useMorpheusStore } from '../store';


const POLL_INTERVAL_MS = 2000;

interface JobState {
  jobId: string;
  status: OperationStatusResponse['status'];
  progress: number;
  message: string;
  result: OperationStatusResponse['result'] | null;
  error: string | null;
}


export function TimelineToolbar() {
  const { currentProject, selectedItems, clearSelection } = useMorpheusStore();
  const [job, setJob] = useState<JobState | null>(null);
  const pollTimer = useRef<number | null>(null);

  const selectedFrameIds = selectedItems
    .filter((item) => item.type === 'frame')
    .map((item) => item.id);

  const isJobActive = job !== null && (job.status === 'queued' || job.status === 'running');

  useEffect(() => {
    return () => {
      if (pollTimer.current !== null) {
        window.clearTimeout(pollTimer.current);
        pollTimer.current = null;
      }
    };
  }, []);

  const pollOnce = useCallback(
    async (projectId: string, jobId: string) => {
      try {
        const snapshot = await getOperationStatus(projectId, jobId);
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
    if (!currentProject) return;
    if (selectedFrameIds.length === 0) return;
    if (isJobActive) return;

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
  }, [currentProject, selectedFrameIds, isJobActive, pollOnce]);

  const handleDismiss = useCallback(() => {
    if (pollTimer.current !== null) {
      window.clearTimeout(pollTimer.current);
      pollTimer.current = null;
    }
    setJob(null);
  }, []);

  if (!currentProject) {
    return null;
  }

  const buttonLabel =
    selectedFrameIds.length > 0
      ? `Mass edit (${selectedFrameIds.length})`
      : 'Mass edit';

  return (
    <div className="timeline-toolbar" data-testid="timeline-toolbar">
      <Button
        size="sm"
        variant="outline"
        onClick={handleRun}
        disabled={selectedFrameIds.length === 0 || isJobActive}
        data-testid="timeline-toolbar-mass-edit"
      >
        {buttonLabel}
      </Button>
      {selectedFrameIds.length > 0 && !isJobActive ? (
        <Button
          size="sm"
          variant="ghost"
          onClick={clearSelection}
          data-testid="timeline-toolbar-clear-selection"
        >
          Clear
        </Button>
      ) : null}
      {job ? (
        <div
          className={`timeline-toolbar-status timeline-toolbar-status-${job.status}`}
          data-testid="timeline-toolbar-status"
          data-status={job.status}
        >
          <span className="timeline-toolbar-status-label">{job.status}</span>
          {job.status === 'running' || job.status === 'queued' ? (
            <span className="timeline-toolbar-status-progress">{job.progress}%</span>
          ) : null}
          {job.message ? (
            <span className="timeline-toolbar-status-message">{job.message}</span>
          ) : null}
          {job.error ? (
            <span className="timeline-toolbar-status-error">{job.error}</span>
          ) : null}
          {job.status === 'complete' || job.status === 'error' ? (
            <Button
              size="sm"
              variant="ghost"
              onClick={handleDismiss}
              data-testid="timeline-toolbar-status-dismiss"
            >
              Dismiss
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
