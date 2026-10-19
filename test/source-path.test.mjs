import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:net';
import { startSourceRun } from '../service/file-start.mjs';

// Unit: startSourceRun — URL branch (host attachment-path-to-URL transformation)
test('startSourceRun fetches a URL attachment through the guarded downloader', async () => {
  const seen = [];
  const started = [];
  await startSourceRun({ source_path: 'https://files.example.com/uploads/screenplay.txt', agent: 'unit' }, {
    getDocument: async file => { seen.push(file); return { text: 'alpha bravo charlie', file_name: 'screenplay.txt', format: 'text' }; },
    start: async (opts, { loadSource }) => { started.push({ ...opts, ...(await loadSource()) }); return { ok: true }; },
  });
  assert.deepEqual(seen, [{ download_url: 'https://files.example.com/uploads/screenplay.txt', file_id: 'source_path', file_name: 'screenplay.txt' }]);
  assert.equal(started[0].text, 'alpha bravo charlie');
  assert.equal(started[0].name, 'screenplay');
});

// Unit: startSourceRun — local path branch, and isolation
test('startSourceRun reads a local script unless the deployment is text-only', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'storyatom-srcpath-'));
  const p = join(dir, 'scene.txt');
  writeFileSync(p, 'INT. ROOM - DAY\nMilo enters.');
  const started = [];
  const opts = { start: async (o, { loadSource }) => { started.push({ ...o, ...(await loadSource()) }); return { ok: true }; } };
  await startSourceRun({ source_path: p, agent: 'unit' }, opts);
  assert.match(started[0].text, /Milo enters/);
  assert.equal(started[0].name, 'scene');
  await assert.rejects(() => startSourceRun({ source_path: p }, { ...opts, textOnly: true }), /SOURCE_PATH_DISABLED/);
  await assert.rejects(() => startSourceRun({ source_path: join(dir, 'missing.txt') }, opts), /NO_SUCH_SOURCE/);
  rmSync(dir, { recursive: true, force: true });
});

// Server-level: the published MCP interface accepts source_path end to end
test('HTTP MCP starts a run from a local source_path, refuses paths when text-only, routes URLs', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'storyatom-srcpath-srv-'));
  const p = join(dir, 'script.txt');
  writeFileSync(p, Array.from({ length: 60 }, (_, i) => `w${i}`).join(' '));
  const lease = createServer(); await new Promise(r => lease.listen(0, '127.0.0.1', r));
  const port = lease.address().port; await new Promise(r => lease.close(r));
  const spawnSrv = textOnly => spawn(process.execPath, ['service/server.mjs'], { env: { ...process.env, PORT: String(port), SA_DATA_DIR: dir, SA_RUNS_DIR: join(dir, 'runs'), ...(textOnly ? { SA_TEXT_ONLY: 'true' } : {}) }, stdio: ['ignore', 'pipe', 'pipe'] });
  let sid, id = 0;
  const mk = server => async (method, params) => {
    const r = await fetch(`http://127.0.0.1:${port}/mcp`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(sid ? { 'Mcp-Session-Id': sid } : {}) }, body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }) });
    sid = r.headers.get('mcp-session-id') || sid;
    assert.equal(r.status, 200); const b = await r.json(); assert.ok(!b.error); return b.result;
  };
  try {
    let server = spawnSrv(false);
    await new Promise((res, rej) => { server.stdout.once('data', res); server.once('exit', c => rej(new Error('exit ' + c))); });
    let rpc = mk(server);
    const call = async (name, args = {}) => { const r = await rpc('tools/call', { name, arguments: args }); return r.isError ? r : JSON.parse(r.content[0].text); };
    // schema advertises source_path alongside file and text
    const tools = (await rpc('tools/list', {})).tools;
    const startSchema = tools.find(t => t.name === 'story_atom_start').inputSchema;
    assert.ok(startSchema.properties.source_path, 'source_path is part of the published contract');
    assert.deepEqual(startSchema.anyOf.map(x => x.required[0]).sort(), ['file', 'source_path', 'text']);
    // local path starts a run and returns the first Stage A job
    let job = await call('story_atom_start', { source_path: p, name: 'srcpath-test' });
    const run = job.run;
    assert.equal(job.source_status, 'preparing');
    for (let attempt = 0; job.source_status === 'preparing' && attempt < 100; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 5));
      job = await call('story_atom_next', { run });
    }
    assert.equal(job.job, 'A_point');
    const st = (await call('story_atom_runs')).find(r => r.run === job.run);
    assert.equal(st.jobs, 4); // 3 tps (60 words) + 1 B_window
    server.kill(); await new Promise(r => server.once('exit', r)); sid = undefined;

    // text-only deployment: local path refused with the structured message
    server = spawnSrv(true);
    await new Promise((res, rej) => { server.stdout.once('data', res); server.once('exit', c => rej(new Error('exit ' + c))); });
    rpc = mk(server);
    const refused = await rpc('tools/call', { name: 'story_atom_start', arguments: { source_path: p } });
    assert.equal(refused.isError, true);
    assert.match(refused.content[0].text, /Filesystem paths are not available/);
    // structured error observability: stable code, pipeline stage, correlation id, server-side log
    assert.deepEqual(refused.structuredContent.code, 'SOURCE_PATH_DISABLED');
    assert.equal(refused.structuredContent.stage, 'source-selection');
    assert.ok(refused.structuredContent.cid);
    const logLines = readFileSync(join(dir, 'errors.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l));
    const entry = logLines.at(-1);
    assert.equal(entry.code, 'SOURCE_PATH_DISABLED');
    assert.equal(entry.stage, 'source-selection');
    assert.equal(entry.tool, 'story_atom_start');
    assert.equal(entry.cid, refused.structuredContent.cid);
    assert.equal(JSON.stringify(entry).includes(String(p)), false, 'log must never record source contents or paths');
    // URL source_path is attempted even in text-only mode (host attachment transformation)
    let urlTry = await call('story_atom_start', { source_path: 'https://127.0.0.1/nope.txt' });
    assert.equal(urlTry.source_status, 'preparing');
    for (let attempt = 0; urlTry.source_status === 'preparing' && attempt < 100; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 5));
      urlTry = await call('story_atom_next', { run: urlTry.run });
    }
    assert.equal(urlTry.source_status, 'failed');
    assert.equal(urlTry.source_error.code, 'FILE_URL_NOT_ALLOWED');
    server.kill(); await new Promise(r => server.once('exit', r));
  } finally { rmSync(dir, { recursive: true, force: true }); }
});
