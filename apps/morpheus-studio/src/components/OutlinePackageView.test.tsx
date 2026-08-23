/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useMorpheusStore } from '../store';
import { OutlinePackageView } from './OutlinePackageView';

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

describe('OutlinePackageView', () => {
  it('shows chronicle events with entity pills and edged dialogue', () => {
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
              chr: { strings: { lane: 'Mei', line: 'Keeps the ledger.', grain: 'beat' } },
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
    expect(screen.getByTestId('packet-entity-pill-rail')).toBeTruthy();
    expect(screen.getByTestId('packet-dialogue-block')).toBeTruthy();
    expect(screen.getAllByTestId('packet-chr-event').map((node) => node.textContent)).toContain('chr_0001');
    expect(screen.getByTestId('outline-package-event').getAttribute('data-cid')).toBe('chr_0001');
    expect(screen.getByText('Mei: Keeps the ledger.')).toBeTruthy();
    expect(screen.getAllByText('Mei keeps the ledger.').length).toBeGreaterThan(0);
    expect(screen.getByTestId('packet-entity-group-cast').textContent).toContain('Mei');
    expect(screen.getByTestId('packet-entity-group-prop').textContent).toContain('Ledger');
    expect(screen.getByTestId('packet-entity-group-location').textContent).toContain('Office');
    expect(screen.getByText('Hold.')).toBeTruthy();
    expect(screen.getByText('dlgx_0001')).toBeTruthy();
    expect(screen.getByText('extra edged here is not in the store')).toBeTruthy();
    expect(screen.queryByTestId('packet-group-bodies')).toBeNull();
  });
});
