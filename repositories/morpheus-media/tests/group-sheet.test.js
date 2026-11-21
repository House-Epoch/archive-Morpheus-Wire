// One sheet per group (Nik 2026-11-05): a cast entry of several people is one sheet of all of them, and a frame paints the whole group
// where its one stand-in figure stands.
import test from 'node:test';
import assert from 'node:assert/strict';
import { castTurnaroundPrompt, boardFramePrompt } from '../src/core/prompts/presets.js';
import { frameGroups, boardFrameJob } from '../src/core/tools/execution.js';

const base = { style_line: 'Warm film look.', name: 'The Ghostbusters', appearance: 'Three men in their thirties: one tall and lanky, one stocky with glasses, one wiry and dark-haired.', age: '30-40', wardrobe: 'Tan coveralls with proton packs.', mark: 'none' };

test('a group sheet asks for every one of its people in every panel, inside the template lines', () => {
  const p = castTurnaroundPrompt({ ...base, people: 3 });
  assert.match(p, /3 different people together/);
  assert.match(p, /all 3 of them, full-body FRONT view/);
  assert.match(p, /never add a row, a panel or a line/);
  assert.doesNotMatch(p, /ONE character/);
  assert.doesNotMatch(p, /Same person/);
  const photo = castTurnaroundPrompt({ ...base, people: 3, photo: true });
  assert.match(photo, /^Edit image 2\./);
  assert.match(photo, /the 3 people of The Ghostbusters from image 1/);
});

test('one person keeps the sheet exactly as before', () => {
  for (const people of [undefined, 1, '1']) {
    const p = castTurnaroundPrompt({ ...base, people });
    assert.match(p, /ONE character, The Ghostbusters/);
    assert.equal(p, castTurnaroundPrompt(base));
  }
});

test('a frame paints the whole group where its one figure stands', () => {
  const legend = 'A001 = The Ghostbusters (person) — three men\nA002 = Janine (person) — receptionist\nA003 = desk — wood';
  const cast = [{ node: 'character_ghostbusters', name: 'The Ghostbusters', people: 3 }, { node: 'character_janine', name: 'Janine' }, { node: 'character_slimer', name: 'Slimer', people: 2 }];
  assert.deepEqual(frameGroups(legend, cast), [{ name: 'The Ghostbusters', people: 3 }]);
  const p = boardFramePrompt({ legend, cast: true, groups: frameGroups(legend, cast) });
  assert.match(p, /The figure tagged The Ghostbusters is 3 people: paint all 3 of them in that spot, as image 2 shows them\./);
  assert.doesNotMatch(boardFramePrompt({ legend, cast: true }), /is 3 people/);
  const job = boardFrameJob({ time_point: 't1', render: 'media_r', legend, sheets: { cast: 'media_c' }, dissect: { board: { node: 'b', time_points: [{ time_point: 't1' }] } }, workspace_id: 'w', groups: frameGroups(legend, cast) });
  assert.deepEqual(job.graph.groups, [{ name: 'The Ghostbusters', people: 3 }]);
});

import { waveItems } from '../src/core/execution/waves.js';

test('a cast edit that leaves the sheet crops stale is remade by its whole sheet, once per person', async () => {
  const crops = ['front', 'back', 'icon', 'eyes', 'strip'].map((c) => ({ node: 'character_ghostbusters', media_id: 'media_' + c, role: c === 'icon' ? 'icon' : 'reference', slot: 'cast_turnaround_' + c, association_meta: { crop: c, sheet_media_id: 'media_sheet' } }));
  const ctx = { owner: 'o', config: {}, repo: { media: async (_o, action, p) => (action === 'link_of' ? crops.find((l) => l.media_id === p.media_id) : {}) },
    storyAtom: { staleSet: async () => crops.map((l) => ({ node: l.node, media_id: l.media_id, reason: 'character_ghostbusters: changed to version 5' })) } };
  const { items, unrouted } = await waveItems(ctx, 'p', 'workspace_a', 'rebuild');
  assert.deepEqual(unrouted, []);
  assert.deepEqual(items.map((i) => i.node + ':' + i.route), ['character_ghostbusters:cast_turnaround']);
});
