import test from 'node:test';
import assert from 'node:assert/strict';
import {createSdkBridge} from '../../service/sdk/bridge.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser} from '../../service/sa/projects.mjs';
import {issueToken} from '../../service/sa/auth.mjs';
import {TOOLS} from '../../service/sa/tools.mjs';
import {startStoryAtom} from '../helpers/sa_server.mjs';

// Claude prompts for approval on every call of a tool that is not readOnlyHint:true, which blocks voice sessions.
// Every advertised tool (story_atom_*, SDK aliases, Studio, bridged morpheus_*) must carry all four hints.
const HINTS = ['readOnlyHint', 'destructiveHint', 'idempotentHint', 'openWorldHint'];
const READ_ONLY = ['story_atom_find', 'story_atom_node', 'story_atom_window', 'story_atom_graph', 'story_atom_graph_readback', 'story_atom_source', 'story_atom_skill',
  'story_atom_run', 'story_atom_approve', 'story_atom_next',
  'service_status', 'get_profile', 'list_projects', 'open_project', 'get_project_state', 'get_connection_status', 'verify_workspace', 'get_skill', 'get_workflow_contract',
  'get_studio_skill', 'list_documents', 'list_media', 'list_node_media', 'get_media_delivery', 'list_media_providers', 'get_frame_review_state', 'get_approval_state',
  'studio_get_capabilities', 'studio_read_api',
  'morpheus_read_provider_job', 'morpheus_read_wave', 'morpheus_review_results', 'morpheus_list_provider_tools', 'morpheus_get_execution_updates', 'morpheus_read_assembly'];

function check(tools, label) {
  const by = new Map(tools.map(t => [t.name, t.annotations]));
  for (const t of tools) {
    assert.ok(t.annotations && typeof t.annotations === 'object', label + ': ' + t.name + ' has no annotations');
    for (const k of HINTS) assert.equal(typeof t.annotations[k], 'boolean', label + ': ' + t.name + '.' + k);
    if (t.annotations.readOnlyHint) assert.equal(t.annotations.destructiveHint, false, label + ': ' + t.name);
  }
  return by;
}

test('registry: every story_atom tool has all four hints and graph reads are readOnlyHint:true', () => {
  const by = check(TOOLS, 'registry');
  for (const n of READ_ONLY.filter(n => n.startsWith('story_atom_'))) assert.equal(by.get(n).readOnlyHint, true, n);
  assert.equal(by.get('story_atom_workspace').destructiveHint, true, 'workspace delete action');
  assert.equal(by.get('story_atom_press').openWorldHint, true);
  assert.equal(by.get('story_atom_pregraph_start').openWorldHint, true);
  assert.equal(by.get('story_atom_pregraph_start').readOnlyHint, false);
});

test('tools/list over MCP HTTP (outside host) carries annotations on every tool', async () => {
  const sa = await startStoryAtom(), nik = await sa.signIn('Annotations');
  try {
    const list = await (await sa.session(nik.token, 'claude-ai')).mcp('tools/list', {});
    const by = check(list.tools, 'http tools/list');
    for (const n of READ_ONLY.filter(n => n.startsWith('story_atom_') && n !== 'story_atom_next')) assert.equal(by.get(n)?.readOnlyHint, true, n);
  } finally { await sa.close?.(); }
});

test('SDK bridge tools/list: aliases, Studio and bridged morpheus_* media keep or gain correct hints', async () => {
  const store = createMemoryStore(), u = await createUser(store, { name: 'Owner' });
  const token = (await issueToken(store, { user_id: u.id })).access_token;
  const env = { SERVICE_TOKEN: 'service_secret_1234567890', SDK_RESOURCE: 'https://sdk.example/mcp', MW_INTERNAL_URL: 'http://media.internal', RAILWAY_GIT_COMMIT_SHA: 'test-sha' };
  const schema = { type: 'object', properties: { project_id: { type: 'string' } } };
  const sec = [{ type: 'oauth2', scopes: ['projects:read', 'media:read'] }];
  // read_provider_job arrives with full hints; read_wave, review_results and cancel_provider_job arrive from an older service with none.
  const media = [
    { name: 'read_provider_job', description: 'read', inputSchema: schema, securitySchemes: sec, annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false } },
    { name: 'read_wave', description: 'read', inputSchema: schema, securitySchemes: sec },
    { name: 'review_results', description: 'read', inputSchema: schema, securitySchemes: sec },
    { name: 'cancel_provider_job', description: 'cancel', inputSchema: schema, securitySchemes: sec, annotations: { readOnlyHint: false } },
    { name: 'execute_provider_job', description: 'run', inputSchema: schema, securitySchemes: sec, annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: true, openWorldHint: true } },
  ];
  const bridge = createSdkBridge({ store, env, morpheus: {}, deps: { widgetHtml: '<html/>', fetchImpl: async (url, init) => {
    const p = JSON.parse(init?.body || '{}');
    return Response.json(p.action === 'catalog' ? { contract: 'morpheus.native-media/v1', tools: media } : { status: 'ok' });
  } } });
  const headers = { authorization: 'Bearer ' + env.SERVICE_TOKEN, 'x-storyatom-authorization': 'Bearer ' + token };
  const tools = (await bridge(headers, { jsonrpc: '2.0', id: 1, method: 'tools/list' })).body.result.tools;
  const by = check(tools, 'sdk tools/list');
  for (const n of READ_ONLY.filter(n => !n.startsWith('studio_') && n !== 'story_atom_next' && by.has(n))) assert.equal(by.get(n).readOnlyHint, true, n);
  for (const n of ['morpheus_read_provider_job', 'morpheus_read_wave', 'morpheus_review_results']) assert.equal(by.get(n).readOnlyHint, true, n);
  assert.equal(by.get('morpheus_cancel_provider_job').destructiveHint, true);
  assert.equal(by.get('morpheus_execute_provider_job').openWorldHint, true);
  assert.equal(by.get('morpheus_execute_provider_job').readOnlyHint, false);
  assert.equal(by.get('list_media').readOnlyHint, true);
  console.log('SAMPLE ' + JSON.stringify(['morpheus_read_provider_job', 'morpheus_cancel_provider_job', 'morpheus_execute_provider_job', 'story_atom_find', 'story_atom_workspace', 'story_atom_pregraph_start', 'list_media'].map(n => [n, by.get(n)])));
});
