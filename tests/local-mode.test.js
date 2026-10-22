// LOCAL MODE: real migration SQL in a persistent PGlite in the project folder, media as files on disk, loopback HTTP and stdio.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, existsSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawn } from 'node:child_process';
import { openLocal, LOCAL_USER } from '../src/core/local.js';

const ROOT = new URL('..', import.meta.url);
const env = project => ({ ...process.env, MW_MODE: 'local', MW_PROJECT_DIR: project, PORT: '0', SUPABASE_URL: '', SUPABASE_SECRET_KEY: '', SERVICE_TOKEN: '', SA_INTERNAL_URL: '', NODE_ENV: 'production' });

function start(project) {
  const child = spawn(process.execPath, ['src/server.js'], { cwd: ROOT, env: env(project) });
  return new Promise((resolve, reject) => {
    let buf = '';
    child.stdout.on('data', d => { buf += d; const m = buf.match(/\{"event":"listening".*\}/); if (m) resolve({ child, ...JSON.parse(m[0]) }); });
    child.on('exit', c => reject(new Error('server exited ' + c + ' ' + buf)));
  });
}
const stop = c => new Promise(r => { c.once('exit', r); c.kill(); });
const mcp = async (url, method, params = {}) => {
  const r = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) });
  return { status: r.status, body: await r.json() };
};

test('local database: migrations apply once, persist, and the real media gateway works against files on disk', async () => {
  const dir = join(mkdtempSync(join(tmpdir(), 'mw-local-')), '.morpheus', 'morpheus');
  let l = await openLocal(dir, () => 'http://127.0.0.1:1');
  assert.ok(l.applied.length >= 17 || l.from_template, 'first open: migrated, or copied from the migrated template');
  assert.ok((await l.db.query('select count(*)::int n from public.local_migrations')).rows[0].n >= 17, 'every migration is recorded');
  const m = await l.repo.media(LOCAL_USER, 'reserve_media_upload', { project_id: 'project_local_test', filename: 'frame.png', mime_type: 'image/png', size: 4, idempotency_key: 'reserve-local-1' });
  await l.repo.store(m.object_path, Buffer.from([1, 2, 3, 4]), 'image/png');
  assert.ok(existsSync(join(dir, 'media', ...m.object_path.split('/'))), 'bytes are a real file in the project folder');
  const fin = await l.repo.media(LOCAL_USER, 'finalize_media_upload', { project_id: 'project_local_test', media_id: m.media_id, idempotency_key: 'reserve-local-1-f' });
  assert.equal(fin.status ?? fin.media?.status ?? 'ready', 'ready');
  await l.close();
  l = await openLocal(dir, () => 'http://127.0.0.1:1');
  assert.equal(l.applied.length, 0, 'no migration runs twice');
  const listed = await l.repo.media(LOCAL_USER, 'list_media', { project_id: 'project_local_test' });
  assert.ok(JSON.stringify(listed).includes(m.media_id), 'media survives reopening');
  await l.close();
});

test('local HTTP: loopback only, local identity without a token, endpoint recorded, survives restart', async () => {
  const project = mkdtempSync(join(tmpdir(), 'mw-proj-'));
  let s = await start(project);
  assert.match(s.url, /^http:\/\/127\.0\.0\.1:\d+$/);
  assert.equal(s.store, 'local');
  assert.equal(JSON.parse(readFileSync(join(project, '.morpheus', 'morpheus', 'endpoint.json'), 'utf8')).url, s.url);
  const init = await mcp(s.mcp, 'initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'local-test-client', version: '1' } });
  assert.equal(init.status, 200);
  const tools = (await mcp(s.mcp, 'tools/list')).body.result.tools.map(t => t.name);
  assert.ok(tools.includes('list_media') && tools.includes('get_profile'));
  const profile = (await mcp(s.mcp, 'tools/call', { name: 'get_profile', arguments: {} })).body.result;
  assert.ok(JSON.stringify(profile).includes(LOCAL_USER), 'acts as the local user');
  await stop(s.child);
  s = await start(project);
  assert.equal((await mcp(s.mcp, 'tools/list')).status, 200, 'reopens the same project database');
  await stop(s.child);
});

test('local stdio: MCP over stdin/stdout, and forwards to the running server instead of opening a second database', async () => {
  const project = mkdtempSync(join(tmpdir(), 'mw-proj-'));
  const talk = (child, msgs) => new Promise(resolve => {
    const got = []; let buf = '';
    child.stdout.on('data', d => { buf += d; let i; while ((i = buf.indexOf('\n')) >= 0) { const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (line) got.push(JSON.parse(line)); if (got.length === msgs.filter(m => m.id !== undefined).length) resolve(got); } });
    for (const m of msgs) child.stdin.write(JSON.stringify(m) + '\n');
  });
  const msgs = [{ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'codex', version: '1' } } },
    { jsonrpc: '2.0', method: 'notifications/initialized' }, { jsonrpc: '2.0', id: 2, method: 'tools/list' }];
  let io = spawn(process.execPath, ['src/stdio.js'], { cwd: ROOT, env: env(project) });
  let [init, list] = await talk(io, msgs);
  assert.equal(init.result.serverInfo.name, 'morpheus-cloud-mcp');
  assert.ok(list.result.tools.some(t => t.name === 'list_media'));
  io.stdin.end(); await new Promise(r => io.once('exit', r));
  const s = await start(project);
  io = spawn(process.execPath, ['src/stdio.js'], { cwd: ROOT, env: env(project) });
  const forwarded = new Promise(r => io.stderr.on('data', d => { if (String(d).includes('forwarding')) r(true); }));
  [init, list] = await talk(io, msgs);
  assert.ok(await forwarded);
  assert.ok(list.result.tools.some(t => t.name === 'list_media'));
  io.stdin.end(); await new Promise(r => io.once('exit', r));
  await stop(s.child);
});
