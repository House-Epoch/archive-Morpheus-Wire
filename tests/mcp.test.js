import { test } from 'node:test';
import assert from 'node:assert/strict';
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
    assert.ok(!gemini.some(n => n.startsWith('run_')) && !gemini.includes('reserve_media_upload'));
    const grok = await names(s, 'grok');
    assert.ok(grok.includes('run_graph_batch') && grok.includes('run_workspace_snapshot'));
    assert.ok(!grok.includes('graph_node'));
    const init = await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'Grokbot', version: '1' } });
    assert.match(init.body.result.instructions, /run_\* tools/);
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

    await s.call('graph_node', { project_id: id, idempotency_key: 'node-0001', cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } }, { client: 'gemini' });
    const second = await s.call('graph_node', { project_id: id, idempotency_key: 'node-0002', cid: 'loc_bay', type: 'loc', fields: { name: 'Bay' }, edges: [{ to_cid: 'cast_ren', type: 'appears_in' }] }, { client: 'gemini' });
    assert.match(second.content[0].text, /Added loc_bay/);
    const dangling = await s.call('graph_node', { project_id: id, idempotency_key: 'node-0003', cid: 'loc_bay', edges: [{ to_cid: 'cast_missing' }] }, { client: 'gemini' });
    assert.equal(dangling.isError, true);
    assert.match(dangling.content[0].text, /dangling_edge/);

    // Upload (inline app only), finish it against the stored object, then show it on a node.
    const reserved = await s.call('reserve_media_upload', { project_id: id, idempotency_key: 'reserve-0001', filename: 'ren.png', mime_type: 'image/png', size: 10 }, { client: 'chatgpt' });
    // This service has no inline app, so the signed upload capability never reaches the chat.
    assert.doesNotMatch(JSON.stringify(reserved), /storage\.test/);
    const { asset_id: asset, object_path } = (await s.db.query('select asset_id,object_path from public.mwcp_media')).rows[0];
    await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":10,\"mimetype\":\"image/png\"}')", [object_path]);
    const early = await s.call('link_node_media', { project_id: id, idempotency_key: 'link-0000', cid: 'cast_ren', asset_id: asset }, { client: 'gemini' });
    assert.match(early.content[0].text, /media_not_ready/);
    await s.call('finalize_media_upload', { project_id: id, idempotency_key: 'final-0001', asset_id: asset }, { client: 'gemini' });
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
    assert.deepEqual(batch.batch, ['read_graph', 'graph_node ×N', 'save_graph', 'verify_workspace']);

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
    const id = (await s.call('create_project', { idempotency_key: 'create-0001', name: 'Inline' }, { client: 'claude' })).structuredContent.id;
    const list = (await s.rpc('tools/list', {}, { client: 'chatgpt' })).body.result.tools;
    const open = list.find(t => t.name === 'open_workspace');
    // Versioned by content so hosts that cache by address load each new build; the bare address still reads.
    const uri = open._meta.ui.resourceUri;
    assert.match(uri, /^ui:\/\/morpheus-wire\/workspace-[0-9a-f]{12}\.html$/);
    assert.equal(open._meta['openai/outputTemplate'], uri);
    assert.equal((await s.rpc('resources/list', {}, { client: 'chatgpt' })).body.result.resources[0].uri, uri);
    assert.equal((await s.rpc('resources/read', { uri }, { client: 'chatgpt' })).body.result.contents[0].uri, uri);
    // ChatGPT can request a stale content-hashed URI after an SDK deployment. It must still resolve.
    const priorUri = 'ui://morpheus-wire/workspace-d99e6424c393.html';
    const prior = (await s.rpc('resources/read', { uri: priorUri }, { client: 'chatgpt' })).body.result.contents[0];
    const current = (await s.rpc('resources/read', { uri }, { client: 'chatgpt' })).body.result.contents[0];
    assert.equal(prior.uri, priorUri);
    assert.equal(prior.text, current.text);
    const bad = (await s.rpc('resources/read', { uri: 'ui://morpheus-wire/malicious.html' }, { client: 'chatgpt' })).body;
    assert.ok(bad.error, 'unrelated resource URIs must remain inaccessible');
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
    assert.equal(ws.structuredContent.media, 1);
    assert.equal(ws._meta['mw/payload'].media[0].status, 'pending');
    assert.equal(ws._meta['mw/view'].tool, 'open_workspace');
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
