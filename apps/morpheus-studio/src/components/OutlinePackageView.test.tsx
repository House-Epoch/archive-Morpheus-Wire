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
  it('shows chronicle events with entity pills and edged dialogue, ids kept as data', () => {
    render(
      <OutlinePackageView
        packet={{
          available: true,
          format: 'storyatom.outline_package.v1',
          wave: '3.5',
          synopsis: [{ cid: 'syn_main', strings: { premise: 'Mei keeps the ledger.' } }],
          arcs: [{ cid: 'arc_mei', strings: { cast_id: 'cast_mei', from: 'clerk', to: 'keeper' } }],
          events: [
            {
              cid: 'chr_0001',
              chr: { strings: { lane: 'lane_1', lane_seq: 1, line: 'Keeps the ledger.', grain: 'beat' } },
              dialogue: [{ cid: 'dlgx_0001', kind: 'dlgx', strings: { speaker: 'Mei', text: 'Hold.' } }],
              motion: [{ cid: 'mov_0001', kind: 'motion', strings: { line: 'Turns the page.' } }],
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
    // the chronicle id travels as data, never as page text
    expect(screen.getByTestId('outline-package-event').getAttribute('data-cid')).toBe('chr_0001');
    expect(screen.getByTestId('packet-group-dialogue').getAttribute('data-chr-event')).toBe('chr_0001');
    expect(screen.getByTestId('packet-dialogue-line').getAttribute('data-cid')).toBe('dlgx_0001');
    expect(screen.queryByText('chr_0001')).toBeNull();
    expect(screen.queryByText('dlgx_0001')).toBeNull();
    // the moment reads as its line, with the grain/lane bookkeeping left out
    expect(screen.getByText('Keeps the ledger.')).toBeTruthy();
    expect(screen.queryByText(/grain/)).toBeNull();
    expect(screen.getAllByText('Mei keeps the ledger.').length).toBeGreaterThan(0);
    expect(screen.getByTestId('packet-entity-group-cast').textContent).toContain('Mei');
    expect(screen.getByTestId('packet-entity-group-prop').textContent).toContain('Ledger');
    expect(screen.getByTestId('packet-entity-group-location').textContent).toContain('Office');
    expect(screen.getByText('Hold.')).toBeTruthy();
    expect(screen.getByText('Turns the page.')).toBeTruthy();
    expect(screen.getByText('extra edged here is not in the store')).toBeTruthy();
    // the arc card is named for its character
    expect(screen.getByTestId('packet-arc').textContent).toContain('Mei');
    expect(screen.queryByTestId('packet-group-bodies')).toBeNull();
  });
});
