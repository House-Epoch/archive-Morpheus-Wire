// SA-3 / astra warning 2: a top-level location is three distinct assets (top-down draft → eye-level icon → final
// top-down). They stay distinct slots through link_media, currentLinks, the workspace pointers and required_media,
// also when the chain is interrupted and links are re-delivered.
import test from 'node:test';
import assert from 'node:assert/strict';
import { startStoryAtom } from '../helpers/sa_server.mjs';
import { createProject } from '../../service/sa/projects.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { currentLinks } from '../../service/sa/stale.mjs';
import { openFlags } from '../../service/sa/flags.mjs';

const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');

async function fixture() {
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik');
  const p = await createProject(sa.store, { owner_id: nik.user, name: 'Julie' });
  for (let i = 1; i <= 2; i++) await sa.store.insert('sa_time_points', { project_id: p.id, id: timePointId(i), order: i, text: `moment ${i}`, source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await submitForm(sa.store, { project_id: p.id, kind: 'locations', entries: [{ name: 'Bar', time_points: [timePointId(1)] }] });
  await submitForm(sa.store, { project_id: p.id, kind: 'locations', entries: [{ name: 'Bar Top', parent: 'location_bar', time_points: [timePointId(2)] }] });
  await submitTimePointForm(sa.store, { project_id: p.id, entries: [{ time_point: timePointId(1), location: 'location_bar' }] });
  await createWorkspace(sa.store, { project_id: p.id, name: 'Trailer', output: 'trailer' });
  const body = { project_id: p.id, workspace_id: 'workspace_trailer' };
  const internal = (path, b) => sa.internal(path, { ...body, ...b }, { user: nik.user });
  const slots = async () => (await internal('/internal/required_media', {})).body.items.filter(i => i.node === 'location_bar').map(i => i.slot);
  const bar = async () => sa.store.get('sa_nodes', { project_id: p.id, id: 'location_bar' });
  return { sa, nik, project_id: p.id, internal, slots, bar };
}

test('interrupted 3-step location chain: draft, icon and final stay three distinct slots', async () => {
  const f = await fixture();
  try {
    assert.deepEqual(await f.slots(), ['location_draft', 'location_icon', 'location_final']);

    // step 1: the top-down draft (Morpheus names the slot)
    const draft = { link_id: link(1), node: 'location_bar', media_id: media(1), role: 'reference', slot: 'location_draft', workspace_id: 'workspace_trailer' };
    assert.equal((await f.internal('/internal/link_media', draft)).status, 200);
    assert.deepEqual(await f.slots(), ['location_icon', 'location_final'], 'one draft fills only the draft');

    // interruption: the icon generation fails (Morpheus raises a flag) and its outbox re-delivers the draft link
    assert.equal((await f.internal('/internal/raise_flag', { source: 'system', kind: 'provider_failure', node: 'location_bar', message: 'location_icon failed twice.' })).status, 200);
    assert.equal((await f.internal('/internal/link_media', draft)).body.duplicate, true);
    assert.deepEqual(await f.slots(), ['location_icon', 'location_final']);
    assert.ok((await openFlags(f.sa.store, f.project_id)).some(fl => fl.kind === 'provider_failure' && fl.node === 'location_bar'));

    // resumed: step 2, the eye-level icon; step 3, the final top-down
    await f.internal('/internal/link_media', { link_id: link(2), node: 'location_bar', media_id: media(2), role: 'icon', slot: 'location_icon', workspace_id: 'workspace_trailer' });
    assert.deepEqual(await f.slots(), ['location_final'], 'the draft is not taken for the final');
    await f.internal('/internal/link_media', { link_id: link(3), node: 'location_bar', media_id: media(3), role: 'reference', slot: 'location_final', workspace_id: 'workspace_trailer' });
    assert.deepEqual(await f.slots(), []);

    // all three are current at once; the final did not replace the draft (core links and workspace pointers)
    const cur = currentLinks((await f.bar()).media);
    assert.deepEqual(cur.map(l => [l.slot, l.media_id]).sort(), [['location_draft', media(1)], ['location_final', media(3)], ['location_icon', media(2)]]);
    const ws = await f.sa.store.get('sa_workspaces', { project_id: f.project_id, id: 'workspace_trailer' });
    assert.deepEqual([ws.media['location_bar:location_draft'], ws.media['location_bar:location_icon'], ws.media['location_bar:location_final']], [media(1), media(2), media(3)]);

    // a rebuilt final (rebase) supersedes the old final only; the draft stays current
    await f.internal('/internal/link_media', { link_id: link(4), node: 'location_bar', media_id: media(4), role: 'reference', slot: 'location_final', workspace_id: 'workspace_trailer', rebase: true });
    const after = currentLinks((await f.bar()).media);
    assert.deepEqual(after.map(l => [l.slot, l.media_id]).sort(), [['location_draft', media(1)], ['location_final', media(4)], ['location_icon', media(2)]]);
    assert.deepEqual(await f.slots(), []);
  } finally { await f.sa.close(); }
});

test('without a slot on the wire the chain order decides: a reference before the icon is the draft, after it the final', async () => {
  const f = await fixture();
  try {
    const send = (n, role) => f.internal('/internal/link_media', { link_id: link(n), node: 'location_bar', media_id: media(n), role, workspace_id: 'workspace_trailer' });
    await send(1, 'reference');
    await send(2, 'reference');   // a redone draft (the chain was interrupted before the icon): still the draft
    assert.deepEqual(await f.slots(), ['location_icon', 'location_final']);
    assert.deepEqual(currentLinks((await f.bar()).media).map(l => [l.slot, l.media_id]), [['location_draft', media(2)]]);
    await send(3, 'icon');
    await send(4, 'sheet');
    assert.deepEqual(await f.slots(), []);
    assert.deepEqual(currentLinks((await f.bar()).media).map(l => [l.slot, l.media_id]).sort(), [['location_draft', media(2)], ['location_final', media(4)], ['location_icon', media(3)]]);
    // a slot that contradicts the role is refused; a sublocation keeps its single slot
    assert.deepEqual((await f.internal('/internal/link_media', { link_id: link(5), node: 'location_bar', media_id: media(5), role: 'reference', slot: 'location_icon' })).body, { error: 'slot_role_mismatch' });
    assert.equal((await f.internal('/internal/link_media', { link_id: link(6), node: 'location_bar', media_id: media(6), role: 'reference', slot: 'Location Final' })).body.error, 'invalid_slot');
    await f.internal('/internal/link_media', { link_id: link(7), node: 'location_bar_top', media_id: media(7), role: 'reference', workspace_id: 'workspace_trailer' });
    assert.equal(currentLinks((await f.sa.store.get('sa_nodes', { project_id: f.project_id, id: 'location_bar_top' })).media)[0].slot, undefined);
  } finally { await f.sa.close(); }
});

test('the slot also keeps the crops of one turnaround apart (all role reference)', async () => {
  const f = await fixture();
  try {
    await submitForm(f.sa.store, { project_id: f.project_id, kind: 'characters', entries: [{ name: 'Julie', time_points: [timePointId(1)] }] });
    let n = 10;
    for (const crop of ['front', 'back', 'eyes', 'strip'])
      await f.internal('/internal/link_media', { link_id: link(++n), node: 'character_julie', media_id: media(n), role: 'reference', slot: 'cast_turnaround_' + crop, workspace_id: 'workspace_trailer' });
    const julie = await f.sa.store.get('sa_nodes', { project_id: f.project_id, id: 'character_julie' });
    assert.equal(currentLinks(julie.media).length, 4);
  } finally { await f.sa.close(); }
});

test('a stale rebuild without slots on the wire refills draft, icon and final in chain order', async () => {
  const f = await fixture();
  try {
    const send = (n, role) => f.internal('/internal/link_media', { link_id: link(n), node: 'location_bar', media_id: media(n), role, workspace_id: 'workspace_trailer' });
    await send(1, 'reference'); await send(2, 'icon'); await send(3, 'reference');
    // the Bar is edited: its three assets go stale
    await submitForm(f.sa.store, { project_id: f.project_id, kind: 'locations', entries: [{ node: 'location_bar', expected_version: 1, appearance: 'flooded' }] });
    assert.deepEqual(currentLinks((await f.bar()).media).filter(l => l.stale).map(l => l.slot).sort(), ['location_draft', 'location_final', 'location_icon']);
    await send(4, 'reference');   // the rebuilt draft, not the final
    assert.deepEqual(currentLinks((await f.bar()).media).map(l => [l.slot, l.media_id, l.stale]).sort(),
      [['location_draft', media(4), false], ['location_final', media(3), true], ['location_icon', media(2), true]]);
    await send(5, 'icon'); await send(6, 'reference');
    assert.deepEqual(currentLinks((await f.bar()).media).map(l => [l.slot, l.media_id, l.stale]).sort(),
      [['location_draft', media(4), false], ['location_final', media(6), false], ['location_icon', media(5), false]]);
    assert.deepEqual((await f.internal('/internal/stale_set', {})).body.items, []);
  } finally { await f.sa.close(); }
});
