import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash, randomBytes, randomUUID } from 'node:crypto';
import http from 'node:http';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import express from 'express';
import { fixture, gateway, createPayload, users } from './helpers.js';
import { stack } from './stack.js';
import { hash } from '../src/core/db.js';
import { sealer } from '../src/core/providers.js';
import { download, hostAllowed, isPublicAddress, OUTPUT_HOSTS, sniff, verifyOutput, vetOutputUrl } from '../src/core/execution/provider-output.js';
import { dispatchArguments, pollStatuses, receiptJobIds } from '../src/core/execution/provider-io.js';

// Provider input bridge and output ingestion: real SQL in PGlite, a fake Higgsfield MCP server, no network and no spend.
let n = 0;
const key = p => p + '-' + String(++n).padStart(6, '0');
const rpc = async (db, action, p, token = 'token0') =>
  (await db.query('select public.mwcp_execution($1,$2,$3,$4::jsonb) result', [token, 'https://plugin.test/mcp', action, JSON.stringify(p)])).rows[0].result;
const approve = async (db, j) => (await db.query('select public.mwcp_execution_approve($1,$2,$3,$4) result', [users[0], j.id, j.manifest_hash, j.version])).rows[0].result;
async function project(db, token = 'token0') {
  const p = await gateway(db, 'create_project', createPayload(key('project')), token);
  const owner = token === 'token1' ? users[1] : users[0];
  for (const stage of ['brief', 'story']) await db.query("insert into public.mwcp_stage_state(project_id,owner_user_id,stage_id,status,completed_story_revision) values($1,$2,$3,'completed',0)", [p.id, owner, stage]);
  await gateway(db, 'story_write', { project_id: p.id, idempotency_key: key('write'), nodes: [{ cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } }] }, token);
  return gateway(db, 'open_project', { project_id: p.id }, token);
}
async function asset(db, p, name = 'plate.png', mime = 'image/png', token = 'token0') {
  const a = await gateway(db, 'reserve_media_upload', { project_id: p.id, filename: name, mime_type: mime, size: 10, idempotency_key: key('reserve') }, token);
  await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2)", [a.object_path, JSON.stringify({ size: 10, mimetype: mime })]);
  await gateway(db, 'finalize_media_upload', { project_id: p.id, asset_id: a.asset_id, idempotency_key: key('final') }, token);
  return a.asset_id;
}
const png = (w = 4, h = 3) => { const b = Buffer.alloc(64); Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b); b.writeUInt32BE(13, 8); b.write('IHDR', 12, 'latin1'); b.writeUInt32BE(w, 16); b.writeUInt32BE(h, 20); return b; };
const spec = (p, extra = {}) => ({ provider: 'higgsfield', stage: 'moodboard', tool: 'generate_image', arguments: { params: { model: 'soul_2', prompt: 'x' } },
  schema_hash: 'a'.repeat(64), source_commit: 'b'.repeat(40), story_revision: p.story_revision, project_revision: p.revision, ...extra });

test('output guard: origin allowlist, public addresses only, signatures, size and type agreement', async () => {
  for (const a of ['10.0.0.1', '127.0.0.1', '169.254.169.254', '172.16.5.4', '192.168.1.1', '100.64.0.1', '0.0.0.0', '224.0.0.1', '198.18.0.1',
    '::1', '::', 'fe80::1', 'fc00::1', 'fd12::3', '::ffff:127.0.0.1', '::ffff:10.1.2.3', '2001:db8::1', '64:ff9b::a00:1', '2002:a00:1::1', 'not-an-ip']) assert.equal(isPublicAddress(a), false, a);
  for (const a of ['93.184.216.34', '8.8.8.8', '2606:4700::1111', '::ffff:8.8.8.8']) assert.equal(isPublicAddress(a), true, a);
  const hosts = OUTPUT_HOSTS.higgsfield;
  assert.ok(hostAllowed('cdn.higgsfield.ai', hosts));
  assert.ok(!hostAllowed('higgsfield.ai.evil.test', hosts) && !hostAllowed('evilhiggsfield.ai', hosts));
  const publicDns = async () => [{ address: '93.184.216.34', family: 4 }];
  assert.equal((await vetOutputUrl('https://cdn.higgsfield.ai/r/1.png', { hosts, lookup: publicDns })).address, '93.184.216.34');
  for (const url of ['http://cdn.higgsfield.ai/1.png', 'https://user:pw@cdn.higgsfield.ai/1.png', 'https://cdn.higgsfield.ai:8443/1.png',
    'https://evil.test/1.png', 'https://93.184.216.34/1.png', 'https://[2606:4700::1111]/1.png', 'not a url'])
    await assert.rejects(vetOutputUrl(url, { hosts, lookup: publicDns }), /output_origin_not_allowed/, url);
  // DNS rebinding or a mixed answer pointing inward is refused before any connection.
  await assert.rejects(vetOutputUrl('https://cdn.higgsfield.ai/1.png', { hosts, lookup: async () => [{ address: '169.254.169.254', family: 4 }] }), /output_address_unsafe/);
  await assert.rejects(vetOutputUrl('https://cdn.higgsfield.ai/1.png', { hosts, lookup: async () => [{ address: '93.184.216.34', family: 4 }, { address: '10.0.0.8', family: 4 }] }), /output_address_unsafe/);
  await assert.rejects(vetOutputUrl('https://cdn.higgsfield.ai/1.png', { hosts, lookup: async () => { throw Error('NXDOMAIN'); } }), /output_address_unsafe/);

  assert.equal(sniff(png()), 'image/png');
  assert.equal(sniff(Buffer.from([0xff, 0xd8, 0xff, 0xe0])), 'image/jpeg');
  assert.equal(sniff(Buffer.from('RIFF\0\0\0\0WEBPVP8 ', 'latin1')), 'image/webp');
  assert.equal(sniff(Buffer.from('\0\0\0\x18ftypisom', 'latin1')), 'video/mp4');
  assert.equal(sniff(Buffer.from('\0\0\0\x18ftypheic', 'latin1')), null);
  assert.equal(sniff(Buffer.from('<html>', 'latin1')), null);
  const v = verifyOutput(png(1920, 1080), 'image/png', 'image');
  assert.deepEqual([v.mime, v.size, v.width, v.height], ['image/png', 64, 1920, 1080]);
  assert.equal(v.sha256, createHash('sha256').update(png(1920, 1080)).digest('hex'));
  assert.throws(() => verifyOutput(Buffer.from('<html>evil</html>'), 'image/png', 'image'), /output_type_unrecognized/);
  assert.throws(() => verifyOutput(png(), 'image/png', 'video'), /output_mime_mismatch/);
  assert.throws(() => verifyOutput(png(), 'video/mp4', 'image'), /output_mime_mismatch/);
  assert.equal(verifyOutput(png(), 'application/octet-stream; charset=binary', 'image').mime, 'image/png');
  assert.throws(() => verifyOutput(png(), null, null, 10), /output_too_large/);
  assert.throws(() => verifyOutput(Buffer.alloc(0), null), /output_type_unrecognized/);
});

test('output download: pinned to the vetted address, no redirects, bounded bytes', async t => {
  const big = Buffer.alloc(4096, 1);
  const server = http.createServer((req, res) => {
    if (req.url === '/redirect') { res.writeHead(302, { location: 'http://169.254.169.254/' }); return res.end(); }
    if (req.url === '/big') { res.writeHead(200, { 'content-type': 'image/png' }); return res.end(big); }
    if (req.url === '/declared') { res.writeHead(200, { 'content-length': '999999999' }); return res.end(); }
    res.writeHead(200, { 'content-type': 'image/png' }); res.end(png());
  });
  server.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r)); t.after(() => new Promise(r => server.close(r)));
  // The name never resolves: the request reaches the server only through the pinned address.
  const at = path => ({ url: new URL('http://output.invalid:' + server.address().port + path), address: '127.0.0.1', family: 4 });
  const ok = await download(at('/ok.png'), { request: http.request });
  assert.equal(sniff(ok.bytes), 'image/png'); assert.equal(ok.contentType, 'image/png');
  await assert.rejects(download(at('/redirect'), { request: http.request }), /output_download_failed/);
  await assert.rejects(download(at('/big'), { request: http.request, maxBytes: 1024 }), /output_too_large/);
  await assert.rejects(download(at('/declared'), { request: http.request }), /output_too_large/);
});

test('receipt and status parsing: Higgsfield job ids and jobs_wait results', () => {
  const id = randomUUID(), id2 = randomUUID();
  const text = v => ({ content: [{ type: 'text', text: JSON.stringify(v) }] });
  assert.deepEqual(receiptJobIds(text({ job_id: id, status: 'queued' })), [id]);
  assert.deepEqual(receiptJobIds({ structuredContent: { jobs: [{ index: 0, job_id: id }, { index: 1, job_id: id2 }] } }), [id, id2]);
  assert.deepEqual(receiptJobIds(text({ job_ids: [id, 'not-a-uuid'] })), [id]);
  assert.deepEqual(receiptJobIds(text({ message: 'queued' })), []);
  assert.deepEqual(receiptJobIds({ content: [{ type: 'text', text: 'not json' }] }), []);
  // The shape observed from the live jobs_wait tool, plus a finished entry.
  const polled = pollStatuses(text({ jobs: [
    { index: 0, job_id: id, status: 'completed', results: [{ url: 'https://cdn.higgsfield.ai/a.png', thumbnail_url: 'https://cdn.higgsfield.ai/a_t.webp' }] },
    { index: 1, job_id: id2, status: 'lookup_failed', error: 'Generation not found', retryable: false }], all_terminal: true }), [id, id2]);
  assert.deepEqual(polled, [{ job_id: id, state: 'done', urls: ['https://cdn.higgsfield.ai/a.png'] }, { job_id: id2, state: 'failed', status: 'lookup_failed' }]);
  assert.equal(pollStatuses(text({ jobs: [{ index: 0, job_id: id, status: 'in_progress' }], all_terminal: false }), [id])[0].state, 'running');
  assert.deepEqual(pollStatuses(text({ jobs: [{ index: 0, job_id: id, status: 'completed', result_url: 'http://plain.test/a.png' }] }), [id])[0].urls, []);
  assert.throws(() => pollStatuses({ isError: true, content: [] }, [id]), /provider_poll_failed/);
  const s = { arguments: { params: { model: 'm', medias: [{ role: 'image_references', value: 'asset' }] } }, inputs: [{ role: 'image_references', asset_id: 'asset' }], medias_field: 'params.medias' };
  assert.deepEqual(dispatchArguments(s, [{ role: 'image_references', value: 'hf-media-1' }]).params.medias, [{ role: 'image_references', value: 'hf-media-1' }]);
  assert.equal(s.arguments.params.medias[0].value, 'asset', 'frozen arguments are not changed');
});

test('execution SQL: frozen inputs, binding only after approval, claim refuses unbound inputs, ingestion is owner-scoped', async t => {
  const db = await fixture(); t.after(() => db.close());
  const p = await project(db);
  const plate = await asset(db, p);
  const pending = (await gateway(db, 'reserve_media_upload', { project_id: p.id, filename: 'p.png', mime_type: 'image/png', size: 10, idempotency_key: key('reserve') })).asset_id;
  const inputs = [{ role: 'image_references', asset_id: plate }];
  await assert.rejects(rpc(db, 'prepare', { project_id: p.id, idempotency_key: key('job'), spec: spec(p, { inputs: [{ role: 'image_references', asset_id: pending }] }) }), /media_not_ready/);
  await assert.rejects(rpc(db, 'prepare', { project_id: p.id, idempotency_key: key('job'), spec: spec(p, { inputs: [{ role: 'Bad Role', asset_id: plate }] }) }), /invalid_request/);
  await assert.rejects(rpc(db, 'prepare', { project_id: p.id, idempotency_key: key('job'), spec: spec(p, { association: { role: 'poster', cid: 'cast_ren' } }) }), /invalid_request/);
  const other = await project(db, 'token1');
  const foreign = await asset(db, other, 'f.png', 'image/png', 'token1');
  await assert.rejects(rpc(db, 'prepare', { project_id: p.id, idempotency_key: key('job'), spec: spec(p, { inputs: [{ role: 'image_references', asset_id: foreign }] }) }), /media_not_ready/);
  let j = await rpc(db, 'prepare', { project_id: p.id, idempotency_key: key('job'), spec: spec(p, { inputs, association: { role: 'reference', cid: 'cast_ren', association_meta: { plate: 'base' } } }) });
  assert.deepEqual([j.state, j.inputs_bound, j.outputs], ['prepared', [], []]);
  const bindings = [{ role: 'image_references', asset_id: plate, value: 'hf-media-1', source: 'imported' }];
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: p.id, job_id: j.id, bindings }), /APPROVAL_REQUIRED/);
  j = await approve(db, j);
  await assert.rejects(rpc(db, 'claim', { project_id: p.id, job_id: j.id, expected_version: j.version }), /provider_inputs_unbound/);
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: p.id, job_id: j.id, bindings: [] }), /invalid_request/);
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: p.id, job_id: j.id, bindings: [{ ...bindings[0], asset_id: pending }] }), /invalid_request/);
  // A reused provider job must be the one recorded on the asset.
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: p.id, job_id: j.id, bindings: [{ ...bindings[0], source: 'provider_job', value: randomUUID() }] }), /invalid_request/);
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: p.id, job_id: j.id, bindings }, 'token1'), /not_found/);
  assert.equal((await rpc(db, 'bind_inputs', { project_id: p.id, job_id: j.id, bindings })).inputs_bound[0].value, 'hf-media-1');
  // Written once: a later bind cannot swap the provider value of an input.
  assert.equal((await rpc(db, 'bind_inputs', { project_id: p.id, job_id: j.id, bindings: [{ ...bindings[0], value: 'hf-media-2' }] })).inputs_bound[0].value, 'hf-media-1');
  const c = await rpc(db, 'claim', { project_id: p.id, job_id: j.id, expected_version: j.version });
  const pj = randomUUID();
  const reserve = extra => rpc(db, 'ingest_reserve', { project_id: p.id, job_id: j.id, provider_job_id: pj, filename: 'output-0.png', mime_type: 'image/png', size: 64, ...extra });
  await assert.rejects(reserve(), /invalid_state/); // nothing is ingested before the provider answered
  await rpc(db, 'response', { project_id: p.id, job_id: j.id, lease_id: c.lease_id, response: { content: [{ type: 'text', text: JSON.stringify({ job_id: pj }) }] } });
  await assert.rejects(reserve({ provider_job_id: '../escape' }), /invalid_request/);
  const slot = await reserve();
  assert.equal((await reserve()).asset_id, slot.asset_id, 'a second collector converges on the same asset');
  assert.ok(slot.object_path.startsWith(users[0] + '/' + p.id + '/' + slot.asset_id + '/'));
  await assert.rejects(rpc(db, 'ingest_reserve', { project_id: p.id, job_id: j.id, provider_job_id: pj, filename: 'o.png', mime_type: 'image/png', size: 64 }, 'token1'), /not_found/);
  const finalize = extra => rpc(db, 'ingest_finalize', { project_id: p.id, job_id: j.id, asset_id: slot.asset_id, sha256: 'c'.repeat(64), source_host: 'cdn.higgsfield.ai', link: true, ...extra });
  await assert.rejects(finalize(), /storage_object_mismatch/); // no bytes stored yet
  await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2)", [slot.object_path, JSON.stringify({ size: 64, mimetype: 'image/png' })]);
  await assert.rejects(rpc(db, 'ingest_complete', { project_id: p.id, job_id: j.id, asset_ids: [slot.asset_id] }), /invalid_state/);
  const done = await finalize();
  assert.equal(done.asset.status, 'ready'); assert.equal(done.asset.object_path, undefined);
  assert.deepEqual([done.asset.source, done.asset.provider, done.asset.provider_job_id, done.asset.job_id], ['generation', 'higgsfield', pj, j.id]);
  assert.equal(done.asset.metadata.inputs[0].value, 'hf-media-1');
  assert.equal(done.association.associations[0].association_meta.plate, 'base');
  assert.equal((await db.query('select created_by_job_id from public.mwcp_node_media where asset_id=$1', [slot.asset_id])).rows[0].created_by_job_id, j.id);
  const ingested = await rpc(db, 'ingest_complete', { project_id: p.id, job_id: j.id, asset_ids: [slot.asset_id] });
  assert.deepEqual([ingested.state, ingested.outputs.length, ingested.outputs[0].sha256], ['ingested', 1, 'c'.repeat(64)]);
  assert.equal((await db.query("select count(*)::int n from public.mwcp_stage_state where project_id=$1 and stage_id='moodboard' and status='completed'", [p.id])).rows[0].n, 0);
  await assert.rejects(rpc(db, 'ingest_fail', { project_id: p.id, job_id: j.id, error_code: 'provider_job_failed' }), /invalid_state/);
  const events = await rpc(db, 'events', { project_id: p.id, after_seq: 0, limit: 100 });
  assert.deepEqual(events.events.filter(e => e.job_id === j.id).map(e => e.state), ['prepared', 'approved', 'dispatching', 'response_received', 'ingested']);
  await db.exec('set role authenticated'); await assert.rejects(db.query('select * from public.mwcp_execution_inputs'), /permission denied/); await db.exec('reset role');
});

// A fake Higgsfield MCP server: generate_image (params.medias), media_import_url and jobs_wait, with the live tool shapes.
async function higgsfield() {
  const params = { anyOf: [{ type: 'object', additionalProperties: {}, required: ['model'], properties: { model: { type: 'string' }, prompt: { type: 'string' },
    medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } }, { type: 'string' }] };
  const tools = [
    { name: 'generate_image', description: 'Fixture image generation', inputSchema: { type: 'object', required: ['params'], properties: { params } } },
    { name: 'media_import_url', description: 'Import an HTTPS URL', inputSchema: { type: 'object', required: ['url'], properties: { url: { type: 'string' }, type: { type: 'string', enum: ['auto', 'image', 'video', 'audio'] } } } },
    { name: 'jobs_wait', description: 'Long-poll jobs', inputSchema: { type: 'object', required: ['jobs'], properties: { timeout_seconds: { type: 'integer', minimum: 0, maximum: 15 },
      jobs: { type: 'array', minItems: 1, maxItems: 12, items: { type: 'object', required: ['index', 'job_id'], properties: { index: { type: 'integer' }, job_id: { type: 'string' } } } } } } },
  ];
  const state = { calls: [], status: 'in_progress', url: 'https://cdn.higgsfield.ai/out/result.png', jobs: [] };
  const app = express(); app.use(express.json());
  app.post('/mcp', async (req, res) => {
    if (req.get('authorization') !== 'Bearer provider-test-secret') return res.sendStatus(401);
    const server = new Server({ name: 'fixture-higgsfield', version: '1.0.0' }, { capabilities: { tools: {} } });
    server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools }));
    server.setRequestHandler(CallToolRequestSchema, async r => {
      const { name, arguments: a } = r.params;
      state.calls.push({ name, arguments: a });
      const json = v => ({ content: [{ type: 'text', text: JSON.stringify(v) }] });
      if (name === 'media_import_url') return json({ media_id: 'hf-media-' + state.calls.filter(c => c.name === name).length, type: a.type });
      if (name === 'generate_image') { const id = randomUUID(); state.jobs.push(id); return json({ job_id: id, status: 'queued' }); }
      if (name === 'jobs_wait') return json({ jobs: a.jobs.map(j => ({ ...j, status: state.status, ...(state.status === 'completed' ? { results: [{ url: state.url }] } : {}) })), all_terminal: state.status !== 'in_progress' });
      return { isError: true, content: [{ type: 'text', text: 'unknown tool' }] };
    });
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => { void transport.close(); void server.close(); });
    await server.connect(transport); await transport.handleRequest(req, res, req.body);
  });
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r));
  return { state, url: 'http://127.0.0.1:' + server.address().port + '/mcp', close: () => new Promise(r => server.close(r)), count: name => state.calls.filter(c => c.name === name).length };
}
const result = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r; };
const jobOf = r => result(r)._meta['mw/execution'];

async function wired(t, { production = false } = {}) {
  const remote = await higgsfield(); t.after(remote.close);
  const tokenKey = randomBytes(32).toString('base64');
  const fetched = [];
  // The fixture CDN: real verification, bytes served from memory instead of the network.
  const outputs = production ? undefined : (async (provider, url, o) => { fetched.push({ provider, url }); const bytes = png(1280, 720); return { bytes, ...verifyOutput(bytes, 'image/png', o.expectedKind), source_host: new URL(url).hostname }; });
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: tokenKey, PROVIDER_DISPATCH_ENABLED: 'true' }, discover: async () => ({ resource: remote.url }), fetchOutput: outputs });
  t.after(s.close);
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: users[0], provider: 'higgsfield', authorization_server: 'https://auth.test', client_id: 'test', access_enc: sealer(tokenKey).seal('provider-test-secret'), scope: 'images' })]);
  const p = await project(s.db, hash(s.token));
  return { s, remote, p, fetched };
}

test('MCP route: inputs imported at dispatch, results polled without approval, stored, verified, linked and reused as inputs', async t => {
  const { s, remote, p, fetched } = await wired(t);
  const plate = await asset(s.db, p, 'plate.png', 'image/png', hash(s.token));
  const association = { role: 'reference', cid: 'cast_ren', association_meta: { plate: 'base' } };
  const prepare = (inputs, idem) => s.call('prepare_provider_job', { project_id: p.id, provider: 'higgsfield', stage: 'moodboard', tool: 'generate_image', prompt_field: 'params.prompt',
    details: 'Ren, base plate', arguments: { params: { model: 'gpt_image_2_5' } }, inputs, association, idempotency_key: idem });
  // A host that fills medias itself and passes inputs is refused: the service owns that list.
  const clash = await s.call('prepare_provider_job', { project_id: p.id, provider: 'higgsfield', stage: 'moodboard', tool: 'generate_image', prompt_field: 'params.prompt', details: 'x',
    arguments: { params: { model: 'gpt_image_2_5', medias: [] } }, inputs: [{ role: 'image_references', asset_id: plate }], idempotency_key: key('clash') });
  assert.equal(clash.isError, true); assert.match(clash.content[0].text, /provider_medias_conflict/);

  const prep = jobOf(await prepare([{ role: 'image_references', asset_id: plate, input: 'base' }], key('first')));
  assert.deepEqual(prep.spec.inputs, [{ role: 'image_references', asset_id: plate }]);
  assert.deepEqual(prep.spec.arguments.params.medias, [{ role: 'image_references', value: plate }], 'the approved manifest names every input');
  assert.deepEqual(prep.spec.association, association);
  assert.equal(remote.state.calls.filter(c => c.name !== 'tools/list').length, 0, 'preparing imports nothing');
  // Unapproved: nothing leaves Morpheus.
  assert.equal((await s.call('execute_provider_job', { project_id: p.id, job_id: prep.id, expected_version: prep.version })).isError, true);
  assert.equal(remote.count('media_import_url'), 0);

  const a = await approve(s.db, prep);
  const sent = jobOf(await s.call('execute_provider_job', { project_id: p.id, job_id: prep.id, expected_version: a.version }));
  assert.equal(sent.state, 'response_received');
  assert.equal(remote.count('media_import_url'), 1); assert.equal(remote.count('generate_image'), 1);
  const imported = remote.state.calls.find(c => c.name === 'media_import_url').arguments;
  assert.deepEqual(imported, { url: 'https://storage.test/' + users[0] + '/' + p.id + '/' + plate + '/plate.png', type: 'image' }, 'a fresh signed URL of the ready asset');
  assert.deepEqual(remote.state.calls.find(c => c.name === 'generate_image').arguments.params.medias, [{ role: 'image_references', value: 'hf-media-1' }]);
  assert.deepEqual(sent.inputs_bound.map(b => [b.asset_id, b.value, b.source]), [[plate, 'hf-media-1', 'imported']]);

  // Polling while the provider works stores nothing and spends nothing.
  const running = result(await s.call('collect_provider_job', { project_id: p.id, job_id: prep.id, wait_seconds: 0 }));
  assert.equal(running._meta['mw/execution'].state, 'response_received');
  assert.ok(running.content.some(c => /still working/.test(c.text)), 'reports the provider is still running');
  assert.equal(remote.count('generate_image'), 1); assert.equal(fetched.length, 0);
  assert.equal(remote.state.calls.find(c => c.name === 'jobs_wait').arguments.jobs[0].job_id, remote.state.jobs[0]);

  remote.state.status = 'completed';
  const collected = jobOf(await s.call('collect_provider_job', { project_id: p.id, job_id: prep.id }));
  assert.equal(collected.state, 'ingested');
  assert.deepEqual(fetched, [{ provider: 'higgsfield', url: remote.state.url }]);
  const out = collected.outputs[0];
  assert.deepEqual([out.status, out.mime_type, out.size, out.width, out.height, out.provider_job_id], ['ready', 'image/png', 64, 1280, 720, remote.state.jobs[0]]);
  assert.equal(out.sha256, createHash('sha256').update(png(1280, 720)).digest('hex'));
  assert.equal(out.metadata.manifest_hash, prep.manifest_hash); assert.equal(out.metadata.source_host, 'cdn.higgsfield.ai');
  const stored = (await s.db.query('select m.object_path,o.metadata from public.mwcp_media m join storage.objects o on o.name=m.object_path where m.asset_id=$1', [out.asset_id])).rows[0];
  assert.deepEqual([stored.metadata.size, stored.metadata.mimetype], [64, 'image/png']);
  const links = await gateway(s.db, 'node_links', { project_id: p.id, cid: 'cast_ren', role: 'reference' }, hash(s.token));
  assert.deepEqual(links.associations.map(l => [l.asset_id, l.association_meta.plate, l.created_by_job_id]), [[out.asset_id, 'base', prep.id]]);
  // Collecting again changes nothing and calls no generator.
  const again = jobOf(await s.call('collect_provider_job', { project_id: p.id, job_id: prep.id }));
  assert.equal(again.outputs.length, 1); assert.equal(remote.count('generate_image'), 1); assert.equal(fetched.length, 1);

  // The stored result is an input of the next job: its provider job id is reused, nothing is imported.
  const next = jobOf(await prepare([{ role: 'image_references', asset_id: out.asset_id }, { role: 'image_references', asset_id: plate }], key('second')));
  const b = await approve(s.db, next);
  jobOf(await s.call('execute_provider_job', { project_id: p.id, job_id: next.id, expected_version: b.version }));
  assert.equal(remote.count('media_import_url'), 2, 'only the uploaded plate is imported again');
  assert.deepEqual(remote.state.calls.filter(c => c.name === 'generate_image')[1].arguments.params.medias,
    [{ role: 'image_references', value: remote.state.jobs[0] }, { role: 'image_references', value: 'hf-media-2' }]);
});

test('MCP route: provider failure, refused output origins and unrecognised receipts', async t => {
  const { s, remote, p } = await wired(t, { production: true });
  const run = async (idem, extra = {}) => {
    const prep = jobOf(await s.call('prepare_provider_job', { project_id: p.id, provider: 'higgsfield', stage: 'moodboard', tool: 'generate_image', prompt_field: 'params.prompt',
      details: 'A board', arguments: { params: { model: 'gpt_image_2_5' } }, association: { role: 'reference', cid: 'cast_ren' }, idempotency_key: idem, ...extra }));
    const a = await approve(s.db, prep);
    return jobOf(await s.call('execute_provider_job', { project_id: p.id, job_id: prep.id, expected_version: a.version }));
  };
  // The production fetcher refuses a result outside the provider's CDN before any connection; the job stays collectable.
  remote.state.status = 'completed'; remote.state.url = 'https://169.254.169.254/latest/meta-data.png';
  const refused = await run(key('origin'));
  const r1 = await s.call('collect_provider_job', { project_id: p.id, job_id: refused.id });
  assert.equal(r1.isError, true); assert.match(r1.content[0].text, /output_origin_not_allowed/);
  assert.equal(jobOf(await s.call('read_provider_job', { project_id: p.id, job_id: refused.id })).state, 'response_received');
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_media where job_id=$1', [refused.id])).rows[0].n, 0);

  // The provider's job failed: terminal, no media, no retry.
  remote.state.status = 'failed';
  const failed = await run(key('failed'));
  const f = jobOf(await s.call('collect_provider_job', { project_id: p.id, job_id: failed.id }));
  assert.deepEqual([f.state, f.error_code], ['provider_failed', 'provider_job_failed']);
  const generated = remote.count('generate_image');
  assert.equal(jobOf(await s.call('collect_provider_job', { project_id: p.id, job_id: failed.id })).state, 'provider_failed');
  assert.equal(remote.count('generate_image'), generated);
  assert.equal((await s.call('execute_provider_job', { project_id: p.id, job_id: failed.id, expected_version: f.version })).isError, undefined);
  assert.equal(remote.count('generate_image'), generated, 'a failed job is never resubmitted');

  // An unrecognised receipt is reported, not guessed.
  await s.db.query("update public.mwcp_execution_jobs set state='response_received',response=$2::jsonb,version=version+1 where id=$1", [refused.id, JSON.stringify({ content: [{ type: 'text', text: 'ok' }] })]);
  const r2 = await s.call('collect_provider_job', { project_id: p.id, job_id: refused.id });
  assert.equal(r2.isError, true); assert.match(r2.content[0].text, /provider_receipt_unrecognized/);
  // A provider tool error with no job id is terminal.
  await s.db.query("update public.mwcp_execution_jobs set response=$2::jsonb,version=version+1 where id=$1", [refused.id, JSON.stringify({ isError: true, content: [{ type: 'text', text: 'insufficient credits' }] })]);
  assert.deepEqual(Object.values((({ state, error_code }) => ({ state, error_code }))(jobOf(await s.call('collect_provider_job', { project_id: p.id, job_id: refused.id })))), ['provider_failed', 'provider_reported_error']);
});

test('MCP route: link false stores the result and leaves linking for after inspection', async t => {
  const { s, remote, p } = await wired(t);
  const prep = jobOf(await s.call('prepare_provider_job', { project_id: p.id, provider: 'higgsfield', stage: 'moodboard', tool: 'generate_image', prompt_field: 'params.prompt',
    details: 'A board', arguments: { params: { model: 'gpt_image_2_5' } }, association: { role: 'reference', cid: 'cast_ren', association_meta: { plate: 'base' } }, idempotency_key: key('inspect') }));
  const a = await approve(s.db, prep);
  jobOf(await s.call('execute_provider_job', { project_id: p.id, job_id: prep.id, expected_version: a.version }));
  remote.state.status = 'completed';
  const stored = jobOf(await s.call('collect_provider_job', { project_id: p.id, job_id: prep.id, link: false }));
  assert.equal(stored.state, 'ingested');
  const tok = hash(s.token);
  assert.equal((await gateway(s.db, 'node_links', { project_id: p.id, cid: 'cast_ren', role: 'reference' }, tok)).associations.length, 0);
  const linked = jobOf(await s.call('collect_provider_job', { project_id: p.id, job_id: prep.id, link: true }));
  assert.equal(linked.state, 'ingested');
  assert.deepEqual((await gateway(s.db, 'node_links', { project_id: p.id, cid: 'cast_ren', role: 'reference' }, tok)).associations.map(l => l.asset_id), [stored.outputs[0].asset_id]);
});
