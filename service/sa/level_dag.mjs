// LEVEL DAG - the one shared config (config/level_dag.json) read by the validator and the node forms.
// docs/samo/02 + 12 LEVEL DAG: 40 kinds, born_from = the board arrows (child -> parent), roots = time points.
import { readFileSync } from 'node:fs';

export const DAG = JSON.parse(readFileSync(new URL('../../config/level_dag.json', import.meta.url), 'utf8'));
export const KINDS = Object.freeze(Object.keys(DAG.kinds));
export const kindOf = kind => (Object.hasOwn(DAG.kinds, kind) ? DAG.kinds[kind] : null);
export const isKind = kind => kindOf(kind) !== null;
export const levelOf = kind => kindOf(kind)?.level ?? null;
export const allowedParents = kind => kindOf(kind)?.born_from ?? [];
export const isAllowedEdge = (childKind, parentKind) => allowedParents(childKind).includes(parentKind);
export const needsTimePoints = kind => !DAG.time_points_optional.includes(kind);
// L1 kinds hang directly on the time point roots: their born_from is empty by definition.
export const isRootKind = kind => isKind(kind) && allowedParents(kind).length === 0;

// kind from a node id by its id_prefix; the longest prefix wins (time_of_day_night -> time_of_day, not time).
// Time point ids (time_point_0001) are roots, never nodes, so they have no kind. nodeId() never builds an id that
// reads as another kind, so this lookup is unambiguous for every id code builds.
export const isTimePointId = id => String(id).startsWith('time_point_');
const PREFIXES = KINDS.map(k => [DAG.kinds[k].id_prefix + '_', k]).sort((a, b) => b[0].length - a[0].length);
export function kindFromId(id) {
  if (isTimePointId(id)) return null;
  const hit = PREFIXES.find(([p]) => String(id).startsWith(p));
  return hit ? hit[1] : null;
}
