import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sceneHeadingOf, mentionClass, writeMentions, secondPass, mergePasses, answersOf, cuesIn, lastNamedActor, resolvedLine } from './mentions.mjs';
import { indexGraph } from './binding.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
process.env.STAGE2_SA_ROOT ||= path.resolve(here, '../..');   // this repo: the engine reads Story Atom from where it lives
const CONFIG = { provider: 'test', repairModel: 'm-test', repairEffort: 'low', repairMaxTokens: 1000 };

test('an ALL-CAPS descriptor after a determiner is a vague mention, not a name (An older MAN)', () => {
  assert.equal(mentionClass('An older MAN'), 'vague');
  assert.equal(mentionClass('A MAN'), 'vague');
  assert.equal(mentionClass('the man in the jacket'), 'vague');
});
test('a real name is still a name, and pronouns stay pronouns', () => {
  assert.equal(mentionClass('EVAN'), null);
  assert.equal(mentionClass('Dr. Shah'), null);
  assert.equal(mentionClass('DOCKMASTER'), null);
  assert.equal(mentionClass('he'), 'pronoun');
});

// ---- fakes: an in-memory Story Atom (story_atom_graph / story_atom_change) and a model call that answers from the request body
const TPS = ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004'];
const TEXTS = ['Harry Potter walks in.', 'HARRY: Hello, Ron.', 'he waves at the door.', 'RON: Hi, Harry.'];
function snapshot(nodes, semantic = []) {
  return {
    time_points: TPS.map((id, i) => ({ id, order: i + 1, text: TEXTS[i] })),
    nodes: nodes.map(n => ({ version: 1, fields: {}, description: '', time_points: [], ...n })),
    parents: {}, semantic, counts: {},
  };
}
function fakeClient(sc) {
  const calls = [];
  return {
    calls,
    async call(name, args) {
      calls.push({ name, args: structuredClone(args) });
      if (name === 'story_atom_graph') return { structuredContent: structuredClone(sc) };
      if (name === 'story_atom_change') return { structuredContent: { written: 1, rejected: [] } };
      throw new Error('unexpected tool ' + name);
    },
  };
}
// the call type is the prefix of the prompt_cache_key (callType_tier1hash_tier2hash)
const typeOf = cacheKey => cacheKey.replace(/_[0-9a-f]{8}_[0-9a-f]{8}$/, '').replace(/^binding_/, '');
function fakeAsk(respond) {
  const log = [];
  const ask = async ({ cacheKey, messages }) => {
    const type = typeOf(cacheKey), body = JSON.parse(messages.at(-1).content);
    log.push({ type, body });
    const out = respond({ type, body });
    return { text: JSON.stringify(out ?? {}), input: 10, output: 5, reasoning: 1, cached: 4, format: 'json_schema', cache_key: cacheKey };
  };
  return { ask, log, sent: type => log.filter(l => l.type === type) };
}

const HARRY = { id: 'character_harry', kind: 'characters', name: 'Harry Potter', time_points: ['time_point_0001', 'time_point_0002'] };
const RON = { id: 'character_ron', kind: 'characters', name: 'Ron Weasley', time_points: ['time_point_0002', 'time_point_0004'] };
const NOTES_3 = { id: 'info_tp3', kind: 'information', name: 'time_point_0003 notes', time_points: ['time_point_0003'], fields: { notes: 'mentions: ["he"]' } };

test('a resolved time point mention adds that time point to the named character (absorption, one characters form)', async () => {
  const sc = snapshot([HARRY, RON, NOTES_3]);
  const client = fakeClient(sc);
  const ctx = { client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const row = {
    mentions: [{ node: 'mention:time_point_0003:he', time_point: 'time_point_0003', text: 'he', cls: 'pronoun', notes_node: 'info_tp3' }],
    decisions: [{ mentions: [{ node: 'mention:time_point_0003:he', time_point: 'time_point_0003', refers_to: 'character_harry', evidence: 'Harry Potter walks in', status: 'resolved' }] }],
    calls: 1,
  };
  const stats = await writeMentions(ctx, 'characters', row);
  assert.equal(stats.absorbed.time_points_added, 1);
  const changes = client.calls.filter(c => c.name === 'story_atom_change');
  const forms = changes.flatMap(c => c.args.forms.characters ?? []);
  const entry = forms.find(e => e.node === 'character_harry');
  assert.ok(entry, 'the named character gets a characters form');
  assert.deepEqual(entry.time_points, ['time_point_0001', 'time_point_0002', 'time_point_0003'], 'the character gains the time point and keeps its own');
  assert.equal(entry.expected_version, 1);
  // the evidence is a resolved line on the time point notes node too
  assert.ok(JSON.stringify(changes.map(c => c.args)).includes(resolvedLine('he', 'Harry Potter', 'character_harry', 'Harry Potter walks in').replace(/"/g, '\\"')));
});

const castForms = client => client.calls.filter(c => c.name === 'story_atom_change').flatMap(c => c.args.forms.time_point ?? []);

test('a resolved mention of someone in the scene joins the time point cast, and the cast already there stays', async () => {
  const sc = snapshot([HARRY, RON, NOTES_3]);
  sc.time_points[2].cast = ['character_ron'];
  const client = fakeClient(sc);
  const ctx = { client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const row = {
    mentions: [{ node: 'mention:time_point_0003:he', time_point: 'time_point_0003', text: 'he', cls: 'pronoun', notes_node: 'info_tp3' }],
    decisions: [{ mentions: [{ node: 'mention:time_point_0003:he', time_point: 'time_point_0003', refers_to: 'character_harry', evidence: 'Harry Potter walks in', status: 'resolved', in_scene: true }] }],
    calls: 1,
  };
  await writeMentions(ctx, 'characters', row);
  assert.deepEqual(castForms(client), [{ time_point: 'time_point_0003', cast: ['character_ron', 'character_harry'] }]);
});

test('a resolved mention of someone only talked about stays off the time point cast', async () => {
  const sc = snapshot([HARRY, RON, NOTES_3]);
  const client = fakeClient(sc);
  const ctx = { client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const row = {
    mentions: [{ node: 'mention:time_point_0003:he', time_point: 'time_point_0003', text: 'he', cls: 'pronoun', notes_node: 'info_tp3' }],
    decisions: [{ mentions: [{ node: 'mention:time_point_0003:he', time_point: 'time_point_0003', refers_to: 'character_harry', evidence: 'Harry Potter walks in', status: 'resolved', in_scene: false }] }],
    calls: 1,
  };
  await writeMentions(ctx, 'characters', row);
  assert.deepEqual(castForms(client), []);
});

test('a mention node resolved at one time point adds that person to the cast of that time point only', async () => {
  const sc = snapshot([HARRY, RON, { id: 'n_he', kind: 'characters', name: 'he', time_points: ['time_point_0003', 'time_point_0004'] }]);
  const client = fakeClient(sc);
  const ctx = { client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const row = {
    mentions: [{ node: 'n_he', time_point: 'time_point_0003', cls: 'pronoun' }, { node: 'n_he', time_point: 'time_point_0004', cls: 'pronoun' }],
    decisions: [{ mentions: [
      { node: 'n_he', time_point: 'time_point_0003', refers_to: 'character_harry', evidence: 'Harry Potter walks in', status: 'resolved', in_scene: true },
      { node: 'n_he', time_point: 'time_point_0004', refers_to: null, evidence: '', status: 'unresolved', in_scene: false },
    ] }],
    calls: 1,
  };
  await writeMentions(ctx, 'characters', row);
  assert.deepEqual(castForms(client), [{ time_point: 'time_point_0003', cast: ['character_harry'] }]);
});

test('the mention prompt tells the model a pair is the other person, so both people reach the cast', async () => {
  const { readFile } = await import('node:fs/promises');
  const prompt = await readFile(new URL('./prompts/binding_mentions_characters.md', import.meta.url), 'utf8');
  assert.match(prompt, /A PAIR:/);
  assert.match(prompt, /their -> Ron Weasley/);
});

test('secondPass sends only the still-open mentions, and its answer overrides an unresolved first answer', async () => {
  const sc = snapshot([HARRY, RON, { id: 'n_he', kind: 'characters', name: 'he', time_points: ['time_point_0003', 'time_point_0004'] }]);
  const g = indexGraph(sc);
  const row = {
    mentions: [
      { node: 'n_he', time_point: 'time_point_0003', cls: 'pronoun' },
      { node: 'n_he', time_point: 'time_point_0004', cls: 'pronoun' },
    ],
    decisions: [{ mentions: [
      { node: 'n_he', time_point: 'time_point_0003', refers_to: 'character_harry', evidence: 'Harry Potter walks in', status: 'resolved' },
      { node: 'n_he', time_point: 'time_point_0004', refers_to: null, evidence: '', status: 'unresolved' },
    ] }],
    calls: 1,
  };
  const fake = fakeAsk(({ body }) => ({ mentions: body.mentions.map(m => ({ node: m.node, time_point: m.time_point, refers_to: 'character_ron', evidence: 'RON: Hi, Harry.', status: 'resolved' })) }));
  const ctx = { client: fakeClient(sc), project: 'p1', config: CONFIG, record: async () => {}, report: () => {}, ask: fake.ask };
  const second = await secondPass(ctx, g, 'characters', row);
  const sent = fake.sent('mentions_characters');
  assert.equal(second.calls, 1);
  assert.equal(sent.length, 1, 'one wide call for the one open mention');
  assert.deepEqual(sent[0].body.mentions.map(m => [m.node, m.time_point]), [['n_he', 'time_point_0004']], 'the resolved mention is not sent again');
  assert.equal(sent[0].body.pass, 'second');
  assert.deepEqual(sent[0].body.mentions[0].cues, ['[time_point_0002] HARRY', '[time_point_0004] RON']);
  const merged = mergePasses(g, 'characters', row, second);
  const byTp = Object.fromEntries(merged.decisions[0].mentions.map(m => [m.time_point, m]));
  assert.equal(byTp.time_point_0004.refers_to, 'character_ron', 'the second pass answer overrides the unresolved first answer');
  assert.equal(byTp.time_point_0003.refers_to, 'character_harry', 'a first answer that resolved stays');
  assert.equal(merged.calls, 2);
  assert.equal(answersOf(merged).get('n_he|time_point_0004').refers_to, 'character_ron');
});

test('secondPass sends nothing when every mention is already resolved', async () => {
  const sc = snapshot([HARRY, { id: 'n_he', kind: 'characters', name: 'he', time_points: ['time_point_0003'] }]);
  const g = indexGraph(sc);
  const row = {
    mentions: [{ node: 'n_he', time_point: 'time_point_0003', cls: 'pronoun' }],
    decisions: [{ mentions: [{ node: 'n_he', time_point: 'time_point_0003', refers_to: 'character_harry', evidence: 'Harry Potter walks in', status: 'resolved' }] }],
    calls: 1,
  };
  const fake = fakeAsk(() => ({ mentions: [] }));
  const ctx = { client: fakeClient(sc), project: 'p1', config: CONFIG, record: async () => {}, report: () => {}, ask: fake.ask };
  const second = await secondPass(ctx, g, 'characters', row);
  assert.equal(second.calls, 0);
  assert.equal(fake.log.length, 0);
});

test('cues and the last named actor come from the speaker lines and the spoken_by / done_by links', () => {
  const sc = snapshot([HARRY, RON], [{ node: 'character_harry', relation: 'spoken_by', target: 'character_harry', time_points: ['time_point_0002'] }]);
  const g = indexGraph(sc);
  assert.deepEqual(cuesIn([{ id: 'time_point_0002', text: 'HARRY: Hello, Ron.' }]), ['[time_point_0002] HARRY']);
  assert.equal(lastNamedActor(g, 2)?.name, 'Harry Potter', 'the nearest speaker at or before index 2');
  assert.equal(lastNamedActor(g, 0), null, 'nothing spoke before the first time point');
});

test('the two mention prompts contain none of the project names', () => {
  const names = ['Julie', 'Evan', 'Mercer', 'Grant', 'Last Light', 'June Bell', 'Reed', 'Shah', 'Leena', 'Crane', 'Hale'];
  const re = new RegExp(`\\b(${names.map(n => n.replace(/ /g, '\\s+')).join('|')})\\b`, 'i');
  for (const f of ['binding_mentions_characters.md', 'binding_mentions_locations.md']) {
    const text = fs.readFileSync(path.join(here, 'prompts', f), 'utf8');
    assert.doesNotMatch(text, re, f);
  }
});

test('a mention gets the scene heading it plays under, however far back: the nearby text may name only some other place', () => {
  const g = { tpIdx: new Map([['t1', 0], ['t2', 1], ['t3', 2], ['t4', 3]]), tps: [
    { id: 't1', text: 'INT. CENTRAL PERK - DAY Rachel pours coffee.' },
    { id: 't2', text: 'He works at the theatre down the block.' },
    { id: 't3', text: 'You need a life outside this room. EXT. BLEECKER STREET - NIGHT Ross waits.' },
    { id: 't4', text: 'He checks his watch.' },
  ] };
  assert.equal(sceneHeadingOf(g, 't2'), 'INT. CENTRAL PERK - DAY');
  assert.equal(sceneHeadingOf(g, 't4'), 'EXT. BLEECKER STREET - NIGHT');
  assert.equal(sceneHeadingOf({ tpIdx: new Map([['a', 0]]), tps: [{ id: 'a', text: 'Chapter one. Rain on the moor.' }] }, 'a'), null, 'prose has no heading');
});
