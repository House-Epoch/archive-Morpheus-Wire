import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const [html, app, server, agent] = await Promise.all([
  readFile(new URL('../public/index.html', import.meta.url), 'utf8'),
  readFile(new URL('../public/app.js', import.meta.url), 'utf8'),
  readFile(new URL('../server.mjs', import.meta.url), 'utf8'),
  readFile(new URL('../src/agent.mjs', import.meta.url), 'utf8'),
]);

test('PNG camera tour is the default view and live WebGL is an optional modal', () => {
  assert.match(html, /id="storyboard-gallery"/u);
  assert.match(html, /PNG CAMERA TOUR/u);
  assert.match(html, /id="open-live-world"/u);
  assert.match(html, /<dialog id="live-world-dialog"/u);
  assert.match(html, /id="live-viewer-panel"[^>]*hidden/u);
  assert.doesNotMatch(app, /^import \{ SpatialLangRenderer \}/mu);
  assert.match(app, /await import\('\/renderer\.js'\)/u);
  assert.match(app, /elements\.liveWorldDialog\.showModal\(\)/u);
  assert.match(app, /elements\.liveWorldDialog\?\.addEventListener\('close', disposeLiveRenderer\)/u);
  assert.match(app, /renderer\?\.dispose\(\)/u);
});

test('compile requests and responses default to a bounded twenty-frame gallery', () => {
  assert.match(app, /storyboard:\s*true/u);
  assert.match(app, /maxShots:\s*20/u);
  assert.match(app, /loading = index < 2 \? 'eager' : 'lazy'/u);
  assert.match(app, /URL\.createObjectURL\(new Blob\(\[bytes\], \{ type: 'image\/png' \}\)\)/u);
  assert.match(app, /URL\.revokeObjectURL\(url\)/u);
  assert.match(server, /body\.storyboard !== false && body\.includeStoryboard !== false/u);
  assert.match(server, /presentationTour:\s*true/u);
  assert.match(server, /Math\.min\(24, Number\(body\.maxShots\) \|\| 20\)/u);
});

test('agent validation retries receive structured compiler repair context', () => {
  assert.match(agent, /'Error code: ' \+ validationFeedback\.code/u);
  assert.match(agent, /'Description: ' \+ \(validationFeedback\.description \?\? validationFeedback\.message\)/u);
  assert.match(agent, /'Error site: ' \+ validationFeedback\.site/u);
  assert.match(agent, /'Offending line number: ' \+ validationFeedback\.lineNumber/u);
  assert.match(agent, /'Validator suggestion: ' \+ validationFeedback\.suggestion/u);
  assert.match(agent, /'Machine repair line: ' \+ validationFeedback\.repairLine/u);
});
