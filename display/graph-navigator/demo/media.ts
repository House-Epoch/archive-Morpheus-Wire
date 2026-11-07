// A small pictured story for the standalone demo (open /?demo=media): characters with identity pictures, locations in their own
// aspect ratio (one 9:16), time points with storyboard media, plain props, themes, dialogue, and time point notes (never shown).
import type { Graph, GEdge, GNode, TimePoint } from '../src/index';

const pic = (name: string) => new URL(`./media/${name}.webp`, import.meta.url).href;

// Storyboard heights at 1024 px wide (each keeps its own aspect ratio).
const BOARD_H: Record<number, number> = { 1: 454, 2: 573, 3: 585, 4: 456, 5: 542, 6: 477 };

const SCENES: { label: string; at: string; board?: number; who: string[]; lines?: [string, string][]; props?: string[] }[] = [
  { label: 'EXT. COAST ROAD - DUSK', at: 'loc_coast_road', board: 1, who: ['cast_mara'], props: ['prop_car'] },
  { label: 'INT. MARA\'S CAR - DUSK', at: 'loc_coast_road', board: 2, who: ['cast_mara'], lines: [['cast_mara', 'Another mile and the road just ends at the water.']] },
  { label: 'EXT. COAST ROAD - NIGHT', at: 'loc_coast_road', who: ['cast_mara'], props: ['prop_car'] },
  { label: 'EXT. HEADLAND - NIGHT', at: 'loc_lighthouse', board: 3, who: ['cast_mara'], lines: [['cast_mara', 'Hello? Mr. Hargrove?']] },
  { label: 'INT. LIGHTHOUSE STAIR - NIGHT', at: 'loc_stair', who: ['cast_mara', 'cast_elias'], lines: [['cast_elias', 'Nobody climbs these stairs without a reason.'], ['cast_mara', 'The harbour office sent me.']] },
  { label: 'INT. KEEPER\'S ROOM - NIGHT', at: 'loc_keepers_room', board: 4, who: ['cast_elias', 'cast_mara'], props: ['prop_logbook'], lines: [['cast_elias', 'Forty years of weather in this book.'], ['cast_mara', 'And one night missing.']] },
  { label: 'INT. KEEPER\'S ROOM - LATER', at: 'loc_keepers_room', who: ['cast_elias', 'cast_mara'], props: ['prop_logbook', 'prop_key'], lines: [['cast_elias', 'Take the key. I will not go down there again.']] },
  { label: 'INSERT - THE BRASS KEY', at: 'loc_keepers_room', board: 5, who: ['cast_mara'], props: ['prop_key'] },
  { label: 'EXT. HARBOUR - NIGHT', at: 'loc_harbor', board: 6, who: ['cast_mara', 'cast_ines'], lines: [['cast_ines', 'You found him, then.'], ['cast_mara', 'He found me.']] },
  { label: 'EXT. HARBOUR PIER - NIGHT', at: 'loc_harbor', who: ['cast_ines', 'cast_mara'], props: ['prop_key'], lines: [['cast_ines', 'That key opens the old boathouse.']] },
  { label: 'INT. BOATHOUSE - NIGHT', at: 'loc_boathouse', who: ['cast_ines', 'cast_mara'], props: ['prop_key', 'prop_lantern'], lines: [['cast_mara', 'Someone has been living here.']] },
  { label: 'INT. BOATHOUSE - CONTINUOUS', at: 'loc_boathouse', who: ['cast_mara'], props: ['prop_lantern', 'prop_logbook'] },
  { label: 'EXT. HEADLAND - DAWN', at: 'loc_lighthouse', who: ['cast_elias', 'cast_mara', 'cast_ines'], lines: [['cast_elias', 'The light was never for the ships.'], ['cast_ines', 'Then who was it for?']] },
  { label: 'EXT. COAST ROAD - MORNING', at: 'loc_coast_road', who: ['cast_mara'], props: ['prop_car'] },
];

// One time point = 25 tokens = 7.5 s.
const SECONDS_PER_TIME_POINT = 7.5;

export function mediaStory(): Graph {
  const timepoints: TimePoint[] = SCENES.map((s, i) => ({
    id: `tp_${String(i + 1).padStart(2, '0')}`, index: i, label: s.label, start: i * SECONDS_PER_TIME_POINT, end: (i + 1) * SECONDS_PER_TIME_POINT,
    ...(s.board ? { thumbnail_url: pic(`board-${s.board}`), thumbnail_ratio: 1024 / BOARD_H[s.board] } : {}),
  }));
  const nodes: GNode[] = [
    { id: 'cast_mara', type: 'L4.CAST', label: 'Mara Quill', thumbnail_url: pic('mara'), thumbnail_ratio: 467 / 640 },
    { id: 'cast_elias', type: 'L4.CAST', label: 'Elias Hargrove', thumbnail_url: pic('elias'), thumbnail_ratio: 467 / 640 },
    { id: 'cast_ines', type: 'L4.CAST', label: 'Dr. Ines Vale', thumbnail_url: pic('ines'), thumbnail_ratio: 467 / 640 },
    { id: 'loc_coast_road', type: 'L4.LOCATION', label: 'Coast Road', thumbnail_url: pic('coast-road'), thumbnail_ratio: 768 / 439 },
    { id: 'loc_lighthouse', type: 'L4.LOCATION', label: 'Hargrove Light', thumbnail_url: pic('lighthouse'), thumbnail_ratio: 768 / 439 },
    { id: 'loc_stair', type: 'L4.LOCATION', label: 'Lighthouse Stair', thumbnail_url: pic('lighthouse-stair'), thumbnail_ratio: 432 / 768 },
    { id: 'loc_keepers_room', type: 'L4.LOCATION', label: 'Keeper\'s Room' },
    { id: 'loc_harbor', type: 'L4.LOCATION', label: 'Harbour', thumbnail_url: pic('harbor'), thumbnail_ratio: 768 / 439 },
    { id: 'loc_boathouse', type: 'L4.LOCATION', label: 'Old Boathouse' },
    { id: 'prop_car', type: 'L4.PROP', label: 'Mara\'s car' },
    { id: 'prop_logbook', type: 'L4.PROP', label: 'Keeper\'s logbook' },
    { id: 'prop_key', type: 'L4.PROP', label: 'Brass key' },
    { id: 'prop_lantern', type: 'L4.PROP', label: 'Storm lantern' },
    { id: 'wardrobe_oilskin', type: 'L4.WARDROBE', label: 'Oilskin coat' },
    { id: 'action_climb', type: 'L6.ACTION', label: 'Mara climbs the stair' },
    { id: 'tod_dusk', type: 'L1.TIME_OF_DAY', label: 'Dusk' },
    { id: 'tod_night', type: 'L1.TIME_OF_DAY', label: 'Night' },
    { id: 'tod_dawn', type: 'L1.TIME_OF_DAY', label: 'Dawn' },
    { id: 'theme_isolation', type: 'L2.THEME', label: 'Isolation' },
    { id: 'theme_inheritance', type: 'L2.THEME', label: 'What we inherit' },
    { id: 'arc_mara', type: 'L5.ARC', label: 'Mara learns the truth' },
  ];
  const edges: GEdge[] = [];
  const link = (source: string, target: string, kind: string) => edges.push({ source, target, kind });
  link('loc_stair', 'loc_lighthouse', 'inside'); link('loc_keepers_room', 'loc_lighthouse', 'inside');
  link('cast_elias', 'theme_isolation', 'expresses'); link('cast_mara', 'theme_inheritance', 'expresses');
  link('wardrobe_oilskin', 'cast_elias', 'worn_by'); link('action_climb', 'cast_mara', 'done_by');
  for (const tp of ['tp_05', 'tp_06', 'tp_07']) link('wardrobe_oilskin', tp, 'time_point');
  link('action_climb', 'tp_05', 'time_point');
  link('arc_mara', 'cast_mara', 'follows'); link('arc_mara', 'theme_inheritance', 'develops');
  link('loc_lighthouse', 'theme_isolation', 'expresses'); link('prop_key', 'theme_inheritance', 'symbolises');
  let line = 0;
  SCENES.forEach((s, i) => {
    const tp = timepoints[i].id;
    link(s.at, tp, 'time_point');
    for (const who of s.who) link(who, tp, 'time_point');
    for (const p of s.props ?? []) link(p, tp, 'time_point');
    link(/DUSK/.test(s.label) ? 'tod_dusk' : /DAWN|MORNING/.test(s.label) ? 'tod_dawn' : 'tod_night', tp, 'time_point');
    if (i % 4 === 0) link('theme_isolation', tp, 'time_point');
    if (s.props?.includes('prop_key') || s.who.length > 2) link('theme_inheritance', tp, 'time_point');
    if (s.who.includes('cast_mara') && i % 3 === 0) link('arc_mara', tp, 'time_point');
    for (const [who, text] of s.lines ?? []) {
      const id = `dlg_${++line}`;
      nodes.push({ id, type: 'L6.DIALOGUE', label: text });
      link(id, tp, 'time_point'); link(id, who, 'spoken_by');
    }
    // The model's working note for each time point: never shown on the navigator.
    nodes.push({ id: `${tp}_note`, type: 'L6.TP_NOTE', label: `Time point ${i + 1} notes` });
    link(`${tp}_note`, tp, 'time_point');
  });
  return { project: { id: 'keepers-light', name: 'The Keeper\'s Light' }, timepoints, nodes, edges };
}
