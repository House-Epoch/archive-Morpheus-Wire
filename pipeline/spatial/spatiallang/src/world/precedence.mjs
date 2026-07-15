/**
 * Default PCG / authoring precedence (ND-006 / MCG-PCG-PRECEDENCE).
 * Lower order runs first; later stages may move geometry of earlier ones only as specified.
 */

export const PRECEDENCE_TABLE = Object.freeze([
  {
    order: 10,
    id: 'explicit-placement',
    statements: ['P', 'C', 'X'],
    description: 'Explicit placements and cast/extras establish base entities and anchors.',
  },
  {
    order: 20,
    id: 'rule-expansion',
    statements: ['R'],
    description: 'PCG rules expand in source order; local anchor= overrides placement origin.',
  },
  {
    order: 30,
    id: 'structural-relations',
    statements: ['L+'],
    description: 'L a + b adjoin and L a | b separate move target footprints after placement.',
  },
  {
    order: 40,
    id: 'materials',
    statements: ['M'],
    description: 'Material overrides apply to existing entities without relocating them.',
  },
  {
    order: 50,
    id: 'deltas',
    statements: ['D'],
    description: 'Deltas apply last among world mutations; tombstones never reuse IDs.',
  },
  {
    order: 60,
    id: 'acts-cameras',
    statements: ['A', 'K'],
    description: 'Acts and cameras reference resolved IDs; frozen frames only (no motion).',
  },
  {
    order: 70,
    id: 'spatial-queries',
    statements: ['Q'],
    description: 'Queries run after geometry is finalized; results are engine-computed.',
  },
]);

export function precedenceIds() {
  return PRECEDENCE_TABLE.map((row) => row.id);
}

/** True if stage A must complete before stage B. */
export function precedes(stageIdA, stageIdB) {
  const a = PRECEDENCE_TABLE.find((r) => r.id === stageIdA);
  const b = PRECEDENCE_TABLE.find((r) => r.id === stageIdB);
  if (!a || !b) return false;
  return a.order < b.order;
}

export function assertPrecedenceTable() {
  let prev = -Infinity;
  const ids = new Set();
  for (const row of PRECEDENCE_TABLE) {
    if (!(row.order > prev)) throw new Error('Precedence order not strictly increasing: ' + row.id);
    if (ids.has(row.id)) throw new Error('Duplicate precedence id ' + row.id);
    ids.add(row.id);
    prev = row.order;
  }
  return true;
}
