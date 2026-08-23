import { describe, expect, it } from 'vitest';

import { packetEntityPills } from './packetEntityPills';

describe('packetEntityPills', () => {
  it('groups cast, props, locations, and presence rows into pills', () => {
    const pills = packetEntityPills({
      bodies: [{ cid: 'cast_mei', kind: 'cast', strings: { name: 'Mei' } }],
      extras: [{ cid: 'xtr_clerk', kind: 'extra', strings: { label: 'Clerk' } }],
      props: [{ cid: 'prop_ledger', kind: 'prop', strings: { name: 'Ledger' } }],
      places: [{ cid: 'loc_office', kind: 'place', strings: { name: 'Office' } }],
    });

    expect(pills.map((pill) => pill.group)).toEqual(['cast', 'extra', 'prop', 'location']);
    expect(pills.map((pill) => pill.label)).toEqual(['Mei', 'Clerk', 'Ledger', 'Office']);
  });
});
