// Cleanup stage (ctx.cleanupOnly): today's whole-list binding fed only what binding left. Fake client and model as in binding.test.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runBinding, runCleanup } from './binding.mjs';
import { loadDefs } from './schema.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
await loadDefs();

const CONFIG = { provider: 'test', repairModel: 'm-test', repairEffort: 'low', repairMaxTokens: 1000, bindingPasses: 1 };
const tp = i => `time_point_${String(i + 1).padStart(4, '0')}`;
const TPS = ['Tony Stark walks into the lab.', 'Stark looks at the suit.', 'Pepper Potts calls Stark.', 'Stark leaves the lab.'];

// ---- in-memory Story Atom: story_atom_graph and story_atom_change (the writes are accepted, nothing is validated here)
function fakeSA({ nodes, parents = {}, semantic = [] }) {
  const st = { tps: TPS.map((text, i) => ({ id: tp(i), order: i + 1, text })), nodes: new Map(), parents: structuredClone(parents), semantic: structuredClone(semantic), counter: 100 };
  for (const n of nodes) st.nodes.set(n.id, { version: 1, description: '', fields: {}, ...n });
  const client = {
    async call(name, args) {
      if (name === 'story_atom_graph') {
        return { structuredContent: {
          time_points: st.tps.map(t => ({ ...t })), nodes: [...st.nodes.values()].map(n => ({ ...n, fields: { ...n.fields } })),
          parents: structuredClone(st.parents), semantic: structuredClone(st.semantic), counts: {},
        } };
      }
      if (name !== 'story_atom_change') throw new Error('unexpected tool ' + name);
      let written = 0;
      for (const [kind, entries] of Object.entries(args.forms)) for (const e of entries) {
        if (e.node && st.nodes.has(e.node)) { if (e.born_from) st.parents[e.node] = e.born_from; written++; continue; }
        if (kind === 'time_point') continue;
        written++;
      }
      return { structuredContent: { written, rejected: [] } };
    },
  };
  return { st, client };
}

// the call type is the prefix of the prompt_cache_key (callType_tier1hash_tier2hash)
const typeOf = cacheKey => cacheKey.replace(/_[0-9a-f]{8}_[0-9a-f]{8}$/, '').replace(/^binding_/, '');

/** Fake model: records every call; the round 1 grouping answers come from respond(type). */
function fakeAsk(respond = () => ({})) {
  const calls = [];
  const ask = async ({ messages, cacheKey, tools }) => {
    const type = typeOf(cacheKey);
    calls.push({ type, messages: structuredClone(messages), tools });
    const out = respond(type);
    return { text: JSON.stringify(out), input: 10, output: 5, reasoning: 1, cached: 4, format: 'json_schema', cache_key: cacheKey };
  };
  return { ask, calls, of: type => calls.filter(c => c.type === type) };
}

const grp = (canonical, members) => ({ canonical, members, evidence: [], why: 'test' });
const respond = type => (type === 'characters' ? { groups: [grp('TONY STARK', ['c1', 'c2'])] } : type === 'props' ? { groups: [grp('PHONE', ['p1', 'p2'])] } : {});

// Tony Stark (c1) is the canonical identity; Stark (c2) is born_from it (the characters identity link, as binding writes it).
// The phone (p1) is canonical; STARK'S PHONE (p2) is same_as it (the same_as link of the other kinds).
const starkScenario = () => fakeSA({
  nodes: [
    { id: 'c1', kind: 'characters', name: 'Tony Stark', time_points: [tp(0)] },
    { id: 'c2', kind: 'characters', name: 'Stark', time_points: [tp(1), tp(3)] },
    { id: 'c3', kind: 'characters', name: 'Pepper Potts', time_points: [tp(2)] },
    { id: 'p1', kind: 'props', name: 'PHONE', time_points: [tp(0)] },
    { id: 'p2', kind: 'props', name: "STARK'S PHONE", time_points: [tp(2)] },
  ],
  parents: { c2: ['c1'] },
  semantic: [{ node: 'p2', relation: 'same_as', target: 'p1', time_points: [tp(2)] }],
});

const rowsOf = (records, stage) => records.filter(r => r.stage === stage);
/** The FULL LIST node lines of a whole-list call: "<id> | <name> | ...". */
const listLines = messages => messages.at(-1).content.split('\n').filter(l => /^[a-z]\d+ \| /.test(l));
const listedNames = messages => listLines(messages).map(l => l.split(' | ')[1]);

// sha256 of the characters call input (system, roster and list) with the default mode: pinned to the input built before this change (HEAD)
const DEFAULT_CHARACTERS_INPUT_SHA = '8645e538cafeec578f4a3c83aea97548fe87fa9c7a0611f32df40454d768b539';

test('default mode: the characters call input is byte-identical to the pre-change input (Tony Stark and Stark both listed)', async () => {
  const sa = starkScenario(), model = fakeAsk(respond);
  const records = [], reports = [];
  await runBinding({ client: sa.client, project: 'p1', ask: model.ask, config: CONFIG, record: async r => { records.push(r); }, report: r => { reports.push(r); } });
  const [call] = model.of('characters');
  const sha = createHash('sha256').update(JSON.stringify(call.messages)).digest('hex');
  assert.equal(sha, DEFAULT_CHARACTERS_INPUT_SHA, 'actual sha256 ' + sha);
  assert.deepEqual(listedNames(call.messages), ['Tony Stark', 'Stark', 'Pepper Potts']);
  // no cleanup stage anywhere in the default mode
  assert.equal(records.filter(r => r.stage === 'cleanup' || r.sub_stage).length, 0);
  assert.equal(reports.filter(r => r.stage === 'cleanup').length, 0);
  assert.ok(rowsOf(records, 'binding_1_characters').some(r => r.kind === 'model'));
});

test('cleanup: the characters call lists Tony Stark once and not Stark; Stark is not in the list at all', async () => {
  const sa = starkScenario(), model = fakeAsk(respond);
  const records = [];
  await runCleanup({ client: sa.client, project: 'p1', ask: model.ask, config: CONFIG, record: async r => { records.push(r); }, report: () => {} });
  const [call] = model.of('characters');
  assert.deepEqual(listedNames(call.messages), ['Tony Stark', 'Pepper Potts']);
  assert.equal(listLines(call.messages).filter(l => l.includes('Tony Stark')).length, 1);
  assert.equal(listLines(call.messages).filter(l => /^c2 \|/.test(l)).length, 0);
  // the props list follows the same rule: STARK'S PHONE is same_as PHONE, so only PHONE is listed
  const [props] = model.of('props');
  assert.deepEqual(listedNames(props.messages), ['PHONE']);
});

test('cleanup: every record row and report event carries stage cleanup; the stage it had moves to sub_stage', async () => {
  const sa = starkScenario(), model = fakeAsk(respond);
  const records = [], reports = [];
  await runCleanup({ client: sa.client, project: 'p1', ask: model.ask, config: CONFIG, record: async r => { records.push(r); }, report: r => { reports.push(r); } });
  assert.ok(records.length > 0);
  assert.ok(records.every(r => r.stage === 'cleanup'), JSON.stringify(records.filter(r => r.stage !== 'cleanup').map(r => r.kind)));
  assert.ok(reports.length > 0);
  assert.ok(reports.every(r => r.stage === 'cleanup'));
  const model1 = records.find(r => r.kind === 'model' && r.sub_stage === 'binding_1_characters');
  assert.ok(model1, 'the model row keeps its binding stage as sub_stage');
  assert.ok(records.some(r => r.kind === 'binding_loops_done' && r.stage === 'cleanup'));
  assert.ok(reports.some(r => r.type === 'binding_write' && r.stage === 'cleanup'));
});

test('cleanup and default mode snapshot: same system prompt, same roster; only the list differs', async () => {
  const dflt = fakeAsk(respond), clean = fakeAsk(respond);
  await runBinding({ client: starkScenario().client, project: 'p1', ask: dflt.ask, config: CONFIG });
  await runCleanup({ client: starkScenario().client, project: 'p1', ask: clean.ask, config: CONFIG });
  const [d] = dflt.of('characters'), [c] = clean.of('characters');
  assert.equal(c.messages[0].content, d.messages[0].content, 'tier 1 identical');
  assert.equal(c.messages[1].content, d.messages[1].content, 'tier 2 roster identical (already canonical)');
  const head = s => s.slice(0, s.indexOf('FULL LIST'));
  assert.equal(head(c.messages.at(-1).content), head(d.messages.at(-1).content), 'context and header identical');
  assert.notEqual(c.messages.at(-1).content, d.messages.at(-1).content);
});

// Locations: a same_as link (the form every non-character kind uses) folds the merged place into its canonical one.
const placeScenario = () => fakeSA({
  nodes: [
    { id: 'l1', kind: 'locations', name: 'Abandoned Warehouse', time_points: [tp(0)] },
    { id: 'l2', kind: 'locations', name: 'Old Mill', time_points: [tp(1)] },
    { id: 'l3', kind: 'locations', name: 'Harbor Dock', time_points: [tp(2)] },
  ],
  semantic: [{ node: 'l2', relation: 'same_as', target: 'l1', time_points: [tp(1)] }],
});

test('cleanup: a location merged by same_as is listed once, under its canonical place; default mode lists every place', async () => {
  const model = fakeAsk(() => ({}));
  await runBinding({ client: placeScenario().client, project: 'p1', ask: model.ask, config: CONFIG });
  const [dflt] = model.of('locations');
  assert.deepEqual(listedNames(dflt.messages), ['Abandoned Warehouse', 'Old Mill', 'Harbor Dock']);

  const clean = fakeAsk(() => ({}));
  await runCleanup({ client: placeScenario().client, project: 'p1', ask: clean.ask, config: CONFIG });
  const [cl] = clean.of('locations');
  assert.deepEqual(listedNames(cl.messages), ['Abandoned Warehouse', 'Harbor Dock']);
  assert.equal(listLines(cl.messages).filter(l => /^l2 \|/.test(l)).length, 0);
});
