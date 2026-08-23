/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useMorpheusStore } from '../store';
import { ScriptsPackageView } from './ScriptsPackageView';

vi.mock('../store', async () => {
  const actual = await vi.importActual<typeof import('../store')>('../store');
  return {
    ...actual,
    useMorpheusStore: Object.assign(
      (selector: (state: ReturnType<typeof actual.useMorpheusStore.getState>) => unknown) =>
        selector(actual.useMorpheusStore.getState()),
      {
        getState: actual.useMorpheusStore.getState,
        setState: actual.useMorpheusStore.setState,
      },
    ),
  };
});

afterEach(() => {
  cleanup();
});

beforeEach(() => {
  useMorpheusStore.setState({ entities: [] }, false);
});

describe('ScriptsPackageView', () => {
  it('shows frame prompts with entity pills, edged dialogue, and chr events', () => {
    render(
      <ScriptsPackageView
        packet={{
          available: true,
          format: 'storyatom.scripts_package.v1',
          wave: '7',
          containers: [
            {
              cid: 'scene_0001',
              kind: 'scene',
              strings: { number: 1, title: 'The bell' },
              frames: [
                {
                  cid: 'frame_scene_0001_0001',
                  kind: 'frame',
                  picture: {
                    strings: {
                      delivery_order: 1,
                      shot: 'close',
                      composition: 'Mei at the desk',
                      evt_id: 'chr_0001',
                    },
                  },
                  dialogue: [{ cid: 'dlgx_0001', kind: 'dlgx', strings: { speaker: 'Mei', text: 'Hold.' } }],
                  motion: [{ cid: 'mov_0001', strings: { description: 'Turns the page.' } }],
                  staging: 'Mei is left of the bell.',
                  bodies: [{ cid: 'cast_mei', kind: 'cast', strings: { name: 'Mei' } }],
                  extras: [{ cid: 'xtr_clerk', kind: 'extra', strings: { label: 'Clerk' } }],
                  props: [{ cid: 'prop_ledger', kind: 'prop', strings: { name: 'Ledger' } }],
                  places: [{ cid: 'loc_office', kind: 'place', strings: { name: 'Office' } }],
                  light: { quality: 'late sun' },
                },
              ],
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId('scripts-package')).toBeTruthy();
    expect(screen.getByText(/source chronicle event/)).toBeTruthy();
    expect(screen.getByTestId('scripts-package-container').getAttribute('data-cid')).toBe('scene_0001');
    expect(screen.getByTestId('scripts-package-frame').getAttribute('data-cid')).toBe('frame_scene_0001_0001');
    expect(screen.getByTestId('packet-entity-pill-rail')).toBeTruthy();
    expect(screen.getByTestId('packet-dialogue-block')).toBeTruthy();
    expect(screen.getAllByTestId('packet-chr-event').map((node) => node.textContent)).toContain('chr_0001');
    expect(screen.getByText('scene 1 · The bell')).toBeTruthy();
    expect(screen.getByText('Mei at the desk')).toBeTruthy();
    expect(screen.getByText('Hold.')).toBeTruthy();
    expect(screen.getByText('Mei is left of the bell.')).toBeTruthy();
    expect(screen.getByText('Clerk')).toBeTruthy();
    expect(screen.getByText('Ledger')).toBeTruthy();
    expect(screen.getByText('Office')).toBeTruthy();
    expect(screen.getByText('late sun')).toBeTruthy();
    expect(screen.queryByTestId('packet-group-bodies')).toBeNull();
  });
});
