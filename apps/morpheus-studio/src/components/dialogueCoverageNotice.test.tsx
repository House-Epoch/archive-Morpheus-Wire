// @vitest-environment jsdom
//
// The dialogue line count has to be visible where the dialogue is.
//
// A dropped line is the one authoring fault with no symptom in the artifact --
// a silent panel and a panel that lost its balloon are the same picture -- so
// Story Atom counts the lines at each hop and the runner writes the result to
// `reports/`. Nothing read it back: it was a log line on a worker. Live on
// 2026-08-05 a comic shipped having lost both of its authored lines to the
// project brief, green the whole way, with the losses on disk the entire time.
//
// This renders the real Script tab, because the thing worth asserting is that
// the notice reaches the surface a user is looking at when they would care.
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { DetailPanel } from './DetailPanel';
import { useMorpheusStore } from '../store';
import type { DialogueCoverageReport, Project, ProjectScope, TabType } from '../types';

const BASE_STATE = useMorpheusStore.getState();

const LOSSES = [
  'error: 2 line(s) lost at scene_to_panel (2 placed of 2)',
  'error: 2 line(s) placed more than once at scene_to_panel',
];

function selectProject(
  dialogueCoverage: DialogueCoverageReport | null,
  activeTab: TabType = 'script',
  scope: ProjectScope = 'comic',
) {
  const project = {
    id: 'project_1',
    name: 'Coverage Case',
    description: '',
    status: 'script_review',
    createdAt: new Date(),
    updatedAt: new Date(),
    creativityLevel: 'balanced',
    projectScope: scope,
    projectScopes: [scope],
    beatBudget: 'auto',
    generationMode: 'assisted',
    progress: 66,
  } as unknown as Project;
  useMorpheusStore.setState({
    currentProject: project,
    projects: [project],
    activeTab,
    // Non-empty so the tab renders the shot list rather than its wait surface.
    scriptText: 'KAELIN: The bridges are dying.',
    reports: { dialogueCoverage },
  });
}

beforeEach(() => {
  useMorpheusStore.setState(BASE_STATE, true);
});

afterEach(() => {
  // No vitest setup file in this project, so RTL auto-cleanup is never
  // registered and renders would otherwise stack in document.body.
  cleanup();
  useMorpheusStore.setState(BASE_STATE, true);
});

describe('dialogue coverage notice', () => {
  it('shows every loss story-atom reported, in its own words', () => {
    selectProject({
      losses: LOSSES,
      lost: 2,
      stage: 'stage4',
      phase: 'pages',
      url: '/api/projects/project_1/file/reports/storyatom_dialogue_coverage.json',
    });

    render(<DetailPanel />);

    const notice = screen.getByTestId('dialogue-coverage-notice');
    for (const loss of LOSSES) {
      expect(notice.textContent).toContain(loss);
    }
    expect(notice.textContent).toContain('2 dialogue checks failed');
  });

  it('stays out of the way when every line landed', () => {
    selectProject({ losses: [], lost: 0, stage: 'stage4', phase: 'pages', url: null });

    render(<DetailPanel />);

    expect(screen.queryByTestId('dialogue-coverage-notice')).toBeNull();
  });

  it('renders nothing when no count was taken at all', () => {
    // A project that predates the check. Absence is not a clean bill of
    // health, but it is not a warning either.
    selectProject(null);

    render(<DetailPanel />);

    expect(screen.queryByTestId('dialogue-coverage-notice')).toBeNull();
  });

  it('reaches a trailer on its Cut tab, which is the same slot', () => {
    // Scoped to a trailer deliberately: a comic has no Cut tab, and the panel
    // corrects an active tab the strip does not offer.
    selectProject(
      { losses: [LOSSES[0]], lost: 1, stage: 'stage3', phase: 'cut', url: null },
      'cut',
      'trailer',
    );

    render(<DetailPanel />);

    const notice = screen.getByTestId('dialogue-coverage-notice');
    expect(notice.textContent).toContain('1 dialogue check failed');
    expect(notice.textContent).toContain(LOSSES[0]);
  });
});
