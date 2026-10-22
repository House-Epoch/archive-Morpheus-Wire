// LOCAL MODE: project-folder store (journal + snapshot), HTTP bound to loopback, stdio transport, one writer.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createLocalStore } from '../../service/sa/store/local.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'sa-local-'));
const SCRIPT = 'INT. LAST LIGHT BAR - NIGHT\n\nEVAN MERCER (32) wipes the counter. The jukebox hums.\n\nEVAN\nWe close at two.\n\nJULIE steps in from the rain, holding a red umbrella.\n\nJULIE\nThen I have an hour.';

test('local store persists every write across restarts and compacts the journal', async () => {
  const dir = tmp();
  let s = await createLocalStore({ dir });
  await s.insert('sa_users', { id: 'user_local', email: null, display_name: 'local', auth_subject: null });
  await s.insert('sa_projects', { id: 'project_one', owner_id: 'user_local', name: 'One' });
  await s.update('sa_projects', { id: 'project_one' }, { name: 'Renamed' });
  await s.insert('sa_projects', { id: 'project_two', owner_id: 'user_local', name: 'Two' });
  await s.remove('sa_projects', { id: 'project_two' });
  assert.equal(fs.readFileSync(path.join(dir, 'journal.jsonl'), 'utf8').trim().split('\n').length, 5);
  await s.close();
  assert.equal(fs.readFileSync(path.join(dir, 'journal.jsonl'), 'utf8'), '');
  s = await createLocalStore({ dir });
  assert.equal((await s.get('sa_projects', { id: 'project_one' })).name, 'Renamed');
  assert.equal(await s.get('sa_projects', { id: 'project_two' }), null);
  await assert.rejects(s.insert('sa_projects', { id: 'project_one', owner_id: 'user_local', name: 'x' }), /CONFLICT/);
  await s.close();
});

test('a torn last journal line from a crash is skipped; acknowledged writes survive', async () => {
  const dir = tmp();
  const s = await createLocalStore({ dir });
  await s.insert('sa_users', { id: 'user_local', email: null, display_name: 'local', auth_subject: null });
  fs.appendFileSync(path.join(dir, 'journal.jsonl'), '{"op":"put","table":"sa_users","row":{"id":"user_tor');   // crash mid-write
  fs.unlinkSync(path.join(dir, 'lock'));   // simulate the dead process
  const again = await createLocalStore({ dir });
  assert.ok(await again.get('sa_users', { id: 'user_local' }));
  assert.equal(again.replayed, 1);
  await again.close();
});

test('a second writer on the same folder is refused while the first is alive', async () => {
  const dir = tmp();
  const child = spawn(process.execPath, ['-e', `import('${pathUrl('service/sa/store/local.mjs')}').then(m=>m.createLocalStore({dir:${JSON.stringify(dir)}})).then(()=>{console.log('ready');setInterval(()=>{},1000)})`]);
  await new Promise(r => child.stdout.once('data', r));
  await assert.rejects(createLocalStore({ dir }), /STORE_LOCKED/);
  child.kill();
});

function pathUrl(rel) { return new URL('file:///' + path.join(ROOT, rel).replace(/\\/g, '/')).href; }

async function startServer(projectDir) {
  const child = spawn(process.execPath, [path.join(ROOT, 'service/server.mjs')], { env: { ...process.env, SA_MODE: 'local', SA_PROJECT_DIR: projectDir, PORT: '0', SUPABASE_URL: '', SUPABASE_SECRET_KEY: '', SERVICE_TOKEN: '' } });
  const line = await new Promise((resolve, reject) => {
    let buf = '';
    child.stdout.on('data', d => { buf += d; const m = buf.match(/\{.*"listening".*\}/); if (m) resolve(JSON.parse(m[0])); });
    child.on('exit', c => reject(new Error('server exited ' + c)));
  });
  return { child, ...line };
}
const rpc = async (mcp, method, params = {}) => (await (await fetch(mcp, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) })).json());
const stop = child => new Promise(r => { child.once('exit', r); child.kill('SIGINT'); });

test('local HTTP: loopback only, local user, project data lands in the project folder and survives restart', async () => {
  const project = tmp();
  let srv = await startServer(project);
  assert.match(srv.url, /^http:\/\/127\.0\.0\.1:\d+$/);
  assert.equal(srv.store, 'local');
  assert.equal(srv.dir, path.join(project, '.morpheus', 'storyatom'));
  const tools = (await rpc(srv.mcp, 'tools/list')).result.tools.map(t => t.name);
  assert.ok(tools.includes('story_atom_start') && tools.includes('story_atom_submit'));
  const started = (await rpc(srv.mcp, 'tools/call', { name: 'story_atom_start', arguments: { text: SCRIPT, name: 'Local Bar' } })).result.structuredContent;
  assert.match(started.project_id, /^project_/);
  let next;
  for (let i = 0; i < 50; i++) {
    next = (await rpc(srv.mcp, 'tools/call', { name: 'story_atom_next', arguments: { project_id: started.project_id } })).result.structuredContent;
    if (next.stage === 'extract') break;
    await new Promise(r => setTimeout(r, 100));
  }
  assert.equal(next.stage, 'extract');
  assert.ok(next.forms.characters && next.source.includes('EVAN MERCER'));
  await stop(srv.child);
  srv = await startServer(project);
  const listed = (await rpc(srv.mcp, 'tools/call', { name: 'story_atom_projects', arguments: { action: 'list' } })).result.structuredContent;
  assert.ok(JSON.stringify(listed).includes(started.project_id), 'project survives a restart');
  await stop(srv.child);
});

test('local stdio: JSON-RPC over stdin/stdout, and forwards to the running server instead of a second writer', async () => {
  const project = tmp();
  const ask = (child, msgs) => new Promise(resolve => {
    const got = []; let buf = '';
    child.stdout.on('data', d => { buf += d; let i; while ((i = buf.indexOf('\n')) >= 0) { got.push(JSON.parse(buf.slice(0, i))); buf = buf.slice(i + 1); if (got.length === msgs.length) resolve(got); } });
    for (const m of msgs) child.stdin.write(JSON.stringify(m) + '\n');
  });
  const env = { ...process.env, SA_MODE: 'local', SA_PROJECT_DIR: project, SUPABASE_URL: '', SUPABASE_SECRET_KEY: '', SERVICE_TOKEN: '' };
  let io = spawn(process.execPath, [path.join(ROOT, 'service/stdio.mjs')], { env });
  let [init, list, start] = await ask(io, [{ jsonrpc: '2.0', id: 1, method: 'initialize', params: { clientInfo: { name: 'test' } } }, { jsonrpc: '2.0', id: 2, method: 'tools/list' },
    { jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name: 'story_atom_start', arguments: { text: SCRIPT, name: 'Stdio Bar' } } }]);
  assert.equal(init.result.serverInfo.name, 'story-atom');
  assert.ok(list.result.tools.length >= 15);
  const pid = start.result.structuredContent.project_id;
  io.stdin.end(); await new Promise(r => io.once('exit', r));
  // app holds the store; stdio must forward
  const srv = await startServer(project);
  io = spawn(process.execPath, [path.join(ROOT, 'service/stdio.mjs')], { env });
  const [projects] = await ask(io, [{ jsonrpc: '2.0', id: 9, method: 'tools/call', params: { name: 'story_atom_projects', arguments: { action: 'list' } } }]);
  assert.ok(JSON.stringify(projects.result).includes(pid));
  io.stdin.end(); await new Promise(r => io.once('exit', r));
  await stop(srv.child);
});
