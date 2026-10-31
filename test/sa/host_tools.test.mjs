import test from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS, HOST_HIDDEN, hostTools, hostRefuses } from '../../service/sa/tools.mjs';
import { createSdkBridge } from '../../service/sdk/bridge.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { issueToken } from '../../service/sa/auth.mjs';
import { startStoryAtom } from '../helpers/sa_server.mjs';

const names = list => list.map(t => t.name);

test('HOST_HIDDEN is exactly next/submit, and both stay in TOOLS for the pregraph engine and the Studio', () => {
  assert.deepEqual([...HOST_HIDDEN].sort(), ['story_atom_next', 'story_atom_submit']);
  for (const n of HOST_HIDDEN) assert.ok(names(TOOLS).includes(n), n + ' stays in TOOLS');
});

test('hostTools: the Studio gets all of TOOLS; every other host (and an unknown one) loses next/submit', () => {
  assert.equal(hostTools('morpheuswire-studio'), TOOLS);
  for (const host of ['claude', 'chatgpt', 'ChatGPT', undefined, null]) {
    const list = names(hostTools(host));
    for (const n of HOST_HIDDEN) assert.ok(!list.includes(n), `${host}: ${n} hidden`);
    assert.equal(list.length, TOOLS.length - HOST_HIDDEN.size);
    assert.ok(list.includes('story_atom_pregraph_start') && list.includes('story_atom_run'));
  }
});

test('hostRefuses: only a known non-Studio host is refused, and only for the hidden tools', () => {
  assert.equal(hostRefuses('claude', 'story_atom_next'), true);
  assert.equal(hostRefuses('claude', 'story_atom_submit'), true);
  assert.equal(hostRefuses('claude', 'story_atom_find'), false);
  assert.equal(hostRefuses('morpheuswire-studio', 'story_atom_submit'), false);
  assert.equal(hostRefuses(undefined, 'story_atom_next'), false, 'an unknown host passes');
});

test('HTTP /mcp: claude does not see next/submit and is refused with WINDOW_FLOW_RETIRED; the Studio sees and calls them', async () => {
  const sa = await startStoryAtom(), nik = await sa.signIn('Host tools');
  try {
    const claude = await sa.session(nik.token, 'claude'), studio = await sa.session(nik.token, 'morpheuswire-studio');
    const claudeNames = names((await claude.mcp('tools/list', {})).tools), studioNames = names((await studio.mcp('tools/list', {})).tools);
    assert.ok(!claudeNames.includes('story_atom_next') && !claudeNames.includes('story_atom_submit'));
    assert.ok(studioNames.includes('story_atom_next') && studioNames.includes('story_atom_submit'));
    assert.ok(claudeNames.includes('story_atom_pregraph_start'));

    const start = await claude.tool('story_atom_start', { name: 'Hosted', text: 'Ren waits by the door.' });
    const data = start.structuredContent;
    assert.equal(data.next_action.tool, 'story_atom_pregraph_start');
    assert.deepEqual(data.next_action.arguments, { project_id: data.project_id });
    assert.match(data.continuation, /story_atom_pregraph_start/);
    assert.doesNotMatch(data.continuation + data.next, /story_atom_next|story_atom_submit/);

    for (const name of ['story_atom_next', 'story_atom_submit']) {
      const refused = await claude.tool(name, { project_id: data.project_id, job: 'x', forms: {} });
      assert.equal(refused.isError, true);
      assert.equal(refused.structuredContent.code, 'WINDOW_FLOW_RETIRED');
      assert.match(refused.content[0].text, /story_atom_pregraph_start/);
    }
    const allowed = await studio.tool('story_atom_next', { project_id: data.project_id });
    assert.ok(!allowed.isError, 'the Studio is not refused');
    // a session with no initialize (a lost session) is not locked out
    const lost = await sa.tool(nik.token, 'story_atom_next', { project_id: data.project_id });
    assert.ok(!lost.isError, 'an unknown host passes');
  } finally { await sa.close(); }
});

test('story_atom_add_source points at pregraph_start / addsource_build, not the window loop', async () => {
  const sa = await startStoryAtom(), nik = await sa.signIn('Add source host');
  try {
    const claude = await sa.session(nik.token, 'claude');
    const start = (await claude.tool('story_atom_start', { name: 'Hosted', text: 'Ren waits by the door.' })).structuredContent;
    const add = (await claude.tool('story_atom_add_source', { project_id: start.project_id, text: 'The rain stops.' })).structuredContent;
    assert.equal(add.next_action.tool, 'story_atom_pregraph_start');
    assert.match(add.next, /story_atom_pregraph_start/);
    assert.match(add.next, /story_atom_addsource_build/);
    const tools = (await claude.mcp('tools/list', {})).tools;
    const startTool = tools.find(t => t.name === 'story_atom_start');
    assert.match(startTool.description, /Ingest only/);
    assert.match(startTool.description, /story_atom_pregraph_start/);
    assert.doesNotMatch(startTool.description, /story_atom_next/);
  } finally { await sa.close(); }
});

test('SDK bridge: next/submit are not listed and invoke refuses them with WINDOW_FLOW_RETIRED', async () => {
  const store = createMemoryStore(), u = await createUser(store, { name: 'Bridge host' });
  const token = (await issueToken(store, { user_id: u.id })).access_token;
  const env = { SERVICE_TOKEN: 'service_secret_1234567890', MW_INTERNAL_URL: 'http://media.internal' };
  const bridge = createSdkBridge({ store, env, morpheus: {}, deps: { widgetHtml: '<html/>', fetchImpl: async () => Response.json({ status: 'ok' }) } });
  const headers = { authorization: 'Bearer ' + env.SERVICE_TOKEN, 'x-storyatom-authorization': 'Bearer ' + token };
  const list = names((await bridge(headers, { id: 1, method: 'tools/list' })).body.result.tools);
  assert.ok(!list.includes('story_atom_next') && !list.includes('story_atom_submit'));
  assert.ok(list.includes('story_atom_pregraph_start'));
  for (const name of ['story_atom_next', 'story_atom_submit']) {
    const r = (await bridge(headers, { id: 2, method: 'tools/call', params: { name, arguments: { project_id: 'project_x', job: 'x', forms: {} } } })).body.result;
    assert.equal(r.isError, true);
    assert.equal(r.structuredContent.code, 'WINDOW_FLOW_RETIRED');
    assert.match(r.structuredContent.message, /story_atom_pregraph_start/);
  }
});
