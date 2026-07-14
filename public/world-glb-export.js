export const WORLD_GLB_FORMAT = 'spatiallang-world-glb';
export const WORLD_GLB_FORMAT_VERSION = '1.0.0';

/**
 * Cast is runtime population, not world geometry. Keep the kind check as the
 * canonical contract and the semantic/fidelity checks for older Scene IR.
 */
export function isCastPrimitive(primitive = {}) {
  return primitive.kind === 'person'
    || /^actor\.person(?:\.|$)/u.test(String(primitive.semanticId ?? ''))
    || primitive.actorFidelity === 'key-cast'
    || primitive.actorFidelity === 'representative';
}

/** Select the complete compiler-visible world, independent of viewport cuts. */
export function exportableWorldPrimitives(primitives = []) {
  return primitives.filter((primitive) => primitive?.visible !== false && !isCastPrimitive(primitive));
}

export function summarizeWorldGlbSelection(primitives = []) {
  const visible = primitives.filter((primitive) => primitive?.visible !== false);
  const selected = exportableWorldPrimitives(primitives);
  return {
    primitives: selected,
    sourcePrimitiveCount: visible.length,
    exportedPrimitiveCount: selected.length,
    excludedCastPrimitiveCount: visible.length - selected.length,
    exportedEntityCount: new Set(selected.map((primitive) => primitive.entityId ?? primitive.id)).size,
  };
}

export function worldGlbFilename(sceneName = 'spatiallang') {
  const slug = String(sceneName)
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/gu, '-')
    .replace(/^-+|-+$/gu, '')
    .slice(0, 64)
    .replace(/-+$/gu, '');
  return `${slug || 'spatiallang'}-world-no-cast.glb`;
}
