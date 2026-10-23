import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { bridgeInputs } from '../src/core/execution/provider-io.js';

// bridgeInputs with a fake session, a fake repo and a loopback PUT server: no network, no provider, no spend.
const MEDIA = 'mw-media-1';
const BYTES = Buffer.from('fake-png-bytes-0123456789');
const schema = (required, props) => ({ type: 'object', required, properties: props });
const tools = [
  { name: 'media_import_url', inputSchema: schema(['url'], { url: { type: 'string' }, type: { type: 'string' } }) },
  { name: 'media_upload', inputSchema: schema(['filename'], { filename: { type: 'string' }, content_type: { type: 'string' } }) },
  { name: 'media_confirm', inputSchema: schema(['media_id'], { type: { type: 'string' }, media_id: { type: 'string' } }) },
];
const json = v => ({ content: [{ type: 'text', text: JSON.stringify(v) }] });
const job = { job_id: 'job-1', project_id: 'p1', spec: { provider: 'higgsfield', inputs: [{ role: 'image_references', media_id: MEDIA }] } };

function setup({ preview, uploadResponse, confirmError = false, putStatus = 200 }) {
  const calls = [], puts = [];
  const asset = { status: 'ready', mime_type: 'image/png', object_path: 'p1/' + MEDIA + '/tagged.png', provider: null };
  const session = { call: async (name, args) => {
    calls.push({ name, args });
    if (name === 'media_upload') return uploadResponse();
    if (name === 'media_confirm') return confirmError ? { isError: true, content: [] } : json({ ok: true });
    if (name === 'media_import_url') return json({ media_id: 'hf-imported' });
    throw Error('unexpected ' + name);
  } };
  const ctx = { owner: 'u', repo: { media: async () => asset, preview: async () => preview, download: async () => BYTES }, fetch: undefined };
  const executed = [];
  const execute = async (_c, action, p) => { executed.push(p); return { inputs_bound: p.bindings }; };
  return { calls, puts, ctx, session, execute, executed };
}

async function putServer(t, status = 200) {
  const got = [];
  const srv = http.createServer((req, res) => {
    const chunks = []; req.on('data', c => chunks.push(c));
    req.on('end', () => { got.push({ method: req.method, type: req.headers['content-type'], body: Buffer.concat(chunks) }); res.writeHead(status); res.end(); });
  });
  srv.listen(0, '127.0.0.1'); await new Promise(r => srv.on('listening', r)); t.after(() => new Promise(r => srv.close(r)));
  return { got, port: srv.address().port };
}

test('loopback preview: bytes go through media_upload, PUT and media_confirm, bound as imported (stored binding source)', async t => {
  const { got, port } = await putServer(t);
  const s = setup({ preview: 'http://127.0.0.1:7711/local-media/p1/x/tagged.png', uploadResponse: () => json({ uploads: [{ upload_url: 'https://upload.test/slot', media_id: 'hf-up-1' }] }) });
  // The presigned URL must be https; the fake fetch redirects it to the loopback server.
  s.ctx.fetch = (url, init) => { assert.equal(url, 'https://upload.test/slot'); return fetch('http://127.0.0.1:' + port + '/put', init); };
  const bindings = await bridgeInputs(s.ctx, s.session, tools, job, s.execute);
  assert.deepEqual(s.calls.map(c => c.name), ['media_upload', 'media_confirm']);
  assert.deepEqual(s.calls[0].args, { filename: 'tagged.png', content_type: 'image/png' });
  assert.deepEqual(s.calls[1].args, { type: 'image', media_id: 'hf-up-1' });
  assert.equal(got.length, 1); assert.equal(got[0].method, 'PUT'); assert.equal(got[0].type, 'image/png'); assert.deepEqual(got[0].body, BYTES);
  assert.deepEqual(bindings.map(b => [b.media_id, b.value, b.source]), [[MEDIA, 'hf-up-1', 'imported']]);
});

test('https preview: media_import_url path unchanged', async () => {
  const s = setup({ preview: 'https://storage.test/p1/x/image.png', uploadResponse: () => { throw Error('no upload'); } });
  const bindings = await bridgeInputs(s.ctx, s.session, tools, job, s.execute);
  assert.deepEqual(s.calls, [{ name: 'media_import_url', args: { url: 'https://storage.test/p1/x/image.png', type: 'image' } }]);
  assert.deepEqual(bindings.map(b => [b.value, b.source]), [['hf-imported', 'imported']]);
});

test('upload response without a URL fails provider_import_failed with a reason', async () => {
  const s = setup({ preview: 'http://127.0.0.1:7711/local-media/a.png', uploadResponse: () => json({ media_id: 'hf-x' }) });
  await assert.rejects(bridgeInputs(s.ctx, s.session, tools, job, s.execute), e => e.message === 'provider_import_failed' && e.details.reason === 'upload_no_url');
  assert.equal(s.calls.filter(c => c.name === 'media_confirm').length, 0);
});

test('PUT failure and confirm error carry reasons; missing upload tools are provider_tool_not_found', async t => {
  const bad = await putServer(t, 403);
  const s = setup({ preview: 'http://127.0.0.1:7711/a.png', uploadResponse: () => json({ upload_url: 'https://u.test/s', media_id: 'm1' }) });
  s.ctx.fetch = (url, init) => fetch('http://127.0.0.1:' + bad.port + '/', init);
  await assert.rejects(bridgeInputs(s.ctx, s.session, tools, job, s.execute), e => e.details.reason === 'upload_put_403');
  const ok = await putServer(t);
  const c = setup({ preview: 'http://127.0.0.1:7711/a.png', uploadResponse: () => json({ files: [{ upload_url: 'https://u.test/s', media_id: 'm1' }] }), confirmError: true });
  c.ctx.fetch = (url, init) => fetch('http://127.0.0.1:' + ok.port + '/', init);
  await assert.rejects(bridgeInputs(c.ctx, c.session, tools, job, c.execute), e => e.details.reason === 'confirm_error');
  const n = setup({ preview: 'http://127.0.0.1:7711/a.png', uploadResponse: () => json({}) });
  await assert.rejects(bridgeInputs(n.ctx, n.session, tools.filter(x => x.name === 'media_import_url'), job, n.execute), e => e.message === 'provider_tool_not_found');
});
