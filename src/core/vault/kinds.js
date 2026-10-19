// The vault skeleton (Story Atom Master Specification v2.0, L1–L6 35 canonical node types + span/point):
// the kinds a vault note may have, their canonical level, legacy level compatibility, leftover v1.5 types,
// the Electron export type and the inspector band.
// SQL mirrors this table in mwcp_vault_level, mwcp_vault_allows_level and mwcp_atom_class.
export const KINDS = Object.freeze({
  // Level 1 — Root atoms (4 canonical v2 types: time [span + point], space, genre, theme)
  span: { level: 1, old: ['lane'], export: 'lane', band: 'Story' },
  point: { level: 1, old: ['chr'], export: 'chr', band: 'Story' },
  time: { level: 1, old: [], export: null, band: 'Story', timeless: true },
  space: { level: 1, old: [], export: null, band: 'Places', timeless: true },
  genre: { level: 1, old: [], export: null, band: 'World', timeless: true },
  theme: { level: 1, old: ['thm'], export: 'thm', band: 'World', timeless: true },
  // Level 2 — Story foundations (6 canonical v2 types: setting, era, principles, tone, story_time, progression)
  setting: { level: 2, old: ['vis'], export: 'vis', band: 'World' },
  era: { level: 2, old: [], export: null, band: 'World' },
  principles: { level: 2, old: ['aes'], export: 'aes', band: 'World' },
  tone: { level: 2, old: [], export: null, band: 'World' },
  story_time: { level: 2, old: [], export: null, band: 'Story' },
  progression: { level: 2, levels: [2, 6], old: [], export: null, band: 'Story' },
  // Level 3 — World and events (5 canonical v2 types: world, culture, existence, advancement, event)
  world: { level: 3, old: ['lore'], export: 'lore', band: 'World' },
  culture: { level: 3, old: ['cul'], export: 'cul', band: 'World' },
  existence: { level: 3, old: ['spc'], export: 'spc', band: 'World' },
  advancement: { level: 3, old: [], export: null, band: 'World' },
  event: { level: 3, old: ['ke'], export: 'ke', band: 'Story' },
  // Level 4 — Entities and narratives (6 canonical v2 types: character, location, prop, faction, narrative, information)
  character: { level: 4, old: ['cast'], export: 'cast', band: 'Characters' },
  location: { level: 4, old: ['loc'], export: 'loc', band: 'Places' },
  prop: { level: 4, old: ['prop'], export: 'prop', band: 'Props' },
  faction: { level: 4, old: ['fac'], export: 'fac', band: 'World' },
  narrative: { level: 4, old: ['nar'], export: 'nar', band: 'Story' },
  information: { level: 4, old: [], export: null, band: 'Story' },
  // Level 5 — Narrative development (9 canonical v2 types: goal, conflict, arc, plot, perspective, narrator, relationship, motifs, character_interior)
  goal: { level: 5, old: [], export: null, band: 'Story' },
  conflict: { level: 5, old: ['cfl'], export: 'cfl', band: 'Story' },
  arc: { level: 5, old: ['arc'], export: 'arc', band: 'Characters' },
  plot: { level: 5, old: [], export: null, band: 'Story' },
  perspective: { level: 5, old: ['vw'], export: 'vw', band: 'Story' },
  narrator: { level: 5, old: [], export: null, band: 'Story' },
  relationship: { level: 5, old: ['rel'], export: 'rel', band: 'Story' },
  motifs: { level: 5, old: [], export: null, band: 'Story' },
  character_interior: { level: 5, old: [], export: null, band: 'Characters' },
  // Level 6 — Expression (9 canonical v2 types: color, media_style, sound, ambience, wardrobe, camera, movement, dialogue, narrative_voice)
  color: { level: 6, old: [], export: null, band: 'Story' },
  media_style: { level: 6, old: [], export: null, band: 'Story' },
  sound: { level: 6, old: [], export: null, band: 'Story' },
  ambience: { level: 6, levels: [6, 3], old: [], export: null, band: 'World' },
  wardrobe: { level: 6, levels: [6, 5], old: ['state'], export: 'state', band: 'Characters' },
  camera: { level: 6, old: [], export: null, band: 'Story' },
  movement: { level: 6, old: ['mov'], export: 'mov', band: 'Story' },
  dialogue: { level: 6, old: ['dlg', 'dlgx'], export: 'dlgx', band: 'Dialogue' },
  narrative_voice: { level: 6, old: [], export: null, band: 'Dialogue' },
});

// Plural/singular aliases from Master Spec v2.0 tables map cleanly to canonical vault kinds.
export const KIND_ALIASES = Object.freeze({
  advancements: 'advancement',
  events: 'event',
  characters: 'character',
  locations: 'location',
  props: 'prop',
  factions: 'faction',
  narratives: 'narrative',
  goals: 'goal',
  conflicts: 'conflict',
  arcs: 'arc',
  relationships: 'relationship',
  motif: 'motifs',
});

export const canonicalKind = type => KIND_ALIASES[type] || type;

// Exported as a field on another desktop node rather than a node of their own (§1.2, §1.4 Electron export).
export const FIELD_EXPORT = Object.freeze({
  time: 'syn', space: 'vis', genre: 'syn', era: 'aes', tone: 'aes', story_time: 'syn', progression: 'syn',
  advancement: 'lore', information: 'nar', goal: 'nar', narrator: 'nar', motifs: 'syn', character_interior: 'cast',
  ambience: 'vis', color: 'vis', camera: 'vis', narrative_voice: 'syn',
});

export const LEVEL_NAMES = Object.freeze({ 1: 'Root atoms', 2: 'Story foundations', 3: 'World and events', 4: 'Entities and narratives', 5: 'Narrative development', 6: 'Expression' });
export const kindsAt = level => Object.keys(KINDS).filter(k => KINDS[k].level === level);
export const allowsLevel = (type, level) => {
  const k = KINDS[canonicalKind(type)];
  return Boolean(k && (k.level === level || k.levels?.includes(level)));
};

// Facts folded into another note (§1.3). Not accepted as a kind on a vault project.
export const FOLDED = Object.freeze({ age: 'character.fields.ages[]', subloc: 'location.fields.places[]', sublocation: 'location.fields.places[]', mode: 'prop.fields.modes[]',
  prop_mode: 'prop.fields.modes[]', body: 'character.fields.body', crowd: 'point.fields.crowd', crd: 'point.fields.crowd', xtr: 'point.fields.extras[]', extras: 'point.fields.extras[]',
  condition: 'wardrobe.fields.conditions[]', speech_tag: 'dialogue.fields.speech_tag', cho: 'movement.fields.choreography', choreography: 'movement.fields.choreography',
  state_trigger: 'wardrobe.fields.trigger', synopsis: 'the root span body', syn: 'the root span body' });

export const PRODUCTION_TYPES = new Set(['scene', 'page', 'cut', 'beat', 'evt', 'panel', 'frame', 'media', 'image', 'sound', 'video', 'comic_page']);

const CLASS_OF = Object.fromEntries([
  ...Object.entries(KINDS).flatMap(([kind, k]) => [[kind, kind], ...k.old.map(t => [t, kind])]),
  ...Object.entries(KIND_ALIASES),
]);
// Total: unknown types return themselves (scene, frame, age, subloc, syn, ...).
export const atomClass = type => CLASS_OF[type] || type;
export const levelOf = type => KINDS[canonicalKind(type)]?.level ?? null;
export const isKind = type => Object.hasOwn(KINDS, canonicalKind(type));
export const bandOf = type => KINDS[atomClass(type)]?.band || null;

export const VIEWER_CLASSES = Object.freeze(['Background', 'Unknowing', 'Knowing', 'Subjective']);
export const PLOT_MARKS = Object.freeze(['flashback', 'flashforward', 'simultaneous', 'return']);
export const ENVELOPE_KEYS = Object.freeze(['level', 'at', 'during', 'depends_on', 'relates_to']);
