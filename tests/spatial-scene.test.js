import test from 'node:test';
import assert from 'node:assert/strict';
import { ensureBoardScene, momentsOf, runSceneLoop } from '../src/core/execution/spatial-scene.js';
import { shotLayoutSheet } from '../src/core/compose/layout-sheet.js';
import { boardEditPrompt } from '../src/core/prompts/presets.js';

const scope = '/world/place_a';
const jsx = '```jsx\n<Scene id="scene_1" />\n```';
const moments = [{ what: 'One' }, { what: 'Two' }];

function fakeClient({ snapshot = () => ({ text: 'A001 = Table' , images: [] }) } = {}) {
  const calls = [];
  return {
    calls,
    create: async (bundle) => { calls.push({ name: 'create', bundle }); return 'job_1'; },
    remove: async () => {},
    file: async (_j, rel) => ({ bytes: Buffer.from(rel.endsWith('.txt') ? 'A001 = Table' : rel) }),
    tool: async (_j, name, args) => {
      calls.push({ name, args });
      if (name === 'spatial_scene_snapshots') return snapshot();
      return { text: name, images: [] };
    },
  };
}
const fakeLuna = (replies) => {
  const seen = [];
  return { seen, write: async ({ content }) => { seen.push(content); return { text: replies.shift(), id: 'r' }; } };
};

test('the scene plays in the stored world, Luna sees one snapshot per moment, then finishes', async () => {
  const client = fakeClient();
  const luna = fakeLuna([jsx, 'DONE']);
  const out = await runSceneLoop({ client, luna, bundle: { version: 1 }, scope, cast: [], moments });
  assert.deepEqual(client.calls[0].bundle, { version: 1 });
  assert.equal(luna.seen[1].filter((c) => c.type === 'input_image').length, 2);
  assert.equal(out.panels.length, 2);
  assert.equal(out.finished, true);
  assert.equal(out.legend, 'A001 = Table');
  assert.ok(out.jsx.includes('scene_1'));
});

test('a refused scene goes back to Luna', async () => {
  const client = fakeClient({ snapshot: (() => { let n = 0; return () => (n++ === 0 ? { error: 'bad shot' } : { text: 'ok', images: [] }); })() });
  const luna = fakeLuna([jsx, jsx, 'DONE']);
  const out = await runSceneLoop({ client, luna, bundle: {}, scope, cast: [], moments });
  assert.ok(JSON.stringify(luna.seen[1]).includes('bad shot'));
  assert.equal(out.finished, true);
});

test('no scene after the rounds fails plainly', async () => {
  const luna = fakeLuna(['no', 'no']);
  await assert.rejects(runSceneLoop({ client: fakeClient(), luna, bundle: {}, scope, cast: [], moments, stopAfterRounds: 2 }), (e) => e.code === 'scene_not_made');
});

test('moments take action, dialogue and staging from the board', () => {
  assert.deepEqual(momentsOf({ time_points: [{ action: 'Sits', staging: 'wide', dialogue: [{ speaker: 'Ada', line: 'Hello' }] }] }),
    [{ what: 'Sits', where: null, staging: 'wide', dialogue: 'Ada: Hello' }]);
  assert.equal(momentsOf({ time_points: [{ action: 'Sits', dialogue: [{ line: 'It still works.' }] }] })[0].dialogue, 'It still works.');
});

test('off, it does nothing', async () => {
  assert.equal(await ensureBoardScene({}, { project_id: 'p', bi: { node: 'b' } }), null);
});

test('a cell with a snapshot shows the picture full size with no text over it', async () => {
  const sharp = (await import('sharp')).default;
  const red = await sharp({ create: { width: 1024, height: 576, channels: 3, background: { r: 255, g: 0, b: 0 } } }).png().toBuffer();
  const sheet = (await shotLayoutSheet([{ time_point: 't1', action: 'Long words here' }, { time_point: 't2', action: 'More words' }], [red, null])).bytes;
  const { data, info } = await sharp(sheet).raw().toBuffer({ resolveWithObject: true });
  const at = (x, y) => [...data.subarray((y * info.width + x) * info.channels, (y * info.width + x) * info.channels + 3)];
  // Near the corner of the cell, where the old padding was, and in the middle: pure picture with no wash.
  assert.deepEqual(at(30, 30), [255, 0, 0]);
  assert.deepEqual(at(500, 280), [255, 0, 0]);
});

test('the board prompt tells the legend as text and says what the snapshots are for', () => {
  const told = boardEditPrompt({ frames: [{ action: 'Sits' }], grounded: true, legend: 'A001 = Ada (person)' });
  assert.match(told, /A001 = Ada/);
  assert.match(told, /placement only/);
  assert.match(told, /Do not draw these labels/);
  const plain = boardEditPrompt({ frames: [{ action: 'Sits' }] });
  assert.doesNotMatch(plain, /placement only/);
});
