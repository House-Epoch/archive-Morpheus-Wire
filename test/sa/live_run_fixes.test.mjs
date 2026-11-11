// Regression tests for the first live run (2026-11-11, build cb4cd82): every point where a tester agent, following only the
// served instructions, was left guessing on the Story Atom side.
import test from 'node:test';
import assert from 'node:assert/strict';
import { startStoryAtom } from '../helpers/sa_server.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { issueToken } from '../../service/sa/auth.mjs';
import { createSdkBridge } from '../../service/sdk/bridge.mjs';
import { tokensOf, READ_BUDGETS } from '../../service/sa/budget.mjs';
import { SKILL, TOOLS, CONNECT, CONFIRM_RULE } from '../../service/sa/tools.mjs';
import { COVER_FIX } from '../../service/sa/cover.mjs';
import { PICK_SHAPE } from '../../service/sa/workspaces.mjs';
import { auditGraph } from '../../service/sa/audit.mjs';
import { currentJob } from '../../service/sa/pass.mjs';
import { stepOfWave, HYBRID_STEPS } from '../../service/sa/hybrid/build.mjs';

const N = 160;   // a story long enough that the 2K brief must page its lists to stay inside its budget
async function seed(store, project_id) {
  const places = ['location_dock', 'location_ferry_deck', 'location_harbour_office', 'location_lighthouse'];
  for (const [i, id] of places.entries()) await store.insert('sa_nodes', { project_id, id, kind: 'locations', level: 4, name: `Place ${i + 1} ${'with a long descriptive name '.repeat(2)}`, version: 1, fields: {}, time_points: [], media: [] });
  for (let c = 1; c <= 40; c++) await store.insert('sa_nodes', { project_id, id: `character_c${c}`, kind: 'characters', level: 4, name: `Character Number ${c}`, version: 1,
    description: 'A person on the dock who watches the boats and says very little. '.repeat(3), fields: {}, time_points: [], media: [] });
  for (let i = 1; i <= N; i++) {
    const id = `time_point_${String(i).padStart(4, '0')}`;
    await store.insert('sa_time_points', { project_id, id, order: i, text: `Beat ${i}. Character Number ${1 + (i % 40)} unties the rope from the dock and looks at the ferry.`,
      location: places[Math.floor(i / 2) % places.length], cast: [`character_c${1 + (i % 40)}`], dialogue: [], props: [], media: [] });
  }
}

test('item 1: brief, cards and story_map carry their compact read in the TEXT block, within the documented budget; the workspace form is bounded', async () => {
  const sa = await startStoryAtom(), nik = await sa.signIn('Reads');
  try {
    const p = await sa.call(nik.token, 'story_atom_projects', { action: 'create', name: 'Long dock' });
    await seed(sa.store, p.project_id);
    const reads = [
      ['brief', 'story_atom_graph', { mode: 'brief' }, READ_BUDGETS.brief],
      ['cards', 'story_atom_graph', { mode: 'cards' }, READ_BUDGETS.cards],
      ['story_map', 'story_atom_projects', { action: 'story_map' }, READ_BUDGETS.cards],
      ['workspace form', 'story_atom_workspace', { action: 'form' }, READ_BUDGETS.cards],
    ];
    for (const [label, name, args, budget] of reads) {
      const r = await sa.tool(nik.token, name, { project_id: p.project_id, ...args });
      assert.ok(!r.isError, label + ': ' + r.content[0].text);
      const text = r.content[0].text;
      const parsed = JSON.parse(text);   // the text is the read itself, not a one-line summary
      assert.deepEqual(parsed, r.structuredContent, label + ': text and structured content are the same read');
      assert.ok(tokensOf(parsed) <= budget, `${label}: ${tokensOf(parsed)} tokens > ${budget}`);
      if (label === 'brief') assert.ok(Object.values(parsed.page ?? {}).some(pg => pg.next_cursor !== undefined), label + ': a long story is paged, not cut');
    }
    const brief = JSON.parse((await sa.tool(nik.token, 'story_atom_graph', { project_id: p.project_id, mode: 'brief' })).content[0].text);
    assert.ok(brief.cast.length > 0 && brief.scenes.length > 0, 'the brief text names cast and scenes');
    const map = JSON.parse((await sa.tool(nik.token, 'story_atom_projects', { project_id: p.project_id, action: 'story_map' })).content[0].text);
    assert.ok(map.scenes.length > 0 && map.board_candidates_count > 0);
    const next = await sa.call(nik.token, 'story_atom_projects', { project_id: p.project_id, action: 'story_map', cursor: { scenes: map.page.scenes.next_cursor ?? 0 } });
    assert.ok(next.page.scenes.from === (map.page.scenes.next_cursor ?? 0), 'story_map pages with cursor');
    const form = JSON.parse((await sa.tool(nik.token, 'story_atom_workspace', { project_id: p.project_id, action: 'form' })).content[0].text);
    assert.ok(Buffer.byteLength(JSON.stringify(form)) < 62000 / 2, 'the form is a fraction of the 62 KB that overflowed the host');
    assert.ok(form.board_candidates.every(b => b.board_id && Array.isArray(b.time_points) && b.time_points.length >= 1 && b.time_points.length <= 6));
    assert.ok(form.how.includes(PICK_SHAPE));
  } finally { await sa.close(); }
});

test('item 2: one staged ingest flow in every served text; story_atom_start polls story_atom_run, then builds', async () => {
  for (const [label, text] of [['connect', CONNECT], ['skill', SKILL()]]) {
    const stage = text.indexOf('story_atom_pregraph_stage'), promote = text.indexOf('story_atom_pregraph_promote');
    assert.ok(stage >= 0 && promote > stage, label + ': stage before promote');
    assert.doesNotMatch(text, /story_atom_start \+ story_atom_pregraph_start/, label + ': the unstaged pair is gone');
  }
  const skill = SKILL();
  const step0 = skill.slice(skill.indexOf('- Step 0:'), skill.indexOf('- Step 1:'));
  assert.ok(['story_atom_pregraph_stage', 'story_atom_start', 'story_atom_pregraph_start', 'story_atom_pregraph_promote'].every(t => step0.includes(t)));
  const build = skill.slice(skill.indexOf('## Building the graph'), skill.indexOf('## Source normalization'));
  for (const t of ['story_atom_pregraph_stage', 'story_atom_start {project_id: staging_project_id', 'story_atom_pregraph_start {project_id: staging_project_id}', 'story_atom_pregraph_promote'])
    assert.ok(build.includes(t), 'building the graph: ' + t);
  assert.ok(build.indexOf('Review and correct the staging graph') < build.indexOf('Promote, then confirm'));
  const sa = await startStoryAtom(), nik = await sa.signIn('Staged');
  try {
    const staged = await sa.call(nik.token, 'story_atom_pregraph_stage', { name: 'Dock' });
    const start = await sa.call(nik.token, 'story_atom_start', { project_id: staged.staging_project_id, text: 'Ren unties the rope from the dock.' });
    assert.equal(start.next_action.kind, 'poll');
    assert.equal(start.next_action.tool, 'story_atom_run');
    assert.deepEqual(start.next_action.arguments, { run: start.run });
    assert.deepEqual(start.next_action.after, { tool: 'story_atom_pregraph_start', arguments: { project_id: staged.staging_project_id } });
  } finally { await sa.close(); }
});

test('item 3: one confirm rule, in the tool and the skill', () => {
  const projects = TOOLS.find(t => t.name === 'story_atom_projects').description;
  for (const [label, text] of [['projects', projects], ['skill', SKILL()]]) {
    assert.ok(text.includes(CONFIRM_RULE), label);
    assert.doesNotMatch(text, /never confirm on their behalf/i, label);
  }
});

test('item 4: one style reference path everywhere it is written', async () => {
  const PATH = 'morpheus_link_node_media {node: <workspace id>, media_id, role: "style_ref"}';
  const ws = TOOLS.find(t => t.name === 'story_atom_workspace');
  assert.ok(ws.description.includes(PATH));
  assert.ok(SKILL().includes(PATH));
  for (const text of [ws.description, SKILL()]) assert.doesNotMatch(text, /link it on the media_style node/);
  const { NATIVE_NOTES } = await import('../../service/sdk/native-media.mjs');
  assert.ok(NATIVE_NOTES.generate_style_reference.includes(PATH));
  // and the refusal names it: style_ref passed as a workspace field
  const sa = await startStoryAtom(), nik = await sa.signIn('Style');
  try {
    const p = await sa.call(nik.token, 'story_atom_projects', { action: 'create', name: 'Style' });
    const r = await sa.call(nik.token, 'story_atom_workspace', { project_id: p.project_id, action: 'submit_form', entries: [{ name: 'Film', output: 'film', style_ref: 'media_' + 'a'.repeat(32) }] });
    assert.ok(r.rejected[0].problems[0].includes(PATH), JSON.stringify(r));
  } finally { await sa.close(); }
});

test('item 5: the cover step names the route, and the refusal names the fix (native and SDK bridge)', async () => {
  const projects = TOOLS.find(t => t.name === 'story_atom_projects').description;
  assert.ok(projects.includes(COVER_FIX));
  const step2 = SKILL().slice(SKILL().indexOf('- Step 2:'), SKILL().indexOf('- Step 3:'));
  assert.match(step2, /morpheus_link_node_media \{node: <workspace id>, media_id, role: "cover"\}/);
  assert.match(step2, /story_atom_projects action cover/);
  const sa = await startStoryAtom(), nik = await sa.signIn('Cover');
  try {
    const p = await sa.call(nik.token, 'story_atom_projects', { action: 'create', name: 'Cover' });
    const r = await sa.tool(nik.token, 'story_atom_projects', { project_id: p.project_id, action: 'cover', cover: { media_id: 'media_' + 'b'.repeat(32) } });
    assert.equal(r.isError, true);
    assert.equal(r.structuredContent.code, 'COVER_NOT_IN_PROJECT');
    assert.ok(r.content[0].text.includes('role: "cover"'), r.content[0].text);
  } finally { await sa.close(); }
  const b = await bridgeFixture();
  const r = await b.call('story_atom_projects', { project_id: b.project.id, action: 'cover', cover: { media_id: 'media_' + 'b'.repeat(32) } });
  assert.equal(r.isError, true);
  assert.ok(r.content[0].text.includes('role: \\"cover\\"') || r.content[0].text.includes('role: "cover"'), r.content[0].text);
  assert.deepEqual(r.structuredContent.problems, [COVER_FIX]);
});

async function bridgeFixture() {
  const store = createMemoryStore(), user = await createUser(store, { name: 'Bridge owner' });
  const project = await createProject(store, { owner_id: user.id, name: 'Bridge' });
  for (let i = 1; i <= 6; i++) await store.insert('sa_time_points', { project_id: project.id, id: `time_point_000${i}`, order: i, text: `Beat ${i}.`, cast: [], dialogue: [], props: [], media: [] });
  const token = (await issueToken(store, { user_id: user.id })).access_token;
  const env = { SERVICE_TOKEN: 'live_run_fix_service_secret' };
  const bridge = createSdkBridge({ store, env, morpheus: {}, deps: { widgetHtml: '<html>w</html>', fetchImpl: async () => Response.json({ contract: 'morpheus.native-media/v1', tools: [] }) } });
  const headers = { authorization: 'Bearer ' + env.SERVICE_TOKEN, 'x-storyatom-authorization': 'Bearer ' + token };
  const call = async (name, args) => (await bridge(headers, { id: 1, method: 'tools/call', params: { name, arguments: args } })).body.result;
  return { store, project, call };
}

test('item 6: create accepts the {time_points, duration_seconds} pick shape; a bad arrangement says exactly what is wrong (native and SDK bridge)', async () => {
  const b = await bridgeFixture();
  const ok = await b.call('story_atom_workspace', { project_id: b.project.id, action: 'create', name: 'Teaser', output: 'trailer',
    arrangement: { picks: [{ time_points: ['time_point_0001', 'time_point_0002'], duration_seconds: 5 }] } });
  assert.ok(!ok.isError, ok.content[0].text);
  assert.equal(ok.structuredContent.arrangement.picks[0].pick_id, 'pick_1');
  assert.deepEqual(ok.structuredContent.time_points, ['time_point_0001', 'time_point_0002']);
  const bad = await b.call('story_atom_workspace', { project_id: b.project.id, action: 'create', name: 'Bad', output: 'trailer', arrangement: { picks: [] } });
  assert.equal(bad.isError, true);
  assert.equal(bad.structuredContent.code, 'INVALID_WORKSPACE');
  assert.ok(bad.structuredContent.problems.some(p => p.includes(PICK_SHAPE)), JSON.stringify(bad.structuredContent));
  assert.ok(bad.content[0].text.includes('non-empty picks list'), bad.content[0].text);
  const ws = TOOLS.find(t => t.name === 'story_atom_workspace');
  assert.ok(ws.description.includes(PICK_SHAPE) && ws.inputSchema.properties.arrangement.description.includes(PICK_SHAPE));
});

test('item 7: board limits read 1 to 6 frames; no 4-frame wording in the tools Story Atom serves', () => {
  const all = TOOLS.map(t => t.description + JSON.stringify(t.inputSchema)).join('\n') + SKILL() + CONNECT;
  assert.doesNotMatch(all, /4-cell|1 to 4 cells|4-time-point|four_time_points_required/);
  const fr = TOOLS.find(t => t.name === 'story_atom_frame_review').inputSchema.properties;
  assert.equal(fr.time_points.maxItems, 6);
  assert.equal(fr.decisions.maxItems, 6);
});

test('item 8: audit lens beat lays each time point beside what the graph stored (no judgement); the review step points to it', async () => {
  const store = createMemoryStore(), p = await createProject(store, { owner_id: 'user_x', name: 'Ferry' });
  const pid = p.id;
  const node = (id, kind, name, extra = {}) => store.insert('sa_nodes', { project_id: pid, id, kind, level: 4, name, version: 1, fields: {}, time_points: [], media: [], ...extra });
  await node('location_dock', 'locations', 'Dock');
  await node('location_ferry_deck', 'locations', 'Small White Ferry - deck');
  await node('character_mara', 'characters', 'Mara');
  await node('character_jon', 'characters', 'Jon');
  await node('props_red_raincoat', 'props', 'red raincoat');
  await node('wardrobe_mara_raincoat', 'wardrobe', 'Mara: red raincoat', { fields: { worn_by: ['character_mara'] }, time_points: ['time_point_0002'] });
  await node('action_untie', 'action', 'unties the rope', { fields: { _semantic_relations: [{ relation: 'done_by', target: 'character_jon', time_points: ['time_point_0002'] }] }, time_points: ['time_point_0002'] });
  await store.insert('sa_time_points', { project_id: pid, id: 'time_point_0001', order: 1, text: 'Mara stands on the dock with the letter.', location: 'location_dock', cast: ['character_mara'], props: [], dialogue: [], media: [] });
  await store.insert('sa_time_points', { project_id: pid, id: 'time_point_0002', order: 2, text: 'Still on the dock, Mara unties the rope.', location: 'location_ferry_deck', cast: ['character_mara'],
    props: ['location_dock', 'props_red_raincoat'], action: 'unties the rope', dialogue: [], media: [] });
  const out = await auditGraph(store, pid, { lens: 'beat', from: 'time_point_0001', to: 'time_point_0002' });
  assert.equal(out.beats.length, 2);
  const b2 = out.beats[1];
  assert.equal(b2.text, 'Still on the dock, Mara unties the rope.');
  assert.equal(b2.place.name, 'Small White Ferry - deck');
  assert.deepEqual(b2.action_by, ['Jon']);
  assert.deepEqual(b2.wardrobe_worn, ['Mara: red raincoat']);
  assert.ok(b2.notes.some(n => n.includes('a locations node')), 'a place stored as a prop is pointed out');
  assert.ok(b2.notes.some(n => n.includes('shares its name with an outfit')), 'the raincoat as prop and outfit is pointed out');
  assert.equal(out.beats[0].notes, undefined, 'nothing is judged where nothing is structurally off');
  const all = await auditGraph(store, pid, {});
  assert.ok(all.candidates.every(c => c.lens !== 'beat'), 'beat is only served when asked for');
  const review = SKILL().slice(SKILL().indexOf('Review and correct the staging graph'), SKILL().indexOf('Promote, then confirm'));
  assert.match(review, /lens: "beat"/);
  assert.match(review, /place, props, cast and who does the action with its verbatim text/);
});

test('item 9: readiness counts are not failures; run stages use the documented step names', async () => {
  const store = createMemoryStore(), p = await createProject(store, { owner_id: 'user_x', name: 'Counts' });
  await store.insert('sa_time_points', { project_id: p.id, id: 'time_point_0001', order: 1, text: 'A goal.', cast: [], props: [], dialogue: [], media: [] });
  await store.insert('sa_nodes', { project_id: p.id, id: 'goal_escape', kind: 'goals', level: 2, name: 'Escape', version: 1, fields: {}, time_points: ['time_point_0001'], media: [] });
  await store.update('sa_projects', { id: p.id }, { graph_pass: { extract_through: 1, cleanup_through: 1, l5_through: 1, extract_done: [] }, living_stage_completed_at: new Date().toISOString() });
  const j = await currentJob(store, p.id);
  assert.equal(j.done, true);
  assert.ok(j.validation.problems.every(x => !/born_from is empty/.test(x.message)), JSON.stringify(j.validation));
  assert.equal(j.validation.rejects, j.validation.problems.length);
  if (j.validation.readiness) assert.ok(j.validation.readiness.born_from_pending >= 1);
  for (const w of ['w0', 'w1', 'w2', 'w3_entity', 'w3_prop', 'w3_building', 'w4_l5', 'w4b_l6', 'w5_staging', 'compile', 'roster', 'write'])
    assert.ok(HYBRID_STEPS.includes(stepOfWave(w)), w + ' -> ' + stepOfWave(w));
  assert.equal(stepOfWave('w4b_l6'), 'l6');
  assert.equal(stepOfWave('w3_entity'), 'enrich');
});
