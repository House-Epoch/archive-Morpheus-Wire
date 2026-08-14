import { describe, expect, it } from 'vitest';
import type { CastStateVariant, Entity } from '../types';
import { ageBaseCandidates, applyStateTag, branchApplyCandidates, variantLabel } from './applyReferenceToStates';

function variant(
  tag: string,
  ageTag: string,
  overrides: Partial<CastStateVariant> = {},
): CastStateVariant {
  return {
    tag,
    ageTag,
    stateTag: tag.includes(':') ? tag.split(':')[1] : tag,
    status: 'pending',
    imageUrl: null,
    ...overrides,
  };
}

const OLD_BRANCH = [
  variant('age_old:on_duty', 'age_old'),
  variant('age_old:storm', 'age_old', { status: 'ready', imageUrl: '/x/storm.png' }),
  variant('age_old:ruined', 'age_old'),
];
const YOUNG_BRANCH = [
  variant('age_young:cadet', 'age_young'),
  variant('age_young:first_flight', 'age_young'),
];

describe('branchApplyCandidates', () => {
  it('offers the dropped state’s siblings and never the state itself', () => {
    const candidates = branchApplyCandidates(OLD_BRANCH, 'age_old:on_duty');
    expect(candidates.map((item) => item.tag)).toEqual([
      'age_old:storm',
      'age_old:ruined',
    ]);
  });

  it('never crosses into another age branch', () => {
    // Age branches are different physiologies of the same person, so a
    // photograph of them at 40 is not a reference for their teenage plate.
    const candidates = branchApplyCandidates(
      [...OLD_BRANCH, ...YOUNG_BRANCH],
      'age_old:on_duty',
    );
    expect(candidates.every((item) => item.ageTag === 'age_old')).toBe(true);
    expect(candidates.map((item) => item.tag)).not.toContain('age_young:cadet');
  });

  it('marks states that already carry an image', () => {
    const candidates = branchApplyCandidates(OLD_BRANCH, 'age_old:on_duty');
    const byTag = Object.fromEntries(candidates.map((item) => [item.tag, item.hasImage]));
    expect(byTag['age_old:storm']).toBe(true);
    expect(byTag['age_old:ruined']).toBe(false);
  });

  it('offers every state on an identity-base drop so Select all can fill the card', () => {
    const candidates = branchApplyCandidates([...OLD_BRANCH, ...YOUNG_BRANCH], null, 'base');
    expect(candidates.map((item) => item.tag)).toEqual([
      'age_old:on_duty',
      'age_old:storm',
      'age_old:ruined',
      'age_young:cadet',
      'age_young:first_flight',
    ]);
  });

  it('rewrites new-card state ids into age:state tags the resolver can find', () => {
    const live = [
      variant('state_lyra_party', 'age_lyra_adult'),
      variant('state_lyra_walk', 'age_lyra_adult'),
    ];
    expect(branchApplyCandidates(live, null, 'base').map((item) => item.tag)).toEqual([
      'age_lyra_adult:state_lyra_party',
      'age_lyra_adult:state_lyra_walk',
    ]);
    expect(applyStateTag('state_lyra_party', 'age_lyra_adult')).toBe(
      'age_lyra_adult:state_lyra_party',
    );
    expect(applyStateTag('age_old:storm', 'age_old')).toBe('age_old:storm');
  });

  it('offers only the current age page when the drop is an age portrait', () => {
    const candidates = branchApplyCandidates(
      [...OLD_BRANCH, ...YOUNG_BRANCH],
      null,
      'age_young',
    );
    expect(candidates.map((item) => item.tag)).toEqual([
      'age_young:cadet',
      'age_young:first_flight',
    ]);
  });

  it('handles legacy flat states that carry no age at all', () => {
    const flat = [variant('on_duty', ''), variant('storm', '')];
    expect(branchApplyCandidates(flat, 'on_duty').map((item) => item.tag)).toEqual(['storm']);
  });

  it('returns nothing when the entity has no other states', () => {
    expect(branchApplyCandidates([], null)).toEqual([]);
    expect(branchApplyCandidates(undefined, null)).toEqual([]);
    expect(branchApplyCandidates([variant('age_old:solo', 'age_old')], 'age_old:solo')).toEqual([]);
  });
});

describe('variantLabel', () => {
  it('reads the state out of a composite tag', () => {
    expect(variantLabel(variant('age_old:on_duty', 'age_old'))).toBe('on duty');
  });

  it('falls back to the bare tag when no state tag is set', () => {
    expect(variantLabel({ tag: 'storm', status: 'pending' } as CastStateVariant)).toBe('storm');
  });
});

describe('ageBaseCandidates', () => {
  const member = {
    id: 'cast_lana',
    type: 'cast',
    name: 'Lana',
    description: '',
    status: 'ready',
    imageUrl: '/lana.png',
  } as Entity;
  const child = {
    id: 'age_lana_child',
    type: 'cast_age',
    parentId: 'cast_lana',
    name: 'Lana · Child',
    description: '',
    status: 'pending',
    metadata: { label: 'Child', parent_cast_id: 'cast_lana' },
  } as Entity;
  const adult = {
    id: 'age_lana_adult',
    type: 'cast_age',
    parentId: 'cast_lana',
    name: 'Lana · Adult',
    description: '',
    status: 'ready',
    imageUrl: '/adult.png',
    metadata: { band: 'Adult', parent_cast_id: 'cast_lana' },
  } as Entity;

  it('lists identity and each age, minus the card already targeted', () => {
    const onIdentity = ageBaseCandidates(member, [child, adult], 'cast_lana');
    expect(onIdentity.map((item) => item.id)).toEqual(['age_lana_child', 'age_lana_adult']);
    expect(onIdentity[0]?.label).toBe('Child');
    expect(onIdentity[1]?.label).toBe('Adult');
    expect(onIdentity[0]?.hasImage).toBe(false);
    expect(onIdentity[1]?.hasImage).toBe(true);

    const onChild = ageBaseCandidates(member, [child, adult], 'age_lana_child');
    expect(onChild.map((item) => item.id)).toEqual(['cast_lana', 'age_lana_adult']);
    expect(onChild[0]?.label).toBe('Identity (base)');
  });

  it('ignores ages that belong to someone else', () => {
    const stranger = { ...adult, id: 'age_wren_adult', parentId: 'cast_wren' } as Entity;
    expect(ageBaseCandidates(member, [stranger], 'cast_lana')).toEqual([]);
  });
});

describe('branchApplyCandidates — mixed legacy and age-tagged graphs', () => {
  it('binds to the primary’s own branch even when that branch is flat', () => {
    // A found primary always decides the branch. Falling through to the first
    // variant here would offer age_old's plates for a drop on a flat state.
    const mixed = [
      variant('age_old:on_duty', 'age_old'),
      variant('storm', ''),
      variant('ruined', ''),
    ];
    const candidates = branchApplyCandidates(mixed, 'storm');
    expect(candidates.map((item) => item.tag)).toEqual(['ruined']);
    expect(candidates.every((item) => item.ageTag === '')).toBe(true);
  });
});
