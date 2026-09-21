/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useMorpheusStore } from '../store';
import { ProjectScriptSurface } from './ProjectScriptSurface';
import { ProjectJourneyTabs } from './ProjectJourneyTabs';
import type { Project, ProjectDocument } from '../types';
import documents from '../../e2e/fixtures/project-documents.json';

vi.mock('../store', async () => {
  const actual = await vi.importActual<typeof import('../store')>('../store');
  return {
    ...actual,
    useMorpheusStore: Object.assign(
      (selector?: (state: ReturnType<typeof actual.useMorpheusStore.getState>) => unknown) =>
        selector ? selector(actual.useMorpheusStore.getState()) : actual.useMorpheusStore.getState(),
      {
        getState: actual.useMorpheusStore.getState,
        setState: actual.useMorpheusStore.setState,
      },
    ),
  };
});

afterEach(cleanup);

beforeEach(() => {
  useMorpheusStore.setState({
    entities: [],
    outlineSockets: null,
    outlinePackage: null,
    scriptsPackage: null,
    scriptText: '',
    projectDocument: null,
    currentProject: null,
    executionState: null,
    workers: [],
  }, false);
});

describe('ProjectScriptSurface', () => {
  it.each(['generating_references', 'generating_assets'] as const)('projects the failed worker over stale %s and workspace execution without hiding the story', (status) => {
    useMorpheusStore.setState({
      currentProject: { id: 'repair', status } as Project,
      executionState: { state: 'generating', jobKey: 'reference_build', action: 'wait', retryable: false, displayMessage: 'Making references' },
      workers: [
        { id: 'preproduction_build', name: 'Earlier preparation', status: 'error', progress: 0,
          execution: { state: 'replanning', jobKey: 'preproduction_build', action: 'retry', retryable: true, displayMessage: 'Needs a new plan' } },
        { id: 'atom_outline', name: 'Story', status: 'error', progress: 0,
          execution: { state: 'failed', jobKey: 'atom_outline', reasonCode: 'storyatom_outcome_unknown',
            requiresUserInput: false, recoveryMode: 'system', action: 'none', retryable: false, displayMessage: 'Saved response needs reconciliation.' } },
      ],
      outlineSockets: { surface: 'outline', ready: true, labels: {}, unresolved: [], values: {
        'outline.items': [{ id: 'chr_0001', lane_seq: 1, line: 'The pavilion stands silent.', dialogueLines: [] }],
      } },
    });
    const { container } = render(<><ProjectJourneyTabs activeTab="outline" onChange={() => {}} /><ProjectScriptSurface /></>);
    expect(screen.getAllByText('Story needs repair')).toHaveLength(2);
    expect(screen.getByText('The pavilion stands silent.')).toBeTruthy();
    expect(screen.getByText('No dialogue is available for this moment.')).toBeTruthy();
    expect(screen.queryByText('Creating')).toBeNull();
    expect(screen.queryByText('Refining')).toBeNull();
    expect(container.querySelector('.is-working')).toBeNull();
    expect(container.querySelector('[data-section="frames"]')?.getAttribute('aria-disabled')).toBe('true');
  });

  it('projects a live authoring job onto Project even when the stored stage says references', () => {
    useMorpheusStore.setState({ currentProject: { id: 'repair', status: 'generating_references' } as Project,
      workers: [{ id: 'atom_outline', name: 'Story', status: 'running', progress: 10,
        execution: { state: 'generating', jobKey: 'atom_outline', action: 'wait', retryable: false, displayMessage: 'Authoring' } }] });
    const { container } = render(<><ProjectJourneyTabs activeTab="outline" onChange={() => {}} /><ProjectScriptSurface /></>);
    expect(screen.getAllByText('Writing')).toHaveLength(2);
    expect(container.querySelector('[data-section="project"]')?.classList.contains('is-working')).toBe(true);
    expect(container.querySelector('[data-section="world"]')?.classList.contains('is-working')).toBe(false);
    expect(screen.queryByText('Creating')).toBeNull();
  });
  it('shows partial chr_ moments immediately before a mechanical gate completes', () => {
    useMorpheusStore.setState({
      outlineSockets: {
        surface: 'outline',
        ready: true,
        labels: {},
        unresolved: [],
        values: {
          'outline.items': [{
            id: 'chr_0001',
            lane_seq: 1,
            line: 'Mei finds the ledger.',
            participants: ['Mei'],
            dialogueLines: [{ id: 'dlgx_0001', speaker: 'Mei', text: 'This is it.' }],
          }],
        },
      },
    }, false);

    render(<ProjectScriptSurface />);

    expect(screen.getByTestId('project-script-surface')).toBeTruthy();
    expect(screen.getAllByTestId('project-event')).toHaveLength(1);
    expect(screen.getByText('CHR 01')).toBeTruthy();
    expect(screen.getByText('Mei finds the ledger.')).toBeTruthy();
    expect(screen.getByText('This is it.')).toBeTruthy();
    expect(screen.getByTestId('project-event').getAttribute('data-chr-event')).toBe('chr_0001');
  });

  it('enriches the same chr_ event instead of replacing it with a separate script screen', () => {
    useMorpheusStore.setState({
      outlineSockets: {
        surface: 'outline',
        ready: true,
        labels: {},
        unresolved: [],
        values: {
          'outline.items': [{ id: 'chr_0001', lane_seq: 1, line: 'Mei finds the ledger.', participants: ['Mei'], dialogueLines: [] }],
        },
      },
      outlinePackage: {
        available: true,
        format: 'storyatom.outline_package.v1',
        wave: '3.5',
        synopsis: [],
        arcs: [],
        events: [{
          cid: 'chr_0001',
          chr: { strings: { lane_seq: 1, line: 'Mei finds the ledger.' } },
          dialogue: [{ cid: 'dlgx_0002', kind: 'dlgx', strings: { speaker: 'Mei', text: 'I knew it.' } }],
          motion: [],
          bodies: [{ cid: 'cast_mei', kind: 'cast', strings: { name: 'Mei' } }],
          props: [],
          places: [],
          gaps: [],
        }],
      },
    }, false);

    render(<ProjectScriptSurface />);

    expect(screen.getAllByTestId('project-event')).toHaveLength(1);
    expect(screen.getByText('I knew it.')).toBeTruthy();
  });
});


describe('canonical Project document', () => {
  it('renders five authored moments for seven pictures without duplicating dialogue', () => {
    const document = documents['completed-film-mixed-event-ids'] as ProjectDocument;
    useMorpheusStore.setState({ currentProject: { id: document.projectId, status: 'complete' } as Project,
      projectDocument: document });
    const { container } = render(<ProjectScriptSurface />);
    expect(screen.getAllByTestId('project-event')).toHaveLength(5);
    expect(container.querySelectorAll('[data-dialogue-id]')).toHaveLength(3);
    expect(screen.queryByText('Refining')).toBeNull();
    expect(screen.getAllByText('No dialogue in this moment.')).toHaveLength(2);
  });

  it('keeps saved content visible without stale refining cues when the worker fails', () => {
    const document = documents['partial-generating-film'] as ProjectDocument;
    useMorpheusStore.setState({ currentProject: { id: document.projectId, status: 'generating_script' } as Project,
      projectDocument: document, workers: [{ id: 'atom_outline', name: 'Story', status: 'error', progress: 0,
        execution: { state: 'failed', jobKey: 'atom_outline', action: 'none', retryable: false,
          displayMessage: 'Saved response needs reconciliation.' } }] });
    render(<ProjectScriptSurface />);
    expect(screen.getAllByTestId('project-event')).toHaveLength(document.events.length);
    expect(screen.queryByText('Refining')).toBeNull();
    expect(screen.getByText('Needs attention')).toBeTruthy();
  });

  it('does not display a previous project document after switching projects', () => {
    useMorpheusStore.setState({ currentProject: { id: 'another-project', status: 'complete' } as Project,
      projectDocument: documents['completed-film-mixed-event-ids'] as ProjectDocument });
    render(<ProjectScriptSurface />);
    expect(screen.queryAllByTestId('project-event')).toHaveLength(0);
    expect(screen.getByTestId('project-script-empty')).toBeTruthy();
  });
});
