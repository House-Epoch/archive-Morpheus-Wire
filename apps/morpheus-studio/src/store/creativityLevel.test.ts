/**
 * @vitest-environment jsdom
 *
 * Surprise me writes `creative` on the open project. The wizard still sits
 * on the create default (`balanced`) on the server until submit, so a
 * same-project rebind or an onboarding snapshot used to put Balanced back.
 */
import { beforeEach, describe, expect, it } from 'vitest';

import { useMorpheusStore } from './index';
import type { Project } from '../types';

const BASE_STATE = useMorpheusStore.getState();

function project(overrides: Partial<Project> = {}): Project {
  return {
    id: 'proj-wizard',
    name: 'Wizard Case',
    description: '',
    status: 'onboarding',
    createdAt: new Date(),
    updatedAt: new Date(),
    creativityLevel: 'balanced',
    projectScope: 'film',
    projectScopes: ['film'],
    beatBudget: 'auto',
    generationMode: 'assisted',
    progress: 0,
    ...overrides,
  };
}

function emptySnapshot(nextProject: Project) {
  return {
    project: nextProject,
    creativeConcept: null,
    skeletonPlan: null,
    scriptText: '',
    entities: [],
    storyboardFrames: [],
    timelineFrames: [],
    dialogueBlocks: [],
  };
}

describe('creativityLevel during onboarding', () => {
  beforeEach(() => {
    useMorpheusStore.setState(BASE_STATE, true);
  });

  it('keeps Surprise me when the same project is rebound with the create default', () => {
    const opened = project();
    useMorpheusStore.getState().selectProject(opened);
    useMorpheusStore.getState().setCurrentView('onboarding');
    useMorpheusStore.getState().setCreativityLevel('creative');

    useMorpheusStore.getState().selectProject(project({ creativityLevel: 'balanced' }));

    const state = useMorpheusStore.getState();
    expect(state.creativityLevel).toBe('creative');
    expect(state.currentProject?.creativityLevel).toBe('creative');
  });

  it('takes the incoming creativity when opening a different project', () => {
    useMorpheusStore.getState().selectProject(project({ id: 'proj-a', creativityLevel: 'creative' }));
    useMorpheusStore.getState().selectProject(project({ id: 'proj-b', creativityLevel: 'strict' }));

    expect(useMorpheusStore.getState().creativityLevel).toBe('strict');
    expect(useMorpheusStore.getState().currentProject?.id).toBe('proj-b');
  });

  it('does not let an onboarding snapshot restore the create default', () => {
    const opened = project();
    useMorpheusStore.getState().selectProject(opened);
    useMorpheusStore.getState().setCurrentView('onboarding');
    useMorpheusStore.getState().setCreativityLevel('creative');

    useMorpheusStore.getState().hydrateWorkspace(
      emptySnapshot(project({ creativityLevel: 'balanced' })),
    );

    const state = useMorpheusStore.getState();
    expect(state.creativityLevel).toBe('creative');
    expect(state.currentProject?.creativityLevel).toBe('creative');
  });

  it('applies snapshot creativity after the wizard has been left', () => {
    useMorpheusStore.getState().selectProject(project());
    useMorpheusStore.getState().setCurrentView('project');
    useMorpheusStore.getState().setCreativityLevel('creative');

    useMorpheusStore.getState().hydrateWorkspace(
      emptySnapshot(project({ creativityLevel: 'strict' })),
    );

    expect(useMorpheusStore.getState().creativityLevel).toBe('strict');
  });
});
