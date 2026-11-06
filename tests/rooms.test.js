// A place with rooms of its own (Nik 2026-11-05: the bar's kitchen and dining room ran together, a grill among the tables and stools
// in the cook line). The direction is a principle, every room does its own job, never a list of what belongs in which room.
import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import * as world from '../src/core/execution/spatial-world.js';

const { ensureLocationWorld, openWorld, WORLD_SLOTS } = world;
// Read through the module so each test below fails on its own where the version is missing.
const WORLD_PROCESS = world.WORLD_PROCESS ?? 2;
import { momentsOf, openScene } from '../src/core/execution/spatial-scene.js';

const guideClient = { tool: async (_j, name, args) => (name === 'spatial_open' ? { text: 'the place' } : { text: `guide ${args.topic}` }) };

test('the place builder builds each room of a place as its own room doing its own job, and judges it so', async () => {
  const { instructions } = await openWorld(guideClient, 'job', { location: { name: 'Central Perk', sub_locations: [{ name: 'Central Perk / Back Room' }] }, scope: '/world/central_perk' });
  assert.match(instructions, /A place can hold rooms of its own: its sub_locations/);
  assert.match(instructions, /Build each as its own room with its own job/);
  assert.match(instructions, /nothing that does one room's work stands in another/);
  assert.match(instructions, /Does every room do its own job, and only its own\?/);
  assert.doesNotMatch(instructions, /\b(grill|hood|stool|stove|sink|dishwasher|espresso)\b/i);
});

test('each moment says the room it plays in, and the scene writer stages it there', async () => {
  const moments = momentsOf({ time_points: [
    { time_point: 'time_point_0001', action: 'Gunther washes cups.', sublocation_name: 'Central Perk / Back Room' },
    { time_point: 'time_point_0002', action: 'Rachel serves coffee.' },
  ] });
  assert.equal(moments[0].where, 'Central Perk / Back Room');
  assert.equal(moments[1].where, null);
  const { instructions, content } = await openScene(guideClient, 'job', { scope: '/world/central_perk', cast: [], moments });
  assert.match(content[0].text, /1\. Gunther washes cups\.\n {3}Where: Central Perk \/ Back Room/);
  assert.doesNotMatch(content[0].text, /2\. Rachel serves coffee\.\n {3}Where/);
  assert.match(instructions, /A moment that says where it plays happens in that room of the place: stage it there, with that room in the shot\./);
});

// A world stored by an older process is built again, so the rooms reach places already built; the old one is retired.
const png = await sharp({ create: { width: 16, height: 9, channels: 3, background: '#445566' } }).png().toBuffer();
function harness(meta) {
  const node = 'location_central_perk', scope = '/world/' + node, links = [], blobs = new Map();
  let minted = 0, writes = 0;
  for (const [slot, media_id] of [[WORLD_SLOTS.top, 'media_old_top'], [WORLD_SLOTS.view, 'media_old_view'], [WORLD_SLOTS.bundle, 'media_old_world']]) {
    links.push({ node, slot, media_id, is_stale: false, role: 'board', association_meta: { legend: 'A001 = Couch', ...meta } });
  }
  blobs.set('o/media_old_top', png); blobs.set('o/media_old_view', png);
  const ctx = {
    owner: 'user_a', worldProjects: null, config: { serviceToken: 'x'.repeat(40) },
    spatial: {
      create: async () => 'job_1', remove: async () => {},
      bundle: async () => ({ version: 2, scopes: { [scope]: { w: 10, d: 8, stickers: [] } } }),
      files: async (_j, prefix) => [{ path: `${prefix}shot.png` }, { path: `${prefix}shot_clean.png` }, { path: `${prefix}legend.txt` }],
      file: async (_j, rel) => ({ bytes: rel.endsWith('legend.txt') ? Buffer.from('A001 = Couch') : png }),
      tool: async (_j, name, args) => (name === 'spatial_guide' ? { text: `guide ${args.topic}` } : name === 'spatial_apply' ? { text: 'Lint Status: 0 Errors' } : { text: 'ok' }),
    },
    worldWriter: { write: async () => { writes++; return { text: writes === 1 ? '```jsx\n<Scope rooms />\n```' : 'DONE', id: 'r' + writes }; } },
    repo: {
      media: async (_o, action, p) => {
        if (action === 'node_links') return { links: links.filter((l) => l.node === p.node) };
        if (action === 'derived_reserve') { minted++; return { media_id: `media_new_${minted}`, object_path: `o/media_new_${minted}` }; }
        if (action === 'derive_finalize') return {};
        if (action === 'media_capability') return { status: 'ready', object_path: 'o/' + p.media_id };
        if (action === 'node_link') { links.push({ ...p, is_stale: false }); return { links: [] }; }
        if (action === 'mark_stale') { for (const i of p.items) for (const l of links) if (l.node === i.node && l.media_id === i.media_id) l.is_stale = true; return {}; }
        throw new Error('unexpected ' + action);
      },
      store: async (path, bytes) => { blobs.set(path, bytes); },
      download: async (path) => blobs.get(path),
    },
    storyAtom: { graphFields: async () => ({ location: { name: 'Central Perk' } }), raiseFlag: async () => {} },
  };
  return { ctx, node, links, writes: () => writes };
}
const current = (links, slot) => links.filter((l) => l.slot === slot && !l.is_stale);

test('a world built before this process is built again, stamped, and the old one retired', async () => {
  const h = harness({});
  await ensureLocationWorld(h.ctx, { project_id: 'project_a', workspace_id: 'workspace_a', node: h.node });
  assert.equal(h.writes(), 2);
  for (const slot of Object.values(WORLD_SLOTS)) {
    const now = current(h.links, slot);
    assert.equal(now.length, 1, slot);
    assert.match(now[0].media_id, /^media_new_/);
    assert.equal(now[0].association_meta.made_with, WORLD_PROCESS);
  }
  assert.ok(h.links.filter((l) => /^media_old_/.test(l.media_id)).every((l) => l.is_stale));
});

test('a world from this process is kept as it is', async () => {
  const h = harness({ made_with: WORLD_PROCESS });
  await ensureLocationWorld(h.ctx, { project_id: 'project_a', workspace_id: 'workspace_a', node: h.node });
  assert.equal(h.writes(), 0);
  assert.equal(h.links.filter((l) => l.is_stale).length, 0);
});

test('worlds stored before this change count as older', () => {
  assert.ok(world.WORLD_PROCESS >= 2);
});
