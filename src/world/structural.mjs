/**
 * Structural spatial relations L a + b (adj) and L a | b (sep).
 * Adjusts entity positions (and attached primitives/labels) after placement.
 */

export const SEP_MIN_CENTER_M = 6.0;
export const ADJ_GAP_M = 0.15; // shared-boundary gap (wall thickness)

function footprintHalf(entity) {
  const sx = entity.size?.[0] ?? (entity.kind === 'person' ? 0.6 : 1);
  const sz = entity.size?.[2] ?? (entity.kind === 'person' ? 0.4 : 1);
  return { hx: sx / 2, hz: sz / 2 };
}

/**
 * Move entity by delta and shift all related primitives + label records.
 */
export function translateEntity(entity, delta, primitives = []) {
  entity.position = [
    entity.position[0] + delta[0],
    entity.position[1] + delta[1],
    entity.position[2] + delta[2],
  ];
  for (const p of primitives) {
    if (p.entityId !== entity.id) continue;
    p.position = [p.position[0] + delta[0], p.position[1] + delta[1], p.position[2] + delta[2]];
  }
  if (entity.labelRecord?.position) {
    entity.labelRecord.position = [
      entity.labelRecord.position[0] + delta[0],
      entity.labelRecord.position[1] + delta[1],
      entity.labelRecord.position[2] + delta[2],
    ];
  }
}

/**
 * Apply adjoin: place target so its XZ bounding box shares a boundary with subject
 * (target is moved; subject stays — deterministic for author order).
 */
export function applyAdjoin(subject, target, primitives = []) {
  const a = footprintHalf(subject);
  const b = footprintHalf(target);
  const dx = target.position[0] - subject.position[0];
  const dz = target.position[2] - subject.position[2];
  const preferX = Math.abs(dx) >= Math.abs(dz);
  let desired;
  if (preferX) {
    const sign = dx === 0 ? 1 : Math.sign(dx);
    const x = subject.position[0] + sign * (a.hx + b.hx + ADJ_GAP_M);
    desired = [x, target.position[1], subject.position[2]];
  } else {
    const sign = dz === 0 ? 1 : Math.sign(dz);
    const z = subject.position[2] + sign * (a.hz + b.hz + ADJ_GAP_M);
    desired = [subject.position[0], target.position[1], z];
  }
  const delta = [
    desired[0] - target.position[0],
    desired[1] - target.position[1],
    desired[2] - target.position[2],
  ];
  translateEntity(target, delta, primitives);
  return { mode: 'adj', moved: target.id, delta };
}

/**
 * Apply separation: ensure center distance ≥ SEP_MIN_CENTER_M.
 * Moves both entities symmetrically along the XZ separation vector.
 */
export function applySeparate(subject, target, primitives = [], minDist = SEP_MIN_CENTER_M) {
  let dx = target.position[0] - subject.position[0];
  let dz = target.position[2] - subject.position[2];
  let dist = Math.hypot(dx, dz);
  if (dist >= minDist) return { mode: 'sep', moved: null, dist };
  if (dist < 1e-6) {
    dx = 1;
    dz = 0;
    dist = 1;
  }
  const need = (minDist - dist) / 2;
  const ux = dx / dist;
  const uz = dz / dist;
  translateEntity(subject, [-ux * need, 0, -uz * need], primitives);
  translateEntity(target, [ux * need, 0, uz * need], primitives);
  return { mode: 'sep', moved: [subject.id, target.id], dist: minDist };
}

/**
 * Apply all structural relations in order.
 * @param {Array<{code?:string,semanticId?:string,source:string,target:string}>} relations
 * @param {Map<string,object>} entities
 * @param {Array} primitives
 */
export function applyStructuralRelations(relations, entities, primitives = []) {
  const applied = [];
  for (const rel of relations) {
    const code = rel.code || (rel.semanticId?.includes('adjoined') ? 'adj' : rel.semanticId?.includes('separated') ? 'sep' : null);
    if (code !== 'adj' && code !== 'sep') continue;
    const subject = entities.get(rel.source);
    const target = entities.get(rel.target);
    if (!subject || !target || subject.deleted || target.deleted) continue;
    if (code === 'adj') applied.push(applyAdjoin(subject, target, primitives));
    else applied.push(applySeparate(subject, target, primitives));
  }
  return applied;
}
