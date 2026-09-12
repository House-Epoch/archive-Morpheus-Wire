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
      displayMessage: 'Story Atom is refreshing the package. Waiting to continue on the current revision.',
      action: 'wait',
      retryable: false,
      jobKey: 'video_generation',
      revisionState: 'stale',
      replanRequired: true,
      resolutionAction: 'wait_current_revision',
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
  it('renders a wait strip without retry or raw diagnostics', () => {
    render(<WorkerNavStrip />);

    expect(screen.getByTestId('nav-worker-revision-wait-badge').textContent).toContain(
      'Updating story',
    );
    expect(screen.queryByTestId('nav-worker-revision-retry-btn')).toBeNull();
    expect(screen.queryByTestId('nav-worker-failure-badge')).toBeNull();
    expect(document.body.textContent).toContain('Waiting to continue on the current revision');
    expect(document.body.textContent).not.toContain('super-secret');
    expect(document.body.textContent).not.toContain('/private/owner');
  });
});

it('suppresses the activity-strip retry for system-owned authoring repair', () => {
  const project = { ...useMorpheusStore.getState().currentProject!, status: 'entity_review' } as Project;
  const worker: WorkerStatus = { id: 'atom_outline', name: 'Story authoring', status: 'error', progress: 42,
    subProgress: { kind: 'failure', retryable: true },
    execution: { state: 'failed', reasonCode: 'storyatom_authoring_incomplete', jobKey: 'atom_outline',
      action: 'retry', retryable: true, requiresUserInput: false, recoveryMode: 'system',
      displayMessage: 'Story structure needs repair. Automatic continuation stopped.' } };
  useMorpheusStore.setState({ currentProject: project, projects: [project], workers: [worker], executionState: worker.execution ?? null });
  render(<WorkerNavStrip />);
  expect(document.body.textContent).toContain('Story structure needs repair');
  expect(screen.queryByRole('button', { name: /retry/i })).toBeNull();
});
