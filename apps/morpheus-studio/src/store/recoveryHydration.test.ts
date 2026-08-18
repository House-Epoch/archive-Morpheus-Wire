import { beforeEach, describe, expect, it } from 'vitest';

import type { Project, WorkspaceSnapshot } from '../types';
import { useMorpheusStore } from './index';

const project = {
  id: 'project-1',
  name: 'Project',
  status: 'generating_video',
  progress: 85,
} as Project;

describe('workspace recovery hydration', () => {
  beforeEach(() => {
    useMorpheusStore.setState({ currentProject: project, projects: [project] });
  });

  it('preserves stale lane and revision execution state', () => {
    const snapshot = {
      project,
      creativeConcept: null,
      skeletonPlan: null,
      scriptText: '',
      entities: [],
      storyboardFrames: [],
      timelineFrames: [],
      dialogueBlocks: [],
      workers: [],
      messages: [],
      recovery: {
        clips: {
          state: 'replanning',
          readiness: 'stale',
          reasonCode: 'artifact_fingerprint_changed',
          displayMessage: 'Story changes were detected. The generation plan is being refreshed.',
          action: 'replan',
          retryable: true,
          expected: 1,
          complete: 0,
          ready: false,
          recoverable: true,
          retryTargets: ['clip-1'],
          missing: [],
          failed: [],
          stale: ['clip-1'],
          blocked: [],
          inFlight: [],
        },
      },
      executionState: {
        state: 'replanning',
        readiness: 'stale',
        reasonCode: 'authoring_revision_mismatch',
        displayMessage: 'Story changes were detected. The generation plan is being refreshed.',
        action: 'replan',
        retryable: false,
        revisions: { current: 'B', expected: 'A', match: false },
      },
    } as unknown as WorkspaceSnapshot;

    useMorpheusStore.getState().hydrateWorkspace(snapshot);

    expect(useMorpheusStore.getState().recovery?.clips.stale).toEqual(['clip-1']);
    expect(useMorpheusStore.getState().executionState?.revisions).toEqual({
      current: 'B', expected: 'A', match: false,
    });
  });
});
