import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const html = await readFile(resolve(ROOT, 'public/index.html'), 'utf8');
const app = await readFile(resolve(ROOT, 'public/app.js'), 'utf8');

test('v3.8 viewer exposes an accessible Walk/Orbit navigation control', () => {
  assert.match(html, /id="navigation-toggle"/u);
  assert.match(html, /id="navigation-toggle"[\s\S]*?aria-pressed="false"/u);
  assert.match(html, /aria-describedby="navigation-status"/u);
  assert.match(html, /aria-label="Switch to walk navigation"/u);
  assert.match(html, /id="navigation-status"[^>]*role="status"[^>]*aria-live="polite"/u);
  assert.match(html, />Walk<\/button>/u);
});

test('v3.8 navigation control calls the renderer and reports both modes', () => {
  assert.match(app, /navigationToggle:\s*document\.querySelector\('#navigation-toggle'\)/u);
  assert.match(app, /navigationStatus:\s*document\.querySelector\('#navigation-status'\)/u);
  assert.match(app, /renderer\.toggleNavigationMode\(\)/u);
  assert.match(app, /mode === 'first-person'/u);
  assert.match(app, /setAttribute\('aria-pressed', String\(walking\)\)/u);
  assert.match(app, /Walk navigation active\. Use W, A, S, and D to move\./u);
  assert.match(app, /Orbit navigation active\. Drag to orbit and scroll to zoom\./u);
});

