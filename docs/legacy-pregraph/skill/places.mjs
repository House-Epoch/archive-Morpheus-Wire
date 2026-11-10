// Places: pure helpers for the location rules (no I/O, no model calls).
//   headingOnly(name)   a scene heading with no place in it (EXT., INT./EXT., I/E, EXT. - DAY): never a location.
//   placeSize(name)    how small and vague a place is: 3 = furniture or a part of a room with no name of its own,
//                      2 = a room or bare generic place, 1 = a named building, business or named room,
//                      0 = a named city, region or large area. Smallest and vaguest first in investigation.
//   smallestFirst(nodes) the nodes sorted for investigation: placeSize descending, then first time point ascending.
//   topLevelStats(g)   the counts of the location rules over an indexed graph (binding.mjs indexGraph).

// Scene heading words and time-of-day suffixes: a name made only of these has no place in it.
const HEADING_WORDS = new Set(['INT', 'EXT', 'I', 'E', 'DAY', 'NIGHT', 'CONTINUOUS', 'LATER', 'MORNING', 'AFTERNOON', 'EVENING', 'DUSK', 'DAWN', 'SAME', 'MOMENTS']);

/** True for a scene heading with no place words after INT/EXT and the time of day (or an empty name). */
export function headingOnly(name) {
  const words = String(name ?? '').toUpperCase().split(/[^\p{L}]+/u).filter(Boolean);
  return words.every(w => HEADING_WORDS.has(w));
}

// Determiners and possessives that do not name anything ('the bar', 'her house', 'his apartment').
const DET = new Set(['the', 'a', 'an', 'her', 'his', 'their', 'my', 'our', 'its', 'your', 'this', 'that', 's']);
// Furniture or a part of a room: 3 whatever the surrounding words (a bar counter, a booth, a doorway, a bed).
const FURNITURE = new Set(['bed', 'beds', 'counter', 'booth', 'booths', 'doorway', 'door', 'table', 'tables', 'stool', 'stools', 'couch', 'sofa',
  'window', 'windows', 'corner', 'chair', 'chairs', 'desk', 'bench', 'stairs', 'steps', 'seat', 'seats', 'sink', 'shower', 'tub', 'closet', 'booth']);
// Bare generic places with no name of their own: 2.
const GENERIC = new Set(['room', 'rooms', 'bathroom', 'kitchen', 'hallway', 'hall', 'bar', 'outside', 'upstairs', 'downstairs', 'house', 'apartment',
  'office', 'lobby', 'landing', 'basement', 'attic', 'garden', 'yard', 'backyard', 'street', 'shop', 'store', 'car', 'roof', 'cell', 'stage']);
// Region and large-area words: 0 when the name holds one of them or is a known large place.
const REGION_WORDS = new Set(['city', 'town', 'county', 'country', 'region', 'state', 'island', 'valley', 'forest', 'kingdom', 'realm', 'village',
  'grounds', 'district', 'province', 'coast', 'desert', 'mountains', 'ocean', 'sea', 'world']);
const REGION_NAMES = new Set(['gotham', 'metropolis', 'london', 'paris', 'tokyo', 'chicago', 'new york', 'los angeles', 'new jersey', 'jersey shore',
  'mordor', 'middle earth', 'the shire', 'hogsmeade', 'asgard', 'wakanda', 'neverland']);

const words = s => String(s ?? '').split(/[^\p{L}]+/u).filter(Boolean);
const stripDet = ws => { let i = 0; while (i < ws.length && DET.has(ws[i].toLowerCase())) i += 1; return ws.slice(i); };

/** How small and vague a place name is: 3 (smallest, vaguest) .. 0 (largest). Pure. */
export function placeSize(name) {
  const raw = words(name);
  const ws = stripDet(raw).map(w => w.toLowerCase());
  if (!ws.length) return 3;
  if (ws.some(w => FURNITURE.has(w))) return 3;
  const plain = ws.join(' ');
  if (REGION_NAMES.has(plain) || ws.some(w => REGION_WORDS.has(w))) return 0;
  // every word a generic word or a determiner: a bare room or place ('the bar', 'her house', 'upstairs')
  if (ws.every(w => GENERIC.has(w) || DET.has(w)) && ws.some(w => GENERIC.has(w))) return 2;
  if (ws.length === 1 && GENERIC.has(ws[0])) return 2;
  // a name of its own: a capitalised word that is not a determiner ('Central Perk', 'Cheers', 'Wayne Manor')
  if (raw.some(w => /^\p{Lu}/u.test(w) && !DET.has(w.toLowerCase()))) return 1;
  // unknown lowercase generic place with no name of its own
  return 2;
}

/** A NEW array of the nodes, smallest and vaguest first: placeSize descending, then the first time point index ascending. Stable. */
export function smallestFirst(nodes) {
  return (nodes ?? []).map((n, i) => ({ n, i }))
    .sort((a, b) => placeSize(b.n.name) - placeSize(a.n.name) || (a.n.idx?.[0] ?? Infinity) - (b.n.idx?.[0] ?? Infinity) || a.i - b.i)
    .map(x => x.n);
}

/**
 * Counts over the canonical location nodes of an indexed graph (binding.mjs indexGraph; canon maps an id to its canonical id).
 * A location has a parent when: its node carries fields.parent (how Round 1 writes a place's parent: the parent's id),
 * or a location parent is in g.parents (born_from), or a semantic part_of entry names it.
 */
export function topLevelStats(g, canon = x => x) {
  const locs = g.byKind('locations').filter(n => canon(n.id) === n.id);
  const hasSemanticParent = new Set((g.semantic ?? []).filter(s => s.relation === 'part_of').map(s => s.node));
  const hasParent = n => hasSemanticParent.has(n.id)
    || typeof n.fields?.parent === 'string' && n.fields.parent.trim() !== ''
    || (g.parents?.[n.id] ?? []).some(p => g.nodes.get(p)?.kind === 'locations');
  const top = locs.filter(n => !hasParent(n));
  return {
    locations: locs.length,
    top_level: top.length,
    vague_top_level: top.filter(n => placeSize(n.name) >= 2).length,
    single_tp: locs.filter(n => n.time_points.length === 1).length,
    heading_only: locs.filter(n => headingOnly(n.name)).length,
  };
}
