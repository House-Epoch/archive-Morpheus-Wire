/**
 * Display-only ordering for the semantic label overlay.
 *
 * Scene IR and the semantic mesh registry retain every entity. This policy only
 * decides which camera-visible annotations earn scarce canvas space when a view
 * is crowded.
 */
export const DENSE_OVERLAY_MAX_LABELS = 14;

const ROLE_RANK = Object.freeze({
  room: 1,
  furnishing: 2,
  shell: 3,
  module: 3,
  'vehicle-shell': 3,
  hallway: 4,
  stair: 4,
  balcony: 4,
  path: 4,
  road: 4,
  'arrangement-item': 4,
  'assembly-root': 5,
  'arrangement-root': 5,
  door: 6,
  window: 6,
  'anchor-socket': 7,
  'vehicle-interior': 7,
  wall: 9,
  floor: 9,
});

const SUPPORTING_STRUCTURE_ROLES = new Set(['door', 'window', 'anchor-socket', 'vehicle-interior']);
const LOW_INFORMATION_STRUCTURE_ROLES = new Set(['wall', 'floor']);

function normalizedRole(candidate) {
  return String(candidate?.entry?.role ?? candidate?.role ?? '').toLowerCase();
}

/** Lower values are laid out first. Authored priority remains a tie-breaker. */
export function overlayCandidatePriority(candidate) {
  if (candidate?.kind === 'person' || candidate?.entry?.kind === 'person') return 0;
  const role = normalizedRole(candidate);
  const roleRank = ROLE_RANK[role] ?? 3;
  const authoredPriority = Number(candidate?.entry?.priority ?? candidate?.priority ?? 2);
  return roleRank * 100 + (Number.isFinite(authoredPriority) ? authoredPriority : 2);
}

function sortCandidates(candidates) {
  return candidates
    .map((candidate, inputIndex) => ({ candidate, inputIndex }))
    .sort((left, right) => {
      const priorityDelta = overlayCandidatePriority(left.candidate) - overlayCandidatePriority(right.candidate);
      if (priorityDelta) return priorityDelta;
      const idDelta = String(left.candidate?.id ?? '').localeCompare(String(right.candidate?.id ?? ''));
      return idDelta || left.inputIndex - right.inputIndex;
    })
    .map(({ candidate }) => candidate);
}

function semanticGroupKey(candidate) {
  return String(
    candidate?.entry?.semanticId ??
      candidate?.semanticId ??
      candidate?.id ??
      '',
  ).replace(/\.[0-9]+$/u, '');
}

function keepSemanticDiversity(candidates, maxPerSemantic = 2) {
  const selected = [];
  const counts = new Map();
  for (const candidate of candidates) {
    // Visible people remain individually useful even when several are extras.
    if (candidate?.kind === 'person' || candidate?.entry?.kind === 'person') {
      selected.push(candidate);
      continue;
    }
    const key = semanticGroupKey(candidate);
    const count = counts.get(key) ?? 0;
    if (count >= maxPerSemantic) continue;
    counts.set(key, count + 1);
    selected.push(candidate);
  }
  return selected;
}

/**
 * Keep sparse views complete. In dense views, preserve meaningful annotations,
 * admit at most two supporting openings, and show wall/floor fragments only
 * when fewer than three more-informative candidates exist.
 */
export function prioritizeOverlayCandidates(
  candidates = [],
  { dense = false, maxLabels = DENSE_OVERLAY_MAX_LABELS } = {},
) {
  const ranked = sortCandidates(candidates);
  if (!dense) return ranked;

  const budget = Math.max(1, Math.trunc(maxLabels) || DENSE_OVERLAY_MAX_LABELS);
  const primary = [];
  const supporting = [];
  const fragments = [];

  for (const candidate of ranked) {
    const role = normalizedRole(candidate);
    if (LOW_INFORMATION_STRUCTURE_ROLES.has(role)) fragments.push(candidate);
    else if (SUPPORTING_STRUCTURE_ROLES.has(role)) supporting.push(candidate);
    else primary.push(candidate);
  }

  const selected = keepSemanticDiversity(primary).slice(0, budget);
  const remainingAfterPrimary = budget - selected.length;
  if (remainingAfterPrimary > 0) selected.push(...supporting.slice(0, Math.min(2, remainingAfterPrimary)));

  // A structure-only view still gets a small, useful annotation sample.
  const minimumContext = Math.min(3, budget);
  if (selected.length < minimumContext) {
    selected.push(...fragments.slice(0, minimumContext - selected.length));
  }

  return selected;
}
