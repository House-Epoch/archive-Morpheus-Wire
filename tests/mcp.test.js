import { test } from 'node:test';
import assert from 'node:assert/strict';
import { hash } from '../src/core/db.js';
import { DIRECTIVE } from '../src/core/surfaces.js';
import { sdkService, stack } from './stack.js';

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

test('tool lists follow the orchestration bucket', async () => {
  const s = await stack();
  try {
    const gemini = await names(s, 'gemini');
    assert.ok(gemini.includes('graph_node') && gemini.includes('verify_workspace'));
    // run_graph_batch is the atomic batch write every host gets; the other run_* macros stay with one-call-per-turn hosts.
    assert.ok(gemini.includes('run_graph_batch') && !gemini.includes('run_workspace_snapshot') && !gemini.includes('reserve_media_upload'));
    assert.ok(gemini.includes('get_chr_window_graph') && gemini.includes('get_project_state') && gemini.includes('complete_stage'));
    const geminiInit = await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'gemini-cli', version: '1' } }, { client: 'gemini' });
    const instructions = geminiInit.body.result.instructions;
    assert.match(instructions, /load it with get_skill/);
    assert.match(instructions, /morpheus_story_atom graphs a new project/);
    assert.match(instructions, /The skills own the operation instructions/);
    assert.match(instructions, /480p/);
    assert.ok(geminiInit.body.result.capabilities.prompts);
    const SKILL_ORDER = ['morpheus_story_atom', 'morpheus_moodboard', 'morpheus_reference_plates', 'morpheus_director_boards', 'morpheus_video', 'morpheus_audio_and_assembly',
      'morpheus_provider_execution', 'morpheus_base_reference_plates', 'morpheus_state_reference_plates', 'morpheus_reference_identity_tagging', 'morpheus_visual_review_and_refinement', 'morpheus_output_routing', 'morpheus_workflow_orchestrator'];
    const prompts = await s.rpc('prompts/list', {}, { client: 'gemini' });
    assert.deepEqual(prompts.body.result.prompts.map(p => p.name), SKILL_ORDER);
    const storyAtom = await s.rpc('prompts/get', { name: 'morpheus_story_atom' }, { client: 'gemini' });
    const storyAtomText = storyAtom.body.result.messages[0].content.text;
    for (let level = 1; level < 6; level++) assert.ok(storyAtomText.indexOf('Canonical level prompt ' + level) < storyAtomText.indexOf('Canonical level prompt ' + (level + 1)));
    for (const level of ['Level 1 — Root atoms', 'Story foundations: Setting, Era, Principles, Tone, Story Time, Progression', 'Allowed kinds:** `world`, `culture`, `existence`, `advancement`, `event`', 'Entities and narratives: Character, Location, Prop, Faction, Narrative, Information', 'Narrative development: Goal, Conflict, Arc, Plot, Perspective, Narrator, Relationship, Motifs, Character Interior', 'Level 6 — Expression: Color, Media Style, Sound, Ambience, Wardrobe, Camera, Movement, Dialogue, Narrative Voice']) {
      assert.ok(storyAtomText.includes(level), 'Story Atom prompt missing canonical level content: ' + level);
    }
    assert.match(instructions, /one approval on the complete story before media generation/);
    assert.match(storyAtomText, /no separate approval is asked per level/);
    assert.match(storyAtomText, /This is the only approval in the story stage/);
    for (const [name, required] of [
      ['morpheus_moodboard', ['plan_moodboard', 'style_guide', 'soul_2', 'morpheus_provider_execution']],
      ['morpheus_reference_plates', ['plan_plate', '`plate: "base"`', 'edited from its first one', 'link_node_media']],
      ['morpheus_director_boards', ['set_cut', 'plan_board', 'shot.motion_phase', 'end_state_observation', 'quality high, 4K']],
      ['morpheus_video', ['plan_clip', 'start_condition', 'end_condition', 'camera_motion', 'performance', '480p', 'plan_clip_edit']],
      ['morpheus_audio_and_assembly', ['plan_voiceover', 'set_master_audio', 'set_clip_audio', 'text2speech_v2']],
      ['morpheus_provider_execution', ['prepare_provider_job', 'params.prompt', 'allow_above_480p', 'execute_provider_job', 'collect_provider_job', '`inputs` = `prepare.medias`']],
    ]) {
      const response = await s.rpc('prompts/get', { name }, { client: 'gemini' });
      const text = response.body.result.messages[0].content.text;
      for (const term of required) assert.ok(text.includes(term), `${name} missing ${term}`);
    }
    const prompt = await s.rpc('prompts/get', { name: 'morpheus_workflow_orchestrator' }, { client: 'gemini' });
    const skillText = prompt.body.result.messages[0].content.text;
    for (const skill of SKILL_ORDER.filter(n => n !== 'morpheus_workflow_orchestrator')) assert.ok(skillText.includes(skill), 'orchestrator does not route to skill: ' + skill);
    // The model loads skills itself: get_skill serves the same text as prompts/get, paged, on every host profile.
    assert.ok(gemini.includes('get_skill'));
    const catalog = await s.call('get_skill', {}, { client: 'gemini' });
    for (const name of SKILL_ORDER) assert.ok(JSON.stringify(catalog).includes(name), 'get_skill catalog misses ' + name);
    const page = await s.call('get_skill', { name: 'morpheus_story_atom', length: 4000 }, { client: 'gemini' });
    assert.ok(JSON.stringify(page).includes('more follows at offset 4000'));
    const grok = await names(s, 'grok');
    assert.ok(grok.includes('run_graph_batch') && grok.includes('run_workspace_snapshot'));
    for (const workflowTool of ['get_workflow_contract', 'get_project_state', 'list_workflow_instructions', 'read_workflow_instruction', 'create_workflow_plan', 'read_workflow_plan']) {
      assert.ok(grok.includes(workflowTool), 'server-batched host cannot follow workflow skill: ' + workflowTool);
    }
    assert.ok(!grok.includes('graph_node'));
    const init = await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'Grokbot', version: '1' } });
    assert.match(init.body.result.instructions, /run_\* tools/);
    assert.match(init.body.result.instructions, /load it with get_skill/);
    assert.ok((await names(s, 'grok')).includes('get_skill'));
    assert.equal(init.headers.get('x-morpheus-surface'), 'compact_receipt');
    // Remembered from initialize for later stateless requests by the same connection.
    assert.equal((await s.rpc('tools/list')).headers.get('x-morpheus-surface'), 'compact_receipt');
  } finally { await s.close(); }
});

test('a project through every tier: graph, node images, workspace, verification, macros and receipts', async () => {
  const s = await stack();
  try {
    const project = JSON.parse((await s.call('create_project', { idempotency_key: 'create-0001', name: 'Night Market' }, { client: 'grokbot' })).content[0].text);
    assert.equal(project.ok, true);
    const id = project.project_id;
    assert.match(project.open, /^https:\/\/home\.test\/#\/workspace\?project=/);
    // This walk writes the v1.5 wave graph; new projects are vaults (tests/vault.test.js).
    await s.db.query("update public.mwcp_projects set graph_skeleton='v1.5' where id=$1", [id]);

    await s.call('graph_node', { project_id: id, idempotency_key: 'node-0001', cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } }, { client: 'gemini' });
    const second = await s.call('graph_node', { project_id: id, idempotency_key: 'node-0002', cid: 'loc_bay', type: 'loc', fields: { name: 'Bay' }, edges: [{ to_cid: 'cast_ren', type: 'appears_in' }] }, { client: 'gemini' });
    assert.match(second.content[0].text, /Added loc_bay/);
    const dangling = await s.call('graph_node', { project_id: id, idempotency_key: 'node-0003', cid: 'loc_bay', edges: [{ to_cid: 'cast_missing' }] }, { client: 'gemini' });
    assert.equal(dangling.isError, true);
    assert.match(dangling.content[0].text, /dangling_edge/);

    // Upload tools belong to the inline app: elsewhere they are refused, not only hidden.
    const refused = await s.call('reserve_media_upload', { project_id: id, idempotency_key: 'reserve-0001', filename: 'ren.png', mime_type: 'image/png', size: 10 }, { client: 'chatgpt' });
    assert.equal(refused.isError, true);
    assert.match(refused.content[0].text, /unknown_tool/);
    assert.doesNotMatch(JSON.stringify(refused), /storage\.test/);
    // Reserve and finish through the gateway, as the inline app would.
    const gateway = async (action, p) => (await s.db.query('select public.mwcp_gateway($1,$2,$3::jsonb,$4) r', [hash(s.token), action, JSON.stringify(p), 'https://plugin.test/mcp'])).rows[0].r;
    const { asset_id: asset, object_path } = await gateway('reserve_media_upload', { project_id: id, idempotency_key: 'reserve-0002', filename: 'ren.png', mime_type: 'image/png', size: 10 });
    await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":10,\"mimetype\":\"image/png\"}')", [object_path]);
    const early = await s.call('link_node_media', { project_id: id, idempotency_key: 'link-0000', cid: 'cast_ren', asset_id: asset }, { client: 'gemini' });
    assert.match(early.content[0].text, /media_not_ready/);
    assert.match((await s.call('finalize_media_upload', { project_id: id, idempotency_key: 'final-0000', asset_id: asset }, { client: 'gemini' })).content[0].text, /unknown_tool/);
    await gateway('finalize_media_upload', { project_id: id, idempotency_key: 'final-0001', asset_id: asset });
    await s.call('link_node_media', { project_id: id, idempotency_key: 'link-0001', cid: 'cast_ren', asset_id: asset }, { client: 'gemini' });

    const verified = await s.call('verify_workspace', { project_id: id }, { client: 'gemini' });
    assert.match(verified.content[0].text, /No issues/);

    const exposed = (await s.call('open_workspace', { project_id: id }, { client: 'gemini' })).content[0].text;
    assert.ok(exposed.startsWith(DIRECTIVE));
    assert.match(exposed, /\| Ren \| cast \| Characters \| 1 \| linked \|/);
    assert.match(exposed, new RegExp('\\| image/png \\| ready \\| Ren \\| ' + asset));

    const batch = JSON.parse((await s.call('run_graph_batch', {
      project_id: id, idempotency_key: 'batch-0001', remove_cids: ['loc_bay'],
      nodes: [{ cid: 'scene_open', type: 'scene', fields: { title: 'Opening' }, edges: [{ to_cid: 'cast_ren', type: 'participates_in' }] }, { cid: 'thm_loss', type: 'thm', fields: { name: 'Loss' } }],
    }, { client: 'grokbot' })).content[0].text);
    assert.deepEqual([batch.ok, batch.nodes, batch.edges, batch.removed], [true, 3, 1, ['loc_bay']]);
    assert.deepEqual(batch.batch, ['story_write (one transaction)', 'verify_workspace']);

    const bibleRun = JSON.parse((await s.call('run_story_bible', { project_id: id, idempotency_key: 'bible-0001' }, { client: 'grokbot' })).content[0].text);
    assert.equal(bibleRun.issues, 0);
    const context = await s.call('get_project_context', { project_id: id }, { client: 'gemini' });
    assert.match(context.content[0].text, /\| Ren \| cast_ren \| linked \|/);
    const delivery = await s.call('get_media_delivery', { project_id: id, asset_id: asset }, { client: 'gemini' });
    assert.match(delivery.content[0].text, /\[Open the image\]\(https:\/\/storage\.test\//);

    const brief = await s.call('questionnaire', { project_id: id, idempotency_key: 'brief-0001', premise: 'A night market heist.' }, { client: 'gemini' });
    assert.match(brief.content[0].text, /Updated the brief/);
    assert.match((await s.call('questionnaire', { project_id: id }, { client: 'gemini' })).content[0].text, /night market heist/);

    // Homepage deep link view, authorized by the person's homepage session.
    const portal = await fetch(s.url + '/portal/workspace/' + id, { headers: { origin: 'https://home.test', authorization: 'Bearer session-0' } });
    const view = await portal.json();
    assert.equal(view.project.name, 'Night Market');
    assert.equal(view.nodes.find(n => n.cid === 'cast_ren').fields.media_id, asset);
    assert.equal(view.previews[asset], 'https://storage.test/' + object_path);
    assert.equal((await fetch(s.url + '/portal/workspace/' + id, { headers: { origin: 'https://evil.test', authorization: 'Bearer session-0' } })).status, 403);
  } finally { await s.close(); }
});

test('the sdk service serves the inline workspace with host-specific MIME types', async () => {
  const s = await stack({ service: sdkService });
  try {
    const created = (await s.call('create_project', { idempotency_key: 'create-0001', name: 'Inline' }, { client: 'claude' })).structuredContent;
    assert.equal(created.kind, 'morpheus.llm_digest/v1');
    const id = created.project.id;
    const list = (await s.rpc('tools/list', {}, { client: 'chatgpt' })).body.result.tools;
    const open = list.find(t => t.name === 'open_workspace');
    // Versioned by content so hosts that cache by address load each new build; the bare address still reads.
    const uri = open._meta.ui.resourceUri;
    assert.match(uri, /^ui:\/\/morpheus-wire\/workspace-[0-9a-f]{12}\.html$/);
    assert.equal(open._meta['openai/outputTemplate'], uri);
    assert.equal((await s.rpc('resources/list', {}, { client: 'chatgpt' })).body.result.resources[0].uri, uri);
    assert.equal((await s.rpc('resources/read', { uri }, { client: 'chatgpt' })).body.result.contents[0].uri, uri);
    assert.deepEqual(list.find(t => t.name === 'reserve_media_upload')._meta.ui.visibility, ['app']);
    // The inspector opens from a conversation side tab and the sidebar, under the Morpheus mark.
    assert.deepEqual(open._meta['openai/ui'].entrypoints, [{ type: 'thread' }, { type: 'global' }]);
    assert.equal(open.title, 'Morpheus Wire');
    assert.equal(open.icons[0].src, 'https://plugin.test/brand/morpheus-mark.svg');
    assert.equal(list.filter(t => t._meta['openai/ui']).length, 1);
    const mark = await fetch(s.url + '/brand/morpheus-mark.svg');
    assert.match(mark.headers.get('content-type'), /^image\/svg\+xml/);
    const init = (await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'openai-mcp', version: '1' } })).body.result;
    assert.equal(init.serverInfo.icons[0].src, 'https://plugin.test/brand/morpheus-mark.svg');

    const chatgpt = (await s.rpc('resources/read', { uri: 'ui://morpheus-wire/workspace.html' }, { client: 'chatgpt' })).body.result.contents[0];
    assert.equal(chatgpt.mimeType, 'text/html;profile=mcp-app');
    assert.deepEqual(chatgpt._meta['openai/ui'], { availableDisplayModes: ['inline', 'fullscreen'], preferredDisplayMode: 'inline' });
    assert.deepEqual(chatgpt._meta['openai/widgetCSP'].resource_domains, ['https://plugin.test']);
    const claude = (await s.rpc('resources/read', { uri: 'ui://morpheus-wire/workspace.html' }, { client: 'claude' })).body.result.contents[0];
    assert.equal(claude.mimeType, 'text/html;profile=mcp-app');
    assert.equal((await s.rpc('resources/list', {}, { client: 'gemini' })).body.result.resources.length, 0);

    const reserved = await s.call('reserve_media_upload', { project_id: id, idempotency_key: 'reserve-0001', filename: 'a.png', mime_type: 'image/png', size: 4 }, { client: 'claude' });
    assert.match(reserved._meta.upload.signedUrl, /^https:\/\/storage\.test\/upload\//);
    const ws = await s.call('open_workspace', { project_id: id }, { client: 'claude' });
    assert.equal(ws.content.length, 1);
    assert.match(ws.content[0].text, /^Opened Inline: 0 nodes/);
    // The model reads ids in the digest; the inspector gets the whole payload.
    assert.equal(ws.structuredContent.data.media.length, 1);
    assert.match(ws.structuredContent.data.media[0], /pending/);
    assert.equal(ws._meta['mw/payload'].media[0].status, 'pending');
    assert.equal(ws._meta['mw/view'].tool, 'open_workspace');
  } finally { await s.close(); }
});

test('scoped story tools on the inline app: digest for the model, window payload for the inspector, contract errors', async () => {
  const s = await stack({ service: sdkService });
  try {
    const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
    const id = (await call('create_project', { idempotency_key: 'create-0001', name: 'Lantern' })).structuredContent.project.id;
    await s.db.query("update public.mwcp_projects set graph_skeleton='v1.5' where id=$1", [id]);
    const batch = await call('run_graph_batch', { project_id: id, idempotency_key: 'batch-0001', nodes: [
      { cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } }, { cid: 'cast_mo', type: 'cast', fields: { name: 'Mo' } },
      { cid: 'chr_0001', type: 'chr', fields: { participants: ['cast_ren'], line: 'Ren reaches the pier' } },
      { cid: 'dlg_0001', type: 'dlg', fields: { chr_id: 'chr_0001', speaker: 'cast_mo', text: 'Late again.' } }] });
    assert.equal(batch.isError, undefined);
    assert.equal(batch.structuredContent.stage.current, 'brief');

    // The model reads ids; the inspector gets the whole window; previews never reach the model.
    const ren = await s.db.query("select node_id from public.mwcp_story_nodes where cid='cast_ren'");
    const win = await call('get_chr_window_graph', { project_id: id });
    assert.match(win.content[0].text, /^CHR 1–1 of 1: 3 nodes/);
    assert.deepEqual(win.structuredContent.data.chr_events, ['chr_0001 #1 v1 written "Ren reaches the pier"']);
    assert.deepEqual(win.structuredContent.data.nodes, ['cast_ren cast v1 "Ren"', 'dlg_0001 dlg v1', 'cast_mo cast v1 speaker "Mo"']);
    assert.doesNotMatch(JSON.stringify(win.structuredContent), new RegExp(ren.rows[0].node_id));
    assert.equal(win._meta['mw/payload'].kind, 'morpheus.chr_window/v1');
    assert.equal(win._meta['mw/payload'].nodes.find(n => n.cid === 'cast_ren').category, 'Characters');
    assert.equal(win._meta['mw/view'].tab, 'project');
    const again = await call('get_chr_window_graph', { project_id: id, known_revision: win._meta['mw/payload'].project_revision });
    assert.equal(again.structuredContent.data.not_modified, true);

    // Contract errors: a code, a sentence for people, details for the host.
    const typed = await call('graph_node', { project_id: id, idempotency_key: 'node-0001', cid: 'cast_ren', type: 'loc' });
    assert.equal(typed.isError, true);
    assert.equal(typed.structuredContent.code, 'TYPE_IMMUTABLE');
    assert.equal(typed.structuredContent.details.stored_type, 'cast');
    const stale = await call('graph_node', { project_id: id, idempotency_key: 'node-0002', cid: 'cast_ren', expected_version: 7, fields: { age: 30 } });
    assert.deepEqual([stale.structuredContent.code, stale.structuredContent.retryable, stale.structuredContent.details.current_version], ['REVISION_CONFLICT', true, 1]);
    const edit = await call('graph_node', { project_id: id, idempotency_key: 'node-0003', cid: 'cast_ren', expected_version: 1, fields: { age: 30 } });
    assert.match(edit.content[0].text, /^Updated cast_ren at version 2/);
    const gated = await call('set_cut', { project_id: id, idempotency_key: 'cut-0001', moments: ['chr_0001'] });
    assert.equal(gated.structuredContent.code, 'STAGE_DEPENDENCY_MISSING');
    assert.match(gated.content[0].text, /cut needs: story/);

    // Resume in a new chat: one call.
    const state = await call('get_project_state', { project_id: id });
    assert.match(state.content[0].text, /4 nodes, 1 CHR event\. Stage: brief/);
    assert.match(state.structuredContent.stage.statuses, /^brief:available story:locked/);

    // open_workspace carries the first window; refresh_media_preview signs many assets at once; query_graph is app-callable.
    const ws = await call('open_workspace', { project_id: id, tab: 'project' });
    assert.deepEqual(ws._meta['mw/payload'].chr_window.window.chr_cids, ['chr_0001']);
    assert.equal(ws.structuredContent.data.chr_window, '1..1 of 1 CHR events');
    const gateway = async (action, p) => (await s.db.query('select public.mwcp_gateway($1,$2,$3::jsonb,$4) r', [hash(s.token), action, JSON.stringify(p), 'https://plugin.test/mcp'])).rows[0].r;
    const ids = [];
    for (const name of ['a.png', 'b.png']) {
      const a = await gateway('reserve_media_upload', { project_id: id, idempotency_key: 'reserve-' + name.padEnd(6, '0'), filename: name, mime_type: 'image/png', size: 4 });
      await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":4,\"mimetype\":\"image/png\"}')", [a.object_path]);
      await gateway('finalize_media_upload', { project_id: id, idempotency_key: 'final-' + name.padEnd(8, '0'), asset_id: a.asset_id });
      ids.push(a.asset_id);
    }
    const refreshed = await call('refresh_media_preview', { project_id: id, asset_ids: ids });
    assert.deepEqual(Object.keys(refreshed._meta['mw/previews']).sort(), [...ids].sort());
    assert.doesNotMatch(JSON.stringify(refreshed.structuredContent), /storage\.test/);
    const tools = (await s.rpc('tools/list', {}, { client: 'chatgpt' })).body.result.tools;
    assert.equal(tools.find(t => t.name === 'query_graph')._meta['openai/widgetAccessible'], true);

    // Old content-hashed workspace addresses still open with the current build.
    const old = (await s.rpc('resources/read', { uri: 'ui://morpheus-wire/workspace-0123456789ab.html' }, { client: 'chatgpt' })).body.result.contents[0];
    assert.equal(old.uri, 'ui://morpheus-wire/workspace-0123456789ab.html');
    assert.match(old.text, /workspace/);
    assert.equal((await s.rpc('resources/read', { uri: 'ui://morpheus-wire/other.html' }, { client: 'chatgpt' })).body.error.code, -32002);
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
    assert.ok(c.tools.macros.includes('run_graph_batch'));
    assert.ok(c.tools.reasoning.includes('get_chr_window_graph') && c.tools.reasoning.includes('get_project_state'));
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
