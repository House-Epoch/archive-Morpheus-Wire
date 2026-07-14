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

function isPersonCandidate(candidate) {
  return candidate?.kind === 'person' || candidate?.entry?.kind === 'person';
}

function repeatedLabelBase(label) {
  const value = String(label ?? '').trim();
  if (!value) return 'Item';
  // Counted placements are emitted as labels such as `Pine 1`, `Pine 2`.
  // Only remove a terminal instance suffix; meaningful authored numerals in
  // the middle of a name (for example `Floor 2 Slab`) remain untouched.
  return value.replace(/\s+(?:#\s*)?\d+$/u, '').trim() || value;
}

function sharedGroupLabel(labels, candidate) {
  const unique = [...new Set(labels.filter(Boolean))];
  if (unique.length <= 1) return unique[0] || repeatedLabelBase(candidate?.label ?? candidate?.id);

  const tokenLists = unique.map((label) => label.split(/\s+/u));
  const shared = [];
  const shortest = Math.min(...tokenLists.map((tokens) => tokens.length));
  for (let index = 0; index < shortest; index += 1) {
    const token = tokenLists[0][index];
    if (!tokenLists.every((tokens) => tokens[index].toLocaleLowerCase() === token.toLocaleLowerCase())) break;
    shared.push(token);
  }
  if (shared.length) return shared.join(' ');

  // When authored instance names have no useful common prefix, the registry
  // semantic remains the honest shared descriptor.
  const semantic = String(candidate?.entry?.semanticId ?? candidate?.semanticId ?? '').split('.').at(-1);
  if (semantic) {
    return semantic
      .replace(/[_-]+/gu, ' ')
      .replace(/\b\w/gu, (letter) => letter.toLocaleUpperCase());
  }
  return repeatedLabelBase(candidate?.label ?? candidate?.id);
}

/**
 * Collapse repeated, camera-visible semantic instances into one legend item.
 *
 * The returned candidate retains every projected anchor in `markerPoints`, so
 * the renderer can paint the same legend number on each owned mesh. People are
 * deliberately emitted as singleton groups: their names remain individually
 * useful even when they share the same actor semantic ID.
 */
export function groupOverlayCandidates(candidates = []) {
  const groups = [];
  const groupBySemantic = new Map();

  for (const candidate of candidates) {
    if (isPersonCandidate(candidate)) {
      groups.push({
        ...candidate,
        groupCount: 1,
        memberIds: [candidate.id],
        markerPoints: candidate.proj ? [{ id: candidate.id, proj: candidate.proj }] : [],
      });
      continue;
    }

    const key = semanticGroupKey(candidate);
    let group = groupBySemantic.get(key);
    if (!group) {
      group = {
        first: candidate,
        members: [],
        labels: [],
      };
      groupBySemantic.set(key, group);
      groups.push(group);
    }
    group.members.push(candidate);
    group.labels.push(repeatedLabelBase(candidate.label ?? candidate.entry?.label ?? candidate.id));
  }

  return groups.map((group) => {
    // Person candidates and any future pre-expanded singleton groups already
    // have their complete presentation shape.
    if (!group.first) return group;

    const { first, members, labels } = group;
    const groupCount = members.length;
    const baseLabel = sharedGroupLabel(labels, first);
    return {
      ...first,
      label: groupCount > 1 ? `${baseLabel} ×${groupCount}` : first.label,
      groupCount,
      memberIds: members.map(({ id }) => id),
      markerPoints: members
        .filter(({ proj }) => !!proj)
        .map(({ id, proj }) => ({ id, proj })),
    };
  });
}

function keepSemanticDiversity(candidates, maxPerSemantic = 2) {
  const selected = [];
  const counts = new Map();
  for (const candidate of candidates) {
    // Visible people remain individually useful even when several are extras.
    if (isPersonCandidate(candidate)) {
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
