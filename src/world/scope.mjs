/** Scope, focus, and shell degradation for SpatialLang v3.8. */

export const ASSEMBLY_LADDER = Object.freeze([
  'arrangement',
  'room',
  'story',
  'building',
  'lot',
  'district',
  'settlement',
  'region',
  'planet',
  'sol',
]);

const CODE_LEVEL = Object.freeze({
  din: 'arrangement',
  bed: 'arrangement',
  bds: 'arrangement',
  stv: 'arrangement',
  rom: 'room',
  sty: 'story',
  hs: 'building',
  bld: 'building',
  lot: 'lot',
  dst: 'district',
  city: 'settlement',
  stl: 'settlement',
  reg: 'region',
  pln: 'planet',
  sol: 'sol',
  bus: 'room',
  pn: 'room',
  boa: 'room',
  tn: 'room',
});

export function assemblyLevel(code) {
  return CODE_LEVEL[code] ?? null;
}

export function parentScope(level) {
  const index = ASSEMBLY_LADDER.indexOf(level);
  if (index < 0) return null;
  return ASSEMBLY_LADDER[Math.min(ASSEMBLY_LADDER.length - 1, index + 1)];
}

/** Default is one rung above the highest declared assembly. */
export function inferDefaultScope(ruleStatements = []) {
  let highest = -1;
  for (const statement of ruleStatements) {
    const level = assemblyLevel(statement.code);
    highest = Math.max(highest, ASSEMBLY_LADDER.indexOf(level));
  }
  if (highest < 0) return 'room';
  return ASSEMBLY_LADDER[Math.min(ASSEMBLY_LADDER.length - 1, highest + 1)];
}

export function collectFocusReferences(ast) {
  const refs = new Set();
  const add = (value) => {
    if (typeof value === 'string' && value) refs.add(value.replace(/\*$/u, ''));
  };
  for (const statement of ast?.statements ?? []) {
    if (statement.type === 'query') {
      add(statement.left);
      add(statement.right);
    } else if (statement.type === 'camera') add(statement.target);
    else if (statement.type === 'act') {
      for (const clause of statement.clauses ?? []) {
        add(clause.actor);
        for (const assignment of clause.assignments ?? []) add(assignment.target);
      }
    }
  }
  return [...refs].sort();
}

export function resolvedFocusRoots(references, entities, aliases, ruleRoots) {
  const roots = new Set();
  for (const reference of references) {
    const resolved = entities.get(reference) ?? entities.get(aliases.get(reference));
    if (resolved?.ruleId) roots.add(resolved.ruleId);
    for (const root of ruleRoots) {
      if (reference === root || reference.startsWith(root + '.')) roots.add(root);
    }
  }
  return roots;
}

/**
 * Mark presentation nodes for lazy shell rendering.  Semantic entities remain
 * materialized and hashed, which makes lazy/eager world hashes identical while
 * still keeping the browser's initial draw set small.
 */
export function applyLazyShellLod({ entities, primitives, labels, rules, focusRoots = new Set(), solveMode = 'eager' }) {
  const roots = rules.map((rule) => rule.rootId).filter(Boolean).sort();
  const hiddenEntityIds = new Set();
  const shellEntityIds = new Set();
  if (solveMode === 'lazy') {
    for (const root of roots) {
      if (focusRoots.has(root)) continue;
      for (const entity of entities.values()) {
        if (entity.deleted || entity.ruleId !== root || entity.id === root || entity.role === 'shell' || entity.role === 'vehicle-shell') {
          if (entity.id === root || entity.role === 'shell' || entity.role === 'vehicle-shell') shellEntityIds.add(entity.id);
          continue;
        }
        hiddenEntityIds.add(entity.id);
        entity.lodState = 'deferred';
      }
    }
  }
  for (const primitive of primitives) {
    if (hiddenEntityIds.has(primitive.entityId)) primitive.visible = false;
  }
  for (const label of labels) {
    if (hiddenEntityIds.has(label.id)) label.visible = false;
  }
  return {
    solveMode,
    roots,
    focusRoots: [...focusRoots].sort(),
    shellEntityIds: [...shellEntityIds].sort(),
    deferredEntityIds: [...hiddenEntityIds].sort(),
    semanticSolve: 'complete-hermetic',
    presentationSolve: solveMode === 'lazy' ? 'shell-first' : 'expanded',
  };
}
