import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

test('HTTP MCP rejects invalid work, resumes a job, and completes both stages', async () => {
  const data = mkdtempSync(join(tmpdir(), 'storyatom-loop-'));
  // Use an OS-assigned port from a temporary listener to avoid a fixed test port.
  const { createServer } = await import('node:net');
  const lease = createServer(); await new Promise(r => lease.listen(0, '127.0.0.1', r));
  const port = lease.address().port; await new Promise(r => lease.close(r));
  const server = spawn(process.execPath, ['service/server.mjs'], { env: { ...process.env, PORT: String(port), SA_TEXT_ONLY: 'true', SA_DATA_DIR: data, SA_RUNS_DIR: join(data, 'runs') }, stdio: ['ignore', 'pipe', 'pipe'] });
  let sid, id = 0;
  try {
    await new Promise((resolve, reject) => { server.stdout.once('data', resolve); server.once('error', reject); server.once('exit', code => reject(new Error('server exited ' + code))); });
    const rpc = async (method, params) => {
      const r = await fetch(`http://127.0.0.1:${port}/mcp`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(sid ? { 'Mcp-Session-Id': sid } : {}) }, body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }) });
      sid = r.headers.get('mcp-session-id') || sid;
      assert.equal(r.status, 200); const b = await r.json(); assert.ok(!b.error); return b.result;
    };
    const call = async (name, args = {}) => { const r = await rpc('tools/call', { name, arguments: args }); return r.isError ? r : JSON.parse(r.content[0].text); };
    const init = await rpc('initialize', { protocolVersion: '2025-06-18', clientInfo: { name: 'mechanical-contract-test', version: '1' } });
    assert.match(init.instructions, /A_point/);
    const registered = await rpc('tools/list', {});
    assert.equal(registered.tools.length, 11);
    const startTool = registered.tools.find(t => t.name === 'story_atom_start');
    assert.deepEqual(startTool._meta['openai/fileParams'], ['file']);
    assert.deepEqual(startTool.inputSchema.$defs.OpenAIFile.required, ['download_url', 'file_id']);
    assert.equal((await call('story_atom_start', { source_path: '/etc/passwd' })).isError, true);
    let job = await call('story_atom_start', { text: Array.from({ length: 51 }, (_, i) => `word${i}`).join(' '), name: 'mechanical-contract-only' });
    const run = job.run;
    assert.equal(job.source_status, 'preparing');
    for (let attempt = 0; job.source_status === 'preparing' && attempt < 100; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 5));
      job = await call('story_atom_next', { run });
    }
    assert.equal(job.job, 'A_point'); assert.equal(job.jobs_total, 4);
    const rejected = await call('story_atom_submit', { run, answer: { nodes: [], edges: [] } });
    assert.ok(rejected.rejected);
    const resumed = await call('story_atom_next', { run });
    assert.equal(resumed.job_index, job.job_index);
    let a = 0, b = 0;
    while (!job.done) {
      let answer;
      if (job.job === 'A_point') { a++; const tp = job.time_points.split('..')[0]; answer = { nodes: [{ id: 'location_test_room', type: 'location', label: 'Test room', at: [tp] }], edges: [] }; }
      else { assert.equal(job.job, 'B_window'); b++; answer = { merges: [], inside: [], splits: [], speakers: [] }; }
      job = await call('story_atom_submit', { run, answer });
    }
    assert.equal(a, 3); assert.equal(b, 1);
    const status = (await call('story_atom_runs')).find(r => r.run === run);
    assert.equal(status.done, true); assert.equal(status.job, status.jobs);
    assert.equal(job.summary.jobs, 4);
  } finally { server.kill(); await new Promise(r => server.once('exit', r)); rmSync(data, { recursive: true, force: true }); }
});
