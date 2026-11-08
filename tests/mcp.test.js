import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DIRECTIVE } from '../src/core/surfaces.js';
import { sdkService, stack } from './stack.js';
import { readyMedia, PROJECT } from './helpers.js';

const names = async (s, client) => (await s.rpc('tools/list', {}, { client })).body.result.tools.map(t => t.name);

test('2026 discovery probe advertises an honest legacy fallback without bypassing auth', async () => {
  const s = await stack();
  try {
    const probe = { _meta: { 'io.modelcontextprotocol/protocolVersion': '2026-07-28', 'io.modelcontextprotocol/clientCapabilities': {} } };
    const unauth = await s.rpc('server/discover', probe, { auth: null, client: 'chatgpt' });
    assert.equal(unauth.status, 401);
    const response = await s.rpc('server/discover', probe, { client: 'chatgpt' });
    assert.equal(response.status, 400);
    assert.equal(response.body.error.code, -32022);
    assert.equal(response.body.error.data.requested, '2026-07-28');
    assert.ok(response.body.error.data.supported.includes('2025-06-18'));
    assert.ok(!response.body.error.data.supported.includes('2026-07-28'));
    const fallback = await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'openai-mcp', version: '1' } }, { client: 'chatgpt' });
    assert.equal(fallback.status, 200);
    assert.ok((await s.rpc('tools/list', {}, { client: 'chatgpt' })).body.result.tools.length > 0);
  } finally { await s.close(); }
});

test('every /mcp request needs a token and gets a discoverable challenge', async () => {
  const s = await stack();
  try {
    for (const auth of [null, 'x'.repeat(43)]) {
      const r = await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'gemini-cli', version: '1' } }, { auth });
      assert.equal(r.status, 401);
      assert.match(r.headers.get('www-authenticate'), /resource_metadata="https:\/\/plugin\.test\/\.well-known\/oauth-protected-resource"/);
    }
    const meta = await (await fetch(s.url + '/.well-known/oauth-protected-resource')).json();
    assert.equal(meta.resource, 'https://plugin.test/mcp');
  } finally { await s.close(); }
});

// Contract §6: graph, vault, document and agent tools are gone from Morpheus Wire; the media layer remains (08 §4).
const DELETED = ['graph_node', 'save_graph', 'run_graph_batch', 'read_graph', 'query_graph', 'get_chr_window_graph', 'get_time_window', 'get_story_node',
  'write_story_node', 'update_story_node', 'vault_pack', 'vault_search', 'vault_node', 'vault_neighbors', 'vault_path', 'vault_subgraph', 'vault_communities', 'vault_at_time', 'vault_export',
  'complete_level', 'list_documents', 'read_document', 'write_document', 'start_agent_task', 'read_agent_task', 'list_agent_tasks', 'cancel_agent_task', 'get_agent_runner_status',
  'plan_board', 'create_project', 'list_projects', 'open_project', 'open_workspace', 'get_project_state', 'set_cut', 'verify_workspace'];
const SURFACE = ['request_wave_approval', 'read_wave', 'link_node_media', 'list_node_media', 'unlink_node_media', 'raise_flag', 'rebase_choices', 'frame_flag',
  'set_master_audio', 'set_clip_audio', 'prepare_provider_job', 'execute_provider_job', 'collect_provider_job', 'list_media', 'get_media_delivery'];

test('tool lists: the media layer only; deleted tools are gone and refused; instructions route to Story Atom', async () => {
  const s = await stack();
  try {
    const gemini = await names(s, 'gemini');
    for (const name of SURFACE) assert.ok(gemini.includes(name), 'missing ' + name);
    for (const name of DELETED) assert.ok(!gemini.includes(name), 'still listed: ' + name);
    for (const name of DELETED.slice(0, 4)) {
      const r = await s.call(name, {}, { client: 'gemini' });
      assert.equal(r.isError, true); assert.match(r.content[0].text, /unknown_tool/);
    }
    assert.ok(!gemini.includes('run_link_media') && !gemini.includes('reserve_media_upload'));
    const init = await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'gemini-cli', version: '1' } }, { client: 'gemini' });
    const instructions = init.body.result.instructions;
    assert.match(instructions, /Story Atom owns the story graph/);
    assert.match(instructions, /request_wave_approval/); assert.match(instructions, /480p/);
    assert.doesNotMatch(instructions, /vault|graph_node|morpheus_story_atom/);
    assert.ok(init.body.result.capabilities.prompts);
    const SKILL_ORDER = ['morpheus_media_style', 'morpheus_generate_references', 'morpheus_director_boards', 'morpheus_video', 'morpheus_audio_and_assembly',
      'morpheus_provider_execution', 'morpheus_base_references', 'morpheus_state_references', 'morpheus_reference_identity_tagging', 'morpheus_visual_review_and_refinement', 'morpheus_output_routing',
      'morpheus_comic_production', 'morpheus_product_showcase', 'morpheus_music_video', 'morpheus_trailer_production', 'morpheus_spatial_staging', 'morpheus_workflow_orchestrator'];
    const prompts = await s.rpc('prompts/list', {}, { client: 'gemini' });
    assert.deepEqual(prompts.body.result.prompts.map(p => p.name), SKILL_ORDER);
    for (const [name, required] of [
      ['morpheus_media_style', ['style_ref', 'STYLE REFERENCE ONLY', 'style_transfer', 'morpheus_provider_execution']],
      ['morpheus_generate_references', ['cast_turnaround', 'Nano Banana 2.1', 'CONFIRM STATES', 'request_wave_approval', 'link_node_media']],
      ['morpheus_director_boards', ['storyboard', 'ONE LOCATION PER BOARD', 'frame_flag', 'frame_regenerate']],
      ['morpheus_video', ['omni_reference', '480p', 'Finish scene dialogue.', 'grounding video']],
      ['morpheus_audio_and_assembly', ['set_master_audio', 'set_clip_audio', 'text2speech_v2']],
      ['morpheus_provider_execution', ['prepare_provider_job', 'params.prompt', 'allow_above_480p', 'execute_provider_job', 'collect_provider_job', 'request_wave_approval']],
    ]) {
      const response = await s.rpc('prompts/get', { name }, { client: 'gemini' });
      const text = response.body.result.messages[0].content.text;
      for (const term of required) assert.ok(text.includes(term), `${name} missing ${term}`);
    }
    const orchestrator = (await s.rpc('prompts/get', { name: 'morpheus_workflow_orchestrator' }, { client: 'gemini' })).body.result.messages[0].content.text;
    for (const skill of SKILL_ORDER.filter(n => n !== 'morpheus_workflow_orchestrator' && n !== 'morpheus_reference_identity_tagging' && n !== 'morpheus_visual_review_and_refinement'))
      assert.ok(orchestrator.includes(skill), 'orchestrator does not route to skill: ' + skill);
    const catalog = await s.call('get_skill', {}, { client: 'gemini' });
    for (const name of SKILL_ORDER) assert.ok(JSON.stringify(catalog).includes(name), 'get_skill catalog misses ' + name);
    const page = await s.call('get_skill', { name: 'morpheus_provider_execution', length: 4000 }, { client: 'gemini' });
    assert.ok(JSON.stringify(page).includes('more follows at offset 4000'));
    // One-call-per-turn hosts: the batch macro plus the media surface.
    const grok = await names(s, 'grok');
    assert.ok(grok.includes('run_link_media') && grok.includes('request_wave_approval') && grok.includes('get_skill') && grok.includes('frame_flag'));
    const grokInit = await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'Grokbot', version: '1' } });
    assert.match(grokInit.body.result.instructions, /run_\* tools/);
    assert.equal(grokInit.headers.get('x-morpheus-surface'), 'compact_receipt');
    assert.equal((await s.rpc('tools/list')).headers.get('x-morpheus-surface'), 'compact_receipt');
    // A read-only connection gets no write tool.
    await s.db.query("update public.mwcp_connections set scopes=array['projects:read','media:read']");
    const readOnly = await names(s, 'gemini');
    assert.ok(!readOnly.includes('estimate_wave') && readOnly.includes('read_wave') && !readOnly.includes('request_wave_approval') && !readOnly.includes('raise_flag'));
  } finally { await s.close(); }
});

test('media through the tiers: receipts on a compact host, links with history, ids checked, workflow contract', async () => {
  const s = await stack();
  try {
    const m = await readyMedia(s.db);
    const receipt = JSON.parse((await s.call('link_node_media', { project_id: PROJECT, idempotency_key: 'link-tier-0001', media_id: m.media_id, node: 'character_ren', role: 'reference', slot: 'cast_turnaround', workspace_id: 'workspace_trailer' }, { client: 'grokbot' })).content[0].text);
    assert.equal(receipt.ok, true);
    assert.equal(receipt.project_id, PROJECT);
    assert.match(receipt.open, /^https:\/\/home\.test\/#\/media\?project=project_julie/);
    assert.equal(receipt.held, true, 'no Story Atom configured: the handoff is held');
    const listed = await s.call('list_node_media', { project_id: PROJECT, node: 'character_ren' }, { client: 'gemini' });
    assert.ok(listed.content[0].text.startsWith(DIRECTIVE));
    assert.match(listed.content[0].text, /\| character_ren \| reference \| cast_turnaround \| workspace_trailer \|/);
    // Ids are Story Atom's: anything else is refused before it reaches the database.
    for (const bad of [{ project_id: '11111111-1111-4111-8111-111111111111' }, { project_id: 'Project Julie' }, { node: 'Ren' }, { media_id: 'not-a-media-id' }]) {
      const r = await s.call('link_node_media', { project_id: PROJECT, idempotency_key: 'link-bad-00001', media_id: m.media_id, node: 'character_ren', role: 'reference', ...bad }, { client: 'gemini' });
      assert.equal(r.isError, true, JSON.stringify(bad));
    }
    const contract = await s.call('get_workflow_contract', {}, { client: 'gemini' });
    assert.match(contract.content[0].text, /stages/);
    const status = JSON.parse((await s.call('service_status', {}, { client: 'grokbot' })).content[0].text);
    assert.equal(status.ok, true);
  } finally { await s.close(); }
});

test('the sdk service serves the inline widget with host-specific MIME types', async () => {
  const s = await stack({ service: sdkService });
  try {
    const list = (await s.rpc('tools/list', {}, { client: 'chatgpt' })).body.result.tools;
    const media = list.find(t => t.name === 'list_media');
    // Versioned by content so hosts that cache by address load each new build; the bare address still reads.
    const uri = media._meta.ui.resourceUri;
    assert.match(uri, /^ui:\/\/morpheus-wire\/workspace-[0-9a-f]{12}\.html$/);
    assert.equal(media._meta['openai/outputTemplate'], uri);
    assert.equal((await s.rpc('resources/list', {}, { client: 'chatgpt' })).body.result.resources[0].uri, uri);
    assert.equal((await s.rpc('resources/read', { uri }, { client: 'chatgpt' })).body.result.contents[0].uri, uri);
    // ChatGPT and Claude hold bytes themselves: the two upload tools are model-visible for them; the other app-only tools stay widget-only.
    for (const name of ['reserve_media_upload', 'finalize_media_upload']) assert.equal(list.find(t => t.name === name)._meta.ui?.visibility, undefined, name);
    for (const name of ['select_media', 'refresh_media_preview']) assert.deepEqual(list.find(t => t.name === name)._meta.ui.visibility, ['app'], name);
    const mark = await fetch(s.url + '/brand/morpheus-mark.svg');
    assert.match(mark.headers.get('content-type'), /^image\/svg\+xml/);
    const init = (await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'openai-mcp', version: '1' } })).body.result;
    assert.equal(init.serverInfo.icons[0].src, 'https://plugin.test/brand/morpheus-mark.svg');
    const chatgpt = (await s.rpc('resources/read', { uri: 'ui://morpheus-wire/workspace.html' }, { client: 'chatgpt' })).body.result.contents[0];
    assert.equal(chatgpt.mimeType, 'text/html;profile=mcp-app');
    assert.deepEqual(chatgpt._meta['openai/widgetCSP'].resource_domains, ['https://plugin.test']);
    assert.equal((await s.rpc('resources/list', {}, { client: 'gemini' })).body.result.resources.length, 0);
    const reserved = await s.call('reserve_media_upload', { project_id: PROJECT, idempotency_key: 'reserve-0001', filename: 'a.png', mime_type: 'image/png', size: 4 }, { client: 'claude' });
    assert.match(reserved._meta.upload.signedUrl, /^https:\/\/storage\.test\/upload\/project_julie\/media_[0-9a-f]{32}\/a\.png$/);
    // An outside host's model reads the PUT address in the digest: one object, the reserved type, a stated lifetime.
    assert.deepEqual(reserved.structuredContent.data.upload, { method: 'PUT', url: reserved._meta.upload.signedUrl, headers: { 'content-type': 'image/png' }, expires_in: 7200 });
    // The person sees clean copies only; the model reads ids, the widget gets the whole payload.
    const listed = await s.call('list_media', { project_id: PROJECT }, { client: 'claude' });
    assert.equal(listed.structuredContent.data.media.length, 1);
    assert.equal(listed._meta['mw/payload'].media[0].status, 'pending');
    assert.equal(listed._meta['mw/view'].tool, 'list_media');
  } finally { await s.close(); }
});

test('connection catalog lists six hosts with per-service links', async () => {
  const s = await stack({ env: { SDK_ORIGIN: 'https://sdk.test' } });
  try {
    const c = await (await fetch(s.url + '/connection-catalog')).json();
    assert.deepEqual(c.hosts.map(h => h.id), ['chatgpt', 'claude', 'gemini', 'grokbot', 'grok', 'kimi']);
    assert.equal(c.hosts[0].mcpUrl, 'https://sdk.test/mcp?client=chatgpt');
    assert.equal(c.hosts[2].mcpUrl, 'https://plugin.test/mcp?client=gemini');
    assert.equal(c.mcpUrl, 'https://plugin.test/mcp');
    assert.ok(c.tools.macros.includes('run_link_media'));
    assert.ok(c.tools.media_drive.includes('request_wave_approval') && !c.tools.media_drive.includes('estimate_wave') && c.tools.reasoning.includes('get_skill') && !c.tools.reasoning.includes('get_project_state'));
  } finally { await s.close(); }
});

test('OpenAI domain verification serves the configured token as plain text, 404 when unset or malformed', async () => {
  const token = 'oai-challenge_Abc123.xyz';
  for (const [value, status, body] of [[token, 200, token], [undefined, 404, 'Not found'], ['has space', 404, 'Not found']]) {
    const s = await stack({ env: value === undefined ? {} : { OPENAI_APPS_CHALLENGE: value } });
    try {
      const r = await fetch(s.url + '/.well-known/openai-apps-challenge');
      assert.equal(r.status, status);
      assert.match(r.headers.get('content-type'), /^text\/plain/);
      assert.equal(await r.text(), body);
    } finally { await s.close(); }
  }
});

test('instructions teach the outside-host flow to Claude and ChatGPT, not to the Studio or one-call hosts; the contract and policy carry it too', async () => {
  const s = await stack();
  try {
    const init = async (name, client) => (await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name, version: '1' } }, { client })).body.result.instructions;
    for (const [name, client] of [['claude', 'claude'], ['openai-mcp', 'chatgpt']]) {
      const text = await init(name, client);
      for (const needle of ['story_atom_pregraph_start', 'story_atom_run', 'story_atom_graph_note_write', 'reserve_media_upload', 'request_wave_approval', '25-word time points'])
        assert.ok(text.includes(needle), client + ' misses ' + needle);
      assert.doesNotMatch(text, /story_atom_next|story_atom_submit/);
    }
    assert.doesNotMatch(await init('morpheuswire-studio', 'studio'), /Outside hosts/);
    assert.doesNotMatch(await init('grok-client', 'grok'), /Outside hosts/);
    const { workflowContract } = await import('../src/core/tools/doctrine.js');
    assert.match(workflowContract().transport_note, /story_atom_pregraph_start/);
    const policy = await s.call('get_agent_policy', { length: 20000 }, { client: 'claude' });
    assert.match(policy.content[0].text, /Outside hosts: Claude, ChatGPT/);
  } finally { await s.close(); }
});
