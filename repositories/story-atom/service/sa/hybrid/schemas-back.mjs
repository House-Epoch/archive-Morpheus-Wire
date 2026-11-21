// Strict JSON schemas for the back waves: shape contracts only (no name enums, no completeness rules). Nullable = type [x, "null"].
const S = { type: 'string' }, N = { type: ['string', 'null'] }, I = { type: ['integer', 'null'] };
const obj = props => ({ type: 'object', properties: props, required: Object.keys(props), additionalProperties: false });
const arr = items => ({ type: 'array', items });
const en = (...v) => ({ type: 'string', enum: v });
const mk = (name, props) => ({ name, schema: obj(props) });
const V = obj({ v: S, basis: en('evidence', 'inferred'), quote: S });
const BEARING = en('000', '060', '120', '180', '240', '300');
const six = obj({ '000': S, '060': S, '120': S, '180': S, '240': S, '300': S });
const item = props => obj({ name: S, ...props, spans: S, involves: arr(S) });

// ------------------------------------------------------------------ Wave 3 enrich
export const enrich_entity = mk('enrich_entity', {
  id: S, count: I,
  identity: obj({ gender: V, age: V, build: V, height: V, face: V, hair: V, skin: V, eyes: V, marks: V, voice: V }),
  // change points only (STEER-back final pass): a state starts at starts_tp and holds until the next one; code tiles the timeline
  wardrobe: arr(obj({ state: S, occasion: S, starts_tp: S, cause: S, headwear: V, top: V, bottoms: V, footwear: V, carried: arr(S), condition: S })),
});
export const enrich_prop = mk('enrich_prop', {
  id: S, look: V, owner: N,
  states: arr(obj({ state: S, look: S, spans: S, cause: S })),
});
// v4: every wall view carries its own door slot (written with the view, in both spaces a door joins); code pairs the two sides afterwards.
// (v2-v3 had a separate doors list before the views; v1 had it after. Both left 4 in 10 doors drawn on one side only.)
const wallD = obj({ view: S, door: { anyOf: [obj({ name: S, to: S, to_wall: { anyOf: [BEARING, { type: 'null' }] } }), { type: 'null' }] } });
const sixD = obj({ '000': wallD, '060': wallD, '120': wallD, '180': wallD, '240': wallD, '300': wallD });
// v5: a door plan (each door once, both bearings) before the views; the wall slots then copy it
export const enrich_building = mk('enrich_building', {
  id: S, facing: S,
  door_plan: arr(obj({ name: S, a: S, a_wall: BEARING, b: S, b_wall: { anyOf: [BEARING, { type: 'null' }] } })),
  exterior: { anyOf: [six, { type: 'null' }] },
  main_space: { anyOf: [sixD, { type: 'null' }] },
  rooms: arr(obj({ id: S, views: sixD })),
});

// ------------------------------------------------------------------ Wave 4 L5 + 4b L6: one shared schema so the single calls share a cache prefix (front T1 finding)
const l5l6 = {
  goals: arr(item({ who: S, want: S })),
  conflicts: arr(item({ sides: S, over: S })),
  arcs: arr(item({ who: S, start: S, turn: S, turn_tp: S, end: S })),
  plot: arr(item({ beat: S, summary: S })),
  perspective: arr(item({ whose: S, whose_id: N, how: S })),
  narrator: arr(item({ who: S, who_id: N, mode: S })),
  relationships: arr(item({ a: S, b: S, bond: S, change: S })),
  motifs: arr(item({ what: S, meaning: S })),
  factions: arr(item({ members: arr(S), aim: S })),
  narratives: arr(item({ thread: S, summary: S })),
  information: arr(item({ what: S, learned_by: S, from: S })),
  character_interior: arr(item({ who: S, who_id: N, backstory: S, hides: S, believes: S, fears: S })),
  color: arr(item({ palette: arr(S), where: S })),
  sound: arr(item({ effects: S, music: S })),
  ambience: arr(item({ place: S, tone: S })),
  progression: arr(item({ movement: S, change: S })),
};
export const single_back = mk('single_back', l5l6);

// ------------------------------------------------------------------ Wave 5 staging
// staging is given each person's active wardrobe state (no wearing pick); look = the per-moment L6 folded in from the T9 board shape
export const visible = obj({ id: S, screen: en('left', 'centre', 'right'), depth: en('fore', 'mid', 'back'), facing: S, posture: S });
export const look = obj({ color: S, sound: S, ambience: S });
export const frame = obj({ tp: S, place: S, faces: BEARING, shot: en('wide', 'medium', 'close', 'insert', 'over the shoulder', 'pov', 'aerial'), angle: en('eye level', 'high', 'low', 'overhead'), why: S, visible: arr(visible), props: arr(S), background: S, look });
export const staging = mk('staging', { frames: arr(frame) });
