// Experimental taxonomy mirror, sourced from Cloud MCP's vault-skeleton contract
// and the current Level 2-6 authored prompts. This is a *classification* map,
// not permission to mint all categories as persistent nodes.
// Keep the canonical definitions in prompts/levels/{2..6}.md and
// docs/contracts/vault-skeleton.md authoritative.
export const TAXONOMY = Object.freeze({
  2: Object.freeze(['setting', 'era', 'principles', 'tone']),
  3: Object.freeze(['world', 'culture', 'existence', 'advancement', 'event', 'ambience']),
  4: Object.freeze(['character', 'location', 'prop', 'faction', 'narrative']),
  5: Object.freeze(['goal', 'conflict', 'arc', 'plot', 'perspective', 'wardrobe', 'relationship']),
  6: Object.freeze(['color', 'media_style', 'sound', 'progression', 'movement', 'dialogue']),
});

// L5's lean authoring policy matters: recognition != a mandatory new note.
// Dialogue/movement are individual time-anchored occurrences, not identities.
const OWNER_CONTEXT = new Set(['goal', 'conflict', 'arc']);
const EXISTING_LINK = new Set(['relationship']);
const POINT_KNOWLEDGE = new Set(['perspective']);
const OPTIONAL_NOTES = new Set(['plot']);
const OCCURRENCES = new Set(['dialogue', 'movement']);
const PROTECTED = new Set(['principles']);

export function classifyKind(level, kind) {
  if (!Number.isInteger(level) || level < 2 || level > 6 || typeof kind !== 'string') throw Error('laya_kind_invalid');
  const known = TAXONOMY[level].includes(kind);
  const disposition = !known ? 'needs_review' :
    OWNER_CONTEXT.has(kind) ? 'owner_context' :
    EXISTING_LINK.has(kind) ? 'edge_candidate' :
    POINT_KNOWLEDGE.has(kind) ? 'point_knowledge' :
    OPTIONAL_NOTES.has(kind) ? 'optional_note' :
    OCCURRENCES.has(kind) ? 'distinct_occurrence' : 'node_candidate';
  return Object.freeze({
    level, kind, known, disposition,
    requires_creator_approval_for_revision: known && PROTECTED.has(kind),
  });
}

export function taxonomySummary() {
  return Object.freeze(Object.entries(TAXONOMY).flatMap(([level, kinds]) =>
    kinds.map(kind => classifyKind(Number(level), kind))));
}
