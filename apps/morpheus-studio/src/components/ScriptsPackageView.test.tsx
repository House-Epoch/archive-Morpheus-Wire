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
  useMorpheusStore.setState({ entities: [], reports: {} }, false);
});

const packet = {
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
              composition: 'cast_mei at the desk',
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
};

describe('ScriptsPackageView', () => {
  it('shows frames as numbered script cards with pills, dialogue, and folded technical fields', () => {
    render(<ScriptsPackageView packet={packet} />);

    expect(screen.getByTestId('scripts-package')).toBeTruthy();
    expect(screen.getByTestId('scripts-package-container').getAttribute('data-cid')).toBe('scene_0001');
    const frame = screen.getByTestId('scripts-package-frame');
    expect(frame.getAttribute('data-cid')).toBe('frame_scene_0001_0001');
    // the source chronicle event is data on the card, not a badge on the page
    expect(frame.getAttribute('data-chr-event')).toBe('chr_0001');
    expect(screen.queryByText('chr_0001')).toBeNull();
    expect(screen.queryByText('frame_scene_0001_0001')).toBeNull();
    expect(screen.getByTestId('packet-entity-pill-rail')).toBeTruthy();
    expect(screen.getByTestId('packet-dialogue-block')).toBeTruthy();
    expect(screen.getByText('scene 1 · The bell')).toBeTruthy();
    expect(screen.getByText('F1')).toBeTruthy();
    // the picture's composition is the headline, with its id turned into a name
    expect(screen.getByText('Mei at the desk')).toBeTruthy();
    expect(screen.getByText('Hold.')).toBeTruthy();
    expect(screen.getByText('Clerk')).toBeTruthy();
    expect(screen.getByText('Ledger')).toBeTruthy();
    expect(screen.getByText('Office')).toBeTruthy();
    // technical fields stay available, folded
    expect(screen.getByTestId('scripts-package-technical')).toBeTruthy();
    expect(screen.getByText('Mei is left of the bell.')).toBeTruthy();
    expect(screen.getByText('late sun')).toBeTruthy();
    expect(screen.getByText('Turns the page.')).toBeTruthy();
    expect(screen.queryByTestId('packet-group-bodies')).toBeNull();
    // no coverage report, no banner
    expect(screen.queryByTestId('dialogue-coverage-banner')).toBeNull();
  });

  it('leads with the dialogue coverage when the snapshot carries a report', () => {
    useMorpheusStore.setState(
      {
        entities: [],
        reports: {
          dialogueCoverage: {
            losses: ['lost: cast_mei: "Hold."'],
            lost: 1,
            stage: 'frames',
            phase: 'frame_generation',
            authored: 3,
            spoken: 2,
            missing: [{ id: 'spk_dlg_0002_0001', speaker: 'cast_mei', text: 'Hold.' }],
          },
        },
      } as never,
      false,
    );
    render(<ScriptsPackageView packet={packet} />);
    const banner = screen.getByTestId('dialogue-coverage-banner');
    expect(banner.getAttribute('data-lost')).toBe('1');
    expect(banner.textContent).toContain('3 lines authored');
  });
});
