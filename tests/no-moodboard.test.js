import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// EJ 2026-10-27: the style stage was never called anything but media style; only storyboard -> director's board exists. This guard keeps the old word out.
const WORD = ['mood', 'board'].join('');
const ROOT = fileURLToPath(new URL('..', import.meta.url));
const BINARY = /\.(png|jpg|webp|mp4|ico|woff)$/i;
const EXEMPT = [/^reference\//, /^migrations\//, /^docs\/samo\/.*verbatim/];

test('no tracked file uses the old style-stage word', () => {
  const files = execFileSync('git', ['ls-files'], { cwd: ROOT, encoding: 'utf8' }).split('\n').filter(Boolean);
  const hits = [];
  for (const f of files) {
    if (EXEMPT.some(re => re.test(f)) || BINARY.test(f)) continue;
    const text = readFileSync(join(ROOT, f), 'utf8');
    if (text.toLowerCase().includes(WORD)) hits.push(f);
  }
  assert.deepEqual(hits, []);
});
