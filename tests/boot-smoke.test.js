import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { fileURLToPath } from 'node:url';

// No other test loads src/server.js, so a missing import there (commit 6fdeb2d: logLine) shipped and crashed on boot.
// This test boots the real entry point in a child process and waits for its "listening" log line.
const server = fileURLToPath(new URL('../src/server.js', import.meta.url));
const root = fileURLToPath(new URL('..', import.meta.url));

const freePort = () => new Promise((resolve, reject) => {
  const s = createServer();
  s.once('error', reject);
  s.listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => resolve(port)); });
});

test('src/server.js boots and logs listening', async t => {
  const port = await freePort();
  // Inherit the OS basics (a bare env stalls node on Windows) but drop anything that could point at a real service.
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/(SUPABASE|DATABASE|POSTGRES|RAILWAY|TOKEN|SECRET|KEY|PASSWORD|REPLICATE|HIGGSFIELD|STORY_ATOM|QUEUE)/i.test(k)));
  Object.assign(env, { PORT: String(port), NODE_ENV: 'test' });
  const child = spawn(process.execPath, [server], { cwd: root, env, stdio: ['ignore', 'pipe', 'pipe'] });
  t.after(() => { if (child.exitCode === null) child.kill(); });
  let out = '', err = '';
  child.stderr.on('data', d => { err += d; });
  const listening = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`no "listening" line within 15s\nstdout: ${out}\nstderr: ${err}`)), 15000);
    child.on('exit', (code, sig) => { clearTimeout(timer); reject(new Error(`server exited early (code ${code}, signal ${sig})\nstdout: ${out}\nstderr: ${err}`)); });
    child.stdout.on('data', d => {
      out += d;
      if (/"event":\s*"listening"/.test(out)) { clearTimeout(timer); resolve(); }
    });
  });
  await listening;
  const res = await fetch(`http://127.0.0.1:${port}/healthz`);
  assert.equal(res.status, 200);
});
