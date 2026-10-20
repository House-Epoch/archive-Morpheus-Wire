import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash, randomBytes, randomUUID } from 'node:crypto';
import http from 'node:http';
import sharp from 'sharp';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import express from 'express';
import { fixture, media, readyMedia, users, PROJECT } from './helpers.js';
import { stack } from './stack.js';
import { sealer } from '../src/core/providers.js';
import { download, hostAllowed, isPublicAddress, OUTPUT_HOSTS, sniff, verifyOutput, vetOutputUrl } from '../src/core/execution/provider-output.js';
import { dispatchArguments, pollStatuses, receiptJobIds } from '../src/core/execution/provider-io.js';

// Provider input bridge and output ingestion: real SQL in PGlite, a fake Higgsfield MCP server, no network and no spend.
let n = 0;
const key = p => p + '-' + String(++n).padStart(6, '0');
const rpc = async (db, action, p, owner = users[0]) =>
  (await db.query('select public.mwcp_execution($1,$2,$3::jsonb) result', [owner, action, JSON.stringify(p)])).rows[0].result;
const approve = async (db, j) => (await db.query('select public.mwcp_execution_approve($1,$2,$3,$4) result', [users[0], j.job_id, j.manifest_hash, j.version])).rows[0].result;
const png = (w = 4, h = 3) => { const b = Buffer.alloc(64); Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b); b.writeUInt32BE(13, 8); b.write('IHDR', 12, 'latin1'); b.writeUInt32BE(w, 16); b.writeUInt32BE(h, 20); return b; };
const spec = (extra = {}) => ({ provider: 'higgsfield', route: 'cast_state', tool: 'generate_image', arguments: { params: { model: 'nano_banana_2_1', prompt: 'x' } },
  schema_hash: 'a'.repeat(64), ...extra });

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
  const s = { arguments: { params: { model: 'm', medias: [{ role: 'image_references', value: 'asset' }] } }, inputs: [{ role: 'image_references', media_id: 'asset' }], medias_field: 'params.medias' };
  assert.deepEqual(dispatchArguments(s, [{ role: 'image_references', value: 'hf-media-1' }]).params.medias, [{ role: 'image_references', value: 'hf-media-1' }]);
  assert.equal(s.arguments.params.medias[0].value, 'asset', 'frozen arguments are not changed');
});

test('execution SQL: frozen inputs, binding only after approval, claim refuses unbound inputs, ingestion is owner-scoped', async t => {
  const db = await fixture(); t.after(() => db.close());
  const plate = (await readyMedia(db)).media_id;
  const pending = (await media(db, 'reserve_media_upload', { project_id: PROJECT, filename: 'p.png', mime_type: 'image/png', size: 10, idempotency_key: key('reserve') })).media_id;
  const inputs = [{ role: 'image_references', media_id: plate }];
  await assert.rejects(rpc(db, 'prepare', { project_id: PROJECT, idempotency_key: key('job'), spec: spec({ inputs: [{ role: 'image_references', media_id: pending }] }) }), /media_not_ready/);
  await assert.rejects(rpc(db, 'prepare', { project_id: PROJECT, idempotency_key: key('job'), spec: spec({ inputs: [{ role: 'Bad Role', media_id: plate }] }) }), /invalid_request/);
  await assert.rejects(rpc(db, 'prepare', { project_id: PROJECT, idempotency_key: key('job'), spec: spec({ association: { role: 'poster', node: 'character_ren' } }) }), /invalid_request/);
  await assert.rejects(rpc(db, 'prepare', { project_id: PROJECT, idempotency_key: key('job'), spec: spec({ association: { role: 'reference', node: 'Ren' } }) }), /invalid_request/);
  const foreign = (await readyMedia(db, { owner: users[1] })).media_id;
  await assert.rejects(rpc(db, 'prepare', { project_id: PROJECT, idempotency_key: key('job'), spec: spec({ inputs: [{ role: 'image_references', media_id: foreign }] }) }), /media_not_ready/);
  let j = await rpc(db, 'prepare', { project_id: PROJECT, idempotency_key: key('job'), workspace_id: 'workspace_trailer',
    spec: spec({ inputs, association: { role: 'reference', node: 'character_ren', slot: 'cast_state', association_meta: { plate: 'base' } } }) });
  assert.deepEqual([j.state, j.inputs_bound, j.outputs], ['prepared', [], []]);
  const bindings = [{ role: 'image_references', media_id: plate, value: 'hf-media-1', source: 'imported' }];
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: PROJECT, job_id: j.job_id, bindings }), /APPROVAL_REQUIRED/);
  j = await approve(db, j);
  await assert.rejects(rpc(db, 'claim', { project_id: PROJECT, job_id: j.job_id, expected_version: j.version }), /provider_inputs_unbound/);
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: PROJECT, job_id: j.job_id, bindings: [] }), /invalid_request/);
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: PROJECT, job_id: j.job_id, bindings: [{ ...bindings[0], media_id: pending }] }), /invalid_request/);
  // A reused provider job must be the one recorded on the media item.
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: PROJECT, job_id: j.job_id, bindings: [{ ...bindings[0], source: 'provider_job', value: randomUUID() }] }), /invalid_request/);
  await assert.rejects(rpc(db, 'bind_inputs', { project_id: PROJECT, job_id: j.job_id, bindings }, users[1]), /not_found/);
  assert.equal((await rpc(db, 'bind_inputs', { project_id: PROJECT, job_id: j.job_id, bindings })).inputs_bound[0].value, 'hf-media-1');
  // Written once: a later bind cannot swap the provider value of an input.
  assert.equal((await rpc(db, 'bind_inputs', { project_id: PROJECT, job_id: j.job_id, bindings: [{ ...bindings[0], value: 'hf-media-2' }] })).inputs_bound[0].value, 'hf-media-1');
  const c = await rpc(db, 'claim', { project_id: PROJECT, job_id: j.job_id, expected_version: j.version });
  const pj = randomUUID();
  const reserve = extra => rpc(db, 'ingest_reserve', { project_id: PROJECT, job_id: j.job_id, provider_job_id: pj, filename: 'output_0.png', mime_type: 'image/png', size: 64, ...extra });
  await assert.rejects(reserve(), /invalid_state/); // nothing is ingested before the provider answered
  await rpc(db, 'response', { project_id: PROJECT, job_id: j.job_id, lease_id: c.lease_id, response: { content: [{ type: 'text', text: JSON.stringify({ job_id: pj }) }] } });
  await assert.rejects(reserve({ provider_job_id: '../escape' }), /invalid_request/);
  const slot = await reserve();
  assert.equal((await reserve()).media_id, slot.media_id, 'a second collector converges on the same media item');
  assert.ok(slot.object_path.startsWith(PROJECT + '/' + slot.media_id + '/'));
  await assert.rejects(rpc(db, 'ingest_reserve', { project_id: PROJECT, job_id: j.job_id, provider_job_id: pj, filename: 'o.png', mime_type: 'image/png', size: 64 }, users[1]), /not_found/);
  const finalize = extra => rpc(db, 'ingest_finalize', { project_id: PROJECT, job_id: j.job_id, media_id: slot.media_id, sha256: 'c'.repeat(64), source_host: 'cdn.higgsfield.ai', link: true, ...extra });
  await assert.rejects(finalize(), /storage_object_mismatch/); // no bytes stored yet
  await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2)", [slot.object_path, JSON.stringify({ size: 64, mimetype: 'image/png' })]);
  await assert.rejects(rpc(db, 'ingest_complete', { project_id: PROJECT, job_id: j.job_id, media_ids: [slot.media_id] }), /invalid_state/);
  const done = await finalize();
  assert.equal(done.media.status, 'ready'); assert.equal(done.media.object_path, undefined);
  assert.deepEqual([done.media.source, done.media.provider, done.media.provider_job_id, done.media.job_id, done.media.metadata.route], ['generation', 'higgsfield', pj, j.job_id, 'cast_state']);
  assert.equal(done.media.metadata.inputs[0].value, 'hf-media-1');
  // Linked with the job's frozen association and its request order, in the job's workspace.
  const link = done.association.links[0];
  assert.deepEqual([link.node, link.role, link.slot, link.workspace_id, link.association_meta.plate, link.created_by_job_id, link.is_current], ['character_ren', 'reference', 'cast_state', 'workspace_trailer', 'base', j.job_id, true]);
  const ingested = await rpc(db, 'ingest_complete', { project_id: PROJECT, job_id: j.job_id, media_ids: [slot.media_id] });
  assert.deepEqual([ingested.state, ingested.outputs.length, ingested.outputs[0].sha256], ['ingested', 1, 'c'.repeat(64)]);
  await assert.rejects(rpc(db, 'ingest_fail', { project_id: PROJECT, job_id: j.job_id, error_code: 'provider_job_failed' }), /invalid_state/);
  const events = await rpc(db, 'events', { project_id: PROJECT, after_seq: 0, limit: 100 });
  assert.deepEqual(events.events.filter(e => e.job_id === j.job_id).map(e => e.state), ['prepared', 'approved', 'dispatching', 'response_received', 'ingested']);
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
const realPng = (w, h) => sharp({ create: { width: w, height: h, channels: 3, background: '#4a6b8c' } }).png().toBuffer();
const held = async (db, kind) => (await db.query('select payload from public.mwcp_outbox where kind=$1 and delivered_at is null order by outbox_id', [kind])).rows.map(r => r.payload);

async function wired(t, { production = false } = {}) {
  const remote = await higgsfield(); t.after(remote.close);
  const tokenKey = randomBytes(32).toString('base64');
  const fetched = [];
  // The fixture CDN: real verification, real image bytes served from memory instead of the network.
  const outputs = production ? undefined : (async (provider, url, o) => { fetched.push({ provider, url }); const bytes = await realPng(1280, 720); return { bytes, ...verifyOutput(bytes, 'image/png', o.expectedKind), source_host: new URL(url).hostname }; });
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: tokenKey, PROVIDER_DISPATCH_ENABLED: 'true' }, discover: async () => ({ resource: remote.url }), fetchOutput: outputs });
  t.after(s.close);
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: users[0], provider: 'higgsfield', authorization_server: 'https://auth.test', client_id: 'test', access_enc: sealer(tokenKey).seal('provider-test-secret'), scope: 'images' })]);
  return { s, remote, fetched };
}
const association = { role: 'reference', node: 'character_ren', slot: 'cast_state', workspace_id: 'workspace_trailer', label: 'Ren' };
const prepareArgs = (inputs, idem, extra = {}) => ({ project_id: PROJECT, provider: 'higgsfield', route: 'cast_state', tool: 'generate_image', prompt_field: 'params.prompt',
  prompt: 'Edit image 1. Same person, same sheet layout and panels. Change only: rain-soaked coat.', arguments: { params: { model: 'nano_banana_2_1' } }, inputs, association, idempotency_key: idem, ...extra });

test('MCP route: inputs imported at dispatch, results polled without approval, stored, linked, tagged and handed over', async t => {
  const { s, remote, fetched } = await wired(t);
  const plate = (await readyMedia(s.db)).media_id;
  // A host that fills medias itself and passes inputs is refused: the service owns that list.
  const clash = await s.call('prepare_provider_job', prepareArgs([{ role: 'image_references', media_id: plate }], key('clash'), { arguments: { params: { model: 'nano_banana_2_1', medias: [] } } }));
  assert.equal(clash.isError, true); assert.match(clash.content[0].text, /provider_medias_conflict/);

  const prep = jobOf(await s.call('prepare_provider_job', prepareArgs([{ role: 'image_references', media_id: plate }], key('first'))));
  assert.deepEqual(prep.spec.inputs, [{ role: 'image_references', media_id: plate }]);
  assert.deepEqual(prep.spec.arguments.params.medias, [{ role: 'image_references', value: plate }], 'the approved manifest names every input');
  assert.deepEqual(prep.spec.association, association);
  assert.equal(remote.state.calls.length, 0, 'preparing imports nothing');
  // Unapproved: nothing leaves Morpheus.
  assert.equal((await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: prep.version })).isError, true);
  assert.equal(remote.count('media_import_url'), 0);

  const a = await approve(s.db, prep);
  const sent = jobOf(await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: a.version }));
  assert.equal(sent.state, 'response_received');
  assert.equal(remote.count('media_import_url'), 1); assert.equal(remote.count('generate_image'), 1);
  const imported = remote.state.calls.find(c => c.name === 'media_import_url').arguments;
  assert.deepEqual(imported, { url: 'https://storage.test/' + PROJECT + '/' + plate + '/image.png', type: 'image' }, 'a fresh signed URL of the ready media item');
  assert.deepEqual(remote.state.calls.find(c => c.name === 'generate_image').arguments.params.medias, [{ role: 'image_references', value: 'hf-media-1' }]);
  assert.deepEqual(sent.inputs_bound.map(b => [b.media_id, b.value, b.source]), [[plate, 'hf-media-1', 'imported']]);

  // Polling while the provider works stores nothing and spends nothing.
  const running = result(await s.call('collect_provider_job', { project_id: PROJECT, job_id: prep.job_id, wait_seconds: 0 }));
  assert.equal(running._meta['mw/execution'].state, 'response_received');
  assert.ok(running.content.some(c => /still working/.test(c.text)), 'reports the provider is still running');
  assert.equal(remote.count('generate_image'), 1); assert.equal(fetched.length, 0);

  remote.state.status = 'completed';
  const collected = jobOf(await s.call('collect_provider_job', { project_id: PROJECT, job_id: prep.job_id }));
  assert.equal(collected.state, 'ingested');
  assert.deepEqual(fetched, [{ provider: 'higgsfield', url: remote.state.url }]);
  const out = collected.outputs[0];
  assert.deepEqual([out.status, out.mime_type, out.width, out.height, out.provider_job_id, out.variant], ['ready', 'image/png', 1280, 720, remote.state.jobs[0], 'clean']);
  assert.equal(out.metadata.manifest_hash, prep.manifest_hash); assert.equal(out.metadata.source_host, 'cdn.higgsfield.ai');
  // Linked with the frozen association; a tagged copy (name burned in) sits beside it on the same node.
  const links = await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_ren', tagged: true });
  assert.deepEqual(links.links.map(l => [l.variant, l.role, l.slot, l.workspace_id]).sort(), [['clean', 'reference', 'cast_state', 'workspace_trailer'], ['tagged', 'reference', 'cast_state', 'workspace_trailer']]);
  const tagged = links.links.find(l => l.variant === 'tagged');
  assert.equal(links.media.find(m => m.media_id === tagged.media_id).clean_media_id, out.media_id);
  // The person sees the clean copy only.
  assert.deepEqual((await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_ren' })).links.map(l => l.media_id), [out.media_id]);
  // Story Atom is not configured here, so the link_media handoff is held (contract fields, clean copy only).
  assert.deepEqual((await held(s.db, 'link_media')).map(p => [p.node, p.media_id, p.role, p.workspace_id, p.time_point, p.rebase]), [['character_ren', out.media_id, 'reference', 'workspace_trailer', null, false]]);
  // Collecting again changes nothing and calls no generator.
  const again = jobOf(await s.call('collect_provider_job', { project_id: PROJECT, job_id: prep.job_id }));
  assert.equal(again.outputs.length, 1); assert.equal(remote.count('generate_image'), 1); assert.equal(fetched.length, 1);

  // As an input of the next job the reference is sent as its TAGGED copy (imported), never the clean one.
  const next = jobOf(await s.call('prepare_provider_job', prepareArgs([{ role: 'image_references', media_id: out.media_id }, { role: 'image_references', media_id: plate }], key('second'))));
  assert.deepEqual(next.spec.inputs.map(i => i.media_id), [tagged.media_id, plate]);
  const b = await approve(s.db, next);
  jobOf(await s.call('execute_provider_job', { project_id: PROJECT, job_id: next.job_id, expected_version: b.version }));
  assert.equal(remote.count('media_import_url'), 3);
  assert.match(remote.state.calls.filter(c => c.name === 'media_import_url')[1].arguments.url, new RegExp(tagged.media_id + '/tagged\\.png$'));
});

test('MCP route: a generated result never reuses its provider job when a tagged copy exists; uploads without one do', async t => {
  const { s, remote } = await wired(t);
  const prep = jobOf(await s.call('prepare_provider_job', prepareArgs([], key('plain'), { association: { role: 'frame', node: 'time_point_0001', time_point: 'time_point_0001', workspace_id: 'workspace_trailer' } })));
  const a = await approve(s.db, prep);
  jobOf(await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: a.version }));
  remote.state.status = 'completed';
  const out = jobOf(await s.call('collect_provider_job', { project_id: PROJECT, job_id: prep.job_id })).outputs[0];
  // A frame is not a reference: no tagged copy; as an input its provider job id is reused, nothing is imported.
  const next = jobOf(await s.call('prepare_provider_job', prepareArgs([{ role: 'image_references', media_id: out.media_id }], key('frame-edit'), { route: 'frame_edit' })));
  assert.deepEqual(next.spec.inputs.map(i => i.media_id), [out.media_id]);
  const b = await approve(s.db, next);
  jobOf(await s.call('execute_provider_job', { project_id: PROJECT, job_id: next.job_id, expected_version: b.version }));
  assert.equal(remote.count('media_import_url'), 0);
  assert.deepEqual(remote.state.calls.filter(c => c.name === 'generate_image')[1].arguments.params.medias, [{ role: 'image_references', value: remote.state.jobs[0] }]);
});

test('MCP route: provider failure raises a flag; refused output origins and unrecognised receipts', async t => {
  const { s, remote } = await wired(t, { production: true });
  const run = async idem => {
    const prep = jobOf(await s.call('prepare_provider_job', prepareArgs([], idem)));
    const a = await approve(s.db, prep);
    return jobOf(await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: a.version }));
  };
  // The production fetcher refuses a result outside the provider's CDN before any connection; the job stays collectable.
  remote.state.status = 'completed'; remote.state.url = 'https://169.254.169.254/latest/meta-data.png';
  const refused = await run(key('origin'));
  const r1 = await s.call('collect_provider_job', { project_id: PROJECT, job_id: refused.job_id });
  assert.equal(r1.isError, true); assert.match(r1.content[0].text, /output_origin_not_allowed/);
  assert.equal(jobOf(await s.call('read_provider_job', { project_id: PROJECT, job_id: refused.job_id })).state, 'response_received');
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_media where job_id=$1', [refused.job_id])).rows[0].n, 0);

  // The provider's job failed: terminal, no media, no retry, and a flag for the bucket (01 rule 3).
  remote.state.status = 'failed';
  const failed = await run(key('failed'));
  const f = jobOf(await s.call('collect_provider_job', { project_id: PROJECT, job_id: failed.job_id }));
  assert.deepEqual([f.state, f.error_code], ['provider_failed', 'provider_job_failed']);
  const flags = await held(s.db, 'raise_flag');
  assert.deepEqual(flags.map(x => [x.project_id, x.source, x.kind, x.node]), [[PROJECT, 'system', 'provider_failure', 'character_ren']]);
  const generated = remote.count('generate_image');
  assert.equal(jobOf(await s.call('collect_provider_job', { project_id: PROJECT, job_id: failed.job_id })).state, 'provider_failed');
  assert.equal(remote.count('generate_image'), generated);
  assert.equal((await s.call('execute_provider_job', { project_id: PROJECT, job_id: failed.job_id, expected_version: f.version })).isError, undefined);
  assert.equal(remote.count('generate_image'), generated, 'a failed job is never resubmitted');

  // An unrecognised receipt is reported, not guessed.
  await s.db.query("update public.mwcp_execution_jobs set state='response_received',response=$2::jsonb,version=version+1 where job_id=$1", [refused.job_id, JSON.stringify({ content: [{ type: 'text', text: 'ok' }] })]);
  const r2 = await s.call('collect_provider_job', { project_id: PROJECT, job_id: refused.job_id });
  assert.equal(r2.isError, true); assert.match(r2.content[0].text, /provider_receipt_unrecognized/);
  // A provider tool error with no job id is terminal.
  await s.db.query("update public.mwcp_execution_jobs set response=$2::jsonb,version=version+1 where job_id=$1", [refused.job_id, JSON.stringify({ isError: true, content: [{ type: 'text', text: 'insufficient credits' }] })]);
  const terminal = jobOf(await s.call('collect_provider_job', { project_id: PROJECT, job_id: refused.job_id }));
  assert.deepEqual([terminal.state, terminal.error_code], ['provider_failed', 'provider_reported_error']);
  assert.equal((await held(s.db, 'raise_flag')).length, 2);
});

test('MCP route: link false stores the result; link_node_media links it later with its tagged copy', async t => {
  const { s, remote } = await wired(t);
  const prep = jobOf(await s.call('prepare_provider_job', prepareArgs([], key('inspect'))));
  const a = await approve(s.db, prep);
  jobOf(await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: a.version }));
  remote.state.status = 'completed';
  const stored = jobOf(await s.call('collect_provider_job', { project_id: PROJECT, job_id: prep.job_id, link: false }));
  assert.equal(stored.state, 'ingested');
  assert.equal((await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_ren' })).links.length, 0);
  const linked = result(await s.call('link_node_media', { project_id: PROJECT, idempotency_key: key('link'), media_id: stored.outputs[0].media_id, node: 'character_ren', role: 'reference', label: 'Ren' }));
  assert.equal(linked.isError, undefined);
  assert.equal((await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_ren', tagged: true })).links.length, 2);
  // A tagged copy is never delivered or previewed to the person.
  const taggedId = (await media(s.db, 'media_capability', { project_id: PROJECT, media_id: stored.outputs[0].media_id })).tagged.media_id;
  assert.equal((await s.call('get_media_delivery', { project_id: PROJECT, media_id: taggedId })).isError, true);
  assert.equal((await s.call('get_media_delivery', { project_id: PROJECT, media_id: stored.outputs[0].media_id })).isError, undefined);
});
