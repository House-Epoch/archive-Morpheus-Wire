// The instruction contract an outside host reads names only tools that host can call, and the advertised tool list is
// the same list tools/list returns (one source: offeredTools in service/sdk/bridge.mjs). Boards hold 1 to 6 frames.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSdkBridge } from '../../service/sdk/bridge.mjs';
import { NATIVE_MEDIA_NAMES, NATIVE_REPLACED } from '../../service/sdk/native-media.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { issueToken } from '../../service/sa/auth.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { previewFrameReview } from '../../service/sa/widgets.mjs';
import { boardsOf, MAX_BOARD_FRAMES } from '../../service/sa/media.mjs';
import { buildStoryMap } from '../../service/sa/story-map.mjs';
import { TOOLS } from '../../service/sa/tools.mjs';
import { timePointId } from '../../service/sa/ids.mjs';

const RETIRED = ['4-cell', '4/4', 'storyboards wave', 'one price', 'priced by', 'canonical cost', 'assemble_workspace', 'set_mode', 'fill_fields',
  'Native routes are the default', 'OVERRIDES FOR OUTSIDE HOSTS', 'Luna formats', 'cover hold', 'press Approve'];
const visibleToModel = t => t._meta?.['openai/visibility'] !== 'private' && !(t._meta?.ui?.visibility?.length && !t._meta.ui.visibility.includes('model'));

async function liveLikeBridge() {
  const store = createMemoryStore(), u = await createUser(store, { name: 'Owner' });
  await createProject(store, { owner_id: u.id, name: 'Story' });
  const token = (await issueToken(store, { user_id: u.id })).access_token;
  const env = { SERVICE_TOKEN: 'service_secret_1234567890', SDK_RESOURCE: 'https://sdk.example/mcp', MW_INTERNAL_URL: 'http://media.internal', RAILWAY_GIT_COMMIT_SHA: 'test-sha' };
  // Every native name Morpheus can offer; some descriptions point at native readers this connection replaces.
  const catalog = NATIVE_MEDIA_NAMES.map(name => ({ name, description: name === 'plan_boards' ? 'Follow the external-host flow in get_agent_policy; list pictures with morpheus_list_media first.' : 'Native ' + name + '.',
    inputSchema: { type: 'object', properties: {} }, annotations: { readOnlyHint: true }, securitySchemes: [] }));
  const bridge = createSdkBridge({ store, env, morpheus: {}, deps: { widgetHtml: '<html/>', fetchImpl: async (_url, init) => {
    const body = JSON.parse(init.body || '{}');
    return body.action === 'catalog' ? Response.json({ contract: 'morpheus.native-media/v1', tools: catalog }) : Response.json({ data: {} });
  } } });
  const headers = { authorization: 'Bearer ' + env.SERVICE_TOKEN, 'x-storyatom-authorization': 'Bearer ' + token };
  const rpc = async (method, params) => (await bridge(headers, { jsonrpc: '2.0', id: 1, method, params })).body.result;
  return { rpc };
}

test('the advertised tool list is the registered tool list: contract and tools/list cannot drift', async () => {
  const { rpc } = await liveLikeBridge();
  const listed = (await rpc('tools/list')).tools;
  const contract = (await rpc('tools/call', { name: 'get_workflow_contract', arguments: {} })).structuredContent;
  const offered = listed.filter(visibleToModel).map(t => t.name).sort();
  assert.deepEqual([...contract.available_tools].sort(), offered, 'available_tools must equal the model-visible tools/list');
  assert.match(contract.skill, new RegExp('TOOLS ON THIS CONNECTION[^\\n]*: ' + offered.join(', ').replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  for (const native of Object.keys(NATIVE_REPLACED)) assert.ok(!offered.includes('morpheus_' + native), 'morpheus_' + native + ' is replaced, not offered');
  for (const [native, exposed] of Object.entries(contract.media_operations.tool_name_map)) assert.ok(offered.includes(exposed), native + ' -> ' + exposed);
});

test('every tool name in served text (contract, connect text, tool descriptions) is callable from an outside host', async () => {
  const { rpc } = await liveLikeBridge();
  const listed = (await rpc('tools/list')).tools, names = new Set(listed.filter(visibleToModel).map(t => t.name));
  const init = await rpc('initialize', { protocolVersion: '2025-06-18' });
  const contract = (await rpc('tools/call', { name: 'get_workflow_contract', arguments: {} })).structuredContent;
  const surfaces = { initialize: init.instructions, contract: contract.skill, frame_review: contract.frame_review.guidance, approval: contract.approval_confirmation.start,
    ...Object.fromEntries(listed.filter(visibleToModel).map(t => ['description:' + t.name, t.description])) };
  const replacedBare = new RegExp('\\b(' + Object.keys(NATIVE_REPLACED).filter(n => NATIVE_REPLACED[n] !== n).join('|') + ')\\b');
  for (const [where, text] of Object.entries(surfaces)) {
    // story_atom_next / story_atom_submit are named only to forbid them
    const named = [...new Set(String(text).match(/\b(?:story_atom|morpheus)_[a-z_]*[a-z]\b/g) ?? [])].filter(n => !['story_atom_next', 'story_atom_submit'].includes(n));
    assert.deepEqual(named.filter(n => !names.has(n)), [], where + ' names a tool the host cannot call');
    assert.doesNotMatch(String(text), replacedBare, where);
    for (const phrase of RETIRED) assert.ok(!String(text).includes(phrase), where + ' still says "' + phrase + '"');
  }
  assert.match(listed.find(t => t.name === 'morpheus_plan_boards').description, /get_workflow_contract; list pictures with list_media first/);
  assert.ok(init.instructions.length < 2048, 'initialize stays short: ' + init.instructions.length);
});

test('frame review accepts one board of 1 to 6 frames and refuses a seventh', async () => {
  const store = createMemoryStore(), u = await createUser(store, { name: 'Owner' });
  const p = await createProject(store, { owner_id: u.id, name: 'Story' });
  const ids = Array.from({ length: 7 }, (_, i) => timePointId(i + 1));
  for (const [i, id] of ids.entries()) await store.insert('sa_time_points', { project_id: p.id, id, order: i + 1, text: 'moment ' + (i + 1), source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  const ws = await createWorkspace(store, { project_id: p.id, name: 'Film', output: 'film', time_points: ids });
  const ctx = { store, pressSecret: 'press_secret_for_tests_0123456789' };
  const schema = TOOLS.find(t => t.name === 'story_atom_frame_review').inputSchema.properties;
  assert.equal(schema.time_points.maxItems, 6);
  assert.equal(schema.decisions.maxItems, 6);
  for (const n of [1, 6]) {
    const tps = ids.slice(0, n);
    const out = await previewFrameReview(ctx, u.id, { project_id: p.id, workspace_id: ws.id, time_points: tps, decisions: tps.map(time_point => ({ time_point, value: 'keep' })) });
    assert.equal(out.frames.length, n);
    assert.equal(out.recorded.length, n);
  }
  await assert.rejects(previewFrameReview(ctx, u.id, { project_id: p.id, workspace_id: ws.id, time_points: ids }), /TIME_POINT_NOT_IN_WORKSPACE/);
  await assert.rejects(previewFrameReview(ctx, u.id, { project_id: p.id, workspace_id: ws.id, decisions: ids.map(time_point => ({ time_point, value: 'keep' })) }), /INVALID_FRAME_DECISIONS/);
});

test('board candidates and board grouping take 1 to 6 frames, with no fixed 4-frame board', () => {
  assert.equal(MAX_BOARD_FRAMES, 6);
  const nodes = [{ id: 'location_hall', kind: 'locations', name: 'Hall', fields: {} }, { id: 'location_roof', kind: 'locations', name: 'Roof', fields: {} },
    { id: 'character_ann', kind: 'characters', name: 'Ann', fields: {} }];
  const tp = (i, location) => ({ id: timePointId(i), order: i, location, cast: ['character_ann'], action: 'Ann walks on, step ' + i + '.', text: 'Ann walks on, step ' + i + '.', dialogue: [] });
  const timePoints = [...Array.from({ length: 6 }, (_, i) => tp(i + 1, 'location_hall')), tp(7, 'location_roof')];
  const map = buildStoryMap({ project_id: 'project_x', nodes, timePoints });
  const six = map.board_candidates.find(b => b.time_points.length === 6);
  assert.ok(six, 'a clean six-frame board is a candidate');
  assert.equal(six.complete_beat, true);
  const one = map.board_candidates.find(b => b.time_points.join() === timePointId(7));
  assert.ok(one, 'a one-frame scene is a candidate');
  assert.equal(one.complete_beat, true, 'a clean one-frame board is a complete beat; no 4/4 rule');
  assert.ok(map.board_candidates.every(b => b.time_points.length >= 1 && b.time_points.length <= 6));
  assert.deepEqual(map.board_frames, { min: 1, default: 4, max: 6 });
  // a confirmed pick of 6 is one board; a pick of 7 is split by length; a pick of 1 is one board
  const order = timePoints.map(t => t.id), locations = nodes.filter(n => n.kind === 'locations');
  const pick = (ids, pick_id) => ({ pick_id, time_points: ids });
  assert.deepEqual(boardsOf(order.slice(0, 6), timePoints, locations, { picks: [pick(order.slice(0, 6), 'a')] }).map(b => b.length), [6]);
  assert.deepEqual(boardsOf(order, timePoints, locations, { picks: [pick(order, 'a')] }).map(b => b.length), [6, 1]);
  assert.deepEqual(boardsOf([order[6]], timePoints, locations, { picks: [pick([order[6]], 'b')] }).map(b => b.length), [1]);
});
