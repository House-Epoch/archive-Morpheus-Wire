import { parseCalloutCode } from '../core/schema.js';

/**
 * Camera-aware semantic callout & legend policy.
 *
 * Every entity in the world receives a deterministic static code (`A001`..`Z999`).
 * On camera, each visible entity displays its own `[A001]` pill at its exposed
 * surface point of contact, while the top-right legend collapses identical
 * `(label + descriptor)` items onto a single compact line (`A005–A008  Pine tree`).
 */
export const DENSE_OVERLAY_MAX_LABELS = 18;

export interface OverlayMarkerPoint {
  id: string;
  code?: string;
  proj: { x: number; y: number };
}

export interface OverlayCandidate {
  id: string;
  code?: string;
  kind?: 'person' | 'vehicle' | 'object' | 'building' | 'brush';
  label: string;
  descriptor?: string;
  semanticId?: string;
  role?: string;
  priority?: number;
  x?: number;
  y?: number;
  depth?: number;
  proj?: { x: number; y: number };
  entry?: {
    kind?: string;
    role?: string;
    priority?: number;
    semanticId?: string;
    label?: string;
    text?: string;
    descriptor?: string;
  };
  groupCount?: number;
  memberIds?: string[];
  memberCodes?: string[];
  markerPoints?: OverlayMarkerPoint[];
}

export interface LegendEntryInput {
  code: string;
  id: string;
  kind: 'person' | 'vehicle' | 'object' | 'building' | 'brush';
  label: string;
  descriptor?: string;
  semanticId?: string;
  framesVisible?: number;
}

export interface CollapsedLegendRow {
  codeSpan: string;
  codes: string[];
  ids: string[];
  kind: 'person' | 'vehicle' | 'object' | 'building' | 'brush';
  label: string;
  descriptor?: string;
  displayText: string;
}

const ROLE_RANK: Record<string, number> = {
  room: 1,
  furnishing: 2,
  brush: 2,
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
};

const SUPPORTING_STRUCTURE_ROLES = new Set(['door', 'window', 'anchor-socket', 'vehicle-interior']);
const LOW_INFORMATION_STRUCTURE_ROLES = new Set(['wall', 'floor']);

function normalizedRole(candidate: OverlayCandidate): string {
  return String(candidate?.entry?.role ?? candidate?.role ?? '').toLowerCase();
}

function isPersonCandidate(candidate: OverlayCandidate): boolean {
  return candidate?.kind === 'person' || candidate?.entry?.kind === 'person';
}

/** Lower values are laid out first. Authored priority remains a tie-breaker. */
export function overlayCandidatePriority(candidate: OverlayCandidate): number {
  if (isPersonCandidate(candidate)) return 0;
  if (candidate?.kind === 'vehicle') return 50;
  const role = normalizedRole(candidate);
  const roleRank = ROLE_RANK[role] ?? 3;
  const authoredPriority = Number(candidate?.entry?.priority ?? candidate?.priority ?? 2);
  return roleRank * 100 + (Number.isFinite(authoredPriority) ? authoredPriority : 2);
}

function sortCandidates<T extends OverlayCandidate>(candidates: T[]): T[] {
  return candidates
    .map((candidate, inputIndex) => ({ candidate, inputIndex }))
    .sort((left, right) => {
      const priorityDelta = overlayCandidatePriority(left.candidate) - overlayCandidatePriority(right.candidate);
      if (priorityDelta) return priorityDelta;
      const codeLeft = left.candidate.code ?? '';
      const codeRight = right.candidate.code ?? '';
      if (codeLeft && codeRight && codeLeft !== codeRight) {
        return parseCalloutCode(codeLeft) - parseCalloutCode(codeRight);
      }
      const idDelta = String(left.candidate?.id ?? '').localeCompare(String(right.candidate?.id ?? ''));
      return idDelta || left.inputIndex - right.inputIndex;
    })
    .map(({ candidate }) => candidate);
}

export function repeatedLabelBase(label?: string): string {
  const value = String(label ?? '').trim();
  if (!value) return 'Item';
  return value.replace(/\s+(?:#\s*)?\d+$/u, '').trim() || value;
}

function descriptorGroupKey(label: string, descriptor?: string, semanticId?: string): string {
  const baseLabel = repeatedLabelBase(label).toLowerCase();
  const desc = String(descriptor ?? '').trim().toLowerCase();
  const sem = String(semanticId ?? '').replace(/\.[0-9]+$/u, '').toLowerCase();
  return `${sem}|${baseLabel}|${desc}`;
}

/**
 * Formats one or more `A001`..`Z999` codes into a compact span for the top-right legend:
 * - `['A002']` -> `'A002'`
 * - `['A005', 'A006', 'A007']` -> `'A005–A007'`
 * - `['A005', 'A008']` -> `'A005, A008'`
 * - `['A005', 'A007', 'A010']` -> `'A005–A010 (3)'`
 */
export function formatCodeSpan(codes: string[]): string {
  const unique = [...new Set(codes.filter(Boolean))].sort(
    (a, b) => parseCalloutCode(a) - parseCalloutCode(b) || a.localeCompare(b),
  );
  if (unique.length === 0) return 'A001';
  if (unique.length === 1) return unique[0];
  if (unique.length === 2) {
    const idx0 = parseCalloutCode(unique[0]);
    const idx1 = parseCalloutCode(unique[1]);
    return idx0 >= 0 && idx1 === idx0 + 1 ? `${unique[0]}–${unique[1]}` : `${unique[0]}, ${unique[1]}`;
  }
  const indices = unique.map(parseCalloutCode);
  const contiguous = indices.every((idx, i) => idx >= 0 && (i === 0 || idx === indices[i - 1] + 1));
  if (contiguous) {
    return `${unique[0]}–${unique[unique.length - 1]}`;
  }
  return `${unique[0]}–${unique[unique.length - 1]} (${unique.length})`;
}

/**
 * Collapses legend entries that share an identical base label + descriptor onto a single line,
 * while keeping characters (`person`) on their own individual line.
 */
export function collapseLegendRows(entries: LegendEntryInput[]): CollapsedLegendRow[] {
  const rows: CollapsedLegendRow[] = [];
  const byKey = new Map<string, { entries: LegendEntryInput[]; baseLabel: string }>();

  const sorted = [...entries].sort(
    (a, b) => parseCalloutCode(a.code) - parseCalloutCode(b.code) || a.code.localeCompare(b.code),
  );

  for (const entry of sorted) {
    const cleanDesc = entry.descriptor?.trim() || undefined;
    if (entry.kind === 'person') {
      const displayText = cleanDesc ? `${entry.label} — ${cleanDesc}` : entry.label;
      rows.push({
        codeSpan: entry.code,
        codes: [entry.code],
        ids: [entry.id],
        kind: entry.kind,
        label: entry.label,
        descriptor: cleanDesc,
        displayText,
      });
      continue;
    }

    const baseLabel = repeatedLabelBase(entry.label);
    const key = descriptorGroupKey(baseLabel, cleanDesc, entry.semanticId);
    let bucket = byKey.get(key);
    if (!bucket) {
      bucket = { entries: [], baseLabel };
      byKey.set(key, bucket);
    }
    bucket.entries.push(entry);
  }

  for (const { entries: group, baseLabel } of byKey.values()) {
    const first = group[0];
    const codes = group.map((e) => e.code);
    const ids = group.map((e) => e.id);
    const label = group.length > 1 ? baseLabel : first.label;
    const cleanDesc = first.descriptor?.trim() || undefined;
    const displayText = cleanDesc ? `${label} — ${cleanDesc}` : label;
    rows.push({
      codeSpan: formatCodeSpan(codes),
      codes,
      ids,
      kind: first.kind,
      label,
      descriptor: cleanDesc,
      displayText,
    });
  }

  return rows.sort(
    (a, b) => parseCalloutCode(a.codes[0]) - parseCalloutCode(b.codes[0]) || a.codeSpan.localeCompare(b.codeSpan),
  );
}

/**
 * Groups repeated camera-visible semantic instances for legend deduplication while
 * preserving each member's unique `code` (`A001`..`Z999`) in `markerPoints` so every
 * visible surface gets its own individual callout pill.
 */
export function groupOverlayCandidates<T extends OverlayCandidate>(candidates: T[] = []): OverlayCandidate[] {
  const groups: Array<
    | OverlayCandidate
    | {
        first: T;
        members: T[];
        labels: string[];
      }
  > = [];
  const groupByKey = new Map<
    string,
    {
      first: T;
      members: T[];
      labels: string[];
    }
  >();

  for (const candidate of candidates) {
    if (isPersonCandidate(candidate)) {
      groups.push({
        ...candidate,
        groupCount: 1,
        memberIds: [candidate.id],
        memberCodes: candidate.code ? [candidate.code] : [],
        markerPoints: candidate.proj
          ? [{ id: candidate.id, code: candidate.code, proj: candidate.proj }]
          : [],
      });
      continue;
    }

    const baseLabel = repeatedLabelBase(candidate.label ?? candidate.entry?.label ?? candidate.id);
    const desc = candidate.descriptor ?? candidate.entry?.descriptor;
    const key = descriptorGroupKey(baseLabel, desc, candidate.semanticId ?? candidate.entry?.semanticId);
    let group = groupByKey.get(key);
    if (!group) {
      group = {
        first: candidate,
        members: [],
        labels: [],
      };
      groupByKey.set(key, group);
      groups.push(group);
    }
    group.members.push(candidate);
    group.labels.push(baseLabel);
  }

  return groups.map((group) => {
    if (!('first' in group)) return group;
    const { first, members, labels } = group;
    const groupCount = members.length;
    const baseLabel = labels[0] || repeatedLabelBase(first.label ?? first.id);
    return {
      ...first,
      label: groupCount > 1 ? baseLabel : first.label,
      groupCount,
      memberIds: members.map(({ id }) => id),
      memberCodes: members.map(({ code }) => code).filter((c): c is string => Boolean(c)),
      markerPoints: members
        .filter((m): m is T & { proj: { x: number; y: number } } => Boolean(m.proj))
        .map(({ id, code, proj }) => ({ id, code, proj })),
    };
  });
}

function keepSemanticDiversity<T extends OverlayCandidate>(candidates: T[], maxPerSemantic = 4): T[] {
  const selected: T[] = [];
  const counts = new Map<string, number>();
  for (const candidate of candidates) {
    if (isPersonCandidate(candidate) || candidate.kind === 'vehicle') {
      selected.push(candidate);
      continue;
    }
    const key = descriptorGroupKey(
      candidate.label ?? candidate.id,
      candidate.descriptor,
      candidate.semanticId ?? candidate.entry?.semanticId,
    );
    const count = counts.get(key) ?? 0;
    if (count >= maxPerSemantic) continue;
    counts.set(key, count + 1);
    selected.push(candidate);
  }
  return selected;
}

/**
 * Prioritizes visible candidates when a camera view is dense, keeping all characters
 * and vehicles while capping duplicate background props so surface pills stay legible.
 */
export function prioritizeOverlayCandidates<T extends OverlayCandidate>(
  candidates: T[] = [],
  { dense = false, maxLabels = DENSE_OVERLAY_MAX_LABELS }: { dense?: boolean; maxLabels?: number } = {},
): T[] {
  const ranked = sortCandidates(candidates);
  if (!dense) return ranked;

  const budget = Math.max(1, Math.trunc(maxLabels) || DENSE_OVERLAY_MAX_LABELS);
  const primary: T[] = [];
  const supporting: T[] = [];
  const fragments: T[] = [];

  for (const candidate of ranked) {
    const role = normalizedRole(candidate);
    if (LOW_INFORMATION_STRUCTURE_ROLES.has(role)) fragments.push(candidate);
    else if (SUPPORTING_STRUCTURE_ROLES.has(role)) supporting.push(candidate);
    else primary.push(candidate);
  }

  const selected = keepSemanticDiversity(primary).slice(0, budget);
  const remainingAfterPrimary = budget - selected.length;
  if (remainingAfterPrimary > 0) {
    selected.push(...supporting.slice(0, Math.min(2, remainingAfterPrimary)));
  }

  const minimumContext = Math.min(3, budget);
  if (selected.length < minimumContext) {
    selected.push(...fragments.slice(0, minimumContext - selected.length));
  }

  return selected;
}
