import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// Loop Lead launch defaults (test five): with no env they apply, and every env var still overrides them.
// Modules are loaded in a child process so the parent's env never leaks in.
const ROOT = fileURLToPath(new URL('..', import.meta.url));
const LOOP_KEYS = ['PORT', 'SA_PORT', 'SA_COMMIT_SAVE', 'SA_EXTRACT_WINDOW', 'SUPABASE_URL', 'SUPABASE_SECRET_KEY'];

function probe(script, extraEnv = {}) {
  const env = { ...process.env, ...extraEnv };
  for (const k of LOOP_KEYS) if (!(k in extraEnv)) delete env[k];
  const r = spawnSync(process.execPath, ['--input-type=module', '-e', script], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
  return JSON.parse(r.stdout.trim().split('\n').pop());
}

test('SA_EXTRACT_WINDOW defaults to 4 and env overrides it', () => {
  const script = "const m = await import('./service/sa/pass.mjs'); console.log(JSON.stringify({ w: m.EXTRACT_WINDOW }));";
  assert.equal(probe(script).w, 4);
  assert.equal(probe(script, { SA_EXTRACT_WINDOW: '7' }).w, 7);
});

test('SA_COMMIT_SAVE defaults to on (commit store wraps the base) and SA_COMMIT_SAVE=0 turns it off', () => {
  const script = "const { createStore } = await import('./service/sa/store/index.mjs'); const s = createStore(); console.log(JSON.stringify({ commit: typeof s.recover === 'function' }));";
  assert.equal(probe(script).commit, true);
  assert.equal(probe(script, { SA_COMMIT_SAVE: '0' }).commit, false);
});

test('service/server.mjs port defaults to SA_PORT 3216 (PORT still wins)', () => {
  // server.mjs starts listening on import, so the fallback is asserted on its source line.
  const src = readFileSync(new URL('../service/server.mjs', import.meta.url), 'utf8');
  assert.match(src, /const PORT = Number\(process\.env\.PORT \|\| process\.env\.SA_PORT \|\| 3216\);/);
});

test('scripts/start.ps1 and the start:loop npm script exist', () => {
  const pkg = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'));
  assert.match(pkg.scripts['start:loop'], /scripts\/start\.ps1/);
  const ps1 = readFileSync(new URL('../scripts/start.ps1', import.meta.url), 'utf8');
  assert.match(ps1, /--env-file=\.env service\/server\.mjs/);
});
