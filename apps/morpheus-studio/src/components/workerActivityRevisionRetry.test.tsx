// @vitest-environment jsdom

import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { useMorpheusStore } from '../store';
import type { Project, WorkerStatus } from '../types';
import { WorkerNavStrip } from './WorkerActivity';

const BASE_STATE = useMorpheusStore.getState();

beforeEach(() => {
  const project = {
    id: 'project_1',
    name: 'Revision case',
    status: 'generating_video',
    progress: 80,
  } as Project;
  const worker: WorkerStatus = {
    id: 'video_generation',
    name: 'Film render',
    status: 'error',
    progress: 80,
    message: 'Traceback /private/owner/project token=super-secret',
    execution: {
      state: 'replanning',
      readiness: 'stale',
      reasonCode: 'authoring_revision_mismatch',
      displayMessage: 'Story changes were detected. Refresh the plan and try this step again.',
      action: 'retry',
      retryable: true,
      jobKey: 'video_generation',
      revisionState: 'stale',
      replanRequired: true,
      resolutionAction: 'retry_current_revision',
    },
  };
  useMorpheusStore.setState({
    ...BASE_STATE,
    currentProject: project,
    projects: [project],
    workers: [worker],
    pipelineBlocked: null,
    executionState: worker.execution ?? null,
  });
});

afterEach(() => {
  cleanup();
  useMorpheusStore.setState(BASE_STATE, true);
});

describe('WorkerNavStrip revision recovery', () => {
  it('renders an amber refresh-and-retry action without failure or raw diagnostics', () => {
    render(<WorkerNavStrip />);

    expect(screen.getByTestId('nav-worker-revision-badge').textContent).toContain(
      'Story changed',
    );
    expect(screen.getByTestId('nav-worker-revision-retry-btn').textContent).toContain(
      'Refresh & retry',
    );
    expect(screen.queryByTestId('nav-worker-failure-badge')).toBeNull();
    expect(document.body.textContent).not.toContain('super-secret');
    expect(document.body.textContent).not.toContain('/private/owner');
  });
});
