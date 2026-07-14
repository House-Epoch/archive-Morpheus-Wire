/**
 * Runtime degradation + protected class policy (Gate G runtime half).
 * Pure helpers used by the browser renderer (and tests without WebGL).
 */

import { loadExecutionProfile } from './resource-planner.mjs';

/** Semantic roles that degradation must never strip (profile protected classes). */
export const PROTECTED_ROLES = new Set([
  'shell', // keep building silhouette
  'door',
  'stair',
  'room', // anchors for labels / navigation
]);

export const PROTECTED_KIND = new Set(['person']);

/**
 * Whether a primitive/entity may be hidden by degradation.
 */
export function isProtectedEntity(meta = {}) {
  if (meta.kind && PROTECTED_KIND.has(meta.kind)) return true;
  if (meta.role && PROTECTED_ROLES.has(meta.role)) return true;
  if (meta.semanticId && /door|stair|actor\.person/i.test(meta.semanticId)) return true;
  // Labels / relationship endpoints are protected by class name
  if (meta.protectedClass && ['label', 'door', 'stair', 'relationship-endpoint', 'key-target'].includes(meta.protectedClass)) {
    return true;
  }
  return false;
}

/**
 * Ordered degradation steps from the execution profile.
 * Each step returns a filter predicate for which non-protected instances to keep.
 */
export function degradationSteps(profile = loadExecutionProfile()) {
  const order = profile.degradationOrder || [
    'instance-identical-meshes',
    'merge-static-by-cell-material',
    'quantize-compress',
    'lower-mesh-lod',
    'lower-texture-lod',
    'disable-optional-effects',
    'remove-optional-cosmetics',
    'fail',
  ];
  return order;
}

/**
 * Apply degradation level 0..N against a list of instance descriptors.
 * level 0 = full fidelity; higher = more aggressive.
 *
 * Cosmetic roles (window, furnishing, balcony, road detail) drop first.
 */
export function applyDegradationLevel(instances, level = 0) {
  if (level <= 0) {
    return instances.map((inst) => ({ ...inst, visible: inst.visible !== false }));
  }

  const cosmeticRoles = new Set(['window', 'furnishing', 'balcony', 'floor']);
  const secondaryRoles = new Set(['wall', 'hallway', 'road']);

  return instances.map((inst) => {
    if (isProtectedEntity(inst)) return { ...inst, visible: true };
    // Implicit district fabric is deliberately optional: it is retained in
    // the semantic solve but is the first geometry tier to leave a pressured
    // viewport, ahead of user-authored modules and functional infrastructure.
    if (level >= 1 && inst.lod === 'far') return { ...inst, visible: false };
    if (level >= 1 && cosmeticRoles.has(inst.role)) return { ...inst, visible: false };
    if (level >= 2 && secondaryRoles.has(inst.role)) return { ...inst, visible: false };
    if (level >= 3 && inst.role === 'module' && inst.code === 'pz') return { ...inst, visible: false };
    // level >= 4: only protected remain among optionals
    if (level >= 4 && !isProtectedEntity(inst)) return { ...inst, visible: false };
    return { ...inst, visible: inst.visible !== false };
  });
}

/**
 * Recommend degradation level from a resource plan-like estimate vs budgets.
 */
export function recommendDegradationLevel(estimates = {}, budgets = {}) {
  let level = 0;
  const tris = estimates.residentTriangles ?? 0;
  const draws = estimates.drawCallsPerFrame ?? 0;
  const gpu = estimates.managedGpuBytes ?? 0;
  if (budgets.residentTriangles && tris > budgets.residentTriangles * 0.85) level = Math.max(level, 1);
  if (budgets.drawCallsPerFrame && draws > budgets.drawCallsPerFrame * 0.85) level = Math.max(level, 2);
  if (budgets.managedGpuBytes && gpu > budgets.managedGpuBytes * 0.85) level = Math.max(level, 2);
  if (budgets.residentTriangles && tris > budgets.residentTriangles) level = Math.max(level, 3);
  if (budgets.drawCallsPerFrame && draws > budgets.drawCallsPerFrame) level = Math.max(level, 4);
  return level;
}
