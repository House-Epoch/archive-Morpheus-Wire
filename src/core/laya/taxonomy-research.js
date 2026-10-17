import { TAXONOMY } from './taxonomy.js';

// Figma Story Atom Showcase + Gap Review notes, research snapshot.
// NOT an authoritative Vault schema and NEVER permission to write these kinds.
// Differences are kept explicit so experiments can measure broader recall
// without quietly migrating canonical Graph types.
export const FIGMA_RESEARCH_TAXONOMY = Object.freeze({
  1: Object.freeze(['time', 'space', 'genre', 'theme']),
  2: Object.freeze(['setting', 'era', 'principles', 'tone', 'story_time', 'progression']),
  3: Object.freeze(['world', 'culture', 'existence', 'advancement', 'event']),
  4: Object.freeze(['character', 'location', 'prop', 'faction', 'narrative', 'information']),
  5: Object.freeze(['goal', 'conflict', 'arc', 'plot', 'perspective',
    'narrator', 'relationship', 'motif', 'character_interior']),
  6: Object.freeze(['color', 'media_style', 'sound', 'ambience', 'wardrobe',
    'camera', 'movement', 'dialogue', 'narrative_voice']),
});

function definitions(table) {
  const result = new Map();
  for (const [level, kinds] of Object.entries(table)) {
    for (const kind of kinds) {
      if (result.has(kind)) throw Error('taxonomy_ambiguous_kind:' + kind);
      result.set(kind, Number(level));
    }
  }
  return result;
}

export function compareTaxonomyDraft(
    existing = TAXONOMY, proposed = FIGMA_RESEARCH_TAXONOMY) {
  const prev = definitions(existing), next = definitions(proposed);
  return Object.freeze({
    added: [...next].filter(([kind]) => !prev.has(kind))
      .map(([kind, to]) => ({ kind, to })),
    moved: [...next].filter(([kind, to]) => prev.has(kind) && prev.get(kind) !== to)
      .map(([kind, to]) => ({ kind, from: prev.get(kind), to })),
    unchanged: [...next].filter(([kind, to]) => prev.get(kind) === to).length,
    retired: [...prev].filter(([kind]) => !next.has(kind))
      .map(([kind, from]) => ({ kind, from })),
    policy: 'research_only_no_canonical_schema_change',
  });
}
