// Branch selection for the apply-one-reference-to-many-states flow.
//
// Split out of ApplyReferenceToStatesModal so the rule that decides WHICH
// states an upload may occupy is importable (and testable) without pulling in
// the component — the branch rule is the part of this feature that is easy to
// get wrong and invisible when wrong.

import type { CastStateVariant } from '../types';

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
