import { describe, expect, it } from 'vitest';
import type { Project } from '../types';
import {
  isHistoricalPipelineFailure,
  isPipelineFailureActionable,
  projectPipelineAttention,
} from './projectPipelineState';

function project(
  status: Project['status'],
  pipelineJob: Project['pipelineJob'],
): Pick<Project, 'status' | 'pipelineJob'> {
  return { status, pipelineJob };
}

describe('projectPipelineAttention', () => {
  it('surfaces a failed latest job while a card remains in a generating status', () => {
    expect(projectPipelineAttention(project('generating_frames', {
      key: 'frame_generation:5',
      status: 'error',
      progress: 62,
      message: 'Frame rendering stopped.',
    }))).toEqual({
      tone: 'error',
      label: 'Needs attention',
      detail: 'Frame rendering stopped.',
    });
  });

  it('distinguishes cancellation from failure', () => {
    expect(projectPipelineAttention(project('generating_video', {
      key: 'video_generation:6',
      status: 'error',
      progress: 20,
      cancelRequested: true,
    }))?.tone).toBe('paused');
  });

  it('flags a completed job that did not advance the project', () => {
    expect(projectPipelineAttention(project('generating_export', {
      key: 'export:7',
      status: 'complete',
      progress: 100,
    }))?.label).toBe('Waiting to resume');
  });

  it('does not add an alert to active jobs or review gates', () => {
    expect(projectPipelineAttention(project('generating_script', {
      key: 'script_generation:5',
      status: 'running',
      progress: 40,
    }))).toBeNull();
    expect(projectPipelineAttention(project('video_review', {
      key: 'video_generation:6',
      status: 'complete',
      progress: 100,
    }))).toBeNull();
  });

  it('surfaces revision replanning as a neutral, typed wait', () => {
    expect(projectPipelineAttention(project('generating_video', {
      key: 'video_generation:6',
      status: 'queued',
      progress: 0,
      message: '/internal/revision/A does not match B',
      execution: {
        state: 'replanning',
        readiness: 'stale',
        reasonCode: 'authoring_revision_mismatch',
        displayMessage: 'Story changes were detected. The generation plan is being refreshed.',
        action: 'replan',
        retryable: false,
      },
    }))).toEqual({
      tone: 'waiting',
      label: 'Refreshing changes',
      detail: 'Story changes were detected. The generation plan is being refreshed.',
    });
  });

  it('names the operator action when replanning requires a current-revision retry', () => {
    expect(projectPipelineAttention(project('generating_video', {
      key: 'video_generation:6',
      status: 'error',
      progress: 80,
      message: 'Traceback /private/path token=secret',
      execution: {
        state: 'replanning',
        readiness: 'stale',
        reasonCode: 'authoring_revision_mismatch',
        displayMessage: 'Story changes were detected. Refresh the plan and try this step again.',
        action: 'retry',
        retryable: true,
        resolutionAction: 'retry_current_revision',
      },
    }))).toEqual({
      tone: 'waiting',
      label: 'Refresh & retry',
      detail: 'Story changes were detected. Refresh the plan and try this step again.',
    });
  });
});

describe('isPipelineFailureActionable', () => {
  it('ignores stale error rows after authoritative artifacts open a review gate or complete', () => {
    expect(isPipelineFailureActionable('video_review', 'error')).toBe(false);
    expect(isPipelineFailureActionable('complete', 'failed')).toBe(false);
  });

  it('keeps recovery available when the reconciled project is still generating', () => {
    expect(isPipelineFailureActionable('generating_video', 'error')).toBe(true);
    expect(isPipelineFailureActionable('generating_export', 'failed')).toBe(true);
  });

  it('does not let one artifact URL suppress a failed current lane', () => {
    expect(
      isPipelineFailureActionable('generating_video', 'error', {
        hasAuthoritativeStageArtifacts: true,
      }),
    ).toBe(true);
  });
});

describe('isHistoricalPipelineFailure', () => {
  it('recognizes a completed-after-failure queue row', () => {
    expect(
      isHistoricalPipelineFailure({
        statusClass: 'failed_nonblocking',
        reasonCode: 'historical_failed_attempt',
        blocking: false,
      }),
    ).toBe(true);
  });

  it('leaves a blocking current failure actionable', () => {
    expect(
      isHistoricalPipelineFailure({
        statusClass: 'failed',
        reasonCode: 'execution_failed',
        blocking: true,
      }),
    ).toBe(false);
  });
});
