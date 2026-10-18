#!/usr/bin/env node
// SEALED LAUNCHER — the only way an experiment runs.  node src/sealed/run.mjs <spec.json>
// spec: { "test": "test/x.mjs", "source": "<path to raw text>", "model": "laya|jev", "question": "..." }  — every field required, no defaults.
// The test runs in a child under Node's permission model: reads ONLY engine code + the one source file, writes ONLY its run folder.
// Old runs, cast lists, answer keys, .env — blocked by the runtime, not by agent obedience.
import { readFileSync, writeFileSync, mkdirSync, existsSync, statSync } from 'node:fs';
import { resolve, dirname, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const die = m => { console.error('SEALED REFUSED: ' + m); process.exit(2); };
const specPath = process.argv[2]; if (!specPath) die('no spec file given');
const spec = JSON.parse(readFileSync(specPath, 'utf8'));
for (const k of ['test', 'source', 'model', 'question']) if (!spec[k]) die(`spec missing "${k}" — no defaults`);
const test = resolve(REPO, spec.test), source = resolve(spec.source);
if (!/^[^.\\/][^\\/]*\.mjs$/.test(relative(resolve(REPO, 'test'), test))) die('test must be a file directly in test/');
if (!existsSync(source) || !statSync(source).isFile()) die(`source file not found: ${source}`);
const text = readFileSync(source, 'utf8'); if (!text.trim()) die('source file is empty');
const sha = createHash('sha256').update(text).digest('hex');
const id = 'sealed_' + new Date().toISOString().replace(/[-:.]/g, '').replace('T', '_').replace('Z', '') + '_' + Math.random().toString(36).slice(2, 6);
const OUT = resolve(REPO, 'records/sealed', id);
if (existsSync(OUT)) die('run folder already exists — refusing to share evidence between runs');
mkdirSync(OUT, { recursive: true });
const env = Object.fromEntries(readFileSync(resolve(REPO, '.env'), 'utf8').split(/\r?\n/).filter(l => l.includes('=') && !l.startsWith('#')).map(l => [l.slice(0, l.indexOf('=')).trim(), l.slice(l.indexOf('=') + 1).trim()]));
const allowRead = [resolve(REPO, 'src'), resolve(REPO, 'test'), resolve(REPO, 'node_modules'), resolve(REPO, 'package.json'), source];
const args = ['--permission', ...allowRead.map(p => `--allow-fs-read=${p}`), `--allow-fs-write=${OUT}`, '--allow-net',
  '--import', 'file:///' + resolve(REPO, 'src/sealed/harness.mjs').replace(/\\/g, '/'), test];
const t0 = Date.now();
const r = spawnSync(process.execPath, args, { cwd: REPO, encoding: 'utf8', maxBuffer: 64 << 20,
  env: { PATH: process.env.PATH, SYSTEMROOT: process.env.SYSTEMROOT, ...env, SEALED_OUT: OUT, SEALED_SOURCE: source, SEALED_SOURCE_SHA256: sha, SEALED_MODEL: spec.model } });
writeFileSync(`${OUT}/stdout.txt`, r.stdout ?? ''); writeFileSync(`${OUT}/stderr.txt`, r.stderr ?? '');
const ev = existsSync(`${OUT}/evidence.jsonl`) ? readFileSync(`${OUT}/evidence.jsonl`, 'utf8').trim().split('\n').filter(Boolean) : [];
const reasons = [];
if (r.status !== 0) reasons.push(`worker exit ${r.status}`);
if (/ERR_ACCESS_DENIED/.test(r.stderr ?? '')) reasons.push('worker tried to read or write outside the sealed boundary');
if (!ev.length) reasons.push('no evidence: zero model calls recorded');
if (!existsSync(`${OUT}/result.json`)) reasons.push('no result.json written');
// Any model call that did not come back 200 voids the run — judged from the launcher's own evidence log, not the test's self-report.
const failed = ev.map(l => { try { return JSON.parse(l); } catch { return { status: 'unparseable' }; } }).filter(e => e.status !== 200);
if (failed.length) reasons.push(`${failed.length} of ${ev.length} model calls failed (${[...new Set(failed.map(e => e.status))].join(', ')})`);
const manifest = { id, question: spec.question, test: spec.test, model: spec.model, source: { path: source, sha256: sha, chars: text.length },
  started: new Date(t0).toISOString(), ms: Date.now() - t0, model_calls: ev.length, valid: !reasons.length, invalid_reasons: reasons, sealed: { allow_read: allowRead, allow_write: [OUT] } };
writeFileSync(`${OUT}/manifest.json`, JSON.stringify(manifest, null, 2));
console.log(JSON.stringify(manifest, null, 2));
process.exit(manifest.valid ? 0 : 1);
