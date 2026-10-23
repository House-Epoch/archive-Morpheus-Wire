import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { tokenText } from './helpers/token_text.mjs';

// Boots the real entry point (service/server.mjs) as its own process, in-memory store, local dev user, and runs the
// whole served loop over HTTP: start (background ingest) → poll next → submit every job → SATISFIED.
test('server.mjs boots on the store-backed core and completes the loop over HTTP MCP', async () => {
  const { createServer } = await import('node:net');
  const lease = createServer(); await new Promise(r => lease.listen(0, '127.0.0.1', r));
  const port = lease.address().port; await new Promise(r => lease.close(r));
  const env = { ...process.env, PORT: String(port), SA_TEXT_ONLY: 'true', SA_DEV_USER: 'user_local_tester' };
  for (const k of ['SUPABASE_URL', 'SUPABASE_SECRET_KEY', 'SERVICE_TOKEN', 'MW_INTERNAL_URL']) delete env[k];
  const server = spawn(process.execPath, ['service/server.mjs'], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  let id = 0;
  try {
    await new Promise((resolve, reject) => { server.stdout.once('data', resolve); server.once('error', reject); server.once('exit', code => reject(new Error('server exited ' + code))); });
    const rpc = async (method, params) => {
      const r = await fetch(`http://127.0.0.1:${port}/mcp`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }) });
      assert.equal(r.status, 200); const b = await r.json(); assert.ok(!b.error); return b.result;
    };
    const call = async (name, args = {}) => { const r = await rpc('tools/call', { name, arguments: args }); return r.isError ? r : JSON.parse(r.content[0].text); };
    const init = await rpc('initialize', { protocolVersion: '2025-06-18', clientInfo: { name: 'mechanical-contract-test', version: '1' } });
    assert.match(init.instructions, /story_atom_start/);
    const startTool = (await rpc('tools/list', {})).tools.find(t => t.name === 'story_atom_start');
    assert.deepEqual(startTool._meta['openai/fileParams'], ['file']);
    assert.deepEqual(startTool.inputSchema.$defs.OpenAIFile.required, ['download_url', 'file_id']);
    // isolated mode: inline text only
    assert.equal((await call('story_atom_start', { source_path: '/etc/passwd' })).structuredContent.code, 'SOURCE_PATH_DISABLED');
    const text = tokenText(50);
    const start = await call('story_atom_start', { text, name: 'Loop' });
    assert.equal(start.project_id, 'project_loop');
    let job;
    for (let i = 0; i < 100; i++) { job = await call('story_atom_next', { project_id: start.project_id }); if (job.status !== 'running') break; await new Promise(r => setTimeout(r, 20)); }
    const stages = [];
    while (!job.done) { stages.push(job.stage); job = (await call('story_atom_submit', { project_id: start.project_id, job: job.job, forms: {} })).next; }
    assert.deepEqual(stages, ['extract', 'extract', 'cleanup', 'l5_pass', 'living_stage']);
    const run = await call('story_atom_run', { run: start.run });
    assert.deepEqual([run.status, run.result.time_points], ['done', 2]);
  } finally { server.kill(); }
});
