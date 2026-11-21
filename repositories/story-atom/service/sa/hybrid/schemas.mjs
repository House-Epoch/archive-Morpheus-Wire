// Strict JSON schemas: shape contracts only (no name enums, no completeness rules). Nullable = type [x, "null"].
const S = { type: 'string' }, N = { type: ['string', 'null'] }, B = { type: 'boolean' }, I = { type: 'integer' };
const obj = props => ({ type: 'object', properties: props, required: Object.keys(props), additionalProperties: false });
const arr = items => ({ type: 'array', items });
const en = (...v) => ({ type: 'string', enum: v });
const mk = (name, props) => ({ name, schema: obj(props) });
const walls = obj({ '000': S, '060': S, '120': S, '180': S, '240': S, '300': S });
const item = obj({ name: S, description: S, time_points: S, quote: S });

export const roster_people = mk('roster_people', { people: arr(obj({ name: S, kind: en('person', 'group', 'animal'), aka: arr(S), first_tp: S, persona_of: N, persona_physical: { type: ['string', 'null'], enum: ['same_body', 'transformed', null] }, persona_revealed_tp: N })) });
export const roster_places = mk('roster_places', { buildings: arr(obj({ building: S, scale: en('region', 'settlement', 'building', 'vehicle', 'open ground'), int_ext: en('INT', 'EXT', 'INT/EXT'), first_tp: S, walls: { anyOf: [walls, { type: 'null' }] },
  rooms: arr(obj({ room: S, int_ext: en('INT', 'EXT', 'INT/EXT'), first_tp: S, walls })) })) });
export const lane_pool = mk('lane_pool', { lanes: arr(obj({ name: S, period: S, order: I, kind: en('main', 'flashback', 'flashforward', 'dream', 'memory', 'frame', 'parallel', 'other'), first_tp: S })) });
const timeGraphProps = {
  tp: S,
  location: { anyOf: [obj({ handle: N, new_place: { anyOf: [obj({ room: S, building_handle: N, new_building: N }), { type: 'null' }] }, int_ext: en('INT', 'EXT', 'INT/EXT', 'unknown') }), { type: 'null' }] },
  characters: arr(obj({ handle: N, new_entry: { anyOf: [obj({ slug: S, name: S }), { type: 'null' }] }, kind: en('person', 'group', 'animal'), count: { type: ['integer', 'null'] }, on_screen: B, speaks: B, doing: S })),
  mentioned: arr(obj({ ref: N, name: S, kind: en('person', 'place', 'thing') })),
  props: arr(obj({ ref: S, name: S, held_by: N })),
  wardrobe: arr(obj({ who: S, wearing: S })),
  dialogue: arr(obj({ speaker: S, line: S })),
  action: S,
  camera: obj({ shot: en('wide', 'medium', 'close', 'insert', 'over the shoulder', 'pov', 'aerial'), angle: en('eye level', 'high', 'low', 'overhead'), move: en('static', 'pan', 'tilt', 'track', 'push in', 'pull out', 'handheld', 'crane'), subject: N }),
  narrative_voice: N,
  story_time: S,
};
export const time_graph = mk('time_graph', timeGraphProps);
// One call answers a small batch of time points (audit #7): the same per-moment shape, one entry per asked tp.
export const time_graph_batch = mk('time_graph_batch', { answers: arr(obj(timeGraphProps)) });
export const grouped_a = mk('grouped_a', { space: obj({ name: S, reach: S, quote: S }), genre: arr(item), theme: arr(item), setting: arr(item), era: arr(item), principles: arr(item), tone: arr(item) });
export const grouped_b = mk('grouped_b', { world: arr(item), existence: arr(item), advancements: arr(item) });
export const grouped_c = mk('grouped_c', { events: arr(obj({ name: S, summary: S, time_points: S, involves: arr(S), quote: S })) });
export const culture = mk('culture', { cultures: arr(obj({ name: S, world: S, description: S, members: arr(S), time_points: S, quote: S })) });
export const mopup_bind = mk('mopup_bind', {
  merges: arr(obj({ into: S, members: arr(S), why: S, quote: S })),
  parents: arr(obj({ slug: S, building: S, quote: S })),
});

// One shared schema for every single call (Wave 0 and the grouped calls) so they share one cache prefix (STEER round 2).
// The task fills only its own fields; every other list is empty and space is null.
export const single = mk('single', {
  people: roster_people.schema.properties.people, buildings: roster_places.schema.properties.buildings, lanes: lane_pool.schema.properties.lanes,
  space: { anyOf: [grouped_a.schema.properties.space, { type: 'null' }] },
  ...Object.fromEntries(['genre', 'theme', 'setting', 'era', 'principles', 'tone'].map(k => [k, grouped_a.schema.properties[k]])),
  ...grouped_b.schema.properties, events: grouped_c.schema.properties.events,
  // TASK time_of_day: change points only (starts_tp + the time of day that holds from there until the next change)
  time_of_day: arr(obj({ starts_tp: S, time_of_day: S, basis: en('stated', 'inferred'), quote: S })),
});
