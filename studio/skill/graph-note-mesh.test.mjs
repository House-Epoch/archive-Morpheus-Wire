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
const { GraphNoteMesh, meshTier1s, resolveReplacements, specialistFormat, postmanFormat, spansOf } = await import('./graph-note-mesh.mjs');
const { loadDefs } = await import('./schema.mjs');
const defs = await loadDefs();
const LEVEL_OF = k => defs.kinds[k]?.level ?? 4;

/** In-memory Story Atom: graph read, change with version checks (description replaced, notes appended), add_source. */
function fakeSA({ nodes = [], time_points } = {}) {
  const g = { time_points: time_points ?? [1, 2, 3].map(i => ({ id: 'time_point_000' + i, order: i, text: 'Text ' + i })), nodes: [], parents: {}, semantic: [], seq: 0 };
  const calls = [];
  const create = (kind, e) => {
    const id = kind + '_' + (++g.seq);
    g.nodes.push({ id, kind, level: LEVEL_OF(kind), name: e.name, version: 1, description: e.description ?? '', fields: Object.fromEntries(Object.entries(e).filter(([k]) => !['name', 'description', 'born_from', 'time_points', 'confidence'].includes(k))), time_points: e.time_points ?? [], confidence: e.confidence ?? null });
    g.parents[id] = [];
    return id;
  };
  for (const n of nodes) { const id = create(n.kind, n); if (n.born_from) g.parents[id] = n.born_from; }
  return {
    g, calls,
    node: name => g.nodes.find(n => n.name === name),
    async call(name, args) {
      calls.push({ name, args: JSON.parse(JSON.stringify(args)) });
      if (name === 'story_atom_graph') return { structuredContent: { time_points: g.time_points, nodes: g.nodes.map(n => ({ ...n, fields: { ...n.fields } })), parents: g.parents, semantic: g.semantic, counts: { nodes: g.nodes.length } } };
      if (name === 'story_atom_add_source') {
        const base = g.time_points.length;
        for (const [i, t] of args.text.split('\n').entries()) g.time_points.push({ id: 'time_point_' + String(base + i + 1).padStart(4, '0'), order: base + i + 1, text: t });
        return { structuredContent: { run: null } };
      }
      if (name === 'story_atom_change') {
        let written = 0; const rejected = [];
        for (const [kind, entries] of Object.entries(args.forms)) {
          for (const e of entries) {
            if (kind === 'semantic_relation') {
              const src = g.nodes.find(n => n.id === e.node);
              if (!src || src.version !== e.expected_version || !g.nodes.some(n => n.id === e.target)) { rejected.push({ entry: e }); continue; }
              g.semantic.push({ node: e.node, relation: e.relation, target: e.target, time_points: e.time_points }); src.version++; written++;
            } else if (e.node) {
              const n = g.nodes.find(x => x.id === e.node);
              if (!n || n.version !== e.expected_version) { rejected.push({ entry: e }); continue; }
              if ('description' in e) n.description = e.description;
              if ('born_from' in e) g.parents[n.id] = e.born_from;
              for (const [k, v] of Object.entries(e)) if (!['node', 'expected_version', 'description', 'born_from'].includes(k)) n.fields[k] = k === 'notes' ? [n.fields.notes, v].filter(Boolean).join('\n') : v;
              n.version++; written++;
            } else {
              const id = create(kind, e);
              g.parents[id] = (e.born_from ?? []).filter(r => g.nodes.some(n => n.id === r));
              written++;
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
const reply = obj => ({ text: JSON.stringify(obj), input: 100, output: 50 });
const CONFIG = { provider: 'test', repairModel: 'm', repairMaxTokens: 1000, addSourcePollMs: 0, sleep: async () => {}, postmanWindowMs: 0 };
const callOf = system => system.startsWith('STORY ATOM SCHEMA - ALL SIX LEVELS') ? 'postman' : Number(/STORY ATOM SCHEMA - LEVEL (\d)/.exec(system)?.[1]);
/** Postman default: change reports settle (none); everything else must be scripted. */
const settle = body => ({ deliveries: [], none: body.items.filter(i => i.type === 'change_report').map(i => ({ item: i.item, why: 'settled' })) });

function make({ sa = fakeSA(), postman = settle, level = () => ({}), store = memStore(), config = CONFIG } = {}) {
  const events = [], asks = [], recorded = [];
  let active = 0, maxActive = 0;
  const ask = async args => {
    active++; maxActive = Math.max(maxActive, active);
    try {
      const who = callOf(args.system);
      const body = JSON.parse(args.messages.at(-1).content);
      asks.push({ who, body, args });
      return reply(who === 'postman' ? await postman(body, args) : await level(who, body, args));
    } finally { active--; }
  };
  const mesh = new GraphNoteMesh({ project: 'project_x', client: sa, ask, config, report: e => events.push(e), store, defs, record: async r => recorded.push(r) });
  return { mesh, sa, events, asks, store, recorded, maxActive: () => maxActive, levelAsks: L => asks.filter(a => a.who === L) };
}
const ev = (t, name) => t.events.filter(e => e.event === name);
const allEmpty = s => Object.values(s.inboxes).every(l => l.length === 0) && s.postbox.length === 0;

test('start: six specialists run concurrently (max in flight 6), then the mesh settles with every inbox empty', async () => {
  let open, inFlight = 0;
  const barrier = new Promise(r => { open = r; });
  const t = make({ level: async L => { if (++inFlight === 6) open(); await barrier; return { add: [], update: [], links: [], notes: 'L' + L, bounce: [], receipts: [{ item: 'full_pass', applied: 'nothing to add' }] }; } });
  await t.mesh.start();
  await t.mesh.idle();
  assert.equal(t.maxActive(), 6);
  assert.ok(ev(t, 'specialist_start').some(e => e.running_levels.length === 6), 'an event proves six levels running at once');
  const s = t.mesh.status();
  assert.equal(s.max_parallel, 6);
  assert.deepEqual(s.completed.map(c => c.level).sort(), [1, 2, 3, 4, 5, 6]);
  assert.ok(allEmpty(s)); assert.equal(s.settled, true); assert.equal(s.running, false);
  assert.equal(ev(t, 'settled').length, 1);
  assert.equal(t.recorded.length, 0, 'no cost rows from the mesh');
  for (const a of t.asks) assert.equal(a.args.effort, 'medium');
  await t.mesh.start(); await t.mesh.idle();
  assert.equal(t.asks.length, 6, 'start() again does not re-run the full pass');
});

test('a note is split into two levels, applied, and gets a receipt', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa,
    postman: body => body.items[0].type !== 'note' ? settle(body) : { deliveries: [
      { item: 'inbox_1', level: 4, fragment: 'Mara is left handed', about: [mara], why: 'character detail' },
      { item: 'inbox_1', level: 5, fragment: 'Mara wants revenge on the fleet', about: [mara], why: 'a goal' }], none: [] },
    level: (L, body) => {
      if (L === 4) {
        assert.equal(body.mode, 'items'); assert.equal(body.about_nodes[0].id, mara); assert.equal(body.items[0].fragment, 'Mara is left handed');
        assert.ok(body.time_points.some(tp => tp.id === 'time_point_0001' && tp.text === 'Text 1'));
        return { update: [{ node: mara, item: 'inbox_1', add_description: 'Left handed.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: ['inbox_1'] }], receipts: [{ item: 'inbox_1', applied: 'Mara: left handed' }] };
      }
      if (L === 5) return { add: [{ kind: 'goals', item: 'inbox_1', name: 'Revenge on the fleet', description: 'Mara wants revenge.', time_points: ['time_point_0001'], born_from: [mara], inferred: false, based_on: ['inbox_1'] }], receipts: [{ item: 'inbox_1', applied: 'goal Revenge on the fleet' }] };
      return {};
    } });
  const id = await t.mesh.inbox({ kind: 'note', text: 'Mara is left handed and wants revenge on the fleet.' });
  assert.equal(id, 'inbox_1');
  await t.mesh.idle();
  assert.equal(sa.node('Mara').description, 'A pilot. Left handed.');
  assert.ok(sa.node('Revenge on the fleet'));
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied'); assert.equal(r.kind, 'note'); assert.equal(r.seq, 1); assert.ok(r.applied_at);
  assert.deepEqual(r.deliveries.map(d => [d.level, d.status]).sort(), [[4, 'applied'], [5, 'applied']]);
  assert.equal(r.deliveries.find(d => d.level === 4).applied, 'L4: Mara: left handed');
  assert.match(r.receipt, /^Note inbox_1 \(seq 1, .*\) was routed to L4, L5\. .*Applied at /);
  assert.ok(ev(t, 'receipt_applied').some(e => e.id === 'inbox_1' && e.status === 'applied'));
  assert.deepEqual(t.mesh.status().receipts.map(x => x.id), ['inbox_1']);
  assert.ok(allEmpty(t.mesh.status()));
});

test('a correction replaces a description; the node holds only the current value and no notes line is written', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa,
    postman: body => body.items[0].type !== 'correction' ? settle(body) : { deliveries: [{ item: 'inbox_1', level: 4, fragment: 'Mara is a doctor, not a pilot', about: [mara], why: 'w' }], none: [] },
    level: L => L !== 4 ? {} : { update: [{ node: mara, item: 'inbox_1', set_description: 'A doctor.', set_fields: null, add_description: null, add_born_from: [], fields: null, inferred: false, based_on: ['inbox_1'] }], receipts: [] } });
  await t.mesh.inbox({ kind: 'correction', text: 'Mara is a doctor, not a pilot.' });
  await t.mesh.idle();
  const n = sa.node('Mara');
  assert.equal(n.description, 'A doctor.');
  assert.equal(n.fields.notes, undefined, 'a replace writes no notes line');
  assert.doesNotMatch(JSON.stringify(sa.calls.filter(c => c.name === 'story_atom_change').map(c => c.args)), /Earlier version|"notes"/);
  assert.equal(t.mesh.receipt('inbox_1').status, 'applied');
  assert.equal(t.mesh.status().receipts[0].kind, 'correction');
});

test('a change at one level is delivered to a dependent level, which re-fires; the receipt lists the ripple', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa,
    postman: body => {
      const i = body.items[0];
      if (i.type === 'note') return { deliveries: [{ item: i.item, level: 4, fragment: 'Mara lost her brother', about: [mara], why: 'w' }], none: [] };
      if (i.type === 'change_report' && i.from_level === 4) return { deliveries: [{ item: i.item, level: 5, fragment: 'Mara: brother lost; her goals may change', about: i.changed.map(c => c.id), why: 'goals depend on characters' }], none: [] };
      return settle(body);
    },
    level: (L, body) => {
      if (L === 4) return { update: [{ node: mara, item: 'inbox_1', add_description: 'Lost her brother.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] }] };
      if (L === 5) { assert.equal(body.items[0].type, 'ripple'); assert.equal(body.items[0].from_level, 4); assert.equal(body.about_nodes[0].id, mara); return { add: [{ kind: 'goals', item: body.items[0].item, name: 'Avenge her brother', description: 'd', time_points: ['time_point_0001'], born_from: [mara], inferred: true, based_on: [mara] }] }; }
      return {};
    } });
  await t.mesh.inbox({ kind: 'note', text: 'Mara lost her brother.' });
  await t.mesh.idle();
  assert.deepEqual(t.asks.filter(a => a.who !== 'postman').map(a => a.who), [4, 5]);
  const d = ev(t, 'delivered').find(e => e.level === 5);
  assert.equal(d.depth, 1); assert.equal(d.type, 'ripple');
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied');
  assert.deepEqual(r.ripples.map(x => [x.level, x.from_level, x.status]), [[5, 4, 'applied']]);
  // directive 69: no hold. The ripple's create is written, still marked inferred as the model wrote it; the receipt has no 'Held' text
  assert.ok(sa.node('Avenge her brother')); assert.equal(sa.g.nodes.length, 2);
  assert.match(sa.node('Avenge her brother').description, /^\[inferred from: /);
  assert.equal(r.held, undefined); assert.equal(ev(t, 'ripple_held').length, 0);
  assert.doesNotMatch(r.receipt, /Held, not written/);
  assert.equal(ev(t, 'change_report').length, 2);   // L4 changed Mara and L5 added the goal: a ripple's write is a change like any other
  assert.ok(allEmpty(t.mesh.status())); assert.equal(ev(t, 'settled').length, 1);
});

test('mind change: two contradicting notes, the latest wins, no Earlier version line on the node (separate batches and one batch)', async () => {
  // separate batches
  {
    const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
    const mara = sa.g.nodes[0].id;
    const t = make({ sa,
      postman: body => body.items[0].type !== 'note' ? settle(body) : { deliveries: body.items.map(i => ({ item: i.item, level: 4, fragment: i.text, about: [mara], why: 'w' })), none: [] },
      level: (L, body) => L !== 4 ? {} : { update: body.items.map(i => ({ node: mara, item: i.item, set_description: i.fragment.includes('red') ? 'Red hair.' : 'Black hair.', set_fields: null, add_description: null, add_born_from: [], fields: null, inferred: false, based_on: [] })) } });
    await t.mesh.inbox({ kind: 'note', text: 'Mara has red hair.' }); await t.mesh.idle();
    await t.mesh.inbox({ kind: 'note', text: 'No, Mara has black hair.' }); await t.mesh.idle();
    const n = sa.node('Mara'), at1 = t.mesh.receipt('inbox_1').at;
    assert.equal(n.description, 'Black hair.');
    assert.equal(n.fields.notes, undefined, 'no notes line for either replacement');
    assert.ok(t.mesh.receipt('inbox_1') && at1, 'receipt of the first note still exists');
  }
  // one batch (both notes inside the postman window): the higher seq wins inside one reply
  {
    const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
    const mara = sa.g.nodes[0].id;
    let release; const windowGate = new Promise(r => { release = r; });
    const t = make({ sa, config: { ...CONFIG, postmanWindowMs: 5, sleep: () => windowGate },
      postman: body => { if (body.items.every(i => i.type === 'note')) assert.equal(body.items.length, 2); return body.items[0].type !== 'note' ? settle(body) : { deliveries: body.items.map(i => ({ item: i.item, level: 4, fragment: i.text, about: [mara], why: 'w' })), none: [] }; },
      level: (L, body) => {
        if (L !== 4) return {};
        assert.equal(body.items.length, 2);
        return { update: body.items.slice().reverse().map(i => ({ node: mara, item: i.item, set_description: i.fragment.includes('red') ? 'Red hair.' : 'Black hair.', set_fields: null, add_description: null, add_born_from: [], fields: null, inferred: false, based_on: [] })) };
      } });
    await t.mesh.inbox({ kind: 'note', text: 'Mara has red hair.' });
    await t.mesh.inbox({ kind: 'note', text: 'No, Mara has black hair.' });
    release();
    await t.mesh.idle();
    const n = sa.node('Mara'), at1 = t.mesh.receipt('inbox_1').at;
    assert.equal(n.description, 'Black hair.');
    assert.equal(n.fields.notes, undefined, 'no notes line for the replaced value');
    assert.equal(t.mesh.receipt('inbox_1').status, 'applied'); assert.equal(t.mesh.receipt('inbox_2').status, 'applied');
  }
});

test('bounce once; a second bounce of the item goes to the postman as a correction for L4 information', async () => {
  const t = make({
    postman: body => {
      const i = body.items[0];
      if (i.type === 'note') return { deliveries: [{ item: i.item, level: 2, fragment: i.text, about: [], why: 'tone?' }], none: [] };
      if (i.type === 'bounce') { assert.equal(i.from_level, 2); assert.deepEqual(i.suggested_levels, [5]); return { deliveries: [{ item: i.item, level: 5, fragment: i.fragment, about: [], why: 'rerouted' }], none: [] }; }
      if (i.type === 'correction') { assert.equal(i.hint_level, 4); assert.equal(i.hint_kind, 'information'); return { deliveries: [{ item: i.item, level: 4, fragment: i.text, about: [], why: 'hint' }], none: [] }; }
      return settle(body);
    },
    level: (L, body) => {
      const i = body.items[0];
      if (L === 2) return { bounce: [{ item: i.item, why: 'not a foundation', levels: [5] }] };
      if (L === 5) { assert.equal(i.bounced_before, true); return { bounce: [{ item: i.item, why: 'not mine either', levels: [3] }] }; }
      if (L === 4) { assert.equal(i.write_as_kind, 'information'); return { add: [{ kind: 'information', item: i.item, name: 'The ship has no name', description: i.fragment, time_points: [], born_from: [], inferred: false, based_on: [] }], receipts: [{ item: i.item, applied: 'information node' }] }; }
      return {};
    } });
  await t.mesh.inbox({ kind: 'note', text: 'The ship has no name.' });
  await t.mesh.idle();
  assert.deepEqual(ev(t, 'bounced').map(e => [e.level, e.to]), [[2, 'postman'], [5, 'L4_information']]);
  assert.ok(t.sa.node('The ship has no name'));
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied');
  assert.deepEqual(r.deliveries.map(d => [d.level, d.status]), [[2, 'bounced'], [5, 'bounced'], [4, 'applied']]);
  assert.ok(allEmpty(t.mesh.status()));
});

test('an add or update of another level\'s node is not written by this specialist: it becomes a correction for the owning level', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', time_points: ['time_point_0001'] }, { kind: 'setting', name: 'Port City', description: 'A port.', time_points: ['time_point_0001'] }] });
  const [mara, port] = sa.g.nodes.map(n => n.id);
  const seenAtL5 = [];
  const t = make({ sa,
    postman: body => {
      const i = body.items[0];
      if (i.type === 'note') return { deliveries: [{ item: i.item, level: 4, fragment: i.text, about: [mara], why: 'w' }], none: [] };
      if (i.type === 'correction') return { deliveries: [{ item: i.item, level: i.hint_level, fragment: i.text, about: i.about ?? [], why: 'owner' }], none: [] };
      return settle(body);
    },
    level: (L, body) => {
      if (L === 4) return {
        add: [{ kind: 'goals', item: 'inbox_1', name: 'Leave the port', description: 'Mara wants to leave.', time_points: ['time_point_0001'], born_from: [mara], inferred: false, based_on: [] }],
        update: [{ node: port, item: 'inbox_1', add_description: 'Always raining.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] }] };
      if (L === 5) { seenAtL5.push(!!sa.node('Leave the port')); assert.equal(body.items[0].type, 'correction'); return { add: [{ kind: 'goals', item: body.items[0].item, name: 'Leave the port', description: 'Mara wants to leave.', time_points: ['time_point_0001'], born_from: [mara], inferred: false, based_on: [] }] }; }
      if (L === 2) { assert.match(body.items[0].fragment, /Always raining/); assert.equal(body.about_nodes[0].id, port); return { update: [{ node: port, item: body.items[0].item, add_description: 'Always raining.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] }] }; }
      return {};
    } });
  await t.mesh.inbox({ kind: 'note', text: 'Mara wants to leave the port city, where it is always raining.' });
  await t.mesh.idle();
  assert.deepEqual(ev(t, 'converted').map(e => [e.level, e.to_level, e.kind]), [[4, 5, 'goals'], [4, 2, 'setting']]);
  assert.deepEqual(seenAtL5, [false], 'L4 did not write the goal; L5 did');
  assert.ok(sa.node('Leave the port'));
  assert.equal(sa.node('Port City').description, 'A port. Always raining.');
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied');
  assert.deepEqual(r.deliveries.map(d => d.level), [4, 5, 2]);
});

test('ripple cap: per origin note per level at most rippleCap ripples, depth <= rippleDepth; capped ones are on the receipt', async () => {
  // each level changes its own seeded node (a ripple may update, never create: directive 65)
  const kinds = { 1: 'time', 2: 'setting', 3: 'events', 4: 'information', 5: 'goals', 6: 'sound' };
  const sa = fakeSA({ nodes: Object.values(kinds).map(k => ({ kind: k, name: 'Seed ' + k, description: 'd', time_points: ['time_point_0001'] })) });
  const own = Object.fromEntries(Object.entries(kinds).map(([L, k]) => [L, sa.g.nodes.find(x => x.kind === k).id]));
  let n = 0;
  const t = make({ sa, config: { ...CONFIG, rippleCap: 1, rippleDepth: 3 },
    postman: body => {
      const i = body.items[0];
      if (i.type === 'note') return { deliveries: [{ item: i.item, level: 3, fragment: i.text, about: [], why: 'w' }], none: [] };
      // a greedy postman: every change goes to every other level
      return { deliveries: body.items.flatMap(x => [1, 2, 3, 4, 5, 6].filter(L => L !== x.from_level).map(L => ({ item: x.item, level: L, fragment: 'changed', about: [], why: 'w' }))), none: [] };
    },
    level: (L, body) => ({ update: [{ node: own[L], item: body.items[0].item, add_description: 'Change ' + (++n) + '.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] }] }) });
  await t.mesh.inbox({ kind: 'note', text: 'Something happens.' });
  await t.mesh.idle();
  const ripples = ev(t, 'delivered').filter(e => e.type === 'ripple');
  const perLevel = {};
  for (const e of ripples) perLevel[e.level] = (perLevel[e.level] ?? 0) + 1;
  assert.ok(Object.values(perLevel).every(c => c <= 1), JSON.stringify(perLevel));
  assert.ok(ripples.every(e => e.depth <= 3));
  assert.ok(ev(t, 'capped').length > 0);
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied');
  assert.ok(r.ripples.some(x => x.status === 'capped'));
  assert.ok(allEmpty(t.mesh.status())); assert.equal(t.mesh.status().settled, true);
});

test('restart: a batch that was running goes back to the front of its inbox and runs again; finished levels do not', async () => {
  const store = memStore();
  let release, snapshot;
  const gate = new Promise(r => { release = r; });
  const done = new Set();
  let resolveTwo; const two = new Promise(r => { resolveTwo = r; });
  const first = make({ store, level: async L => { if (L > 2) await gate; return {}; } });
  first.mesh.report = e => { first.events.push(e); if (e.event === 'specialist_done') { done.add(e.level); if (done.has(1) && done.has(2)) resolveTwo(); } };
  await first.mesh.start();
  await two;
  snapshot = JSON.parse(JSON.stringify(store.data));
  release();
  await first.mesh.idle();
  assert.deepEqual(Object.entries(snapshot.running).filter(([, b]) => b).map(([L]) => Number(L)), [3, 4, 5, 6]);
  assert.deepEqual(snapshot.completed.map(c => c.level).sort(), [1, 2]);
  const store2 = memStore(); store2.data = snapshot;
  const second = make({ store: store2 });
  await second.mesh.start(); await second.mesh.idle();
  assert.deepEqual(second.asks.map(a => a.who).sort(), [3, 4, 5, 6]);
  assert.ok(second.asks.every(a => a.body.mode === 'full_pass' && a.body.items[0].item === 'full_pass'));
  assert.deepEqual(second.mesh.status().completed.map(c => c.level).sort(), [1, 2, 3, 4, 5, 6]);
  assert.ok(allEmpty(second.mesh.status()));
});

test('postman empty answer: re-sent once with must_deliver; still none -> delivered to all six levels', async () => {
  const postmanBodies = [];
  const t = make({
    postman: body => { postmanBodies.push(body); return { deliveries: [], none: body.items.map(i => ({ item: i.item, why: 'unsure' })) }; },
    level: (L, body) => ({ receipts: [{ item: body.items[0].item, applied: 'kept as context at L' + L }] }) });
  await t.mesh.inbox({ kind: 'note', text: 'Something vague.' });
  await t.mesh.idle();
  assert.equal(postmanBodies.length, 2);
  assert.equal(postmanBodies[1].must_deliver, true);
  assert.deepEqual(postmanBodies[1].items.map(i => i.item), ['inbox_1']);
  assert.deepEqual(t.asks.filter(a => a.who !== 'postman').map(a => a.who).sort(), [1, 2, 3, 4, 5, 6]);
  assert.ok(ev(t, 'postman_fallback').length === 1);
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied'); assert.equal(r.deliveries.length, 6);
});

test('added source: Story Atom add_source first, the postman sees the new time points verbatim', async () => {
  const t = make({
    postman: body => { const i = body.items[0]; if (i.type !== 'source') return settle(body); assert.deepEqual(i.time_points, [{ id: 'time_point_0004', text: 'Mara runs.' }]); return { deliveries: [{ item: i.item, level: 6, fragment: 'Mara runs.', about: [], why: 'action' }], none: [] }; },
    level: (L, body) => { assert.equal(L, 6); assert.deepEqual(body.items[0].time_points, ['time_point_0004']); assert.ok(body.time_points.some(x => x.id === 'time_point_0004')); return {}; } });
  await t.mesh.inbox({ kind: 'source', text: 'Mara runs.', name: 'Ep 2' });
  await t.mesh.idle();
  assert.equal(t.sa.calls.filter(c => c.name === 'story_atom_add_source').length, 1);
  assert.equal(t.mesh.receipt('inbox_1').status, 'applied');
});

test('tier 1 is static per call type, schema first; tier 2 is the roster with levels; forms are strict', async () => {
  const a = meshTier1s(defs), b = meshTier1s(defs);
  assert.deepEqual(a, b);
  assert.deepEqual(Object.keys(a), ['graph_note_postman', 'graph_note_L1', 'graph_note_L2', 'graph_note_L3', 'graph_note_L4', 'graph_note_L5', 'graph_note_L6']);
  for (const x of Object.values(a)) { assert.ok(x.startsWith('STORY ATOM SCHEMA')); assert.ok(x.includes('LEVELS: 1 Root Atoms: ')); assert.ok(x.includes('JULIE and JUNE BELL')); }
  assert.ok(a.graph_note_postman.includes('POSTMAN'));
  assert.ok(a.graph_note_L4.includes('LEVEL 4 SPECIALIST') && a.graph_note_L4.includes('set_description') && a.graph_note_L4.includes('"inferred"'));
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', time_points: ['time_point_0001'] }] });
  const t = make({ sa, postman: body => body.items[0].type !== 'note' ? settle(body) : { deliveries: [{ item: 'inbox_1', level: 4, fragment: 'x', about: [], why: 'w' }], none: [] } });
  await t.mesh.inbox({ kind: 'note', text: 'x' }); await t.mesh.idle();
  const p = t.asks.find(x => x.who === 'postman'), l4 = t.asks.find(x => x.who === 4);
  assert.equal(p.args.messages[0].content, a.graph_note_postman);
  assert.equal(l4.args.messages[0].content, a.graph_note_L4);
  assert.match(p.args.messages[1].content, /^EXISTING NODES.*\n\[characters\] level 4\n/);
  assert.ok(p.args.responseFormat.json_schema.strict && l4.args.responseFormat.json_schema.strict);
  assert.ok(p.args.cacheKey.startsWith('graph_note_postman_'));
  const f = specialistFormat(defs, 4, null);
  assert.deepEqual(f.required, Object.keys(f.properties));
  assert.deepEqual(f.properties.update.items.required, Object.keys(f.properties.update.items.properties));
  assert.deepEqual(postmanFormat(defs).required, ['deliveries', 'none']);
});

test('resolveReplacements: highest seq wins; a newer value already set keeps; replaced values are not returned as notes lines (directive 57)', () => {
  const node = { description: 'Old.', fields: { appearance: 'tall' } };
  const r = resolveReplacements(node, [{ field: 'description', value: 'A.', seq: 3, label: 'inbox_1', at: 't1' }, { field: 'description', value: 'B.', seq: 5, label: 'inbox_2', at: 't2' }, { field: 'appearance', value: 'short', seq: 5, label: 'inbox_2', at: 't2' }]);
  assert.deepEqual(r.set, { description: 'B.', appearance: 'short' });
  assert.equal('lines' in r, false, 'no notes lines are built any more');
  assert.deepEqual(r.prov, { description: { seq: 5, label: 'inbox_2', at: 't2', item: undefined }, appearance: { seq: 5, label: 'inbox_2', at: 't2', item: undefined } });
  const k = resolveReplacements(node, [{ field: 'description', value: 'Older.', seq: 2, label: 'inbox_1', at: 't1' }], { description: { seq: 4, label: 'inbox_2', at: 't2' } });
  assert.deepEqual(k.set, {}); assert.equal('lines' in k, false);
});

test('a replace writes no notes line: two replacements of one field leave the node with the current value only (directive 57)', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa,
    postman: body => ({ deliveries: body.items.filter(i => i.type !== 'change_report').map(i => ({ item: i.item, level: 4, fragment: i.text, about: [mara], why: 'w' })),
      none: body.items.filter(i => i.type === 'change_report').map(i => ({ item: i.item, why: 'settled' })) }),
    level: (L, body) => L !== 4 ? {} : { update: body.items.map(i => ({ node: mara, item: i.item, set_description: i.fragment.includes('first') ? 'Middle.' : 'Last.', set_fields: null, add_description: null, add_born_from: [], fields: null, inferred: false, based_on: [] })) } });
  await t.mesh.inbox({ kind: 'correction', text: 'Mara is first.' }); await t.mesh.idle();
  await t.mesh.inbox({ kind: 'correction', text: 'Mara is last.' }); await t.mesh.idle();
  const n = sa.node('Mara');
  assert.equal(n.description, 'Last.');
  assert.equal(n.fields.notes, undefined);
  for (const c of sa.calls.filter(x => x.name === 'story_atom_change')) for (const list of Object.values(c.args.forms)) for (const e of list) assert.equal('notes' in e, false, JSON.stringify(e));
});

test('inbox validation and limits', async () => {
  const t = make();
  await assert.rejects(t.mesh.inbox({ kind: 'nope', text: 'x' }), /invalid_inbox_item/);
  await assert.rejects(t.mesh.inbox({ kind: 'note', text: '  ' }), /invalid_inbox_item/);
  assert.equal(t.mesh.receipt('inbox_9'), null);
});

test('spansOf: each fragment line is located in the item text by code; a line that is not verbatim is null and the rest still resolve', () => {
  const text = 'Mara is left handed.\nThe ship is named Vesper.\nNothing else.';
  const at = s => text.indexOf(s);
  const spans = spansOf(text, 'Mara is left handed.\nThe ship is called Vesper.\nNothing else.');
  assert.deepEqual(spans, [[at('Mara is left handed.'), at('Mara is left handed.') + 20], null, [at('Nothing else.'), at('Nothing else.') + 'Nothing else.'.length]]);
  assert.deepEqual(spansOf(text, ''), []);
  assert.deepEqual(spansOf(text, '  \n'), []);
  assert.deepEqual(spansOf(text, 'Nothing else.\nMara is left handed.').map(s => text.slice(...s)), ['Nothing else.', 'Mara is left handed.']);
});

test('pointer: every direct delivery says which part of its item it is and where each fragment line sits in the item text, on the receipt and in the specialist view', async () => {
  const note = 'Mara is left handed.\nThe ship is named Vesper.\nNothing else.';
  const at = s => note.indexOf(s), span = s => [at(s), at(s) + s.length];
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const seen = {};
  const t = make({ sa,
    postman: body => body.items[0].type !== 'note' ? settle(body) : { deliveries: [
      { item: 'inbox_1', level: 4, fragment: 'Mara is left handed.\nThe ship is named Vesper.', about: [], why: 'character' },
      { item: 'inbox_1', level: 5, fragment: 'Mara wants revenge.\nNothing else.', about: [], why: 'goal' }], none: [] },
    level: (L, body) => { seen[L] = body.items; return { receipts: [{ item: 'inbox_1', applied: 'L' + L + ' noted' }] }; } });
  await t.mesh.inbox({ kind: 'note', text: note });
  await t.mesh.idle();
  const p4 = { item: 'inbox_1', part: 1, of: 2, spans: [span('Mara is left handed.'), span('The ship is named Vesper.')] };
  const p5 = { item: 'inbox_1', part: 2, of: 2, spans: [null, span('Nothing else.')] };
  const r = t.mesh.receipt('inbox_1');
  assert.deepEqual(r.deliveries.find(d => d.level === 4).pointer, p4);
  assert.deepEqual(r.deliveries.find(d => d.level === 5).pointer, p5);
  assert.deepEqual(seen[4][0].pointers, [p4]);
  assert.deepEqual(seen[5][0].pointers, [p5]);
  assert.deepEqual(p4.spans.map(s => s && note.slice(...s)), ['Mara is left handed.', 'The ship is named Vesper.']);   // the spans slice the item back to the fragment
  assert.deepEqual(p5.spans.map(s => s && note.slice(...s)), [null, 'Nothing else.']);
  assert.ok(ev(t, 'delivered').length >= 2);
  assert.match(r.receipt, /^Note inbox_1 \(seq 1, .*\) was routed to L4, L5\. .*Applied at /);
});

test('receipt text follows its ripples: once the ripple is applied the text says so, never running or queued; the ripple carries its change report as pointer', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa,
    postman: body => ({ deliveries: body.items.map(i => i.type === 'change_report'
      ? { item: i.item, level: 4, fragment: 'Follow-up for Mara.', about: [], why: 'ripple' }
      : { item: i.item, level: 5, fragment: i.text, about: [], why: 'goal' }), none: [] }),
    level: L => L === 5 ? { add: [{ kind: 'goals', item: 'inbox_1', name: 'Revenge on the fleet', description: 'Mara wants revenge.', time_points: ['time_point_0001'], born_from: [mara], inferred: false, based_on: ['inbox_1'] }],
      receipts: [{ item: 'inbox_1', applied: 'goal Revenge on the fleet' }] } : {} });
  await t.mesh.inbox({ kind: 'note', text: 'Mara wants revenge on the fleet.' });
  await t.mesh.idle();
  const r = t.mesh.receipt('inbox_1');
  assert.deepEqual(r.ripples.map(x => [x.level, x.from_level, x.status]), [[4, 5, 'applied']]);
  assert.match(r.ripples[0].pointer.item, /^post_\d+$/); assert.equal(r.ripples[0].pointer.from_level, 5);
  assert.equal(r.status, 'applied');
  assert.match(r.receipt, /Ripples: L4 applied\. Applied at /);
  assert.doesNotMatch(r.receipt, /running|queued/);
});

test('postman_log: the none answer and the re-sent answer are both kept, in order, as postman_answer events', async () => {
  let calls = 0;
  const t = make({ postman: body => { calls++; return calls === 1
    ? { deliveries: [], none: body.items.map(i => ({ item: i.item, why: 'unsure' })) }
    : { deliveries: body.items.map(i => ({ item: i.item, level: 4, fragment: i.text, about: [], why: 'second look' })), none: [] }; } });
  await t.mesh.inbox({ kind: 'note', text: 'Something vague.' });
  await t.mesh.idle();
  const log = t.store.data.postman_log;
  assert.deepEqual(log.map(a => [a.call, a.deliveries.length, a.none.length]), [[1, 0, 1], [2, 1, 0]]);
  assert.deepEqual(log[0].none, [{ item: 'inbox_1', why: 'unsure' }]);
  assert.deepEqual(log[1].deliveries, [{ item: 'inbox_1', level: 4, fragment: 'Something vague.', about: [], why: 'second look' }]);
  assert.deepEqual(ev(t, 'postman_answer').map(e => e.call), [1, 2]);
});

test('postman_log keeps only the last 20 answers per project', async () => {
  const t = make({ postman: body => ({ deliveries: body.items.filter(i => i.type === 'note').map(i => ({ item: i.item, level: 4, fragment: i.text, about: [], why: 'character' })),
    none: body.items.filter(i => i.type === 'change_report').map(i => ({ item: i.item, why: 'settled' })) }) });
  for (let n = 1; n <= 22; n++) { await t.mesh.inbox({ kind: 'note', text: `Note number ${n}.` }); await t.mesh.idle(); }
  const log = t.store.data.postman_log;
  assert.equal(log.length, 20);
  assert.deepEqual(log[0].deliveries, [{ item: 'inbox_3', level: 4, fragment: 'Note number 3.', about: [], why: 'character' }]);
  assert.deepEqual(log.at(-1).deliveries, [{ item: 'inbox_22', level: 4, fragment: 'Note number 22.', about: [], why: 'character' }]);
  assert.equal(ev(t, 'postman_answer').length, 22);
});

/** A fake Story Atom whose story_atom_graph throws while sa.failGraph > 0 (each throw uses one). Arm it after start(), or the full pass uses the throws. */
function flakySA() {
  const sa = fakeSA(); const call = sa.call.bind(sa); sa.failGraph = 0;
  sa.call = async (name, args) => {
    if (name === 'story_atom_graph' && sa.failGraph > 0) { sa.failGraph--; throw new Error('story_atom_graph: The document could not be processed.'); }
    return call(name, args);
  };
  return sa;
}
const noteTo4 = body => body.items[0].type !== 'note' ? settle(body) : { deliveries: [{ item: body.items[0].item, level: 4, fragment: 'Mara is left handed', about: [], why: 'w' }], none: [] };

test('postman throws before its deliveries (graph read fails): the batch goes back to the postbox, is retried, then delivered; nothing stays in s.postman', async () => {
  const sa = flakySA();
  const t = make({ sa, postman: noteTo4 });
  await t.mesh.start(); await t.mesh.idle();
  sa.failGraph = 1;
  const id = await t.mesh.inbox({ kind: 'note', text: 'Mara is left handed.' });
  await t.mesh.idle();
  assert.equal(ev(t, 'postman_retry').length, 1, 'the throw is reported as a retry');
  assert.equal(ev(t, 'postman_start').length, 2, 'the same batch ran twice');
  assert.equal(ev(t, 'postman_capped').length, 0);
  const s = t.mesh.status();
  assert.equal(s.postman.items.length, 0); assert.equal(s.postbox.length, 0);
  assert.equal(t.mesh.state.postman, null);
  assert.deepEqual(t.mesh.state.failed, []);
  assert.equal(t.mesh.receipt(id).status, 'applied');
  assert.deepEqual(t.mesh.receipt(id).deliveries.map(d => d.level), [4]);
  assert.ok(allEmpty(s));
});

test('start() re-queues a batch left in s.postman: it is delivered and its receipt applied', async () => {
  const t = make({ postman: noteTo4 });
  await t.mesh.start(); await t.mesh.idle();
  const id = 'inbox_1', at = new Date().toISOString(), s = t.mesh.state;
  s.receipts[id] = { id, kind: 'note', seq: 1, at, status: 'queued', deliveries: [], ripples: [], applied_at: null, receipt: '' };
  s.postbox.push({ id, type: 'note', seq: 1, at, text: 'Mara is left handed.', origin_notes: [id], direct: true, depth: 0, bounces: 0, hops: 0 });
  s.postman = s.postbox.splice(0);   // stuck in s.postman, as after a throw outside the try
  assert.equal(t.mesh.status().postman.items.length, 1);
  await t.mesh.start(); await t.mesh.idle();
  assert.equal(t.mesh.state.postman, null);
  assert.equal(t.mesh.receipt(id).status, 'applied');
  assert.deepEqual(t.mesh.receipt(id).deliveries.map(d => d.level), [4]);
  assert.ok(allEmpty(t.mesh.status()));
});

test('postman keeps throwing: after postmanTries the batch is recorded in s.failed and its receipt is failed; start() restores it and it is delivered', async () => {
  const sa = flakySA();
  const t = make({ sa, postman: noteTo4 });
  await t.mesh.start(); await t.mesh.idle();
  sa.failGraph = 3;   // exactly the default postmanTries
  const id = await t.mesh.inbox({ kind: 'note', text: 'Mara is left handed.' });
  await t.mesh.idle();
  assert.equal(ev(t, 'postman_retry').length, 2);
  assert.equal(ev(t, 'postman_capped').length, 1);
  const s = t.mesh.state;
  assert.equal(s.postman, null); assert.equal(s.postbox.length, 0);
  assert.deepEqual(s.failed.map(f => [f.level, f.items.map(i => i.id)]), [['postman', [id]]]);
  assert.equal(t.mesh.receipt(id).status, 'failed');
  assert.match(s.last_error, /could not be processed/);
  await t.mesh.start(); await t.mesh.idle();
  assert.equal(s.failed[0].retried, true);
  assert.equal(t.mesh.receipt(id).status, 'applied');
  assert.deepEqual(t.mesh.receipt(id).deliveries.map(d => d.level), [4]);
  assert.ok(allEmpty(t.mesh.status()));
});

test('last_error: a failed postman call sets it; the re-sent call that answers clears it, so the status does not keep a settled error', async () => {
  let calls = 0;
  const t = make({ postman: body => {
    if (body.items[0].type !== 'note') return settle(body);
    if (++calls === 1) throw new Error('postman: first answer lost');
    return { deliveries: [{ item: body.items[0].item, level: 4, fragment: 'Mara is left handed', about: [], why: 'w' }], none: [] };
  } });
  let atPostmanDone;   // read at postman_done, before any specialist runs (a specialist success also clears it)
  await t.mesh.start(); await t.mesh.idle();
  t.mesh.report = e => { t.events.push(e); if (e.event === 'postman_done') atPostmanDone = t.mesh.state.last_error; };
  const id = await t.mesh.inbox({ kind: 'note', text: 'Mara is left handed.' });
  await t.mesh.idle();
  assert.equal(calls, 2, 'call 1 failed, the re-sent call answered');
  assert.equal(ev(t, 'postman_failed').length, 1);
  assert.equal(atPostmanDone, null, 'the answer clears last_error at once');
  assert.equal(t.mesh.receipt(id).status, 'applied');
  assert.equal(t.mesh.status().last_error, null);
});

test('resume on its own: a loaded state with a queued note is pumped without start() (postman runs, receipt applied)', async () => {
  const store = memStore();
  store.data = { project: 'project_x', mode: 'mesh', started: true, seq: 1, user_seq: 1, post_seq: 0, delivery_seq: 0,
    postbox: [{ id: 'inbox_1', type: 'note', seq: 1, at: '2026-10-23T00:00:00.000Z', text: 'Mara is 40', origin_notes: ['inbox_1'], direct: true, depth: 0, bounces: 0, hops: 0 }],
    receipts: { inbox_1: { id: 'inbox_1', kind: 'note', seq: 1, at: '2026-10-23T00:00:00.000Z', status: 'queued', deliveries: [], ripples: [], applied_at: null, receipt: '' } } };
  const t = make({ store, postman: body => ({ deliveries: body.items.map(i => ({ item: i.item, level: 1, fragment: i.text, about: [], why: 'l1' })), none: [] }), level: () => ({}) });
  await t.mesh.idle();   // no start(): the load itself pumps the restored work
  assert.ok(t.asks.some(a => a.who === 'postman'), 'the postman ran without start()');
  assert.equal(t.mesh.status().started, true);
  assert.equal(t.mesh.receipt('inbox_1').status, 'applied');
  assert.ok(allEmpty(t.mesh.status()));
});

test('resume on its own: a loaded state with nothing pending is not pumped', async () => {
  const store = memStore();
  store.data = { project: 'project_x', mode: 'mesh', started: true, seq: 0, user_seq: 0, post_seq: 0, delivery_seq: 0, postbox: [], receipts: {} };
  const t = make({ store });
  await t.mesh.idle();
  assert.equal(t.asks.length, 0);
  assert.equal(t.mesh.status().settled, true);
});

test('inbox_full: a full inbox throws code inbox_full with HTTP status 429; the refused note is not posted', async () => {
  let release; const gate = new Promise(r => { release = r; });
  const t = make({ config: { ...CONFIG, inboxMax: 1 }, postman: async body => { await gate; return settle(body); } });
  assert.equal(await t.mesh.inbox({ kind: 'note', text: 'one' }), 'inbox_1');
  await assert.rejects(t.mesh.inbox({ kind: 'note', text: 'two' }), err => err.code === 'inbox_full' && err.status === 429 && err.message === 'inbox_full');
  assert.equal(t.mesh.receipt('inbox_2'), null);
  release();
  await t.mesh.idle();
  assert.equal(t.mesh.receipt('inbox_1').status, 'applied');
});

test('receipt: deliveries applied with a ripple still running is applied_rippling, not applied; applied once the ripple is done', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  let release; const gate = new Promise(r => { release = r; });
  let startedL5; const l5Started = new Promise(r => { startedL5 = r; });
  const t = make({ sa,
    postman: body => {
      const i = body.items[0];
      if (i.type === 'note') return { deliveries: [{ item: i.item, level: 4, fragment: 'Mara lost her brother', about: [mara], why: 'w' }], none: [] };
      if (i.type === 'change_report' && i.from_level === 4) return { deliveries: [{ item: i.item, level: 5, fragment: 'Mara: brother lost', about: i.changed.map(c => c.id), why: 'goals depend on characters' }], none: [] };
      return settle(body);
    },
    level: async L => {
      if (L === 4) return { update: [{ node: mara, item: 'inbox_1', add_description: 'Lost her brother.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] }] };
      if (L === 5) { await gate; return {}; }
      return {};
    } });
  t.mesh.report = e => { t.events.push(e); if (e.event === 'specialist_start' && e.level === 5) startedL5(); };
  await t.mesh.inbox({ kind: 'note', text: 'Mara lost her brother.' });
  await l5Started;
  const mid = t.mesh.receipt('inbox_1');
  assert.equal(mid.status, 'applied_rippling');
  assert.equal(mid.applied_at, null);
  assert.ok(mid.deliveries.every(d => d.status === 'applied'), 'the direct delivery is applied');
  assert.deepEqual(mid.ripples.map(x => [x.level, x.status]), [[5, 'running']]);
  assert.match(mid.receipt, /Ripples still in flight: L5 running/);
  assert.equal(ev(t, 'receipt_applied').length, 0, 'no applied event while the ripple runs');
  assert.ok(ev(t, 'receipt_rippling').length >= 1);
  release();
  await t.mesh.idle();
  const done = t.mesh.receipt('inbox_1');
  assert.equal(done.status, 'applied');
  assert.deepEqual(done.ripples.map(x => [x.level, x.status]), [[5, 'applied']]);
  assert.match(done.receipt, /Applied at /);
  const l5start = t.events.indexOf(ev(t, 'specialist_start').find(e => e.level === 5));
  assert.ok(t.events.indexOf(ev(t, 'receipt_applied')[0]) > l5start, 'applied only after the ripple ran');
  assert.ok(allEmpty(t.mesh.status()));
});

test('receipt: a capped ripple counts as final, the receipt is applied', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa, config: { ...CONFIG, rippleCap: 0 },
    postman: body => {
      const i = body.items[0];
      if (i.type === 'note') return { deliveries: [{ item: i.item, level: 4, fragment: 'Mara lost her brother', about: [mara], why: 'w' }], none: [] };
      if (i.type === 'change_report' && i.from_level === 4) return { deliveries: [{ item: i.item, level: 5, fragment: 'Mara: brother lost', about: [mara], why: 'w' }], none: [] };
      return settle(body);
    },
    level: async L => (L === 4 ? { update: [{ node: mara, item: 'inbox_1', add_description: 'Lost her brother.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] }] } : {}) });
  await t.mesh.inbox({ kind: 'note', text: 'Mara lost her brother.' });
  await t.mesh.idle();
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied');
  assert.deepEqual(r.ripples.map(x => [x.level, x.status]), [[5, 'capped']]);
  assert.ok(!/still in flight/.test(r.receipt));
});

test('no ripple hold (directive 69): a ripple create, an inferred ripple update and an inferred ripple link all land; another level\'s create is forwarded to its owner', async () => {
  const sa = fakeSA({ nodes: [
    { kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] },
    { kind: 'goals', name: 'Reach the fleet', description: 'Find the fleet.', time_points: ['time_point_0001'] },
    { kind: 'props', name: 'Old Lantern', description: 'A lamp.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id, goal = sa.g.nodes[1].id, lamp = sa.g.nodes[2].id;
  let l5 = 0, l4c = 0;
  const t = make({ sa,
    postman: body => {
      const i = body.items[0];
      if (i.type === 'note') return { deliveries: [{ item: i.item, level: 4, fragment: 'Mara lost her brother', about: [mara], why: 'w' }], none: [] };
      if (i.type === 'change_report' && i.from_level === 4) return { deliveries: [{ item: i.item, level: 5, fragment: 'Mara: brother lost', about: i.changed.map(c => c.id), why: 'dep' }], none: [] };
      if (i.type === 'correction') return { deliveries: [{ item: i.item, level: 4, fragment: i.text, about: [], why: 'owner' }], none: [] };
      return settle(body);
    },
    level: (L, body) => {
      const type = body.items?.[0]?.type;
      if (L === 4 && type === 'note') return { update: [{ node: mara, item: body.items[0].item, add_description: 'Lost her brother.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] }] };
      if (L === 4 && type === 'correction' && l4c++ === 0) return { add: [{ kind: 'characters', item: body.items[0].item, name: 'Julie Mercer', description: 'Her cousin.', time_points: ['time_point_0001'], born_from: [], inferred: false, based_on: [] }] };
      if (L === 5 && l5++ === 0) {
        const ripple = body.items[0].item;
        return {
          update: [
            { node: goal, item: ripple, add_description: 'Now also avenges her brother.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] },
            { node: goal, item: ripple, add_description: 'Secretly grieving.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: true, based_on: [goal] }],
          add: [
            { kind: 'goals', item: ripple, name: 'Avenge her brother', description: 'd', time_points: ['time_point_0001'], born_from: [mara], inferred: true, based_on: [mara] },
            { kind: 'characters', item: ripple, name: 'Julie Mercer', description: 'Her cousin.', time_points: ['time_point_0001'], born_from: [], inferred: false, based_on: [] }],
          links: [{ node: lamp, relation: 'held_by', target: mara, time_points: [], inferred: true, based_on: [mara] }] };
      }
      return {};
    } });
  await t.mesh.inbox({ kind: 'note', text: 'Mara lost her brother.' });
  await t.mesh.idle();
  // the ripple's writes land: the plain update, the inferred update (its prefix kept), the inferred create and the inferred link
  assert.match(sa.node('Reach the fleet').description, /Now also avenges her brother\./);
  assert.match(sa.node('Reach the fleet').description, /\[inferred from: [^\]]+\] Secretly grieving\./);
  assert.match(sa.node('Avenge her brother').description, /^\[inferred from: /);
  assert.ok(sa.g.semantic.some(x => x.node === lamp && x.target === mara && x.relation === 'held_by'));
  // a create of another level's kind is forwarded to its owner (L4), which writes it; L5 writes no characters
  assert.ok(sa.node('Julie Mercer'));
  assert.equal(sa.g.nodes.length, 5);
  assert.ok(t.asks.filter(a => a.who === 'postman').flatMap(a => a.body.items).some(i => i.type === 'correction' && /Julie Mercer/.test(i.text)));
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied');
  assert.equal(r.held, undefined); assert.equal(ev(t, 'ripple_held').length, 0);
  assert.doesNotMatch(r.receipt, /Held, not written/);
  assert.ok(allEmpty(t.mesh.status()));
});

test('a link with no node at either end is forwarded to L4 as information, not lost', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa,
    postman: body => {
      const i = body.items[0];
      if (i.type === 'note') return { deliveries: [{ item: i.item, level: 4, fragment: 'Ghost and Nowhere are linked', about: [mara], why: 'w' }], none: [] };
      if (i.type === 'correction') return { deliveries: [{ item: i.item, level: 4, fragment: i.text, about: [], why: 'owner' }], none: [] };
      return settle(body);
    },
    level: (L, body) => (L === 4 && body.items[0].type === 'note' ? { links: [{ node: 'Ghost', relation: 'involves', target: 'Nowhere', time_points: [], inferred: false, based_on: [] }] } : {}) });
  await t.mesh.inbox({ kind: 'note', text: 'Ghost and Nowhere are linked.' });
  await t.mesh.idle();
  const corr = t.asks.filter(a => a.who === 'postman').flatMap(a => a.body.items).filter(i => i.type === 'correction');
  assert.equal(corr.length, 1);
  assert.match(corr[0].text, /Link with no node at either end/);
  assert.equal(t.levelAsks(4).filter(a => a.body.items[0].type === 'correction').length, 1);
  assert.equal(sa.g.semantic.length, 0);
  assert.equal(t.mesh.receipt('inbox_1').status, 'applied');
  assert.ok(allEmpty(t.mesh.status()));
});

test('more links from one source than the write rounds allow are kept as notes on that source: none lost', async () => {
  const props = Array.from({ length: 10 }, (_, k) => ({ kind: 'locations', name: 'Place ' + k, description: 'd', time_points: ['time_point_0001'] }));
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }, ...props] });
  const mara = sa.g.nodes[0].id, targets = sa.g.nodes.slice(1).map(n => n.id);
  const t = make({ sa,
    postman: body => (body.items[0].type === 'note' ? { deliveries: [{ item: body.items[0].item, level: 4, fragment: 'Mara has ten props', about: [mara], why: 'w' }], none: [] } : settle(body)),
    level: (L, body) => (L === 4 && body.items[0].type === 'note' ? { links: targets.map(target => ({ node: mara, relation: 'positioned_at', target, time_points: [], inferred: false, based_on: [] })) } : {}) });
  await t.mesh.inbox({ kind: 'note', text: 'Mara has ten places.' });
  await t.mesh.idle();
  // 8 rounds write one link per round; the two left over are text on Mara, so all ten are kept
  assert.equal(sa.g.semantic.length, 8);
  assert.equal((sa.node('Mara').fields.notes.match(/^positioned_at: /gm) || []).length, 2);
  assert.equal(t.mesh.receipt('inbox_1').status, 'applied');
  assert.ok(allEmpty(t.mesh.status()));
});

test('curly apostrophe and em dash round-trip byte-exact: postman -> inbox -> specialist -> node -> receipt (directive 65)', async () => {
  const text = 'Rosa Vega is Julie’s cousin — she has been covering Julie’s shifts in secret.';
  const sa = fakeSA();
  const t = make({ sa,
    postman: body => body.items[0].type !== 'note' ? settle(body) : { deliveries: [{ item: 'inbox_1', level: 4, fragment: text, about: [], why: 'the people' }], none: [] },
    level: (L, body) => {
      if (L === 4) {
        assert.equal(body.items[0].fragment, text);
        return { add: [{ kind: 'characters', item: 'inbox_1', name: 'Rosa Vega', description: text, time_points: ['time_point_0001'], born_from: [], inferred: false, based_on: ['inbox_1'] }],
          receipts: [{ item: 'inbox_1', applied: 'Added Rosa Vega: ' + text }] };
      }
      return {};
    } });
  await t.mesh.inbox({ kind: 'note', text });
  await t.mesh.idle();
  assert.equal(t.levelAsks(4)[0].body.items[0].fragment, text);
  assert.equal(sa.node('Rosa Vega').description, text);
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied');
  assert.ok(r.receipt.includes(text));
  assert.ok(allEmpty(t.mesh.status()));
});

test('the state file is UTF-8: a curly apostrophe and an em dash are written as UTF-8 bytes and read back unchanged', async () => {
  const os = await import('node:os');
  const { fileStateStore } = await import('./graph-note.mjs');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'gn-utf8-'));
  try {
    const store = fileStateStore(dir, 'project_x');
    const text = 'Julie’s shifts — in secret';
    await store.save({ receipts: { inbox_1: { applied: text } } });
    assert.ok(fs.readFileSync(store.file).includes(Buffer.from(text, 'utf8')));
    assert.equal((await store.load()).receipts.inbox_1.applied, text);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test('an about id that is not a node is kept as text in the delivery, never dropped (directive 69)', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  let seen = null;
  const t = make({ sa,
    postman: body => (body.items[0].type === 'note' ? { deliveries: [{ item: body.items[0].item, level: 4, fragment: 'Mara and a ghost', about: [mara, 'ghost-9'], why: 'w' }], none: [] } : settle(body)),
    level: (L, body) => { if (L === 4) seen = body.items[0].fragment; return {}; } });
  await t.mesh.inbox({ kind: 'note', text: 'Mara and a ghost.' });
  await t.mesh.idle();
  assert.match(seen, /Mara and a ghost/); assert.match(seen, /about, not a node id: ghost-9/);
  assert.equal(t.mesh.receipt('inbox_1').status, 'applied');
  assert.ok(allEmpty(t.mesh.status()));
});

// ---- directive 69 3a: content over the hop cap is written as text; the cap stops routing only
test('over the hop cap: no correction is routed on; the content is written as notes on the node it is about and the receipt says where', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }, { kind: 'setting', name: 'Port City', description: 'A port.', time_points: ['time_point_0001'] }] });
  const [mara, port] = sa.g.nodes.map(n => n.id);
  const t = make({ sa, config: { ...CONFIG, hopsMax: 0 },
    postman: body => (body.items[0].type === 'note' ? { deliveries: [{ item: body.items[0].item, level: 4, fragment: body.items[0].text, about: [mara], why: 'w' }], none: [] } : settle(body)),
    level: (L) => (L === 4 ? { update: [{ node: port, item: 'inbox_1', add_description: 'Always raining.', set_description: null, set_fields: null, add_born_from: [], fields: null, inferred: false, based_on: [] }] } : {}) });
  await t.mesh.inbox({ kind: 'note', text: 'Mara wants to leave the port city, where it is always raining.' });
  await t.mesh.idle();
  assert.equal(t.asks.filter(a => a.who === 'postman').flatMap(a => a.body.items).filter(i => i.type === 'correction').length, 0, 'the cap stops routing: no correction is posted');
  assert.equal(sa.node('Port City').description, 'A port.', 'the description is not written over the cap');
  assert.match(sa.node('Port City').fields.notes, /^Over the hop cap \(L4 -> L2, setting\): Update setting \S+ "Port City"/m);
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.status, 'applied');
  assert.deepEqual(r.landed.map(x => x.landed_on.map(n => n.name)), [['Port City']]);
  assert.match(r.receipt, /Over the hop cap, kept as notes: L4 to L2: Port City \(setting\)/);
  assert.ok(ev(t, 'over_cap').length === 1);
  assert.equal(t.mesh.status().rejected.total, 0);
  assert.ok(allEmpty(t.mesh.status()));
});

test('over the hop cap with no node about: the text lands on the first node of the level it was headed for (a name in the text first)', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }, { kind: 'goals', name: 'Escape plan', description: 'Plan A.', time_points: ['time_point_0001'] }] });
  const t = make({ sa, config: { ...CONFIG, hopsMax: 0 },
    postman: body => (body.items[0].type === 'note' ? { deliveries: [{ item: body.items[0].item, level: 4, fragment: body.items[0].text, about: [], why: 'w' }], none: [] } : settle(body)),
    level: (L, body) => (L === 4 && body.items[0].type === 'note' ? { add: [{ kind: 'goals', item: 'inbox_1', name: 'Leave the port', description: 'Mara wants to leave.', time_points: ['time_point_0001'], born_from: [sa.g.nodes[0].id], inferred: false, based_on: [] }] } : {}) });
  await t.mesh.inbox({ kind: 'note', text: 'Mara wants to leave the port city.' });
  await t.mesh.idle();
  assert.equal(sa.node('Leave the port'), undefined, 'the over-cap goal is not created as a node');
  assert.match(sa.node('Escape plan').fields.notes, /^Over the hop cap \(L4 -> L5, goals\): Add goals "Leave the port"/m);
  const r = t.mesh.receipt('inbox_1');
  assert.deepEqual(r.landed.map(x => x.landed_on.map(n => n.name)), [['Escape plan']]);
  assert.equal(r.status, 'applied');
});

test('over the hop cap with no node at the target level: the text is kept on the receipt only, and the receipt says so', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const before = sa.g.nodes.length;
  const t = make({ sa, config: { ...CONFIG, hopsMax: 0 },
    postman: body => (body.items[0].type === 'note' ? { deliveries: [{ item: body.items[0].item, level: 4, fragment: body.items[0].text, about: [], why: 'w' }], none: [] } : settle(body)),
    level: (L, body) => (L === 4 && body.items[0].type === 'note' ? { add: [{ kind: 'goals', item: 'inbox_1', name: 'Leave the port', description: 'Mara wants to leave.', time_points: ['time_point_0001'], born_from: [sa.g.nodes[0].id], inferred: false, based_on: [] }] } : {}) });
  await t.mesh.inbox({ kind: 'note', text: 'Mara wants to leave the port city.' });
  await t.mesh.idle();
  assert.equal(sa.g.nodes.length, before);
  const r = t.mesh.receipt('inbox_1');
  assert.equal(r.landed.length, 1);
  assert.equal(r.landed[0].landed_on, null);
  assert.match(r.receipt, /receipt only, no node at that level/);
  assert.equal(r.status, 'applied');
});

// ---- directive 69 3b: Story Atom's rejected writes, per level and total, in the status and the saved state
test('status and saved state count Story Atom rejected writes per level and in total (every write result)', async () => {
  const sa = fakeSA();
  let rejectOnce = true;
  const orig = sa.call.bind(sa);
  sa.call = async (name, args) => {
    if (name === 'story_atom_change' && rejectOnce && args.forms.characters) { rejectOnce = false; return { structuredContent: { written: 0, rejected: [{ entry: args.forms.characters[0] }] } }; }
    return orig(name, args);
  };
  const t = make({ sa,
    postman: body => (body.items[0].type === 'note' ? { deliveries: [{ item: body.items[0].item, level: 4, fragment: body.items[0].text, about: [], why: 'w' }], none: [] } : settle(body)),
    level: (L, body) => (L === 4 && body.items[0].type === 'note' ? { add: [{ kind: 'characters', item: 'inbox_1', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'], born_from: [], inferred: false, based_on: [] }] } : {}) });
  await t.mesh.inbox({ kind: 'note', text: 'Mara is 40.' });
  await t.mesh.idle();
  const s = t.mesh.status();
  assert.deepEqual(s.rejected, { total: 1, by_level: { L1: 0, L2: 0, L3: 0, L4: 1, L5: 0, L6: 0 } });
  assert.equal(Object.values(s.rejected.by_level).reduce((a, b) => a + b, 0), s.rejected.total);
  assert.equal(s.completed.find(c => c.level === 4).rejected, 1);
  assert.equal(t.store.data.rejected.total, 1, 'the count is saved with the state');
});

test('directive 72: an update whose node is absent from the fresh read is forwarded to L4 as information, not skipped', async () => {
  const sa = fakeSA({ nodes: [{ kind: 'characters', name: 'Mara', description: 'A pilot.', time_points: ['time_point_0001'] }] });
  const mara = sa.g.nodes[0].id;
  const t = make({ sa });
  const real = t.mesh._graph.bind(t.mesh); let reads = 0;
  t.mesh._graph = async () => { const g = await real(); reads++; return reads === 1 ? g : { ...g, nodes: g.nodes.filter(n => n.id !== mara) }; };   // gone from the fresh read (second read on)
  const posted = [], realPost = t.mesh._post.bind(t.mesh);
  t.mesh._post = item => { posted.push(item); return realPost(item); };
  const stats = { added: 0, updated: 0, links: 0, rejected: 0, inferred: 0, identity: 0, notes_written: 0, unattached: [], converted: 0, bounced: 0 };
  const batch = [{ item: 'inbox_1', seq: 1, hops: 0, depth: 0, origin_notes: [], direct: true, type: 'delivery', at: new Date().toISOString() }];
  await t.mesh._apply(4, defs, batch, { update: [{ node: mara, item: 'inbox_1', add_description: 'Doctor now.' }] }, { stage: 'test', stats }, { receipts: new Map(), bounced: new Set() });
  const fwd = posted.filter(p => p.type === 'correction' && p.hint_level === 4 && p.hint_kind === 'information');
  assert.equal(fwd.length, 1);
  assert.match(fwd[0].text, /absent from the fresh read/);
  assert.match(fwd[0].text, /Doctor now\./);
  assert.equal(sa.g.nodes.find(n => n.id === mara).description, 'A pilot.', 'nothing is written to the absent node');
});
