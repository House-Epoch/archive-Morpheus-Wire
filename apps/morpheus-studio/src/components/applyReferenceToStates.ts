// Branch selection for the apply-one-reference-to-many-states flow.
//
// Split out of ApplyReferenceToStatesModal so the rule that decides WHICH
// states an upload may occupy is importable (and testable) without pulling in
// the component — the branch rule is the part of this feature that is easy to
// get wrong and invisible when wrong.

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

/**
 * Sibling states of `primaryTag`'s age branch, as apply candidates.
 *
 * Scope is ONE age branch. A cast's age branches are different physiologies of
 * the same person, so a photograph of them at 40 is not a reference for their
 * teenage plate; offering to apply across branches would quietly undo the
 * distinction the age nodes exist to make.
 */
export function branchApplyCandidates(
  variants: CastStateVariant[] | undefined,
  primaryTag: string | null,
): StateApplyCandidate[] {
  const all = variants || [];
  const primary = primaryTag ? all.find((item) => item.tag === primaryTag) : undefined;
  // A base-portrait drop has no state of its own to take a branch from, so it
  // offers the default branch — the one whose plates a base upload would
  // otherwise be the only source for. When a primary IS found its branch is
  // the answer even if that branch is '': falling through to the first
  // variant there would offer a graph mixing flat and age-tagged states a
  // branch the dropped state does not belong to.
  const branch = String((primary ? primary.ageTag : all[0]?.ageTag) ?? '').trim();

  return all
    .filter((variant) => String(variant.ageTag || '').trim() === branch)
    .filter((variant) => variant.tag && variant.tag !== primaryTag)
    .map((variant) => ({
      tag: variant.tag,
      label: variantLabel(variant),
      ageTag: branch,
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
