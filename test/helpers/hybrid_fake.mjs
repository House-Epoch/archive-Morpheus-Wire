// The hybrid build's stand-in model (tests only): answers every hybrid task with schema-shaped JSON. SCRIPT is the fixture
// source those answers fit.
import fs from 'node:fs';

export const SCRIPT = fs.readFileSync(new URL('../fixtures/theres_something_about_julie.txt', import.meta.url), 'utf8').replace(/\r\n/g, '\n');

const pad = n => String(n).padStart(4, '0');
const V = { v: 'x', basis: 'evidence', quote: 'q' };
const item = (extra = {}) => ({ name: 'n', spans: '0001-0004', involves: ['P01'], ...extra });
const walls = { '000': 'a', '060': 'b', '120': 'c', '180': 'd', '240': 'e', '300': 'f' };
const single = o => ({ people: [], buildings: [], lanes: [], space: null, genre: [], theme: [], setting: [], era: [], principles: [], tone: [], world: [], existence: [], advancements: [], events: [], time_of_day: [], ...o });
const grouped = names => Object.fromEntries(names.map(k => [k, [{ name: 'n', description: 'd', time_points: '0001-0004', quote: 'q' }]]));
const singleBack = o => ({ goals: [], conflicts: [], arcs: [], plot: [], perspective: [], narrator: [], relationships: [], motifs: [], factions: [], narratives: [], information: [], character_interior: [], color: [], sound: [], ambience: [], progression: [], ...o });
const answer = task => {
  const t = task.split('\n')[0].replace('TASK ', '');
  switch (t) {
    case 'roster_people': return single({ people: [{ name: 'Anna', kind: 'person', aka: [], first_tp: '0001', persona_of: null }] });
    case 'roster_places': return single({ buildings: [{ building: 'House', scale: 'building', int_ext: 'INT', first_tp: '0001', walls: null, rooms: [{ room: 'Kitchen', int_ext: 'INT', first_tp: '0001', walls }] }] });
    case 'lane_pool': return single({ lanes: [{ name: 'Main', period: 'now', order: 1, kind: 'main', first_tp: '0001' }] });
    case 'grouped_a': return single({ space: { name: 'sp', reach: 'r', quote: 'q' }, ...grouped(['genre', 'theme', 'setting', 'era', 'principles', 'tone']) });
    case 'grouped_b': return single(grouped(['world', 'existence', 'advancements']));
    case 'grouped_c': return single({ events: [{ name: 'e', summary: 's', time_points: '0001-0004', involves: ['P01'], quote: 'q' }] });
    case 'time_of_day': return single({ time_of_day: [{ starts_tp: '0001', time_of_day: 'morning', basis: 'stated', quote: 'q' }] });
    case 'time_graph': return { answers: task.match(/time points: ([\d, ]+)/)[1].split(',').map(s => s.trim()).filter(Boolean).map(tp => ({ tp, location: { handle: 'L02', new_place: null, int_ext: 'INT' },
      characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: true, doing: 'talks' }], mentioned: [],
      props: [{ ref: 'lamp', name: 'Lamp', held_by: 'P01' }], wardrobe: [{ who: 'P01', wearing: 'red coat' }], dialogue: [{ speaker: 'P01', line: 'hi' }],
      action: 'She walks.', camera: { shot: 'medium', angle: 'eye level', move: 'static', subject: null }, narrative_voice: 'calm', story_time: 'S1' })) };
    case 'culture': return { cultures: [{ name: 'c', world: 'n', description: 'd', members: ['P01'], time_points: '0001-0004', quote: 'q' }] };
    case 'mopup_bind': return { merges: [], parents: [] };
    case 'enrich_entity': return { id: 'P01', count: 1, identity: Object.fromEntries(['gender', 'age', 'build', 'height', 'face', 'hair', 'skin', 'eyes', 'marks', 'voice'].map(k => [k, V])),
      wardrobe: [{ state: 'coat', occasion: 'daily', starts_tp: '0001', cause: 'start', headwear: V, top: V, bottoms: V, footwear: V, carried: [], condition: 'new' }] };
    case 'enrich_prop': return { id: 'prop.lamp', look: V, owner: 'P01', states: [] };
    case 'enrich_building': return { id: 'L01', facing: 'north', door_plan: [], exterior: null, main_space: null, rooms: [] };
    case 'l5_story': return singleBack({ goals: [item({ who: 'P01', want: 'w' })], conflicts: [item({ sides: 's', over: 'o' })], arcs: [item({ who: 'P01', start: 'a', turn: 'b', turn_tp: '0002', end: 'c' })], plot: [item({ beat: 'b', summary: 's' })] });
    case 'l5_frame': return singleBack({ perspective: [item({ whose: 'w', how: 'h' })], narrator: [item({ who: 'P01', mode: 'm' })], relationships: [item({ a: 'P01', b: 'L02', bond: 'b', change: 'c' })], motifs: [item({ what: 'w', meaning: 'm' })],
      factions: [item({ members: ['P01'], aim: 'a' })], narratives: [item({ thread: 't', summary: 's' })], information: [item({ what: 'w', learned_by: 'P01', from: 'f' })] });
    case 'l5_interior': return singleBack({ character_interior: [item({ who: 'P01', backstory: 'b', hides: 'h', believes: 'b', fears: 'f' })] });
    case 'l6_pre_storyboard': return singleBack({ color: [item({ palette: ['red'], where: 'w' })], sound: [item({ effects: 'e', music: 'm' })], ambience: [item({ place: 'L02', tone: 't' })], progression: [item({ movement: 'm', change: 'c' })] });
    case 'staging': {
      const [a, b] = task.match(/board (\d+)-?(\d+)?/).slice(1).map(Number);
      return { frames: Array.from({ length: (b || a) - a + 1 }, (_, i) => ({ tp: pad(a + i), place: 'L02', faces: '000', shot: 'medium', angle: 'eye level', why: 'w',
        visible: [{ id: 'P01', screen: 'left', depth: 'mid', facing: 'f', posture: 'p' }], props: ['lamp'], background: 'bg', look: { color: 'c', sound: 's', ambience: 'a' } })) };
    }
    default: throw new Error('fake has no answer for ' + t);
  }
};

export const fakeModel = log => async args => { log.push(args); return { text: JSON.stringify(answer(args.prompt)), input: 2000, output: 200, cached: 1500 }; };
