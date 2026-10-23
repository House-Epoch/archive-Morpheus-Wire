import test from 'node:test';
import assert from 'node:assert/strict';
import { GraphNoteLoop, buildSchemaLines, toForms, mergeUpdate, linkEntries } from './graph-note.mjs';

const DAG = { kinds: {
  time: { level: 1, born_from: [], description: 'When.' }, theme: { level: 1, born_from: [], description: 'Meaning.' },
  setting: { level: 2, born_from: ['time'], description: 'Where and when in general.' },
  events: { level: 3, born_from: ['setting'], description: 'What happens.' },
  characters: { level: 4, born_from: ['events', 'characters'], description: 'People.' },
  locations: { level: 4, born_from: ['setting'], description: 'Places.' },
  goals: { level: 5, born_from: ['characters'], description: 'Wants.' },
  action: { level: 6, born_from: ['characters', 'locations'], description: 'Doings.' },
  dialogue: { level: 6, born_from: ['characters'], description: 'Lines.' },
} };
const LEVEL_OF = k => DAG.kinds[k].level;

/** In-memory Story Atom: graph read, change with version checks, add_source. Logs every call. */
function fakeSA({ nodes = [], time_points } = {}) {
  const g = { time_points: time_points ?? [1, 2, 3].map(i => ({ id: 'time_point_000' + i, order: i, text: 'Text ' + i })), nodes: [], parents: {}, semantic: [], seq: 0 };
  const calls = [];
  const create = (kind, e) => {
    const id = kind + '_' + (++g.seq);
    g.nodes.push({ id, kind, level: LEVEL_OF(kind), name: e.name, version: 1, description: e.description ?? '', fields: Object.fromEntries(Object.entries(e).filter(([k]) => !['name', 'description', 'born_from', 'time_points', 'confidence'].includes(k))), time_points: e.time_points ?? [], confidence: e.confidence ?? null });
    g.parents[id] = [];
    return id;
  };
  for (const n of nodes) { const id = create(n.kind, n); Object.assign(g.nodes.find(x => x.id === id), n.set ?? {}); if (n.born_from) g.parents[id] = n.born_from; }
  const idByRef = (ref, made) => g.nodes.find(n => n.id === ref)?.id ?? made.get(ref) ?? null;
  return {
    g, calls,
    async call(name, args) {
      calls.push({ name, args: JSON.parse(JSON.stringify(args)) });
      if (name === 'story_atom_graph') return { structuredContent: { time_points: g.time_points, nodes: g.nodes.map(n => ({ ...n })), parents: g.parents, semantic: g.semantic, counts: { nodes: g.nodes.length } } };
      if (name === 'story_atom_add_source') {
        const base = g.time_points.length;
        for (const [i, t] of args.text.split('\n').entries()) g.time_points.push({ id: 'time_point_' + String(base + i + 1).padStart(4, '0'), order: base + i + 1, text: t });
        return { structuredContent: { run: null } };
      }
      if (name === 'story_atom_change') {
        let written = 0; const rejected = [];
        const made = new Map();
        for (const [kind, entries] of Object.entries(args.forms)) {
          for (const e of entries) {
            if (kind === 'semantic_relation') {
              const src = g.nodes.find(n => n.id === e.node);
              if (!src || src.version !== e.expected_version || !g.nodes.some(n => n.id === e.target)) { rejected.push({ entry: e }); continue; }
              g.semantic.push({ node: e.node, relation: e.relation, target: e.target, time_points: e.time_points, position: e.position }); src.version++; written++;
            } else if (kind === 'time_point') {
              const tp = g.time_points.find(t => t.id === e.time_point); if (!tp) { rejected.push({ entry: e }); continue; }
              Object.assign(tp, e); written++;
            } else if (e.node) {
              const n = g.nodes.find(x => x.id === e.node);
              if (!n || n.version !== e.expected_version) { rejected.push({ entry: e }); continue; }
              if ('description' in e) n.description = e.description;
              if ('born_from' in e) g.parents[n.id] = e.born_from;
              for (const [k, v] of Object.entries(e)) if (!['node', 'expected_version', 'description', 'born_from'].includes(k)) n.fields[k] = v;
              n.version++; written++;
            } else {
              const id = create(kind, e); made.set(e.name, id);
              g.parents[id] = (e.born_from ?? []).map(r => idByRef(r, made)).filter(Boolean); written++;
            }
          }
        }
        return { structuredContent: { written, rejected } };
      }
      throw new Error('unexpected tool ' + name);
    },
  };
}
const memStore = () => ({ data: null, async load() { return this.data ? JSON.parse(JSON.stringify(this.data)) : null; }, async save(s) { this.data = JSON.parse(JSON.stringify(s)); } });
const levelOf = system => Number(/GRAPH NOTE, LEVEL (\d)/.exec(system)?.[1]);
const reply = obj => ({ text: JSON.stringify(obj), input: 100, output: 50 });
const CONFIG = { provider: 'test', repairModel: 'm', repairMaxTokens: 1000, addSourcePollMs: 0, sleep: async () => {} };

function make({ sa = fakeSA(), script, store = memStore(), config = CONFIG } = {}) {
  const rows = [], events = [], asks = [];
  let active = 0, overlap = 0;
  const ask = async args => {
    active++; overlap = Math.max(overlap, active);
    try {
      const level = levelOf(args.system);
      asks.push(Number.isNaN(level) ? 'inbox' : level);
      return await script({ ...args, level, body: JSON.parse(args.prompt) });
    } finally { active--; }
  };
  const loop = new GraphNoteLoop({ project: 'project_x', client: sa, ask, config, record: async r => { rows.push(r); }, report: e => events.push(e), store, levelDag: DAG });
  return { loop, sa, rows, events, asks, store, overlap: () => overlap };
}

test('levels run 1..6 strictly one at a time, in order', async () => {
  const t = make({ script: async ({ level }) => reply({ add: [{ kind: Object.keys(DAG.kinds).find(k => LEVEL_OF(k) === level), name: 'Node L' + level, description: 'd', time_points: ['time_point_0001'] }], notes: 'n' + level }) });
  await t.loop.start();
  await t.loop.idle();
  assert.deepEqual(t.asks, [1, 2, 3, 4, 5, 6]);
  assert.equal(t.overlap(), 1);
  assert.deepEqual(t.loop.status().completed.map(c => c.level), [1, 2, 3, 4, 5, 6]);
  assert.equal(t.sa.g.nodes.length, 6);
  const levelRows = t.rows.filter(r => r.kind === 'graph_note_level');
  assert.equal(levelRows.length, 6);
  assert.equal(levelRows[0].added, 1);
  assert.equal(levelRows[0].tokens, 150);
  assert.deepEqual(t.rows.filter(r => r.kind === 'model').map(r => r.stage), ['L1', 'L2', 'L3', 'L4', 'L5', 'L6'].map(l => 'graph_note_' + l));
  assert.equal(t.loop.status().running, false);
  // start() again is idempotent: nothing re-runs
  await t.loop.start(); await t.loop.idle();
  assert.equal(t.asks.length, 6);
});

test('updates are append only, inferred is marked, no node_retire is ever sent', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'], set: { fields: { appearance: '', marks: ['scar'] } } }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa, script: async ({ level }) => level !== 4 ? reply({}) : reply({
    add: [{ kind: 'characters', name: 'Old Pilot', description: 'Mara later.', time_points: ['time_point_0002'], born_from: ['Mara', mara, 'unknown thing'], inferred: true, based_on: [mara, 'time_point_0002'] },
      { kind: 'locations', name: 'Hangar', description: 'Big.', time_points: ['time_point_0001'], confidence: 0.9 }],
    update: [{ node: mara, add_description: 'Flies at night.', add_born_from: [], fields: { appearance: 'tall', marks: ['scar', 'tattoo'] }, inferred: true, based_on: ['time_point_0003'] }],
    links: [{ node: mara, relation: 'involves', target: 'Hangar', time_points: ['time_point_0001'] }, { node: mara, relation: 'involves', target: 'nobody', time_points: [] }],
  }) });
  await t.loop.start(); await t.loop.idle();
  const n = id => t.sa.g.nodes.find(x => x.id === id);
  assert.equal(n(mara).description, 'A pilot. [inferred from: time_point_0003] Flies at night.');
  assert.deepEqual(n(mara).fields.marks, ['scar', 'tattoo']);
  assert.equal(n(mara).fields.appearance, 'tall');
  const old = t.sa.g.nodes.find(x => x.name === 'Old Pilot');
  assert.ok(old.description.startsWith('[inferred from: ' + mara + ', time_point_0002] '));
  assert.equal(old.confidence, 0.5);
  assert.deepEqual(t.sa.g.parents[old.id], [mara]); // unknown thing dropped, Mara by name and id deduped
  assert.equal(t.sa.g.nodes.find(x => x.name === 'Hangar').confidence, 0.9);
  assert.equal(t.sa.g.semantic.length, 1); // the invalid target was skipped
  const lvl = t.rows.find(r => r.kind === 'graph_note_level' && r.level === 4);
  assert.equal(lvl.inferred, 2); assert.equal(lvl.links, 1); assert.equal(lvl.updated, 1); assert.equal(lvl.added, 2);
  assert.equal(JSON.stringify(t.sa.calls).includes('node_retire'), false);
  // updates and semantic facts for the same node are separate calls
  const changes = t.sa.calls.filter(c => c.name === 'story_atom_change').map(c => Object.keys(c.args.forms));
  assert.ok(changes.every(keys => !(keys.includes('semantic_relation') && keys.length > 1)));
});

test('an inbox note during a level is triaged at the boundary and its levels join the upward walk (lowest level first)', async () => {
  let loopRef;
  const t = make({ script: async ({ level, body }) => {
    if (Number.isNaN(level)) return reply({ items: [{ inbox: 'inbox_1', levels: [4, 2, 4, 9], about: [], why: 'w' }], placements: [] });
    if (level === 2 && !loopRef.sent) { loopRef.sent = true; assert.equal(await loopRef.loop.inbox({ kind: 'note', text: 'Mara is left handed' }), 'inbox_1'); }
    if (level === 4) assert.equal(body.inbox.length, 1); // routed to level 4
    return reply({});
  } });
  loopRef = t;
  await t.loop.start(); await t.loop.idle();
  assert.deepEqual(t.asks, [1, 2, 'inbox', 2, 3, 4, 5, 6]);
  const item = t.loop.status().inbox[0];
  assert.equal(item.status, 'applied');
  assert.deepEqual(item.levels, [2, 4]);
  const ev = t.events.find(e => e.event === 'inbox_requeued');
  assert.deepEqual(ev.levels, [2, 4]); assert.deepEqual(ev.inbox, ['inbox_1']);
  assert.equal(t.overlap(), 1);
  const reasons = t.loop.status().completed.map(c => c.level + ':' + c.reason);
  assert.ok(reasons.includes('2:inbox:inbox_1'));
  assert.ok(reasons.includes('4:mvg_full_pass;inbox:inbox_1'));
});

test('added source: time points are filled, dialogue and actions are written with their owners', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', time_points: ['time_point_0001'] }, { kind: 'locations', name: 'Hangar', time_points: ['time_point_0001'] }] });
  const [mara, hangar] = sa.g.nodes.map(n => n.id);
  const t = make({ sa, script: async ({ level, body }) => {
    if (!Number.isNaN(level)) return reply({});
    const tp = body.new_time_points[0].id;
    return reply({ items: [{ inbox: 'inbox_1', levels: [], why: 'source' }], placements: [{ time_point: tp, characters: [mara], locations: [hangar], props: [], new_nodes: [{ kind: 'characters', name: 'Kell' }], dialogue: [{ text: 'Run!', speaker: mara, off_screen: true }], action: [{ text: 'Kell leaves', done_by: [] }], time_of_day: 'night' }] });
  } });
  await t.loop.inbox({ kind: 'source', text: 'Mara shouts Run.' });
  await t.loop.idle();
  assert.equal(sa.g.time_points.length, 4);
  const tp = sa.g.time_points[3];
  assert.equal(tp.location, hangar); assert.equal(tp.time_of_day, 'night');
  const kell = sa.g.nodes.find(n => n.name === 'Kell');
  assert.deepEqual(tp.cast, [mara, kell.id]);
  const line = sa.g.nodes.find(n => n.kind === 'dialogue');
  assert.equal(line.description, 'Run!');
  assert.deepEqual(sa.g.semantic, [{ node: line.id, relation: 'spoken_by', target: mara, time_points: [tp.id], position: 'off_screen' }]);
  assert.equal(t.loop.status().inbox[0].status, 'applied');
  assert.equal(t.loop.status().queue.length, 0);
  assert.equal(t.asks.filter(a => typeof a === 'number').length, 0); // no levels were listed, none ran
});

test('state persists and a restarted loop resumes the interrupted level and the rest', async () => {
  const store = memStore();
  let snapshot;
  const first = make({ store, script: async ({ level }) => { if (level === 3 && !snapshot) snapshot = JSON.parse(JSON.stringify(store.data)); return reply({}); } });
  await first.loop.start(); await first.loop.idle();
  assert.equal(snapshot.current.level, 3); assert.deepEqual(snapshot.queue.map(q => q.level), [4, 5, 6]); assert.deepEqual(snapshot.completed.map(c => c.level), [1, 2]);
  const store2 = memStore(); store2.data = snapshot;
  const second = make({ store: store2, script: async () => reply({}) });
  await second.loop.start(); await second.loop.idle();
  assert.deepEqual(second.asks, [3, 4, 5, 6]);
  assert.deepEqual(second.loop.status().completed.map(c => c.level), [1, 2, 3, 4, 5, 6]);
});

test('a failed model call marks the level failed and the loop goes on; transport failures retry once', async () => {
  let transport = 0;
  const t = make({ script: async ({ level }) => {
    if (level === 1) throw new Error('boom');
    if (level === 2 && transport++ === 0) throw Object.assign(new Error('net'), { transport: true });
    return reply({});
  } });
  await t.loop.start(); await t.loop.idle();
  assert.deepEqual(t.asks, [1, 2, 2, 3, 4, 5, 6]);
  const s = t.loop.status();
  assert.deepEqual(s.failed.map(f => f.level), [1]);
  assert.match(s.last_error, /boom/);
  assert.deepEqual(s.completed.map(c => c.level), [2, 3, 4, 5, 6]);
  assert.match(t.rows.find(r => r.kind === 'graph_note_level' && r.level === 1).error, /boom/);
});

test('a kind with more than the part size of existing nodes runs in sequential parts within the level', async () => {
  const nodes = Array.from({ length: 5 }, (_, i) => ({ kind: 'characters', name: 'C' + i, time_points: ['time_point_0001'] }));
  const sa = fakeSA({ nodes });
  const seen = [];
  const t = make({ sa, config: { ...CONFIG, graphNotePartSize: 2 }, script: async ({ level, body }) => { if (level === 4) seen.push(body.graph.level_nodes.map(n => n.name)); return reply({}); } });
  await t.loop.start(); await t.loop.idle();
  assert.deepEqual(seen, [['C0', 'C1'], ['C2', 'C3'], ['C4']]);
  assert.equal(t.overlap(), 1);
  assert.equal(t.rows.filter(r => r.kind === 'graph_note_level').length, 6);
});

test('helpers: schema lines, mergeUpdate, toForms, linkEntries', () => {
  assert.equal(buildSchemaLines(DAG, 2), 'setting: Where and when in general. | parents: time');
  assert.match(buildSchemaLines(DAG, 1), /^time: When\. \| parents: none\ntheme:/);
  const ex = { id: 'n1', version: 3, description: 'A.', born_from: ['p1'], fields: { x: '', list: ['a'] } };
  assert.deepEqual(mergeUpdate(ex, { add_description: 'B.', add_born_from: ['p1', 'p2'], fields: { x: 'v', list: ['a', 'b'], keep: 'k' } }),
    { node: 'n1', expected_version: 3, description: 'A. B.', born_from: ['p1', 'p2'], x: 'v', list: ['a', 'b'], keep: 'k' });
  assert.equal(mergeUpdate(ex, { add_description: 'A.', add_born_from: ['p1'], fields: { list: ['a'] } }), null);
  assert.equal(mergeUpdate({ ...ex, fields: { x: 'set' } }, { fields: { x: 'other' } }), null); // never overwrites a filled field
  const graph = { time_points: [{ id: 'tp1' }], nodes: [{ id: 'c1', kind: 'characters', name: 'Mara', version: 1, time_points: ['tp1'] }], semantic: [] };
  const f = toForms({ add: [{ kind: 'characters', name: 'mara', description: 'dup' }, { kind: 'characters', name: 'Kay', born_from: ['Mara'] }, { kind: 'characters', name: 'Kay2', born_from: ['Kay'] }, { kind: 'goals', name: 'g' }] }, graph, { kinds: new Set(['characters']) });
  assert.equal(f.forms.characters.length, 2); assert.deepEqual(f.forms.characters[0].born_from, ['c1']); assert.deepEqual(f.forms.characters[1].born_from, ['Kay']);
  assert.equal(f.updates.length, 1); assert.equal(f.updates[0].node, 'c1'); assert.equal(f.skipped.add, 1);
  const l = linkEntries([{ node: 'c1', relation: 'involves', target: 'c1' }, { node: 'c1', relation: 'involves', target: 'zzz' }], graph);
  assert.equal(l.entries.length, 0); assert.equal(l.skipped, 2);
});
