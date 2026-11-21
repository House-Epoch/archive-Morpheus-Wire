import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createServer } from 'node:http';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// web-home server.mjs: every response, the page document included, keeps the strict script-src 'self' policy
// with no 'unsafe-eval'. The graph renderer runs under it because Story Atom's navigator module loads 'pixi.js/unsafe-eval'.
// Boots the real server on a spare port.
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
if (!existsSync(path.join(root, 'terms.json'))) { test('web-csp (homepage root only)', { skip: 'terms.json not present in Local Studio' }, () => {}); process.exit(0); }
const dist = path.join(root, 'dist');
const indexPath = path.join(dist, 'index.html');
const PORT = 5300 + Math.floor(Math.random() * 500);

let server;
let supabaseStub;
let stubDist = false;
let dataDir;

test.before(async () => {
  // The SPA routes exist only when dist/ is built. Without a build, a stub shell is written and removed after.
  if (!existsSync(indexPath)) {
    mkdirSync(dist, { recursive: true });
    writeFileSync(indexPath, '<!doctype html><title>csp test</title>');
    stubDist = true;
  }
  // The server reads its published terms from Supabase at boot: a stub answers with the stored hash of terms.json.
  const terms = JSON.parse(readFileSync(path.join(root, 'terms.json'), 'utf8'));
  const sha256 = createHash('sha256').update(terms.lines.join('\n'), 'utf8').digest('hex');
  supabaseStub = createServer((_req, res) => { res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify({ sha256 })); });
  await new Promise((resolve) => supabaseStub.listen(0, '127.0.0.1', resolve));
  dataDir = mkdtempSync(path.join(tmpdir(), 'web-csp-'));
  server = spawn(process.execPath, ['server.mjs'], {
    cwd: root,
    env: {
      PATH: process.env.PATH,
      PORT: String(PORT),
      FILE_DIR: dataDir,
      SUPABASE_URL: `http://127.0.0.1:${supabaseStub.address().port}`,
      SUPABASE_PUBLISHABLE_KEY: 'test-publishable',
      SUPABASE_SECRET_KEY: 'test-secret',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('server did not start')), 15000);
    server.stdout.on('data', (chunk) => {
      if (String(chunk).includes('"event":"start"')) { clearTimeout(timer); resolve(); }
    });
    let stderr = '';
    server.stderr.on('data', (chunk) => { stderr += chunk; });
    server.on('exit', (code) => { clearTimeout(timer); reject(new Error(`server exited ${code}: ${stderr.slice(0, 400)}`)); });
  });
});

test.after(() => {
  if (server && server.exitCode === null) server.kill();
  if (supabaseStub) supabaseStub.close();
  if (stubDist) rmSync(indexPath, { force: true });
  if (dataDir) rmSync(dataDir, { recursive: true, force: true });
});

const base = () => `http://127.0.0.1:${PORT}`;

async function cspOf(urlPath) {
  const res = await fetch(base() + urlPath, { redirect: 'manual' });
  await res.arrayBuffer();
  return res.headers.get('content-security-policy');
}

const scriptSrc = (csp) => csp.split(';').map((d) => d.trim()).find((d) => d.startsWith('script-src'));

test('no response carries unsafe-eval: script-src stays strict on the page document and on every other response', async () => {
  for (const p of ['/', '/studio', '/api/config', '/healthz']) {
    const csp = await cspOf(p);
    assert.ok(csp, `${p} has a CSP header`);
    assert.equal(csp.includes('unsafe-eval'), false, p);
    assert.equal(scriptSrc(csp), "script-src 'self'", p);
  }
});

// The Studio shows sketches and approved images as blob: URLs (fetched with the sign-in header), and plays songs and clips
// from signed Supabase Storage URLs. Without these sources the browser blocks them and the media never shows.
test('images allow blob: and the media element allows blob: and Supabase Storage', async () => {
  const csp = await cspOf('/studio');
  const directive = (name) => csp.split(';').map((d) => d.trim()).find((d) => d.startsWith(name + ' ')) || '';
  assert.match(directive('img-src'), /(^| )blob:( |$)/);
  assert.match(directive('media-src'), /(^| )blob:( |$)/);
  assert.match(directive('media-src'), /http:\/\/127\.0\.0\.1:\d+/);
});
