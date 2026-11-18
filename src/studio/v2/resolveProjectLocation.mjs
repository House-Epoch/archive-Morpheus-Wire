export const PROJECT_DESTINATIONS = Object.freeze([
  'overview',
  'story',
  'graph',
  'scenes',
  'references',
  'production',
  'delivery',
]);

export const ALL_ROUTE_DESTINATIONS = Object.freeze([
  ...PROJECT_DESTINATIONS,
  'activity',
]);

export const PROJECT_LENSES = Object.freeze([
  'focused',
  'detailed',
  'narrative',
  'list',
  'timeline',
]);

const PROJECT_PREFIX_RE = /^project_[a-z0-9][a-z0-9_-]{0,159}$/i;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const ALIASED_ID_RE = /^(?:proj|receipt|deliv)_[a-z0-9][a-z0-9_-]{1,120}$/i;
const SAFE_QUERY_ID_RE = /^[a-z0-9][a-z0-9_.:-]{0,159}$/i;
const RANGE_RE = /^(\d+)\s*[-:,]\s*(\d+)$/;

function safeDecode(raw) {
  try {
    return decodeURIComponent(raw);
  } catch {
    return null;
  }
}

function cleanQueryId(value) {
  if (typeof value !== 'string') return null;
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > 160) return null;
  return SAFE_QUERY_ID_RE.test(trimmed) ? trimmed : null;
}

function parseRange(raw) {
  if (typeof raw !== 'string') return null;
  const m = RANGE_RE.exec(raw.trim());
  if (!m) return null;
  const lo = Number(m[1]);
  const hi = Number(m[2]);
  if (!Number.isSafeInteger(lo) || !Number.isSafeInteger(hi) || lo < 0 || hi < 0) return null;
  return lo <= hi ? [lo, hi] : [hi, lo];
}

/**
 * Normalizes legacy `project_...`, UUID, and aliased receipt links into a canonical project ID,
 * or returns null when the segment is malformed/unsafe.
 * @param {string} rawSegment
 * @param {Record<string, string>} [aliasMap]
 * @returns {{ projectId: string, adaptedFrom: 'canonical' | 'uuid' | 'alias' } | null}
 */
export function adaptLegacyProjectId(rawSegment, aliasMap = undefined) {
  if (typeof rawSegment !== 'string') return null;
  const decoded = safeDecode(rawSegment.trim());
  if (!decoded || decoded.includes('..') || decoded.includes('/') || decoded.includes('\\')) {
    return null;
  }
  if (aliasMap && Object.prototype.hasOwnProperty.call(aliasMap, decoded)) {
    const mapped = aliasMap[decoded];
    if (typeof mapped === 'string' && PROJECT_PREFIX_RE.test(mapped)) {
      return { projectId: mapped, adaptedFrom: 'alias' };
    }
  }
  if (PROJECT_PREFIX_RE.test(decoded)) {
    return { projectId: decoded, adaptedFrom: 'canonical' };
  }
  if (UUID_RE.test(decoded)) {
    return { projectId: decoded.toLowerCase(), adaptedFrom: 'uuid' };
  }
  if (ALIASED_ID_RE.test(decoded)) {
    return { projectId: decoded, adaptedFrom: 'alias' };
  }
  return null;
}

/**
 * Normalizes a destination string; falls back to `'overview'` when omitted.
 * Returns null when an explicit unknown destination was provided.
 */
export function parseDestination(rawDestination) {
  if (!rawDestination) return 'overview';
  const normalized = String(rawDestination).trim().toLowerCase();
  if (ALL_ROUTE_DESTINATIONS.includes(normalized)) return normalized;
  // Backwards-compatible mapping for older panel names in deep links
  if (normalized === 'previs') return 'scenes';
  if (normalized === 'look') return 'references';
  if (normalized === 'output' || normalized === 'video' || normalized === 'comic') return 'production';
  return null;
}

/**
 * Normalizes a lens string into one of the 5 non-mutating lenses.
 */
export function parseLens(rawLens) {
  if (!rawLens) return null;
  const normalized = String(rawLens).trim().toLowerCase();
  if (normalized === 'focus') return 'focused';
  return PROJECT_LENSES.includes(normalized) ? normalized : null;
}

/**
 * Serializes a validated `ProjectLocation` back to a hash route preserving all selected IDs.
 */
export function serializeProjectLocation(location) {
  const projectId = encodeURIComponent(location.projectId);
  const destination = parseDestination(location.destination) ?? 'overview';
  const params = new URLSearchParams();
  if (location.outputWorkspaceId) params.set('output', location.outputWorkspaceId);
  if (location.storySceneId) params.set('scene', location.storySceneId);
  if (location.shotId) params.set('shot', location.shotId);
  if (location.entityId) params.set('entity', location.entityId);
  if (location.assetId) params.set('asset', location.assetId);
  if (location.runId) params.set('run', location.runId);
  if (location.lens) params.set('lens', location.lens);
  if (Array.isArray(location.range) && location.range.length === 2) {
    params.set('range', `${location.range[0]}-${location.range[1]}`);
  }
  if (location.conversationId) params.set('conversation', location.conversationId);
  const qs = params.toString();
  return `#/studio/${projectId}/${destination}${qs ? '?' + qs : ''}`;
}

/**
 * Deterministic deep-link resolver replacing the legacy in-memory `pickProject()` shelf redirect (`N06`).
 * Returns `{ kind: 'non_studio' | 'shelf' | 'project' | 'error', ... }`.
 */
export function resolveProjectLocation(hash, options = {}) {
  const raw = typeof hash === 'string' ? hash : '';
  const cleaned = raw.replace(/^#\/?/, '');
  const qIdx = cleaned.indexOf('?');
  const pathPart = qIdx >= 0 ? cleaned.slice(0, qIdx) : cleaned;
  const queryPart = qIdx >= 0 ? cleaned.slice(qIdx + 1) : '';
  const segments = pathPart.split('/').filter(Boolean);

  if (segments[0] !== 'studio') {
    return {
      ok: true,
      kind: 'non_studio',
      hash: raw,
      location: null,
    };
  }

  if (segments.length === 1) {
    return {
      ok: true,
      kind: 'shelf',
      hash: '#/studio' + (queryPart ? '?' + queryPart : ''),
      location: null,
    };
  }

  const adapted = adaptLegacyProjectId(segments[1], options.aliasMap);
  if (!adapted) {
    return {
      ok: false,
      kind: 'error',
      reason: 'invalid_target',
      projectId: null,
      message: 'That project link is invalid or malformed.',
      recoveryHash: '#/studio',
      location: null,
    };
  }

  const projectId = adapted.projectId;
  const auth = options.accessState?.[projectId] ?? options.projectAccess ?? null;
  if (auth && auth !== 'authorized') {
    const reason = auth === 'deleted' || auth === 'unauthorized' || auth === 'unavailable' ? auth : 'unavailable';
    const messages = {
      unauthorized: 'You do not have access to this project.',
      deleted: 'This project has been deleted.',
      unavailable: 'This project is currently unavailable.',
    };
    return {
      ok: false,
      kind: 'error',
      reason,
      projectId,
      message: messages[reason],
      recoveryHash: '#/studio',
      location: null,
    };
  }

  const rawDestination = segments[2] ?? '';
  const destination = parseDestination(rawDestination);
  if (!destination) {
    return {
      ok: false,
      kind: 'error',
      reason: 'stale_target',
      projectId,
      message: `Unknown studio destination "${rawDestination}".`,
      recoveryHash: `#/studio/${encodeURIComponent(projectId)}/overview`,
      location: null,
    };
  }

  const query = new URLSearchParams(queryPart);
  const location = {
    contract: 'studio.project_location/1',
    projectId,
    destination,
    outputWorkspaceId: cleanQueryId(query.get('output')),
    storySceneId: cleanQueryId(query.get('scene')),
    shotId: cleanQueryId(query.get('shot')),
    entityId: cleanQueryId(query.get('entity')),
    assetId: cleanQueryId(query.get('asset')),
    runId: cleanQueryId(query.get('run')),
    lens: parseLens(query.get('lens')),
    range: parseRange(query.get('range')),
    conversationId: cleanQueryId(query.get('conversation')),
  };

  // Preserve delivery receipt aliases cleanly if present on delivery destination
  const deliveryReceipt = cleanQueryId(query.get('delivery'));
  if (deliveryReceipt && !location.assetId) {
    location.assetId = deliveryReceipt;
  }

  return {
    ok: true,
    kind: 'project',
    adaptedFrom: adapted.adaptedFrom,
    location,
    canonicalHash: serializeProjectLocation(location),
  };
}

/**
 * Authenticated async resolver that verifies project membership/availability via a public query callback
 * without mutating state or triggering any production side effect.
 */
export async function resolveProjectLocationAsync(hash, checkAccess, options = {}) {
  const initial = resolveProjectLocation(hash, options);
  if (!initial.ok || initial.kind !== 'project') return initial;
  if (typeof checkAccess !== 'function') return initial;

  try {
    const access = await checkAccess(initial.location.projectId, initial.location);
    if (!access || access.authorized === false || access.status === 'unauthorized' || access.status === 'deleted' || access.status === 'unavailable') {
      const reason = access?.status === 'deleted' ? 'deleted' : access?.status === 'unauthorized' ? 'unauthorized' : 'unavailable';
      return {
        ok: false,
        kind: 'error',
        reason,
        projectId: initial.location.projectId,
        message: access?.message || (reason === 'deleted' ? 'This project has been deleted.' : reason === 'unauthorized' ? 'You do not have access to this project.' : 'This project is currently unavailable.'),
        recoveryHash: '#/studio',
        location: null,
      };
    }
    const resolvedProjectId = typeof access.canonicalProjectId === 'string' && PROJECT_PREFIX_RE.test(access.canonicalProjectId)
      ? access.canonicalProjectId
      : initial.location.projectId;
    const location = { ...initial.location, projectId: resolvedProjectId };
    return {
      ...initial,
      location,
      canonicalHash: serializeProjectLocation(location),
    };
  } catch {
    return {
      ok: false,
      kind: 'error',
      reason: 'unavailable',
      projectId: initial.location.projectId,
      message: 'Could not verify project access right now. Try again.',
      recoveryHash: '#/studio',
      location: null,
    };
  }
}

/**
 * Preserves a deep-link Studio hash across sign-in and reload without bouncing to `#/studio`.
 */
export function preserveReturnHash(hash) {
  const res = resolveProjectLocation(hash);
  if (res.ok && res.kind === 'project') {
    return res.canonicalHash;
  }
  if (res.ok && res.kind === 'shelf') {
    return res.hash;
  }
  return hash || '#/studio';
}
