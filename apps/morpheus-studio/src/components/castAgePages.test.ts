import { describe, expect, it } from 'vitest';
import type { CastStateVariant, Entity } from '../types';
import { buildCastAgePages, CAST_BASE_AGE_PAGE_ID, isBaseAgeTag } from './castAgePages';

function variant(tag: string, ageTag = '', imageUrl: string | null = null): CastStateVariant {
  return { tag, ageTag, stateTag: tag, status: imageUrl ? 'ready' : 'pending', imageUrl };
}

function cast(partial: Partial<Entity> = {}): Entity {
  return {
    id: 'cast_lana',
    type: 'cast',
    name: 'Lana',
    description: '',
    status: 'ready',
    imageUrl: '/cast/lana_base.png',
    ...partial,
  };
}

describe('buildCastAgePages', () => {
  it('always leads with the identity base', () => {
    const pages = buildCastAgePages(cast({ stateVariants: [variant('school', 'age_lana_child')] }));
    expect(pages[0]?.id).toBe(CAST_BASE_AGE_PAGE_ID);
    expect(pages[0]?.label).toBe('Base');
    expect(pages[0]?.imageUrl).toBe('/cast/lana_base.png');
    expect(pages[0]?.states.map((item) => item.tag)).toEqual(['school']);
  });

  it('folds a lone age onto the base instead of an empty sibling plate', () => {
    const pages = buildCastAgePages(
      cast({
        metadata: { ages: ['age_lana_adult'] },
        stateVariants: [variant('apron', 'age_lana_adult', '/apron.png')],
      }),
      [
        {
          id: 'age_lana_adult',
          type: 'cast_age',
          parentId: 'cast_lana',
          name: 'Lana · Adult',
          description: '',
          status: 'pending',
          metadata: { band: 'Adult', parent_cast_id: 'cast_lana' },
        },
      ],
    );
    expect(pages.map((page) => page.id)).toEqual([CAST_BASE_AGE_PAGE_ID]);
    expect(pages[0]?.states.map((item) => item.tag)).toEqual(['apron']);
  });

  it('puts default/empty-age states on the base page and later ages on their own pages', () => {
    const pages = buildCastAgePages(
      cast({
        metadata: { ages: ['age_lana_child', 'age_lana_adult'] },
        stateVariants: [
          variant('daywear'),
          variant('school', 'age_lana_child', '/child-school.png'),
          variant('night', 'age_lana_adult', '/adult-night.png'),
        ],
      }),
      [
        {
          id: 'age_lana_child',
          type: 'cast_age',
          parentId: 'cast_lana',
          name: 'Lana · Child',
          description: '',
          status: 'ready',
          imageUrl: '/ages/child.png',
          metadata: { label: 'Child', parent_cast_id: 'cast_lana' },
        },
        {
          id: 'age_lana_adult',
          type: 'cast_age',
          parentId: 'cast_lana',
          name: 'Lana · Adult',
          description: '',
          status: 'ready',
          imageUrl: '/ages/adult.png',
          metadata: { band: 'Adult', parent_cast_id: 'cast_lana' },
        },
      ],
    );

    expect(pages.map((page) => page.id)).toEqual([
      CAST_BASE_AGE_PAGE_ID,
      'age_lana_child',
    ]);
    expect(pages[0]?.states.map((item) => item.tag)).toEqual(['daywear', 'night']);
    expect(pages[1]?.label).toBe('Child');
    expect(pages[1]?.imageUrl).toBe('/ages/child.png');
    expect(pages[1]?.states.map((item) => item.tag)).toEqual(['school']);
  });

  it('ignores other casts age rows', () => {
    const pages = buildCastAgePages(cast(), [
      {
        id: 'age_wren_adult',
        type: 'cast_age',
        parentId: 'cast_wren',
        name: 'Wren · Adult',
        description: '',
        status: 'ready',
        imageUrl: '/wren.png',
      },
    ]);
    expect(pages).toHaveLength(1);
    expect(pages[0]?.id).toBe(CAST_BASE_AGE_PAGE_ID);
  });
});

describe('isBaseAgeTag', () => {
  it('treats empty, default, and base as the identity page', () => {
    expect(isBaseAgeTag('')).toBe(true);
    expect(isBaseAgeTag(undefined)).toBe(true);
    expect(isBaseAgeTag('default')).toBe(true);
    expect(isBaseAgeTag('base')).toBe(true);
    expect(isBaseAgeTag('age_lana_child')).toBe(false);
  });
});
