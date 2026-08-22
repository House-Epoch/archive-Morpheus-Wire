/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { ScriptsPackageView } from './ScriptsPackageView';

afterEach(() => {
  cleanup();
});

describe('ScriptsPackageView', () => {
  it('shows the authored scripts packet fields and the image-generation gate', () => {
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
                  picture: { strings: { delivery_order: 1, shot: 'close', composition: 'Mei at the desk' } },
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
    expect(screen.getByText(/Approving this gate starts image generation/)).toBeTruthy();
    expect(screen.getByTestId('scripts-package-container').getAttribute('data-cid')).toBe('scene_0001');
    expect(screen.getByTestId('scripts-package-frame').getAttribute('data-cid')).toBe('frame_scene_0001_0001');
    expect(screen.getByText('scene 1 · The bell')).toBeTruthy();
    expect(screen.getByText('Mei at the desk')).toBeTruthy();
    expect(screen.getAllByText('Hold.').length).toBeGreaterThan(0);
    expect(screen.getByText('Mei is left of the bell.')).toBeTruthy();
    expect(screen.getAllByText('Clerk').length).toBeGreaterThan(0);
    expect(screen.getByText('late sun')).toBeTruthy();
  });
});
