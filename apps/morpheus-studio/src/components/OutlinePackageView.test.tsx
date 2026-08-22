/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { OutlinePackageView } from './OutlinePackageView';

afterEach(() => {
  cleanup();
});

describe('OutlinePackageView', () => {
  it('shows the authored outline packet fields', () => {
    render(
      <OutlinePackageView
        packet={{
          available: true,
          format: 'storyatom.outline_package.v1',
          wave: '3.5',
          synopsis: [{ cid: 'syn_main', strings: { premise: 'Mei keeps the ledger.' } }],
          arcs: [{ cid: 'arc_mei', strings: { from: 'clerk', to: 'keeper' } }],
          events: [
            {
              cid: 'chr_0001',
              chr: { strings: { lane: 'Mei', line: 'Keeps the ledger.' } },
              dialogue: [{ cid: 'dlgx_0001', kind: 'dlgx', strings: { speaker: 'Mei', text: 'Hold.' } }],
              motion: [{ cid: 'mov_0001', kind: 'motion', strings: { description: 'Turns the page.' } }],
              bodies: [{ cid: 'cast_mei', kind: 'cast', strings: { name: 'Mei' } }],
              props: [{ cid: 'prop_ledger', kind: 'prop', strings: { name: 'Ledger' } }],
              places: [{ cid: 'loc_office', kind: 'place', strings: { name: 'Office' } }],
              gaps: [{ cid: 'xtr_clerk', what: 'extra edged here is not in the store' }],
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId('outline-package')).toBeTruthy();
    expect(screen.getByTestId('packet-group-synopsis')).toBeTruthy();
    expect(screen.getByTestId('packet-group-dialogue')).toBeTruthy();
    expect(screen.getByTestId('packet-gaps')).toBeTruthy();
    expect(screen.getByTestId('outline-package-event').getAttribute('data-cid')).toBe('chr_0001');
    expect(screen.getByText('Mei: Keeps the ledger.')).toBeTruthy();
    expect(screen.getAllByText('Mei keeps the ledger.').length).toBeGreaterThan(0);
    expect(screen.getByText('extra edged here is not in the store')).toBeTruthy();
  });
});
