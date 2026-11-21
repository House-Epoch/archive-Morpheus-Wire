import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

// EJ 2026-10-27: the style stage was never called anything but media style; only storyboard -> director's board exists. This guard keeps the old word out.
// It walks the files on disk (the CI container has no git), leaving out what is not the repo's own text: ignored and generated
// folders, the pinned desktop copy (reference/), applied migrations and the verbatim board records (docs/samo/*verbatim*).
const WORD = ['mood', 'board'].join('');
const ROOT = fileURLToPath(new URL('..', import.meta.url));
const SKIP_DIRS = new Set(['.git', '.worktrees', 'node_modules', 'dist', 'build-data', '.dev-local', '.claude', '.base-ast', '.base-ast-cache', 'evidence', 'reference', 'migrations']);
const BINARY = /\.(png|jpe?g|webp|gif|mp4|mp3|wav|ico|woff2?|ttf|zip|gz|tar)$/i;
const EXEMPT = [/^docs\/samo\/.*verbatim/, /^\.env/];

function* files(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) { if (!SKIP_DIRS.has(entry.name)) yield* files(join(dir, entry.name)); }
    else if (entry.isFile()) yield join(dir, entry.name);
  }
}

test('no file of the repo\'s own text uses the old style-stage word', () => {
  const hits = [];
  for (const file of files(ROOT)) {
    const path = relative(ROOT, file).split(sep).join('/');
    if (BINARY.test(path) || EXEMPT.some(re => re.test(path))) continue;
    if (readFileSync(file, 'utf8').toLowerCase().includes(WORD)) hits.push(path);
  }
  assert.deepEqual(hits, []);
});
