import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const { GraphNoteLoop, buildSchemaLines, toForms, mergeUpdate, linkEntries, graphNoteTier1s } = await import('./graph-note.mjs');
const { loadDefs, hash } = await import('./schema.mjs');
const defs = await loadDefs();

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
const LEVEL_OF = k => DAG.kinds[k]?.level ?? 4;   // information (L4) is not in this test DAG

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
              for (const [k, v] of Object.entries(e)) if (!['node', 'expected_version', 'description', 'born_from'].includes(k)) n.fields[k] = k === 'notes' ? [n.fields.notes, v].filter(Boolean).join('\n') : v;   // notes are appended on update (Story Atom)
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
      return await script({ ...args, level, body: JSON.parse(args.messages.at(-1).content) });
    } finally { active--; }
  };
  const loop = new GraphNoteLoop({ project: 'project_x', client: sa, ask, config, record: async r => { rows.push(r); }, report: e => events.push(e), store, levelDag: DAG, defs });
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
    add: [{ kind: 'characters', name: 'Mara Later', description: 'Mara later.', time_points: ['time_point_0002'], born_from: ['Mara', mara, 'unknown thing'], inferred: true, based_on: [mara, 'time_point_0002'] },
      { kind: 'locations', name: 'Hangar', description: 'Big.', time_points: ['time_point_0001'], confidence: 0.9 }],
    update: [{ node: mara, add_description: 'Flies at night.', add_born_from: [], fields: { appearance: 'tall', marks: ['scar', 'tattoo'] }, inferred: true, based_on: ['time_point_0003'] }],
    links: [{ node: mara, relation: 'positioned_at', target: 'Hangar', time_points: ['time_point_0001'] }, { node: mara, relation: 'positioned_at', target: 'nobody', time_points: [] }],
  }) });
  await t.loop.start(); await t.loop.idle();
  const n = id => t.sa.g.nodes.find(x => x.id === id);
  assert.equal(n(mara).description, 'A pilot. [inferred from: time_point_0003] Flies at night.');
  assert.deepEqual(n(mara).fields.marks, ['scar', 'tattoo']);
  assert.equal(n(mara).fields.appearance, 'tall');
  const old = t.sa.g.nodes.find(x => x.name === 'Mara Later');
  assert.ok(old.description.startsWith('[inferred from: ' + mara + ', time_point_0002] '));
  assert.equal(old.confidence, 0.5);
  assert.deepEqual(t.sa.g.parents[old.id], [mara]); // Mara by name and id deduped
  assert.equal(old.fields.notes, 'born_from: unknown thing (kept: text landing, no target)');   // the parent that is no node is text in notes, not dropped
  assert.equal(t.sa.g.nodes.find(x => x.name === 'Hangar').confidence, 0.9);
  assert.equal(t.sa.g.semantic.length, 1); // the link to 'nobody' has no target node: it is text on the source node
  assert.equal(n(mara).fields.notes, 'positioned_at: nobody');
  const lvl = t.rows.find(r => r.kind === 'graph_note_level' && r.level === 4);
  assert.equal(lvl.inferred, 2); assert.equal(lvl.links, 1); assert.equal(lvl.updated, 1); assert.equal(lvl.added, 2);
  assert.equal(lvl.skipped, 0); assert.equal(lvl.prevalidate_skipped, 0); assert.equal(lvl.notes_written, 2);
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
  const t = make({ sa, config: { ...CONFIG, graphNotePartSize: 2 }, script: async ({ level, body }) => { if (level === 4) seen.push(body.level_nodes.map(n => n.name)); return reply({}); } });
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
  assert.deepEqual(mergeUpdate({ ...ex, fields: { x: 'set' } }, { fields: { x: 'other' } }), { node: 'n1', expected_version: 3, x: 'other', notes: 'x (replaced, previous value): set' }); // directive 69: latest wins, the new value is written and the previous one stays as text
  const graph = { time_points: [{ id: 'tp1' }], nodes: [{ id: 'c1', kind: 'characters', name: 'Mara', version: 1, time_points: ['tp1'] }], semantic: [] };
  const f = toForms({ add: [{ kind: 'characters', name: 'mara', description: 'dup' }, { kind: 'characters', name: 'Mara Kay', born_from: ['Mara'] }, { kind: 'characters', name: 'Mara Kay Jr', born_from: ['Mara Kay'] }, { kind: 'goals', name: 'g' }] }, graph, { kinds: new Set(['characters']) });
  assert.equal(f.forms.characters.length, 2); assert.deepEqual(f.forms.characters[0].born_from, ['Mara']); assert.deepEqual(f.forms.characters[1].born_from, ['Mara Kay']);
  assert.equal(f.updates.length, 1); assert.equal(f.updates[0].node, 'c1'); assert.deepEqual(f.skipped, { add: 0, update: 0, link: 0 });
  assert.equal(f.forms.goals.length, 1, 'a kind outside the level is still sent');
  assert.equal(f.forms.goals[0].notes, 'name: g');
  const dupe = toForms({ add: [{ kind: 'characters', name: 'Zed', description: 'one' }, { kind: 'characters', name: 'zed', description: 'two', fields: { mood: 'tense', appearance: 'tall' } }] }, graph, { kinds: new Set(['characters']), dag: defs });
  assert.equal(dupe.forms.characters.length, 1); assert.equal(dupe.forms.characters[0].notes, 'Also written: two\nmood: tense\nappearance: tall');
  const l = linkEntries([{ node: 'c1', relation: 'involves', target: 'c1' }, { node: 'c1', relation: 'involves', target: 'zzz' }, { node: 'ghost', relation: 'involves', target: 'zzz' }], graph);
  assert.equal(l.entries.length, 0); assert.equal(l.skipped, 0);
  assert.deepEqual(l.notes, [{ node: 'c1', line: 'involves: Mara' }, { node: 'c1', line: 'involves: zzz' }]);
  assert.equal(l.unattached.length, 1, 'a link with neither end a node has nothing to ride on and is returned for the record');
});

// ---------------------------------------------------------------- tiered prompts, cost fields, identity, prevalidate
const cap = () => { const calls = []; return { calls, script: async a => { calls.push(a); return reply({}); } }; };
const L4 = calls => calls.filter(c => c.level === 4);

test('tier 1 is static per call type and starts with the schema block; tier 2 differs with the graph', async () => {
  const a = graphNoteTier1s(defs), b = graphNoteTier1s(defs);
  assert.deepEqual(a, b);
  assert.deepEqual(Object.keys(a), ['graph_note_L1', 'graph_note_L2', 'graph_note_L3', 'graph_note_L4', 'graph_note_L5', 'graph_note_L6', 'graph_note_inbox']);
  for (const t of Object.values(a)) assert.ok(t.startsWith('STORY ATOM SCHEMA'));
  assert.ok(a.graph_note_L4.includes('held_by') && a.graph_note_L4.includes('same_as') && !a.graph_note_L4.includes('spoken_by:'));
  assert.ok(a.graph_note_L6.includes('spoken_by'));
  const run = async nodes => { const c = cap(), t = make({ sa: fakeSA({ nodes }), script: c.script }); await t.loop.start(); await t.loop.idle(); return L4(c.calls)[0]; };
  const x = await run([{ kind: 'characters', name: 'Mara', time_points: ['time_point_0001'] }]);
  const y = await run([{ kind: 'locations', name: 'Hangar', time_points: ['time_point_0001'] }, { kind: 'characters', name: 'Kell', time_points: ['time_point_0001'] }]);
  assert.equal(x.messages[0].content, y.messages[0].content);
  assert.equal(x.messages[0].content, a.graph_note_L4);
  assert.notEqual(x.messages[1].content, y.messages[1].content);
  assert.ok(x.messages[1].content.startsWith('EXISTING NODES'));
  assert.ok(x.responseFormat.json_schema.strict);
  assert.ok(x.cacheKey.startsWith('graph_note_L4_'));
});

test('tier 2 is built once per level; tier 3 carries the changes since the snapshot', async () => {
  const nodes = Array.from({ length: 3 }, (_, i) => ({ kind: 'characters', name: 'C' + i, time_points: ['time_point_0001'] }));
  const sa = fakeSA({ nodes });
  const t = make({ sa, config: { ...CONFIG, graphNotePartSize: 2 }, script: async ({ level }) => level !== 4 ? reply({}) : reply({ add: [{ kind: 'locations', name: 'Hangar' + sa.g.seq, description: 'd', time_points: ['time_point_0001'], born_from: [] }] }) });
  const seen = [];
  const ask = t.loop.ask;
  t.loop.ask = async a => { if (a.messages[0].content.includes('LEVEL 4')) seen.push(a.messages); return ask(a); };
  await t.loop.start(); await t.loop.idle();
  assert.equal(seen.length, 2);
  assert.equal(seen[0][1].content, seen[1][1].content);
  assert.equal(JSON.parse(seen[0][2].content).changes_since_snapshot.length, 0);
  assert.equal(JSON.parse(seen[0][2].content).part.part, 1);
  const second = JSON.parse(seen[1][2].content);
  assert.equal(second.part.part, 2);
  assert.ok(second.changes_since_snapshot.some(n => n.kind === 'locations'));
});

test('the cost row carries call type, cache fields, response format, tier hashes and new vs reused counts', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa, script: async ({ level }) => level !== 4 ? reply({}) : ({ ...reply({ add: [{ kind: 'locations', name: 'Hangar', description: 'd', time_points: ['time_point_0001'] }, { kind: 'characters', name: 'Mara', description: 'dup' }],
    update: [{ node: mara, add_description: 'x' }], links: [] }), cached: 40, format: 'json_schema', cache_key: 'k' }) });
  await t.loop.start(); await t.loop.idle();
  const row = t.rows.find(r => r.kind === 'model' && r.stage === 'graph_note_L4');
  assert.equal(row.call_type, 'graph_note_L4'); assert.equal(row.cached_tokens, 40); assert.equal(row.uncached_tokens, 60);
  assert.equal(row.response_format, 'json_schema'); assert.equal(row.cache_key, 'k');
  assert.equal(row.tier1_hash, hash(graphNoteTier1s(defs).graph_note_L4)); assert.match(row.tier2_hash, /^[0-9a-f]{12}$/);
  assert.equal(row.new_nodes, 1); assert.equal(row.reused_nodes, 2);   // Hangar new; Mara by name + the update node
});

test('identity (directive 69): the model\'s persona links are written as given; no identity gate in code', async () => {
  const sa = fakeSA({ nodes: [
    { kind: 'characters', name: 'Julie', time_points: ['time_point_0001'] }, { kind: 'characters', name: 'June', time_points: ['time_point_0001'] },
    { kind: 'characters', name: 'June Bell', time_points: ['time_point_0001'] }, { kind: 'characters', name: 'An older woman', time_points: ['time_point_0001'] }] });
  const [julie, june, bell, older] = sa.g.nodes.map(n => n.id);
  const t = make({ sa, script: async ({ level }) => level !== 4 ? reply({}) : reply({
    add: [{ kind: 'characters', name: 'Officer Reed', description: 'Julie as a cop.', time_points: ['time_point_0001'], born_from: ['Julie'] }],
    update: [{ node: june, add_description: 'Julie in disguise.', add_born_from: [julie] }, { node: older, add_description: 'Is June Bell.', add_born_from: [bell] }] }) });
  await t.loop.start(); await t.loop.idle();
  // directive 69 (W69E): no identity gate in code. The model's persona links are written as given; the rule is a prompt rule
  assert.deepEqual(sa.g.parents[june], [julie]);
  const reed = sa.g.nodes.find(n => n.name === 'Officer Reed');
  assert.deepEqual(sa.g.parents[reed.id], [julie]);
  assert.deepEqual(sa.g.parents[older], [bell]);
  const lvl = t.rows.find(r => r.kind === 'graph_note_level' && r.level === 4);
  assert.equal(lvl.identity_skipped, 0); assert.equal(lvl.skipped, 0); assert.equal(lvl.prevalidate_skipped, 0);
});

test('prevalidate: a row is recorded and EVERY entry is sent; what does not fit is text in notes', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', time_points: ['time_point_0001'] }] });
  const t = make({ sa, script: async ({ level }) => level !== 4 ? reply({}) : reply({ add: [{ kind: 'locations', name: 'Hangar', description: 'ok', time_points: ['time_point_0001'], born_from: [] },
    { kind: 'locations', name: 'Pier', description: 'no time points', time_points: ['time_point_9999'], born_from: [] }] }) });
  await t.loop.start(); await t.loop.idle();
  const rowsPv = t.rows.filter(r => r.kind === 'prevalidate' && r.stage === 'graph_note_L4');
  assert.ok(rowsPv.length >= 1);
  const first = rowsPv[0];
  assert.equal(first.sent, 2); assert.equal(first.kept, 2); assert.equal(first.skipped, 0); assert.equal(first.notes_written, 1);
  assert.equal(first.level, 4);
  const sent = sa.calls.filter(c => c.name === 'story_atom_change').flatMap(c => Object.values(c.args.forms).flat());
  const pier = sent.find(e => e.name === 'Pier');
  assert.ok(pier, 'the entry with an unknown time point is sent');
  assert.deepEqual(pier.time_points, []);
  assert.equal(pier.notes, 'time_points: time_point_9999 (kept: text landing, no target)');
  const lvl = t.rows.find(r => r.kind === 'graph_note_level' && r.level === 4);
  assert.equal(lvl.prevalidate_skipped, 0); assert.equal(lvl.skipped, 0); assert.equal(lvl.notes_written, 1);
  assert.equal(sa.g.nodes.find(n => n.name === 'Pier').fields.notes, 'time_points: time_point_9999 (kept: text landing, no target)');
});

test('an unknown field from the model stays text in notes; a value outside an enum is written as given (directive 69)', async () => {
  const sa = fakeSA({ nodes: [] });
  const t = make({ sa, script: async ({ level }) => level !== 4 ? reply({}) : reply({ add: [{ kind: 'locations', name: 'Hangar', description: 'Big.', time_points: ['time_point_0001'], born_from: [], fields: { colour_palette: 'rust and grey', interior_exterior: 'sideways' } }] }) });
  await t.loop.start(); await t.loop.idle();
  const hangar = sa.g.nodes.find(n => n.name === 'Hangar');
  assert.equal(hangar.description, 'Big.');
  assert.equal(hangar.fields.notes, 'colour palette: rust and grey');
  assert.equal(hangar.fields.colour_palette, undefined);
  assert.equal(hangar.fields.interior_exterior, 'sideways');   // written as given (W69E: no enum gate in code)
});

test('a level whose reasoning spends the whole budget retries once at the same effort with twice the budget', async () => {
  const budgets = [];
  let spent = false;
  const t = make({ script: async ({ level, maxTokens }) => {
    budgets.push([level, maxTokens]);
    if (level === 4 && !spent) { spent = true; return { text: '', input: 100, output: 1000, reasoning: 1000 }; }
    return reply({ notes: 'n' + level });
  } });
  await t.loop.start(); await t.loop.idle();
  assert.deepEqual(t.loop.status().completed.map(c => c.level), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(t.loop.status().failed, []);
  assert.deepEqual(budgets.filter(([l]) => l === 4), [[4, 1000], [4, 2000]]);
  const l4 = t.rows.filter(r => r.kind === 'model' && r.stage === 'graph_note_L4');
  assert.deepEqual(l4.map(r => r.outcome), ['budget_spent', 'answered']);
  assert.equal(l4[1].budget_retry, true);
  assert.equal(l4[1].effort, l4[0].effort);
});

test('start() again re-queues a failed level once; completed levels never re-run', async () => {
  let fail = true;
  const t = make({ script: async ({ level }) => {
    if (level === 4 && fail) { fail = false; return { text: 'no json here', input: 10, output: 5 }; }
    return reply({ notes: 'n' + level });
  } });
  await t.loop.start(); await t.loop.idle();
  assert.deepEqual(t.loop.status().failed.map(f => f.level), [4]);
  await t.loop.start(); await t.loop.idle();
  assert.deepEqual(t.asks, [1, 2, 3, 4, 5, 6, 4]);
  assert.deepEqual(t.loop.status().completed.map(c => [c.level, c.reason]).at(-1), [4, 'retry_failed']);
  await t.loop.start(); await t.loop.idle();
  assert.equal(t.asks.length, 7);
});

test('a dialogue line whose node is not in the graph is written as a note on its speaker, never silently dropped (directive 69)', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const { loop } = make({ sa, script: async () => ({}) });
  const real = loop._change.bind(loop);
  loop._change = async (forms, graph, ctx) => (forms.dialogue ? { written: 0, rejected: 0, notes_written: 0 } : real(forms, graph, ctx));   // the dialogue node is not written, so its link has no source
  loop._ctx = { stage: 'test', level: null, stats: { unattached: [] } };
  await loop._applyPlacements([{ time_point: 'time_point_0001', dialogue: [{ text: 'Hold the line.', speaker: mara }], action: [], characters: [], locations: [], props: [] }]);
  const mara_node = sa.g.nodes.find(n => n.name === 'Mara');
  assert.match(String(mara_node.fields.notes), /spoken_by: Hold the line\. \(its dialogue node is not in the graph\)/);
  assert.equal(loop._ctx.stats.unattached.length, 0);
});

test('no identity gate in code (directive 69): a model born_from link between differently named personas is written as given', () => {
  const existing = { id: 'n1', kind: 'characters', name: 'Julie Mercer', version: 3, description: 'A waitress.', fields: {}, born_from: [] };
  const names = { n2: { id: 'n2', kind: 'characters', name: 'June Bell' } };
  const e = mergeUpdate(existing, { add_born_from: ['n2'] }, new Set(['n2']), null, { nameOf: x => names[x] ?? null });
  assert.deepEqual(e.born_from, ['n2']);
  assert.equal(e.notes, undefined);
});

// ---- directive 72: nothing the model returns is refused; content with no node to attach to lands as labelled text, and is counted
test('directive 72: a placement whose time point is not a new one lands its words as notes on that time point, or as an information node', async () => {
  const sa = fakeSA();
  const { loop } = make({ sa, script: async () => ({}) });
  loop._ctx = { stage: 'test', level: null, stats: { unattached: [] } };
  await loop._landUnplaced([
    { time_point: 'time_point_0002', characters: ['Mara'], action: ['Walks out.'] },
    { time_point: 'time_point_9999', characters: ['Zed'] },
  ]);
  assert.match(String(sa.g.time_points.find(t => t.id === 'time_point_0002').notes), /graph note \(unplaced\): cast: Mara\ngraph note \(unplaced\): action: Walks out\./);
  const info = sa.g.nodes.filter(n => n.kind === 'information');
  assert.equal(info.length, 1);
  assert.match(String(info[0].fields.notes), /cast: Zed/);
  assert.equal(loop._ctx.stats.unattached.length, 2, 'both placements are counted');
});

test('directive 72: a new node with no kind or name is a note on its time point; a link with no node at either end is an information node', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const { loop } = make({ sa, script: async () => ({}) });
  const real = loop._change.bind(loop);
  loop._change = async (forms, graph, ctx) => (forms.dialogue ? { written: 0, rejected: 0, notes_written: 0 } : real(forms, graph, ctx));   // the dialogue is not written
  const realGraph = loop._graph.bind(loop); let reads = 0;
  loop._graph = async () => { const g = await realGraph(); reads++; return reads < 3 ? g : { ...g, nodes: g.nodes.filter(n => n.name !== 'Mara') }; };   // Mara is gone from the later reads
  loop._ctx = { stage: 'test', level: null, stats: { unattached: [] } };
  await loop._applyPlacements([{ time_point: 'time_point_0001', new_nodes: [{ kind: 'characters' }, { name: 'Nobody' }], characters: [], locations: [], props: [],
    dialogue: [{ text: 'Hold it.', speaker: mara }], action: [] }]);
  const tp1 = sa.g.time_points.find(t => t.id === 'time_point_0001');
  assert.match(String(tp1.notes), /graph note \(unplaced\): new node with no kind or name: \{"kind":"characters"\}/);
  assert.match(String(tp1.notes), /graph note \(unplaced\): new node with no kind or name: \{"name":"Nobody"\}/);
  const info = sa.g.nodes.filter(n => n.kind === 'information');
  assert.equal(info.length, 1);
  assert.match(String(info[0].fields.notes), /^link with no node at either end: .*"relation":"spoken_by"/);
  assert.equal(loop._ctx.stats.unattached.length, 3, 'two new nodes and one link are counted');
});

test('directive 72: in a level, an update of a node that is not there and a link with no node at either end are information nodes with their text', async () => {
  const t = make({ script: async ({ level }) => level === 1 ? reply({ update: [{ node: 'ghost_9', add_description: 'Ghost line.' }], links: [{ node: 'nobody', relation: 'spoken_by', target: 'noone' }] }) : reply({}) });
  await t.loop.start(); await t.loop.idle();
  const info = t.sa.g.nodes.filter(n => n.kind === 'information');
  assert.equal(info.length, 2);
  assert.ok(info.some(n => /ghost_9/.test(String(n.fields.notes)) && /Ghost line\./.test(String(n.fields.notes))), 'the update text is kept');
  assert.ok(info.some(n => /nobody/.test(String(n.fields.notes)) && /noone/.test(String(n.fields.notes))), 'the link text is kept');
});
