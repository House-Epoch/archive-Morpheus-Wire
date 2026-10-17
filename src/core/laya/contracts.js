// Candidate operations never write canonical Story Atom records by themselves.
export const LEVELS = Object.freeze([2, 3, 4, 5, 6]);
export const CANDIDATE_TYPES = Object.freeze(['observe', 'link', 'alias', 'merge_candidate', 'state_occurrence', 'needs_review']);

export function validateObservation(value, point) {
  if (!value || typeof value !== 'object' || !LEVELS.includes(value.level) ||
      typeof value.kind !== 'string' || !value.kind ||
      typeof value.label !== 'string' || !value.label ||
      value.point_id !== point.id ||
      !Number.isSafeInteger(value.token_start) || !Number.isSafeInteger(value.token_end) ||
      value.token_start < point.token_start || value.token_end > point.token_end ||
      value.token_start >= value.token_end) throw Error('invalid_observation');
  return Object.freeze({ ...value, source_id: point.source_id, source_revision: point.source_revision });
}

export function validateCandidate(value) {
  if (!value || !CANDIDATE_TYPES.includes(value.op) || !Array.isArray(value.evidence) ||
      !value.evidence.length || value.evidence.some(x => typeof x !== 'string' || !x)) throw Error('invalid_candidate');
  return Object.freeze({ ...value });
}
