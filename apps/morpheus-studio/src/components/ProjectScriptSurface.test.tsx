/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useMorpheusStore } from '../store';
import { ProjectScriptSurface } from './ProjectScriptSurface';
import persistedFilm from '../../../../tests/fixtures/project_document/completed-film-mixed-event-ids.json';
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
  }, false);
});

describe('ProjectScriptSurface', () => {
  it('renders the sanitized persisted production film as five moments with three spoken lines', () => {
    useMorpheusStore.setState({ currentProject: { id: persistedFilm.project_id, name: 'Fixture Film', status: 'complete' } as never,
      outlineSockets: persistedFilm.outline_surface as never, outlinePackage: persistedFilm.outline_packet as never,
      scriptsPackage: persistedFilm.scripts_packet as never, projectDocument: documents['completed-film-mixed-event-ids'] as never,
    });
    render(<ProjectScriptSurface />);
    expect(screen.getAllByTestId('project-event')).toHaveLength(5);
    expect(document.querySelectorAll('[data-dialogue-id]')).toHaveLength(3);
    expect(screen.queryByText('Dialogue is still being written.')).toBeNull();
    expect(screen.queryByText('No dialogue is available for this moment.')).toBeNull();
  });
  it('renders one logical event when the server resolves picture lineage', () => {
    useMorpheusStore.setState({ currentProject: { id: 'fixture-film', name: 'Test Film', status: 'complete' } as never,
      outlineSockets: { surface: 'outline', ready: true, labels: {}, unresolved: [], values: {
        'outline.items': [{ id: 'chr_0001', line: 'A visitor arrives.', lane_seq: 1 }],
      } }, scriptsPackage: { available: true, format: 'storyatom.scripts_package.v1', events: [],
        containers: [{ cid: 'scene_1', frames: [{ cid: 'frame_1', picture: { strings: { evt_id: 'evt_beat_scene_1_1', delivery_order: 1 } }, dialogue: [] }] }] } as never,
      projectDocument: { version: 1, projectId: 'fixture-film', diagnostics: [], events: [{
        id: 'chr_0001', sequence: 1, title: 'A visitor arrives.', dialogue: [], action: [], participants: [], locations: [], props: [], production: [], refining: false,
        state: 'ready', dialogueState: 'missing', sourceIds: ['chr_0001', 'evt_beat_scene_1_1'], frameIds: ['frame_1'],
      }] },
    } as never);
    render(<ProjectScriptSurface />);
    expect(screen.getAllByTestId('project-event')).toHaveLength(1);
  });
  it('does not claim missing dialogue is being authored on a completed project', () => {
    useMorpheusStore.setState({ currentProject: { id: 'fixture-film', name: 'Test Film', status: 'complete' } as never,
      outlineSockets: { surface: 'outline', ready: true, labels: {}, unresolved: [], values: {
        'outline.items': [{ id: 'chr_0001', lane_seq: 1, line: 'A silent arrival.', dialogueLines: [] }],
      } } });
    render(<ProjectScriptSurface />);
    expect(screen.queryByText('Dialogue is still being written.')).toBeNull();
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
    expect(screen.getByText('Moment 01')).toBeTruthy();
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
