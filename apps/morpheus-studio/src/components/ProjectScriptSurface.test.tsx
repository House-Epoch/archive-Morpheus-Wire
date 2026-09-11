/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useMorpheusStore } from '../store';
import { ProjectScriptSurface } from './ProjectScriptSurface';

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
  }, false);
});

describe('ProjectScriptSurface', () => {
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
