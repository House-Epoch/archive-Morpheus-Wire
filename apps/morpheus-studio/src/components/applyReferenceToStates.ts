// Branch selection for the apply-one-reference-to-many-states flow.
//
// Split out of ApplyReferenceToStatesModal so the rule that decides WHICH
// states an upload may occupy is importable (and testable) without pulling in
// the component — the branch rule is the part of this feature that is easy to
// get wrong and invisible when wrong.

import { CAST_BASE_AGE_PAGE_ID, isBaseAgeTag } from './castAgePages';
import type { CastStateVariant, Entity } from '../types';

export interface StateApplyCandidate {
  /** Composite tag the upload endpoint addresses ("age_id:state_id"). */
  tag: string;
  label: string;
  /** Age branch this state belongs to; '' for age-less/legacy flat states. */
  ageTag: string;
  /** True when the state already shows an image that applying would replace. */
  hasImage: boolean;
}

/** Human label for a state variant, falling back through the tag shapes. */
export function variantLabel(variant: CastStateVariant): string {
  const raw = String(variant.stateTag || variant.tag || '').trim();
  const readable = raw.replace(/^.*:/, '').replace(/_/g, ' ').trim();
  return readable || raw || 'state';
}

function pageBranch(ageTag: string | undefined | null): string {
  const tag = String(ageTag || '').trim();
  return isBaseAgeTag(tag) ? '' : tag;
}

/**
 * Tag the upload endpoint understands: ``age_id:state_id`` when the card has
 * a first-class age, otherwise the bare state id. The new cast card stores
 * those as two fields; sending only the state id makes the resolver return
 * "state not found" for every age-page plate.
 */
export function applyStateTag(tag: string, ageTag?: string | null): string {
  const raw = String(tag || '').trim();
  if (!raw) return raw;
  if (raw.includes(':')) return raw;
  const age = pageBranch(ageTag);
  return age ? `${age}:${raw}` : raw;
}

/**
 * States this drop may also occupy.
 *
 * Matches the cast card pages: a drop on one state offers siblings on that
 * page; a drop on an age portrait offers that age's states; a drop on the
 * identity base offers every state the card can show so Select all actually
 * fills the rail the operator is looking at.
 */
export function branchApplyCandidates(
  variants: CastStateVariant[] | undefined,
  primaryTag: string | null,
  pageId?: string | null,
): StateApplyCandidate[] {
  const all = variants || [];
  const primary = primaryTag ? all.find((item) => item.tag === primaryTag) : undefined;

  let scope: 'all' | 'branch' = 'all';
  let branch = '';
  if (primary) {
    scope = 'branch';
    branch = pageBranch(primary.ageTag);
  } else if (pageId && pageId !== CAST_BASE_AGE_PAGE_ID && !isBaseAgeTag(pageId)) {
    scope = 'branch';
    branch = pageId;
  }

  return all
    .filter((variant) => variant.tag && variant.tag !== primaryTag)
    .filter((variant) => {
      if (scope === 'all') return true;
      return pageBranch(variant.ageTag) === branch;
    })
    .map((variant) => ({
      tag: applyStateTag(variant.tag, variant.ageTag),
      label: variantLabel(variant),
      ageTag: pageBranch(variant.ageTag),
      hasImage: Boolean(variant.imageUrl) || variant.status === 'ready',
    }));
}

/** One age plate this photograph can become the base of. */
export interface AgeBaseCandidate {
  /** Entity id to upload as a base portrait (`cast_…` or `age_…`). */
  id: string;
  label: string;
  hasImage: boolean;
}

function ageEntityLabel(entity: Entity): string {
  const band = entity.metadata?.band;
  const label = entity.metadata?.label;
  const named = [band, label].find((value) => typeof value === 'string' && String(value).trim());
  if (named) {
    return String(named).replace(/_/g, ' ').trim();
  }
  const tail = entity.name.split('·').pop()?.trim();
  return (tail || entity.id).replace(/_/g, ' ');
}

/**
 * Age-base plates this upload may also occupy, excluding the card already
 * targeted. Identity first, then each first-class age of this person.
 *
 * A photograph of one age is not a default for another — these start
 * unchecked. The operator opts in.
 */
export function ageBaseCandidates(
  member: Entity,
  ageEntities: Entity[] | undefined,
  primaryEntityId: string,
): AgeBaseCandidate[] {
  const children = (ageEntities || []).filter((entity) => {
    const parent =
      entity.parentId ||
      (typeof entity.metadata?.parent_cast_id === 'string' ? entity.metadata.parent_cast_id : '');
    return parent === member.id;
  });
  const options: AgeBaseCandidate[] = [
    {
      id: member.id,
      label: 'Identity (base)',
      hasImage: Boolean(member.imageUrl || member.thumbnailUrl),
    },
    ...children.map((age) => ({
      id: age.id,
      label: ageEntityLabel(age),
      hasImage: Boolean(age.imageUrl || age.thumbnailUrl),
    })),
  ];
  return options.filter((option) => option.id !== primaryEntityId);
}
