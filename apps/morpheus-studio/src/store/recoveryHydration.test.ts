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

  it('rejects out-of-order Store revisions from replacing newer accepted events', () => {
    const current = { ...project, status: 'generating_assets' } as Project;
    useMorpheusStore.setState({ currentProject: current, projects: [current] });
    const snapshot = (storeRevision: number, title: string, status: Project['status']) => ({
      project: { ...current, status }, creativeConcept: null, skeletonPlan: null, scriptText: '',
      entities: [{ id: title, name: title, type: 'character' }], storyboardFrames: [], timelineFrames: [],
      dialogueBlocks: [], workers: [], messages: [],
      projectDocument: { version: 1, projectId: current.id, revision: title, storeRevision,
        commitSequence: storeRevision, completedCallCount: 1, commitReceipt: null,
        events: [{ id: title, sequence: 1, title, dialogue: [], action: [], participants: [], locations: [],
          props: [], production: [], refining: false, state: 'ready', dialogueState: 'missing', sourceIds: [title], frameIds: [] }], diagnostics: [] },
    } as unknown as WorkspaceSnapshot);

    useMorpheusStore.getState().hydrateWorkspace(snapshot(20, 'New accepted event', 'generating_assets'));
    useMorpheusStore.getState().hydrateWorkspace(snapshot(12, 'Old snapshot', 'draft'));

    const state = useMorpheusStore.getState();
    expect(state.projectDocument?.events[0].title).toBe('New accepted event');
    expect(state.entities[0]?.name).toBe('New accepted event');
    expect(state.currentProject?.status).toBe('generating_assets');
  });
});
