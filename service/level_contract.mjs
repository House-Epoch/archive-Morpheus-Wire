// SAMO contract v0.3: docs/samo/02-level-dag.md is the design authority.
// Parents are allowed kinds, not a requirement to include every listed kind.
// Time points are DAG roots, not a forty-first level kind.
export const LEVELS = Object.freeze(['L1', 'L2', 'L3', 'L4', 'L5', 'L6']);
export const LEVEL_KINDS = Object.freeze([
  ["Time","time","L1",["time_point"]],
  ["Space","space","L1",["time_point"]],
  ["Genre","genre","L1",["time_point"]],
  ["Theme","theme","L1",["time_point"]],
  ["Setting","setting","L2",["space","time"]],
  ["Era","era","L2",["time"]],
  ["Principles","principle","L2",["genre","theme"]],
  ["Tone","tone","L2",["genre","theme"]],
  ["Story Time","story_time","L2",["time"]],
  ["Time of Day","time_of_day","L2",["setting"]],
  ["World","world","L3",["setting","era","principle"]],
  ["Culture","culture","L3",["world"]],
  ["Existence","existence","L3",["world","principle"]],
  ["Advancements","advancement","L3",["era","world"]],
  ["Events","event","L3",["story_time","world"]],
  ["Characters","character","L4",["culture","event"]],
  ["Locations","location","L4",["setting","world"]],
  ["Props","prop","L4",["advancement","culture"]],
  ["Factions","faction","L4",["culture","world"]],
  ["Narratives","narrative","L4",["story_time","event"]],
  ["Information","information","L4",["event"]],
  ["Goals","goal","L5",["character"]],
  ["Conflicts","conflict","L5",["character","faction"]],
  ["Arcs","arc","L5",["character","narrative"]],
  ["Plot","plot","L5",["narrative","event"]],
  ["Perspective","perspective","L5",["character","narrative"]],
  ["Narrator","narrator","L5",["character","narrative"]],
  ["Relationships","relationship","L5",["character","faction"]],
  ["Motifs","motif","L5",["theme","narrative"]],
  ["Character Interior","character_interior","L5",["character","information"]],
  ["Color","color","L6",["genre","tone"]],
  ["Media Style","media_style","L6",["genre"]],
  ["Sound","sound","L6",["tone","location"]],
  ["Ambience","ambience","L6",["location","tone"]],
  ["Wardrobe","wardrobe","L6",["character","culture","faction"]],
  ["Camera","camera","L6",["perspective"]],
  ["Action","action","L6",["character","location"]],
  ["Dialogue","dialogue","L6",["character","relationship"]],
  ["Narrative Voice","narrative_voice","L6",["narrator","tone"]],
  ["Progression","progression","L6",["plot","arc","conflict","relationship","perspective"]],
].map(([label, prefix, level, parents]) => Object.freeze({
  label, prefix, level, parents: Object.freeze(parents)
})));

const displayKey = label => label.toLowerCase().replaceAll(' ', '_');
const byName = new Map(LEVEL_KINDS.flatMap(kind => [
  [kind.prefix, kind], [kind.label, kind], [displayKey(kind.label), kind]
]));
const prefixes = LEVEL_KINDS.map(kind => kind.prefix).sort((a, b) => b.length - a.length);
const canonicalPrefixes = new Set(prefixes);
const emptyParents = Object.freeze([]);
const snakeCase = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/;

// Documented kind labels are distinct from canonical ID prefixes.
export const kindOf = value => byName.get(value) || null;
export const TYPES = Object.freeze(LEVEL_KINDS.map(({ prefix, level, label }) =>
  Object.freeze([prefix, level, displayKey(label)])));
export const allowedParentKinds = kind => kindOf(kind)?.parents || emptyParents;
export const isAllowedParentKind = (child, parent) =>
  allowedParentKinds(child).includes(parent === 'time_point' ? parent : kindOf(parent)?.prefix);

export function buildTimePointId(index) {
  if (!Number.isSafeInteger(index) || index < 1) throw new RangeError('Time point index must be a positive safe integer.');
  return 'time_point_' + String(index).padStart(4, '0');
}

export function isTimePointId(id) {
  if (typeof id !== 'string' || !/^time_point_[0-9]{4,}$/.test(id)) return false;
  const index = Number(id.slice('time_point_'.length));
  return Number.isSafeInteger(index) && index > 0 && buildTimePointId(index) === id;
}

export function typeOfId(id) {
  if (typeof id !== 'string' || !snakeCase.test(id) || canonicalPrefixes.has(id) || id === 'time_point' || id.startsWith('time_point_')) return null;
  return prefixes.find(prefix => id.startsWith(prefix + '_')) || null;
}

export function isNodeId(id, expectedKind) {
  const prefix = typeOfId(id);
  return !!prefix && (expectedKind == null || prefix === kindOf(expectedKind)?.prefix);
}

export function assertNodeId(id, expectedKind) {
  if (!isNodeId(id, expectedKind)) throw new TypeError('Node ID must use a canonical full-word kind prefix and lowercase snake_case.');
  return id;
}

// Names are content; only code constructs the structural identifier.
export function buildNodeId(kind, name) {
  const prefix = kindOf(kind)?.prefix;
  if (!prefix || typeof name !== 'string') return null;
  const suffix = name.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
  const id = suffix ? prefix + '_' + suffix : null;
  return isNodeId(id, prefix) ? id : null;
}
