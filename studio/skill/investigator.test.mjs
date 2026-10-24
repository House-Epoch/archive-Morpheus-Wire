import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const { Investigator, investigatorFormat, isOpenFlag, quoteIn, relatedFor } = await import('./investigator.mjs');
const { indexGraph } = await import('./binding.mjs');
const { widenedWindow } = await import('./mentions.mjs');
const { GraphNoteMesh } = await import('./graph-note-mesh.mjs');
const { loadDefs } = await import('./schema.mjs');
const defs = await loadDefs();
const LEVEL_OF = k => defs.kinds[k]?.level ?? 4;
const INVESTIGATOR_MARK = 'STORY ATOM - GRAPH NOTE, INVESTIGATOR';

const TPS = [
  { id: 'time_point_0001', order: 1, text: 'Rosa stood at the bar and waited for the order.' },
  { id: 'time_point_0002', order: 2, text: 'A motel sign flickered over the parking lot.' },
  { id: 'time_point_0003', order: 3, text: 'The man in the jacket said that Rosa should leave by the back door.' },
  { id: 'time_point_0004', order: 4, text: 'A customer laughed and paid for two drinks.' },
];
const open = (tps) => `unresolved: true (time points: ${tps.join(', ')})`;
const NODES = [
  { id: 'character_rosa', kind: 'characters', name: 'ROSA', description: 'bartender', fields: {}, time_points: ['time_point_0001', 'time_point_0003'] },
  { id: 'character_the_man', kind: 'characters', name: 'The man in the jacket', description: '', fields: { notes: open(['time_point_0003']) }, time_points: ['time_point_0003'] },
  { id: 'character_a_customer', kind: 'characters', name: 'a customer', description: '', fields: { notes: open(['time_point_0004']) }, time_points: ['time_point_0004'] },
  { id: 'location_a_motel', kind: 'locations', name: 'a motel', description: '', fields: { notes: open(['time_point_0002']) }, time_points: ['time_point_0002'] },
  { id: 'character_fake_quote', kind: 'characters', name: 'a stranger', description: '', fields: { notes: open(['time_point_0001']) }, time_points: ['time_point_0001'] },
  { id: 'character_throws', kind: 'characters', name: 'a waiter', description: '', fields: { notes: open(['time_point_0001']) }, time_points: ['time_point_0001'] },
];

/** In-memory Story Atom for the watcher: graph read, flags, node versions, change (counted, no writes needed here). */
function fakeSA({ nodes = NODES, tps = TPS, flags = [] } = {}) {
  const g = { time_points: tps.map(t => ({ ...t })), nodes: nodes.map(n => ({ ...n, version: 1, fields: { ...n.fields } })), parents: {}, semantic: [] };
  const calls = [];
  return {
    g, calls,
    add(node) { g.nodes.push({ version: 1, description: '', fields: {}, ...node }); },
    async call(name, args) {
      calls.push({ name, args: JSON.parse(JSON.stringify(args)) });
      if (name === 'story_atom_graph') return { structuredContent: { time_points: g.time_points, nodes: g.nodes.map(n => ({ ...n, fields: { ...n.fields } })), parents: g.parents, semantic: g.semantic, counts: {} } };
      if (name === 'story_atom_flags') return { structuredContent: { flags } };
      if (name === 'story_atom_node') return { structuredContent: { versions: [] } };
      if (name === 'story_atom_change') return { structuredContent: { written: 0, rejected: [] } };
      throw new Error('unexpected tool ' + name);
    },
  };
}
const memStore = () => ({ data: null, async load() { return this.data ? JSON.parse(JSON.stringify(this.data)) : null; }, async save(s) { this.data = JSON.parse(JSON.stringify(s)); } });
const reply = obj => ({ text: JSON.stringify(obj), input: 100, output: 50 });
const CONFIG = { provider: 'test', repairModel: 'm', repairMaxTokens: 1000, sleep: async () => {}, postmanWindowMs: 0, investigator: { pollMs: 1000000, concurrency: 8 } };
const bodyOf = args => JSON.parse(args.messages.at(-1).content);

/** The investigator's answers, by flag id: attach with a verbatim quote, attach with an invented quote, open, or a failing call. */
const ANSWERS = {
  character_the_man: { decision: 'attach', relation: 'refers_to', target_id: 'character_rosa', evidence_chain: [{ time_point: 'time_point_0003', quote: 'The man in the jacket said that Rosa should leave', step: 'the man is the speaker' }], reason: 'the scene names Rosa' },
  character_a_customer: { decision: 'open', relation: 'none', target_id: '', evidence_chain: [], reason: 'no single target' },
  location_a_motel: { decision: 'attach', relation: 'part_of', target_id: 'character_rosa', evidence_chain: [{ time_point: 'time_point_0002', quote: 'a quote that is nowhere in the source', step: 'invented' }], reason: 'x' },
};

/** Model: investigator calls by flag id (ANSWERS; a flag not listed is open; character_throws fails); postman and specialists are scripted by the caller. */
function makeAsk({ investigatorGate = null, onInvestigator = null, postman = null, level = null } = {}) {
  const asks = [];
  let inFlight = 0, maxInFlight = 0;
  const ask = async args => {
    const sys = args.system;
    if (sys.includes(INVESTIGATOR_MARK)) {
      const body = bodyOf(args), id = body.flag.id;
      asks.push({ who: 'investigator', id, body });
      inFlight++; maxInFlight = Math.max(maxInFlight, inFlight);
      try {
        if (onInvestigator) await onInvestigator(id);
        if (investigatorGate) await investigatorGate;
        if (id === 'character_throws') throw new Error('model down');
        return reply(ANSWERS[id] ?? { decision: 'open', relation: 'none', target_id: '', evidence_chain: [], reason: 'nothing' });
      } finally { inFlight--; }
    }
    const who = sys.startsWith('STORY ATOM SCHEMA - ALL SIX LEVELS') ? 'postman' : 'L' + /LEVEL (\d)/.exec(sys)?.[1];
    const body = bodyOf(args);
    asks.push({ who, body });
    if (who === 'postman') return reply(postman ? postman(body) : { deliveries: [], none: body.items.filter(i => i.type === 'change_report').map(i => ({ item: i.item, why: 'settled' })) });
    return reply(level ? level(who, body) : { add: [], update: [], links: [], notes: '', bounce: [], receipts: [] });
  };
  return { ask, asks, maxInFlight: () => maxInFlight };
}

const newInvestigator = (over = {}) => {
  const sa = over.sa ?? fakeSA();
  const ask = over.ask ?? makeAsk().ask;
  const inv = new Investigator({ project: 'project_x', client: sa, ask, config: CONFIG, mesh: over.mesh ?? null, store: over.store ?? null, dir: over.dir ?? null, defs });
  return { inv, sa, ask };
};

test('the flag rule: an open unresolved line with no investigated line', () => {
  assert.equal(isOpenFlag({ fields: { notes: 'unresolved: true (time points: time_point_0001)' } }), true);
  assert.equal(isOpenFlag({ fields: { notes: 'unresolved: true\ninvestigated: true' } }), false);
  assert.equal(isOpenFlag({ fields: { notes: '' } }), false);
});

test('the answer form and the quote rule', () => {
  assert.equal(investigatorFormat().properties.decision.enum.join(','), 'attach,open');
  assert.equal(quoteIn('Rosa   should', ['The man said that rosa should leave']), true);
  assert.equal(quoteIn('nowhere', ['The man said that Rosa should leave']), false);
});

test('the queue grows only on NEW flags: a poll with no change calls nothing new, a new flag is queued once', async () => {
  const sa = fakeSA({ nodes: NODES.filter(n => n.id !== 'character_throws' && n.id !== 'character_fake_quote') });
  const t = makeAsk();
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, defs });
  await inv.start();
  await inv.idle();
  assert.equal(inv.counts.in, 3, 'three open flags queued');
  assert.equal(inv.counts.calls, 3, 'one call per flag');
  await inv.poll();
  await inv.idle();
  assert.equal(inv.counts.in, 3, 'a poll with no new flag queues nothing');
  assert.equal(inv.counts.calls, 3, 'and calls nothing');
  sa.add({ id: 'character_late', kind: 'characters', name: 'a latecomer', fields: { notes: open(['time_point_0004']) }, time_points: ['time_point_0004'] });
  inv.notify();
  await inv.poll();
  await inv.idle();
  assert.equal(inv.counts.in, 4, 'the new flag is queued');
  assert.equal(inv.counts.calls, 4);
  const investigated = { id: 'character_done', kind: 'characters', name: 'done', fields: { notes: 'unresolved: true\ninvestigated: true' }, time_points: ['time_point_0001'] };
  sa.add(investigated);
  await inv.poll(); await inv.idle();
  assert.equal(inv.counts.in, 4, 'a node that already carries the investigated line is not a flag');
  inv.stop();
});

test('one call per flag, all in flight at once, under the concurrency cap', async () => {
  const sa = fakeSA({ nodes: [1, 2, 3, 4, 5].map(i => ({ id: 'character_p' + i, kind: 'characters', name: 'a person ' + i, fields: { notes: open(['time_point_0001']) }, time_points: ['time_point_0001'] })) });
  let release, arrived = 0;
  const gate = new Promise(r => { release = r; });
  const t = makeAsk({ investigatorGate: gate, onInvestigator: async () => { if (++arrived === 5) release(); } });
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, defs });
  await inv.start();
  await inv.idle();
  assert.equal(t.maxInFlight(), 5, 'all five calls were in flight together');
  assert.equal(inv.counts.calls, 5);
  inv.stop();
  const sa2 = fakeSA({ nodes: [1, 2, 3, 4, 5].map(i => ({ id: 'character_q' + i, kind: 'characters', name: 'a q ' + i, fields: { notes: open(['time_point_0001']) }, time_points: ['time_point_0001'] })) });
  const t2 = makeAsk();
  const capped = new Investigator({ project: 'project_x', client: sa2, ask: t2.ask, config: { ...CONFIG, investigator: { pollMs: 1e6, concurrency: 2 } }, defs });
  await capped.start(); await capped.idle();
  assert.ok(t2.maxInFlight() <= 2, 'the concurrency cap holds');
  assert.equal(capped.counts.closed, 5);
  capped.stop();
});

test('every flag closes in one pass: attach with a verbatim quote, open, an attach written as given (invented quote, target not checked), and a failed call (error)', async () => {
  const sa = fakeSA({ nodes: NODES.filter(n => ['character_rosa', 'character_the_man', 'character_a_customer', 'location_a_motel', 'character_throws'].includes(n.id)) });
  const t = makeAsk();
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, defs });
  await inv.start();
  await inv.idle();
  assert.equal(inv.counts.in, 4);
  assert.equal(inv.counts.closed, inv.counts.in, 'closed == in');
  const byId = Object.fromEntries([...inv.flags.values()].map(f => [f.id, f]));
  assert.equal(byId.character_the_man.decision, 'attach');
  assert.equal(byId.character_the_man.target, 'character_rosa');
  assert.equal(byId.character_the_man.relation, 'refers_to');
  assert.equal(byId.character_a_customer.decision, 'open');
  // directive 69: the model's attach is written as given - no verbatim check, no target check, no rewrite to open
  assert.equal(byId.location_a_motel.decision, 'attach', 'the model attach is written as given');
  assert.equal(byId.location_a_motel.relation, 'part_of');
  assert.equal(byId.location_a_motel.target, 'character_rosa');
  assert.equal(byId.location_a_motel.steps[0].verified, false, 'verified is recorded info only');
  assert.equal(byId.character_throws.decision, 'error');
  assert.equal(inv.counts.attach, 2);
  assert.equal(inv.counts.open, 1);
  assert.equal(inv.counts.error, 1);
  assert.equal(t.asks.filter(a => a.who === 'investigator').length, 4, 'exactly one call per flag, no retries');
  inv.stop();
});

test('corrections reach the postbox with the owning level as hint_level, and a real mesh routes them to that level', async () => {
  const sa = fakeSA({ nodes: NODES.filter(n => ['character_the_man', 'location_a_motel'].includes(n.id)) });
  const seen = [];
  const t = makeAsk({
    postman: body => ({ deliveries: body.items.filter(i => i.type === 'correction').map(i => { seen.push({ item: i.item, hint: i.hint_level, about: i.about }); return { item: i.item, level: i.hint_level, fragment: i.text, about: i.about, why: 'hint' }; }), none: [] }),
  });
  const mesh = new GraphNoteMesh({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, report: () => {}, store: memStore(), defs });
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, mesh, defs });
  await inv.start();
  await inv.idle();
  await mesh.idle();
  assert.equal(inv.counts.closed, 2);
  const byNode = Object.fromEntries(seen.map(s => [s.about[0], s]));
  assert.equal(byNode.character_the_man.hint, LEVEL_OF('characters'), 'characters are owned by their level (4)');
  assert.equal(byNode.character_the_man.hint, 4);
  assert.equal(byNode.location_a_motel.hint, LEVEL_OF('locations'));
  const l4 = t.asks.filter(a => a.who === 'L4').map(a => JSON.stringify(a.body)).join('\n');
  assert.ok(l4.includes('Investigator (flag character_the_man)'), 'the level 4 specialist received the correction');
  assert.equal(mesh.state.postbox.length, 0);
  const marks = sa.calls.filter(c => c.name === 'story_atom_change').flatMap(c => JSON.stringify(c.args).match(/"node":"character_the_man"[^}]*investigated: true/g) ?? []);
  assert.equal(marks.length, 1, 'the owning level wrote the investigated line on the flagged node in its own change');
  inv.stop();
});

test('directive 69: a model attach with a target outside the related set and a quote that is not in the windows is written as an attach, with its relation, target and evidence', async () => {
  const sa = fakeSA({ nodes: NODES.filter(n => n.id === 'location_a_motel') });
  const corrections = [];
  const mesh = { correction: async c => { corrections.push(c); } };
  const answer = { decision: 'attach', relation: 'part_of', target_id: 'character_not_related', evidence_chain: [
    { time_point: 'time_point_0002', quote: 'words that are nowhere in the source', step: 'invented' },
    { time_point: 'time_point_0003', quote: 'The man in the jacket said that Rosa should leave', step: 'verbatim' }], reason: 'the model says so' };
  const t = makeAsk();
  const ask = async args => (args.system.includes(INVESTIGATOR_MARK) ? reply(answer) : t.ask(args));
  const inv = new Investigator({ project: 'project_x', client: sa, ask, config: CONFIG, mesh, defs });
  await inv.start();
  await inv.idle();
  inv.stop();
  const f = inv.flags.get('location_a_motel');
  assert.equal(f.decision, 'attach');
  assert.equal(f.relation, 'part_of');
  assert.equal(f.target, 'character_not_related', 'the target is written as given, even though it is not in the related list');
  assert.equal(f.steps.length, 2, 'every step is kept');
  assert.deepEqual(f.steps.map(s => s.verified), [false, true], 'verified is recorded per step, never used to decide');
  assert.equal(corrections.length, 1);
  assert.match(corrections[0].text, /part_of character_not_related/);
  assert.match(corrections[0].text, /nowhere in the source/, 'the full evidence chain is in the correction');
  assert.deepEqual(corrections[0].about, ['location_a_motel', 'character_not_related']);
});

test('directive 69: a step the model gave with no quote, or a non-object element, is still recorded as given', async () => {
  const sa = fakeSA({ nodes: NODES.filter(n => n.id === 'location_a_motel') });
  const corrections = [];
  const mesh = { correction: async c => { corrections.push(c); } };
  const answer = { decision: 'attach', relation: 'part_of', target_id: 'character_rosa', evidence_chain: [
    { time_point: 'time_point_0002', step: 'a motel sign, no quote given' },
    'a bare string step',
    { time_point: 'time_point_0003', quote: 'The man in the jacket said that Rosa should leave', step: 'verbatim' }], reason: 'x' };
  const t = makeAsk();
  const ask = async args => (args.system.includes(INVESTIGATOR_MARK) ? reply(answer) : t.ask(args));
  const inv = new Investigator({ project: 'project_x', client: sa, ask, config: CONFIG, mesh, defs });
  await inv.start();
  await inv.idle();
  inv.stop();
  const f = inv.flags.get('location_a_motel');
  assert.equal(f.decision, 'attach');
  assert.equal(f.steps.length, 3, 'all three steps are kept');
  assert.deepEqual(f.steps[0], { time_point: 'time_point_0002', quote: '', step: 'a motel sign, no quote given', verified: false }, 'the step with no quote is recorded');
  assert.deepEqual(f.steps[1], { raw: 'a bare string step' }, 'a non-object element is recorded as raw');
  assert.equal(f.steps[2].verified, true);
  assert.match(corrections[0].text, /a motel sign, no quote given/, 'the step is in the correction trail');
});

test('directive 69: an answer that cannot be parsed is a call error (the flag closes with the error, nothing is written)', async () => {
  const sa = fakeSA({ nodes: NODES.filter(n => n.id === 'location_a_motel') });
  const corrections = [];
  const mesh = { correction: async c => { corrections.push(c); } };
  const t = makeAsk();
  const ask = async args => (args.system.includes(INVESTIGATOR_MARK) ? { text: '"just a string, not an object"', input: 1, output: 1 } : t.ask(args));
  const inv = new Investigator({ project: 'project_x', client: sa, ask, config: CONFIG, mesh, defs });
  await inv.start();
  await inv.idle();
  inv.stop();
  const f = inv.flags.get('location_a_motel');
  assert.equal(f.decision, 'error');
  assert.equal(inv.counts.closed, 1);
  assert.equal(corrections.length, 0, 'no correction is written for a call error');
});

test('the watcher does not block the mesh: a note settles while investigator calls are still pending', async () => {
  const sa = fakeSA({ nodes: NODES.filter(n => n.id === 'character_the_man') });
  let release;
  const gate = new Promise(r => { release = r; });
  const t = makeAsk({
    investigatorGate: gate,
    postman: body => ({ deliveries: body.items.filter(i => i.type === 'note').map(i => ({ item: i.item, level: 4, fragment: i.text, about: [], why: 'note' })), none: [] }),
    level: (who, body) => ({ add: [], update: [], links: [], notes: '', bounce: [], receipts: body.items.filter(i => i.type === 'note').map(i => ({ item: i.item, applied: 'written' })) }),
  });
  const mesh = new GraphNoteMesh({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, report: () => {}, store: memStore(), defs });
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, mesh, defs });
  await inv.start();
  const id = await mesh.inbox({ kind: 'note', text: 'Rosa keeps a pencil behind her ear.' });
  const deadline = Date.now() + 5000;
  while (mesh.receipt(id)?.status !== 'applied' && Date.now() < deadline) await new Promise(r => setTimeout(r, 5));
  assert.equal(mesh.receipt(id)?.status, 'applied', 'the note was applied');
  assert.ok(inv.tasks.size > 0, 'investigator calls were still pending when the note settled');
  release();
  await inv.idle();
  await mesh.idle();
  assert.equal(inv.counts.closed, 1);
  inv.stop();
});

test('the JSONL log records flag in, call start and end, the correction and the close; nothing else is written', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'inv-log-'));
  const sa = fakeSA({ nodes: NODES.filter(n => n.id === 'character_a_customer') });
  const t = makeAsk();
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, dir, defs });
  await inv.start();
  await inv.idle();
  inv.stop();
  const rows = fs.readFileSync(path.join(dir, 'project_x.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l));
  assert.deepEqual(rows.map(r => r.type), ['flag_in', 'call_start', 'call_end', 'closed']);
  assert.equal(rows.at(-1).decision, 'open');
});

test('state survives a restart: a closed flag is not queued again, a queued one is', async () => {
  const store = memStore();
  const sa = fakeSA({ nodes: NODES.filter(n => n.id === 'character_a_customer') });
  const t = makeAsk();
  const first = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, store, defs });
  await first.start(); await first.idle(); first.stop();
  await new Promise(r => setTimeout(r, 0));
  const again = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, store, defs });
  await again.start(); await again.idle(); again.stop();
  assert.equal(again.counts.calls, 1, 'the one call was made once, before the restart');
  assert.equal(again.counts.in, 1);
});

// ---------------------------------------------------------------- run 3 (correction 1): candidates, widths, logged inputs and answer
/** A long source (12 time points of about 120 words) and a graph around it: a scene with a table, an apartment and a far character. */
const LONG = Array.from({ length: 12 }, (_, i) => ({ id: 'time_point_' + String(i + 1).padStart(4, '0'), order: i + 1,
  text: `Paragraph ${i + 1}. ` + Array.from({ length: 22 }, (__, k) => `word${i}x${k} filler text here`).join(' ') }));
LONG[8].text += ' Marta sat by the window of the apartment.';
const place = (id, name, tps, extra = {}) => ({ id, kind: 'locations', name, description: '', fields: { ...(extra.fields ?? {}) }, time_points: tps, version: 1 });
const who = (id, name, tps) => ({ id, kind: 'characters', name, description: '', fields: {}, time_points: tps, version: 1 });
function longGraph(extraNodes = [], semantic = []) {
  const nodes = [
    place('location_scene', 'THE KITCHEN', ['time_point_0007', 'time_point_0008', 'time_point_0009']),
    place('location_building', 'THE BUILDING', []),
    place('location_apartment', 'THE APARTMENT', ['time_point_0002']),
    who('character_marta', 'MARTA', ['time_point_0009']),
    who('character_far', 'DORIS', ['time_point_0001']),
    ...extraNodes,
  ];
  const parents = {};
  return indexGraph({ time_points: LONG, nodes, parents, semantic: [...semantic] });
}

test('widened windows are at least 200 tokens wider than the mention window on each side (measured, not assumed)', () => {
  const g = longGraph();
  const w = widenedWindow(g, 'time_point_0007');
  assert.ok(w.left_tokens >= 200, 'left side widened by at least 200 tokens (got ' + w.left_tokens + ')');
  assert.ok(w.right_tokens >= 200, 'right side widened by at least 200 tokens (got ' + w.right_tokens + ')');
  assert.ok(w.time_points.includes('time_point_0007') && w.chars > 0);
});

test('related: time neighbours, a name found in the widened text, and the scene location for a location flag', () => {
  // "Marta" is named in tp 9 (not on the flag tp 7 or its neighbours 6-8): a name match must still bring her in
  const g = longGraph([
    place('location_table', 'a table', ['time_point_0008']),
  ], [{ node: 'location_table', relation: 'part_of', target: 'location_scene', time_points: ['time_point_0008'] }]);
  const node = g.nodes.get('location_table');
  const windows = node.time_points.map(tp => ({ time_point: tp, ...widenedWindow(g, tp) }));
  const rel = relatedFor(g, node, windows);
  const ids = rel.map(r => r.node.id);
  assert.ok(ids.includes('location_scene'), 'the scene location is a candidate (time and part_of)');
  assert.ok(rel.find(r => r.node.id === 'location_scene').why.includes('scene') || rel.find(r => r.node.id === 'location_scene').why.includes('time'));
  assert.ok(ids.includes('character_marta'), 'Marta is named in the widened text, so she is a candidate');
  assert.ok(rel.find(r => r.node.id === 'character_marta').why.includes('name'));
  assert.ok(!ids.includes('location_table'), 'the flag itself is never a candidate');
});

test('related: a location flag gets its part_of chain upward, and the list is capped nearest first', () => {
  const g = longGraph([
    place('location_table', 'a table', ['time_point_0008']),
  ], [
    { node: 'location_table', relation: 'part_of', target: 'location_scene', time_points: ['time_point_0008'] },
    { node: 'location_scene', relation: 'part_of', target: 'location_building', time_points: ['time_point_0008'] },
  ]);
  const node = g.nodes.get('location_table');
  const windows = node.time_points.map(tp => ({ time_point: tp, ...widenedWindow(g, tp) }));
  const rel = relatedFor(g, node, windows);
  const chain = rel.filter(r => r.why.includes('part_of')).map(r => r.node.id);
  assert.ok(chain.includes('location_building'), 'the building is reached up the part_of chain');
  const capped = relatedFor(g, node, windows, { max: 2 });
  assert.equal(capped.length, 2, 'capped');
  assert.ok(capped.every((r, i, a) => i === 0 || a[i - 1].dist <= r.dist), 'nearest first');
});

test('the call_end log row carries the counts of windows, related and versions, the window widths and the parsed answer', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'inv-log3-'));
  const sa = fakeSA({ nodes: NODES.filter(n => ['character_rosa', 'character_the_man'].includes(n.id)) });
  const t = makeAsk();
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, dir, defs });
  await inv.start(); await inv.idle(); inv.stop();
  const rows = fs.readFileSync(path.join(dir, 'project_x.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l));
  const end = rows.find(r => r.type === 'call_end' && r.id === 'character_the_man');
  assert.ok(end, 'a call_end row exists');
  assert.ok(end.inputs.windows >= 1 && Array.isArray(end.inputs.window_tokens));
  assert.ok(Array.isArray(end.inputs.related_ids), 'related ids logged');
  assert.equal(typeof end.inputs.window_chars, 'number');
  assert.equal(end.answer.decision, 'attach', 'the full parsed answer is logged');
  assert.equal(end.answer.target_id, 'character_rosa');
  inv.stop();
});

// ---------------------------------------------------------------- run 4 (correction 2): housekeeping flags, extra tags
test('directive 65.5: housekeeping Story Atom flags never enter the list and cost no call; counts by kind are reported', async () => {
  const sa = fakeSA({
    nodes: NODES.filter(n => ['character_the_man', 'character_rosa'].includes(n.id)),
    flags: [
      { flag: 'f1', kind: 'empty_optional_field', node: 'character_the_man', message: 'optional field empty' },
      { flag: 'f2', kind: 'missing_born_from', node: 'character_the_man', message: 'no parent' },
      { flag: 'f3', kind: 'review_finding', node: 'character_the_man', message: 'please look' },
      { flag: 'f4', kind: 'review_finding', node: 'character_rosa', message: 'not an open node' },
    ],
  });
  const t = makeAsk();
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, defs });
  await inv.start();
  await inv.idle();
  assert.deepEqual(inv.saFlags.seen_by_kind, { empty_optional_field: 1, missing_born_from: 1, review_finding: 2 });
  assert.deepEqual(inv.saFlags.filtered_by_kind, { empty_optional_field: 1, missing_born_from: 1, review_finding: 1 });
  assert.equal(inv.saFlags.entering, 1, 'only the content flag on the open mention enters');
  assert.equal(inv.counts.in, 1, 'the open node is one flag; no housekeeping flag is queued');
  assert.equal(inv.counts.calls, 1, 'one call, none spent on housekeeping');
  assert.equal(inv.status().sa_flags.entering, 1);
  inv.stop();
});

test('directive 66: a character closed as an extra gets the role: extra line (Binding form); an attached character loses it; locations get none', async () => {
  const ROLE = 'role: extra (background character at time_point_0003; the text does not show who this is)';
  const sa = fakeSA({
    nodes: [
      { ...NODES.find(n => n.id === 'character_rosa') },
      { id: 'character_the_man', kind: 'characters', name: 'The man in the jacket', description: '', time_points: ['time_point_0003'],
        fields: { notes: open(['time_point_0003']) + '\n' + ROLE } },
      { id: 'character_a_customer', kind: 'characters', name: 'a customer', description: '', time_points: ['time_point_0004'], fields: { notes: open(['time_point_0004']) } },
      { id: 'location_a_motel', kind: 'locations', name: 'a motel', description: '', time_points: ['time_point_0002'], fields: { notes: open(['time_point_0002']) } },
    ],
  });
  const t = makeAsk({
    postman: body => ({ deliveries: body.items.filter(i => i.type === 'correction').map(i => ({ item: i.item, level: i.hint_level, fragment: i.text, about: i.about, why: 'hint' })), none: [] }),
  });
  const mesh = new GraphNoteMesh({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, report: () => {}, store: memStore(), defs });
  const inv = new Investigator({ project: 'project_x', client: sa, ask: t.ask, config: CONFIG, mesh, defs });
  await inv.start(); await inv.idle(); await mesh.idle();
  assert.equal(inv.counts.closed, 3);
  const writes = sa.calls.filter(c => c.name === 'story_atom_change').flatMap(c => Object.values(c.args.forms).flat());
  const entry = id => writes.filter(e => e.node === id).at(-1);
  if (process.env.DBG) console.log(JSON.stringify(writes.filter(e => e.node === 'character_the_man')));
  // attached (refers_to Rosa): the extra tag is removed; the whole notes text is replaced; the investigated line stays
  const man = entry('character_the_man');
  assert.ok(man, 'the attached character was written');
  assert.equal(man.replace_notes, true, 'replace_notes: the notes text is replaced whole');
  assert.ok(!man.notes.split('\n').some(l => /^role: extra/.test(l)), 'the extra tag is gone');
  assert.ok(man.notes.includes('investigated: true'), 'the investigated line is kept');
  assert.ok(man.notes.includes('unresolved: true'), 'nothing else dropped');
  // open character: the tag is added with the exact Binding form
  const cust = entry('character_a_customer');
  assert.ok(cust.notes.split('\n').includes('role: extra (background character at time_point_0004; the text does not show who this is)'));
  assert.ok(cust.notes.includes('investigated: true'));
  assert.equal(cust.replace_notes, undefined, 'a tag is an append, not a replace');
  // open location: no extra tag
  const motel = entry('location_a_motel');
  assert.ok(motel && motel.notes.includes('investigated: true'));
  assert.ok(!motel.notes.includes('role: extra'), 'locations left open get no extra tag');
  inv.stop();
});
