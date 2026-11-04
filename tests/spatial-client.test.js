import test from 'node:test';
import assert from 'node:assert/strict';
import { spatialClient } from '../src/core/execution/spatial-client.js';

const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const env = { SPATIAL_URL: 'https://spatial.test/' };
const fast = { sleep: async () => {} };

test('with no address the client does not exist, so nothing changes for anyone', () => {
  assert.equal(spatialClient({}), null);
});

test('a job is created from a stored bundle and comes back with its id', async () => {
  let sent;
  const client = spatialClient(env, async (url, init) => {
    sent = { url, body: JSON.parse(init.body), headers: init.headers };
    return json({ ok: true, jobId: 'job_1' });
  }, () => {}, fast);
  const job = await client.create({ version: 1 });
  assert.equal(job, 'job_1');
  assert.equal(sent.url, 'https://spatial.test/api/jobs');
  assert.equal(sent.body.action, 'create');
  assert.deepEqual(sent.body.bundle, { version: 1 });
  assert.equal(sent.headers.authorization, undefined);
});

test('the token is sent when set, and never logged', async () => {
  const lines = [];
  let auth;
  const client = spatialClient({ ...env, SPATIAL_TOKEN: 'secret-value' }, async (_u, init) => {
    auth = init.headers.authorization;
    return new Response('down', { status: 502 });
  }, (l) => lines.push(JSON.stringify(l)), fast);
  await assert.rejects(client.create());
  assert.equal(auth, 'Bearer secret-value');
  assert.ok(lines.length > 0);
  assert.ok(!lines.join('').includes('secret-value'));
});

test('a tool call returns its text and pictures', async () => {
  const client = spatialClient(env, async () => json({
    ok: true,
    results: [{ content: [{ type: 'image', data: 'QUJD', mimeType: 'image/png' }, { type: 'text', text: 'one' }, { type: 'text', text: 'two' }] }],
  }), () => {}, fast);
  const r = await client.tool('job_1', 'spatial_apply', { jsx: '<Scope />' });
  assert.equal(r.text, 'one\ntwo');
  assert.equal(r.images[0].toString(), 'ABC');
  assert.equal(r.error, undefined);
});

test('what the service refuses comes back as feedback, with no retry, so the writer can fix it', async () => {
  let calls = 0;
  const client = spatialClient(env, async () => {
    calls++;
    return json({ ok: false, error: 'bad jsx' }, 400);
  }, () => {}, fast);
  const r = await client.tool('job_1', 'spatial_apply', {});
  assert.equal(r.error, 'bad jsx');
  assert.equal(calls, 1);
});

test('a passing failure is retried', async () => {
  let calls = 0;
  const client = spatialClient(env, async () => {
    calls++;
    if (calls === 1) throw new Error('socket hang up');
    if (calls === 2) return new Response('busy', { status: 503 });
    return json({ ok: true, results: [{ content: [{ type: 'text', text: 'ok' }] }] });
  }, () => {}, fast);
  assert.equal((await client.tool('job_1', 'spatial_status', {})).text, 'ok');
  assert.equal(calls, 3);
});

test('when retries run out it fails plainly, for the caller to flag', async () => {
  const client = spatialClient(env, async () => new Response('down', { status: 500 }), () => {}, fast);
  await assert.rejects(client.tool('job_1', 'spatial_status', {}), (e) => e.code === 'spatial_unavailable');
});

test('renders are capped; other calls are not held back', async () => {
  let inFlight = 0, peak = 0;
  const release = [];
  const client = spatialClient({ ...env, SPATIAL_RENDER_CAP: '2' }, async (_u, init) => {
    const tool = JSON.parse(init.body).operations[0].tool;
    if (tool === 'spatial_scene_snapshots') {
      peak = Math.max(peak, ++inFlight);
      await new Promise((r) => release.push(r));
      inFlight--;
    }
    return json({ ok: true, results: [{ content: [{ type: 'text', text: tool }] }] });
  }, () => {}, fast);
  const renders = Array.from({ length: 5 }, () => client.tool('job_1', 'spatial_scene_snapshots', { scene: 's' }));
  assert.equal((await client.tool('job_1', 'spatial_apply', {})).text, 'spatial_apply');
  for (let done = 0; done < 5; done++) {
    while (release.length === 0) await new Promise((r) => setTimeout(r, 1));
    release.shift()();
    await new Promise((r) => setTimeout(r, 1));
  }
  await Promise.all(renders);
  assert.equal(peak, 2);
});

test('rendered files are listed and fetched by path, with the path kept safe', async () => {
  const urls = [];
  const client = spatialClient(env, async (url) => {
    urls.push(url);
    if (url.endsWith('/files?prefix=storyboard_s%2F')) return json({ ok: true, files: [{ path: 'storyboard_s/panel_01.jpg', size: 3 }] });
    return new Response(Buffer.from('JPG'), { status: 200, headers: { 'content-type': 'image/jpeg' } });
  }, () => {}, fast);
  const files = await client.files('job_1', 'storyboard_s/');
  assert.equal(files[0].size, 3);
  const file = await client.file('job_1', 'storyboard_s/panel 01.jpg');
  assert.equal(file.bytes.toString(), 'JPG');
  assert.equal(file.mimeType, 'image/jpeg');
  assert.equal(urls[1], 'https://spatial.test/api/jobs/job_1/files/storyboard_s/panel%2001.jpg');
});

test('the world comes back out as a bundle to store', async () => {
  const client = spatialClient(env, async () => json({ ok: true, jobId: 'job_1', bundle: { version: 1, scopes: {} } }), () => {}, fast);
  assert.deepEqual(await client.bundle('job_1'), { version: 1, scopes: {} });
});

test('a crashed render browser is the server straining: retried, not handed to the writer', async () => {
  let calls = 0;
  const client = spatialClient(env, async () => {
    calls++;
    if (calls < 3) return json({ ok: false, error: 'The headless browser exited (code unknown) before rendering' }, 400);
    return json({ ok: true, results: [{ content: [{ type: 'text', text: 'rendered' }] }] });
  }, () => {}, fast);
  assert.equal((await client.tool('job_1', 'spatial_scene_snapshots', {})).text, 'rendered');
  assert.equal(calls, 3);
});

test('a render that keeps crashing fails plainly, with its one-time token hidden', async () => {
  const client = spatialClient(env, async () => json({ ok: false, error: 'The headless browser exited (http://x/?job=j&token=abc123&w=1)' }, 400), () => {}, fast);
  await assert.rejects(client.tool('job_1', 'spatial_scene_snapshots', {}), (e) => e.code === 'spatial_unavailable' && !e.message.includes('abc123'));
});

test('a refusal also has any token hidden', async () => {
  const client = spatialClient(env, async () => json({ ok: false, error: 'bad scene (http://x/?token=abc123)' }, 400), () => {}, fast);
  assert.ok(!(await client.tool('job_1', 'spatial_scene', {})).error.includes('abc123'));
});
