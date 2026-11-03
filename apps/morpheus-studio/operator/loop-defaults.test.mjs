import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { resolveSaRoot, saRootCandidates } from './sa-root.mjs';

// Loop Lead launch defaults (test five): with no env they apply, and every env var still overrides them.
// Modules are loaded in a child process with the loop keys removed from its env, so the parent's env never leaks in.
const ROOT = fileURLToPath(new URL('..', import.meta.url));
const LOOP_KEYS = ['STUDIO_PORT', 'STORY_ATOM_ORIGIN', 'FILE_DIR', 'PREGRAPH_PROVIDER', 'PREGRAPH_STAGE1_BATCH', 'PREGRAPH_STAGE1_SAVE_MAX', 'STAGE2_SA_ROOT'];

function probe(script, extraEnv = {}) {
  const env = { ...process.env, ...extraEnv };
  for (const k of LOOP_KEYS) if (!(k in extraEnv)) delete env[k];
  const r = spawnSync(process.execPath, ['--input-type=module', '-e', script], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
  return JSON.parse(r.stdout.trim().split('\n').pop());
}

const PREGRAPH = "const { CONFIG } = await import('./operator/pregraph.mjs'); console.log(JSON.stringify({ provider: CONFIG.provider, batch: CONFIG.stage1Batch, saveMax: CONFIG.stage1SaveMax }));";

test('pregraph defaults: openai provider, stage1 batch 4, save max 1000 when env is unset', () => {
  const c = probe(PREGRAPH);
  assert.deepEqual(c, { provider: 'openai', batch: 4, saveMax: 1000 });
});

test('pregraph env overrides the defaults', () => {
  assert.deepEqual(probe(PREGRAPH, { PREGRAPH_PROVIDER: 'replicate', PREGRAPH_STAGE1_BATCH: '2', PREGRAPH_STAGE1_SAVE_MAX: '16' }),
    { provider: 'replicate', batch: 2, saveMax: 16 });
});

test('STAGE2_SA_ROOT defaults to the sibling Story Atom checkout and env overrides it', () => {
  const script = "const { DEFAULT_SA_ROOT } = await import('./operator/sa-root.mjs'); console.log(JSON.stringify({ root: process.env.STAGE2_SA_ROOT || DEFAULT_SA_ROOT }));";
  const def = probe(script).root;
  assert.ok(saRootCandidates().includes(def), `default ${def} is not a sibling candidate`);
  assert.equal(probe(script, { STAGE2_SA_ROOT: path.resolve('/override-sa-root') }).root, path.resolve('/override-sa-root'));
});

test('sa-root prefers the first candidate that exists, then the cloud app layout, else the first candidate', () => {
  const [a, b, c] = saRootCandidates('/r/wt-hp');
  assert.equal(resolveSaRoot('/r/wt-hp', p => p === a || p === b), a);
  assert.equal(resolveSaRoot('/r/wt-hp', p => p === b), b);
  assert.equal(resolveSaRoot('/r/wt-hp', p => p === c), c);
  assert.equal(resolveSaRoot('/r/wt-hp', () => false), a);
});

test('studio/server.mjs and vite.config.ts carry the Loop Lead fallbacks', () => {
  // server.mjs starts listening on import, so its fallbacks are asserted on source lines.
  const server = readFileSync(new URL('./server.mjs', import.meta.url), 'utf8');
  assert.match(server, /const PORT = Number\(env\.STUDIO_PORT\) \|\| 3106;/);
  assert.match(server, /env\.FILE_DIR \|\| '\.data-loop'/);
  assert.match(server, /sa: env\.STORY_ATOM_ORIGIN \|\| 'http:\/\/localhost:3216'/);
  const vite = readFileSync(new URL('../vite.config.ts', import.meta.url), 'utf8');
  assert.match(vite, /STUDIO_PORT|3106/);
});

test('scripts/start.ps1 and the start:loop npm script exist', { skip: !existsSync(new URL('../scripts/start.ps1', import.meta.url)) && 'homepage root scripts/start.ps1 not in Local Studio' }, () => {
  const pkg = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'));
  assert.match(pkg.scripts['start:loop'], /scripts\/start\.ps1/);
  const ps1 = readFileSync(new URL('../scripts/start.ps1', import.meta.url), 'utf8');
  assert.match(ps1, /node --env-file=\.env studio\/server\.mjs/);
});
