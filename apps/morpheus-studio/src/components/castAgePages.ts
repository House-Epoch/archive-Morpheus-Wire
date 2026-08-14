// Age pages for the cast card: base first, then each age plate.
//
// One card per person. The big portrait is the current age *base*; the
// side scroller only shows that age's states. Chevrons page base → age_1
// → age_2. Grouping lives here so the panel does not re-derive it.

import type { CastStateVariant, Entity } from '../types';

export const CAST_BASE_AGE_PAGE_ID = 'base';

export interface CastAgePage {
  id: string;
  label: string;
  imageUrl: string | null;
  states: CastStateVariant[];
}

export function isBaseAgeTag(ageTag: string | undefined | null): boolean {
  const tag = String(ageTag || '').trim().toLowerCase();
  return !tag || tag === 'default' || tag === 'base';
}

function metadataAges(member: Entity): string[] {
  const raw = member.metadata?.ages;
  if (!Array.isArray(raw)) {
    return [];
  }
  return raw.map((item) => String(item || '').trim()).filter(Boolean);
}

function lifeToken(ageId: string): string {
  return String(ageId || '')
    .trim()
    .toLowerCase()
    .replace(/^age_[^_]+_/, '')
    .replace(/-/g, '_');
}

/** The age that *is* the identity base — not a separate age-change plate. */
export function isMainAgeId(ageId: string, allIds: string[]): boolean {
  const cleaned = String(ageId || '').trim();
  const ids = allIds.map((item) => String(item || '').trim()).filter(Boolean);
  if (!cleaned || ids.length <= 1) {
    return true;
  }
  const young = ids.find((id) => {
    const token = lifeToken(id);
    return token === 'young_adult' || (token.includes('young') && token.includes('adult'));
  });
  if (young) {
    return cleaned === young;
  }
  const adult = ids.find((id) => {
    const parts = new Set(lifeToken(id).split('_'));
    return parts.has('adult') && !parts.has('young');
  });
  if (adult) {
    return cleaned === adult;
  }
  return cleaned === ids[0];
}

function ageEntityLabel(entity: Entity): string {
  const band = entity.metadata?.band;
  const label = entity.metadata?.label;
  const source = entity.metadata?.source_age_id;
  const named = [band, label, source].find((value) => typeof value === 'string' && value.trim());
  if (named) {
    return String(named).replace(/_/g, ' ').trim();
  }
  const tail = entity.name.split('·').pop()?.trim();
  return (tail || entity.id).replace(/_/g, ' ');
}

/**
 * Pages for one cast card: identity base first, then each distinct age.
 *
 * ``ageEntities`` are the first-class ``cast_age`` rows parented to this
 * member — they carry the age-plate image. States still come from the
 * parent card's ``stateVariants`` (grouped by ``ageTag``).
 */
export function buildCastAgePages(member: Entity, ageEntities: Entity[] = []): CastAgePage[] {
  const allStates = (member.stateVariants || []).filter(
    (variant) => variant.tag && variant.tag !== 'base',
  );
  const children = ageEntities.filter((entity) => {
    const parent =
      entity.parentId ||
      (typeof entity.metadata?.parent_cast_id === 'string' ? entity.metadata.parent_cast_id : '');
    return parent === member.id;
  });
  const childById = new Map(children.map((entity) => [entity.id, entity]));

  const order: string[] = [];
  const seen = new Set<string>();
  const addAge = (id: string) => {
    const cleaned = String(id || '').trim();
    if (!cleaned || isBaseAgeTag(cleaned) || seen.has(cleaned)) {
      return;
    }
    seen.add(cleaned);
    order.push(cleaned);
  };
  for (const id of metadataAges(member)) {
    addAge(id);
  }
  for (const child of children) {
    addAge(child.id);
  }
  for (const variant of allStates) {
    addAge(String(variant.ageTag || ''));
  }

  const pages: CastAgePage[] = [
    {
      id: CAST_BASE_AGE_PAGE_ID,
      label: 'Base',
      imageUrl: member.thumbnailUrl || member.imageUrl || null,
      states: allStates.filter((variant) => isBaseAgeTag(variant.ageTag)),
    },
  ];
  for (const ageId of order) {
    const ageStates = allStates.filter((variant) => String(variant.ageTag || '').trim() === ageId);
    if (isMainAgeId(ageId, order)) {
      pages[0].states = [...pages[0].states, ...ageStates];
      continue;
    }
    const child = childById.get(ageId);
    pages.push({
      id: ageId,
      label: child ? ageEntityLabel(child) : ageId.replace(/_/g, ' '),
      imageUrl: child?.thumbnailUrl || child?.imageUrl || null,
      states: ageStates,
    });
  }
  return pages;
}
