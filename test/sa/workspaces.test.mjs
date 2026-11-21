// SA-2 item 5: workspace lifecycle, scoped required_media, link_media with snap-back + rebase, stale_set, frame_flag.
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { submitStateForm, statesAction } from '../../service/sa/states.mjs';
import { openFlags } from '../../service/sa/flags.mjs';
import { staleSet } from '../../service/sa/stale.mjs';
import { createWorkspace, selectWorkspace, reorderTimePoints, setWorkspaceArrangement, setWorkspaceStyle, deleteWorkspace, listWorkspaces, getWorkspace,
  submitWorkspaceForm, buildWorkspaceForm } from '../../service/sa/workspaces.mjs';
import { linkMedia, requiredMedia, frameFlag, boardsOf, rebaseForm } from '../../service/sa/media.mjs';
import { boardInputs } from '../../service/sa/media-inputs.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');
const tp = n => `time_point_${String(n).padStart(4, '0')}`;

async function julie(n = 8) {
  const fx = await projectWithTimePoints(n);
  const { store, project_id } = fx;
  const all = Array.from({ length: n }, (_, i) => tp(i + 1));
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Julie', time_points: all }, { name: 'Evan', time_points: [tp(1)] }] });
  await submitForm(store, { project_id, kind: 'locations', entries: [{ name: 'Bar', time_points: all.slice(0, 4) }, { name: 'Street', time_points: all.slice(4) }] });
  await submitForm(store, { project_id, kind: 'locations', entries: [{ name: 'Bar Top', parent: 'location_bar', time_points: [tp(3)] }] });
  await submitForm(store, { project_id, kind: 'goals', entries: [{ name: 'Escape', born_from: ['character_julie'], time_points: [tp(2)] }] });
  await submitForm(store, { project_id, kind: 'genre', entries: [{ name: 'Noir' }] });
  await submitForm(store, { project_id, kind: 'media_style', entries: [{ name: 'Ink wash', born_from: ['genre_noir'], time_points: [tp(1)] }] });
  await submitTimePointForm(store, { project_id, entries: all.map((id, i) => ({ time_point: id, location: i < 2 ? 'location_bar' : i < 4 ? 'location_bar_top' : 'location_street', cast: i === 0 ? ['character_julie', 'character_evan'] : ['character_julie'] })) });
  return { ...fx, all };
}

test('workspace lifecycle: create (default = all time points in story order), select, reorder, style, delete keeps core', async () => {
  const { store, project_id, all } = await julie();
  const film = await createWorkspace(store, { project_id, name: 'Film', output: 'film' });
  assert.equal(film.id, 'workspace_film');
  assert.deepEqual(film.time_points, all);
  assert.equal((await store.get('sa_projects', { id: project_id })).current_workspace_id, 'workspace_film');   // first one is selected
  const trailer = await createWorkspace(store, { project_id, name: 'Trailer', output: 'trailer', time_points: [tp(5), tp(1), tp(2)], media_style: 'media_style_ink_wash' });
  assert.equal((await store.get('sa_projects', { id: project_id })).default_media_style, 'media_style_ink_wash');   // first pick = core default
  await selectWorkspace(store, { project_id, workspace_id: trailer.id });
  assert.equal((await store.get('sa_projects', { id: project_id })).current_workspace_id, 'workspace_trailer');
  assert.deepEqual((await reorderTimePoints(store, { project_id, workspace_id: trailer.id, time_points: [tp(2), tp(1), tp(6)] })).time_points, [tp(2), tp(1), tp(6)]);
  await assert.rejects(reorderTimePoints(store, { project_id, workspace_id: trailer.id, time_points: [tp(1), tp(1)] }), /INVALID_WORKSPACE/);
  await assert.rejects(reorderTimePoints(store, { project_id, workspace_id: trailer.id, time_points: [tp(99)] }), /INVALID_WORKSPACE/);
  const styled = await setWorkspaceStyle(store, { project_id, workspace_id: trailer.id, media_style: 'media_style_ink_wash' });
  assert.equal(styled.media_style, 'media_style_ink_wash');
  // the style reference is not a workspace field: it is linked on the media_style node (round 2)
  await assert.rejects(setWorkspaceStyle(store, { project_id, workspace_id: trailer.id, style_ref: media(7) }), /INVALID_WORKSPACE/);
  await assert.rejects(setWorkspaceStyle(store, { project_id, workspace_id: trailer.id, media_style: 'genre_noir' }), /INVALID_WORKSPACE/);
  await assert.rejects(setWorkspaceStyle(store, { project_id, workspace_id: trailer.id, style_ref: 'not_media' }), /INVALID_WORKSPACE/);
  // same name again gets a numbered id; bad output is refused
  assert.equal((await createWorkspace(store, { project_id, name: 'Trailer', output: 'social' })).id, 'workspace_trailer_2');
  await assert.rejects(createWorkspace(store, { project_id, name: 'X', output: 'podcast' }), /INVALID_WORKSPACE/);
  const nodesBefore = (await store.list('sa_nodes', { project_id })).length;
  await deleteWorkspace(store, { project_id, workspace_id: trailer.id });
  assert.equal((await store.get('sa_projects', { id: project_id })).current_workspace_id, null);
  assert.deepEqual((await listWorkspaces(store, project_id)).map(w => w.id), ['workspace_film', 'workspace_trailer_2']);
  assert.equal((await store.list('sa_nodes', { project_id })).length, nodesBefore);
  await assert.rejects(getWorkspace(store, project_id, trailer.id), /NO_SUCH_WORKSPACE/);
});

test('WORKSPACE FORM: create + change by form; code builds the id; empty optional fields are flagged', async () => {
  const { store, project_id } = await julie(2);
  assert.deepEqual(buildWorkspaceForm().fields.output.enum, ['film', 'trailer', 'social', 'comic', 'music_video', 'product_showcase', 'custom']);
  const r = await submitWorkspaceForm(store, { project_id, entries: [
    { name: 'Trailer', output: 'trailer', time_points: [tp(2)] },
    { id: 'workspace_x', name: 'X', output: 'film' },
    { name: 'Comic', output: 'comic', media_style: 'media_style_ink_wash' },
    { name: 'Social', output: 'social', style_ref: media(1) },
  ] });
  assert.deepEqual(r.written.map(w => w.workspace), ['workspace_trailer', 'workspace_comic']);
  assert.equal(r.rejected.length, 2);
  assert.match(r.rejected[1].problems[0], /morpheus_link_node_media \{node: <workspace id>, media_id, role: "style_ref"\}/);
  const up = await submitWorkspaceForm(store, { project_id, entries: [{ workspace: 'workspace_trailer', media_style: 'media_style_ink_wash' }] });
  assert.equal(up.written[0].created, false);
  // WP4: the empty optional fields of the workspaces (media_style, style_ref) are counted, never stored as flags
  const flags = await openFlags(store, project_id);
  assert.equal(flags.filter(f => f.kind === 'empty_optional_field').length, 0);
  assert.ok(!flags.some(f => f.node === 'workspace_trailer' || f.node === 'workspace_comic'));
  assert.deepEqual(await store.list('sa_flags', { project_id, kind: 'empty_optional_field' }), []);
});

test('boards: 4 consecutive workspace time points, split at a location change; sublocations stay on the parent board', () => {
  const tps = [1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => ({ id: tp(i), location: i === 1 ? 'location_bar' : i === 2 ? 'location_bar_top' : i === 3 ? null : 'location_street' }));
  const locs = [{ id: 'location_bar', fields: {} }, { id: 'location_bar_top', fields: { parent: 'location_bar' } }, { id: 'location_street', fields: {} }];
  assert.deepEqual(boardsOf(tps.map(t => t.id), tps, locs), [[tp(1), tp(2), tp(3)], [tp(4), tp(5), tp(6), tp(7)], [tp(8), tp(9)]]);
  const same = [1, 2, 3, 4, 5, 6, 7].map(i => ({ id: tp(i), location: 'location_bar' }));
  assert.deepEqual(boardsOf(same.map(t => t.id), same, locs).map(b => b.length), [4, 3]);
  const nine = [1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => ({ id: tp(i), location: 'location_bar' }));
  assert.deepEqual(boardsOf(nine.map(t => t.id), nine, locs).map(b => b.length), [4, 4, 1]);
});

test('required_media is scoped to the workspace and lists only what is missing, as Morpheus route slots', async () => {
  const { store, project_id, user } = await julie();
  await createWorkspace(store, { project_id, name: 'Trailer', output: 'trailer', time_points: [tp(1), tp(2), tp(3)] });
  await submitStateForm(store, { project_id, entries: [{ of_node: 'character_julie', differences: 'wet hair', time_points: [tp(2)], confidence: 0.7 }] });
  // a suggested state is not required until the person confirms it (CONFIRM STATES)
  assert.ok(!(await requiredMedia(store, project_id, 'workspace_trailer')).some(i => i.node === 'state_character_julie_1'));
  await statesAction(store, { project_id, user: user.id, action: 'confirm', states: ['state_character_julie_1'] });
  const items = await requiredMedia(store, project_id, 'workspace_trailer');
  const pairs = items.map(i => `${i.node}:${i.slot}`);
  assert.deepEqual(pairs, [
    'character_evan:cast_turnaround', 'character_julie:cast_turnaround',
    'location_bar:location_draft', 'location_bar:location_icon', 'location_bar:location_final',
    'state_character_julie_1:cast_state',   // location_bar_top is a room: it reuses its parent's pictures (Nik 2026-10-30)
    `${tp(1)}:storyboard`, `${tp(1)}:clip`]);
  assert.ok(!pairs.some(p => p.startsWith('location_street')));   // not on this workspace's time points
  assert.deepEqual(items.at(-1).time_points, [tp(1), tp(2), tp(3)]);
  // a linked reference (upload or promoted) fills the slot
  // A plain portrait is the sheet's source, not the sheet: the character still needs its turnaround (EJ 2026-10-26).
  await linkMedia(store, { project_id, node: 'character_julie', media_id: media(9), role: 'reference', rebase: true });
  assert.ok((await requiredMedia(store, project_id, 'workspace_trailer')).some(i => i.node === 'character_julie' && i.slot === 'cast_turnaround'));
  await linkMedia(store, { project_id, node: 'character_julie', media_id: media(1), role: 'reference', slot: 'cast_turnaround_front' });
  await linkMedia(store, { project_id, node: 'character_evan', media_id: media(2), role: 'reference', workspace_id: 'workspace_film_other' }).catch(e => assert.equal(e.message, 'NO_SUCH_WORKSPACE'));
  const after = (await requiredMedia(store, project_id, 'workspace_trailer')).map(i => `${i.node}:${i.slot}`);
  assert.ok(!after.includes('character_julie:cast_turnaround'));
  assert.ok(after.includes('character_evan:cast_turnaround'));
  // frames for every time point of the board fill the storyboard slot
  for (const id of [tp(1), tp(2), tp(3)]) await linkMedia(store, { project_id, node: id, media_id: media(10), role: 'frame', workspace_id: 'workspace_trailer', time_point: id });
  assert.ok(!(await requiredMedia(store, project_id, 'workspace_trailer')).some(i => i.slot === 'storyboard'));
  await assert.rejects(requiredMedia(store, project_id, 'workspace_missing'), /NO_SUCH_WORKSPACE/);
});

test('link_media: snap-back to the original time point, workspace pointer, idempotent on link_id', async () => {
  const { store, project_id } = await julie();
  await createWorkspace(store, { project_id, name: 'Film', output: 'film' });
  const r = await linkMedia(store, { project_id, link_id: link(1), node: 'character_julie', media_id: media(3), role: 'clip', workspace_id: 'workspace_film', time_point: tp(4), rebase: false });
  assert.deepEqual([r.ok, r.snap_back], [true, tp(4)]);
  const tpRow = await store.get('sa_time_points', { project_id, id: tp(4) });
  assert.deepEqual(tpRow.media.map(l => [l.media_id, l.role, l.node]), [[media(3), 'clip', 'character_julie']]);
  assert.equal((await getWorkspace(store, project_id, 'workspace_film')).media[`character_julie:clip:${tp(4)}`], media(3));
  const again = await linkMedia(store, { project_id, link_id: link(1), node: 'character_julie', media_id: media(3), role: 'clip', workspace_id: 'workspace_film', time_point: tp(4) });
  assert.equal(again.duplicate, true);
  assert.equal((await store.get('sa_nodes', { project_id, id: 'character_julie' })).media.length, 1);
  // cover on the project node; audio on the workspace
  await linkMedia(store, { project_id, node: project_id, media_id: media(4), role: 'cover' });
  assert.equal((await store.get('sa_projects', { id: project_id })).cover_media_id, media(4));
  await linkMedia(store, { project_id, node: 'workspace_film', media_id: media(5), role: 'audio_track', workspace_id: 'workspace_film' });
  assert.equal((await getWorkspace(store, project_id, 'workspace_film')).media['workspace_film:audio_track'], media(5));
  for (const [bad, code] of [[{ media_id: 'x' }, 'INVALID_MEDIA_ID'], [{ role: 'poster' }, 'INVALID_ROLE'], [{ node: 'character_nobody' }, 'NO_SUCH_NODE'],
    [{ time_point: tp(99) }, 'NO_SUCH_TIME_POINT'], [{ link_id: 'link_x' }, 'INVALID_LINK_ID']])
    await assert.rejects(linkMedia(store, { project_id, node: 'character_julie', media_id: media(6), role: 'reference', ...bad }), new RegExp(code));
});

test('editor hair change: rebase link = new base; everything built on the old base is in stale_set; a rebuild clears it', async () => {
  const { store, project_id } = await julie();
  await createWorkspace(store, { project_id, name: 'Trailer', output: 'trailer', time_points: [tp(1), tp(2)] });
  await linkMedia(store, { project_id, node: 'character_julie', media_id: media(1), role: 'reference' });
  await linkMedia(store, { project_id, node: 'character_julie', media_id: media(2), role: 'icon' });
  await linkMedia(store, { project_id, node: tp(2), media_id: media(3), role: 'frame', workspace_id: 'workspace_trailer', time_point: tp(2) });
  assert.deepEqual(await staleSet(store, project_id, 'workspace_trailer'), []);
  const r = await linkMedia(store, { project_id, node: 'character_julie', media_id: media(9), role: 'reference', workspace_id: 'workspace_trailer', time_point: tp(2), rebase: true });
  assert.deepEqual(r.stale, ['goal_escape']);
  const stale = await staleSet(store, project_id, 'workspace_trailer');
  assert.deepEqual(stale.map(s => [s.node, s.media_id]), [['character_julie', media(2)], ['goal_escape', null], [tp(2), media(3)]]);
  assert.match(stale[0].reason, /rebase: new base/);
  const form = await rebaseForm(store, project_id, 'workspace_trailer');
  assert.deepEqual(form.changed.map(c => c.node), ['character_julie']);
  // rebuild the icon and the frame on the new base: nothing of Julie is stale any more
  await linkMedia(store, { project_id, node: 'character_julie', media_id: media(12), role: 'icon' });
  await linkMedia(store, { project_id, node: tp(2), media_id: media(13), role: 'frame', workspace_id: 'workspace_trailer', time_point: tp(2) });
  assert.deepEqual((await staleSet(store, project_id, 'workspace_trailer')).map(s => s.node), ['goal_escape']);
});

test('a form edit makes the node\'s own media and its frames stale (they show the old version)', async () => {
  const { store, project_id } = await julie();
  await createWorkspace(store, { project_id, name: 'Film', output: 'film', time_points: [tp(1)] });
  await linkMedia(store, { project_id, node: 'character_evan', media_id: media(1), role: 'reference' });
  await linkMedia(store, { project_id, node: tp(1), media_id: media(2), role: 'frame', workspace_id: 'workspace_film', time_point: tp(1) });
  await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', expected_version: 1, appearance: 'red hair' }] });
  assert.deepEqual((await staleSet(store, project_id, 'workspace_film')).map(s => [s.node, s.media_id]), [['character_evan', media(1)], [tp(1), media(2)]]);
});

test('frame_flag: regenerate / edit raise a frame_review flag on the time point; keep resolves it', async () => {
  const { store, project_id } = await julie(3);
  await createWorkspace(store, { project_id, name: 'Film', output: 'film', time_points: [tp(1), tp(2)] });
  const r = await frameFlag(store, { project_id, workspace_id: 'workspace_film', time_point: tp(1), value: 'regenerate' });
  assert.ok(r.flag_id);
  assert.deepEqual((await openFlags(store, project_id)).filter(f => f.kind === 'frame_review').map(f => f.node), [tp(1)]);
  assert.equal((await store.get('sa_time_points', { project_id, id: tp(1) })).frame_review.workspace_film.value, 'regenerate');
  await frameFlag(store, { project_id, workspace_id: 'workspace_film', time_point: tp(1), value: 'keep' });
  assert.deepEqual((await openFlags(store, project_id)).filter(f => f.kind === 'frame_review'), []);
  await assert.rejects(frameFlag(store, { project_id, workspace_id: 'workspace_film', time_point: tp(3), value: 'keep' }), /TIME_POINT_NOT_IN_WORKSPACE/);
  await assert.rejects(frameFlag(store, { project_id, workspace_id: 'workspace_film', time_point: tp(1), value: 'maybe' }), /INVALID_FRAME_VALUE/);
});

test('trailer workspace arrangement: derives time_points from picks, validates non-repeating existing time points, and splits boards at pick boundaries even in the same location', async () => {
  const { store, project_id } = await julie(8);
  const arrangement = {
    target_seconds: 32,
    picks: [
      { pick_id: 'pick_1_hook', role: 'hook', time_points: [tp(1), tp(2)], reason: 'Opening hook at Bar.' },
      { pick_id: 'pick_2_turn', role: 'turn', time_points: [tp(3), tp(4)], reason: 'Non-consecutive cut back to Bar Top (same parent location_bar).' },
    ],
    narration_script: [
      { span_index: 1, after_pick_id: 'pick_1_hook', at_seconds: 0, line: 'Every night begins the same way.', voice_direction: 'low trailer narrator' },
    ],
  };
  const trailer = await createWorkspace(store, { project_id, name: 'Trailer Cut', output: 'trailer', arrangement });
  assert.deepEqual(trailer.time_points, [tp(1), tp(2), tp(3), tp(4)]);
  assert.deepEqual(trailer.arrangement, arrangement);

  // Without arrangement, tp(1)..tp(4) are all under location_bar (or child location_bar_top) so boardsOf groups all 4 into 1 board.
  // With arrangement, pick_1_hook ([tp(1), tp(2)]) and pick_2_turn ([tp(3), tp(4)]) split into 2 separate boards at the pick boundary!
  const items = await requiredMedia(store, project_id, trailer.id);
  const storyboards = items.filter(i => i.slot === 'storyboard');
  assert.deepEqual(storyboards.map(s => s.time_points), [[tp(1), tp(2)], [tp(3), tp(4)]]);

  // Updating arrangement via setWorkspaceArrangement updates both arrangement and time_points
  const nextArrangement = {
    target_seconds: 24,
    picks: [
      { pick_id: 'pick_1_hook', role: 'hook', time_points: [tp(5), tp(6)] },
      { pick_id: 'pick_2_button', role: 'button', time_points: [tp(1)] },
    ],
  };
  const updated = await setWorkspaceArrangement(store, { project_id, workspace_id: trailer.id, arrangement: nextArrangement });
  assert.deepEqual(updated.time_points, [tp(5), tp(6), tp(1)]);
  assert.deepEqual(updated.arrangement, nextArrangement);

  // Rejects repeated time points across picks or unknown time points
  await assert.rejects(
    setWorkspaceArrangement(store, {
      project_id,
      workspace_id: trailer.id,
      arrangement: { picks: [{ pick_id: 'p1', time_points: [tp(1)] }, { pick_id: 'p2', time_points: [tp(1)] }] },
    }),
    /INVALID_WORKSPACE/
  );
  await assert.rejects(
    setWorkspaceArrangement(store, {
      project_id,
      workspace_id: trailer.id,
      arrangement: { picks: [{ pick_id: 'p1', time_points: [tp(99)] }] },
    }),
    /INVALID_WORKSPACE/
  );
});


test('Shared Media Pool (3-Layer Model): trailer media populates the shared pool for the film, and film media populates the pool for trailers when board boundaries match', async () => {
  const { store, project_id } = await julie(5);
  const trailer = await createWorkspace(store, { project_id, name: 'Trailer', output: 'trailer', time_points: [tp(1), tp(2), tp(3), tp(4)] });
  const film = await createWorkspace(store, { project_id, name: 'Film', output: 'film', time_points: [tp(1), tp(2), tp(3), tp(4), tp(5)] });

  await linkMedia(store, { project_id, node: 'character_julie', media_id: media(1), role: 'reference', slot: 'cast_turnaround_front', workspace_id: trailer.id });
  await linkMedia(store, { project_id, node: 'character_evan', media_id: media(2), role: 'reference', slot: 'cast_turnaround_front', workspace_id: trailer.id });
  await linkMedia(store, { project_id, node: 'location_bar', media_id: media(3), role: 'reference', slot: 'location_draft', workspace_id: trailer.id });
  await linkMedia(store, { project_id, node: 'location_bar', media_id: media(4), role: 'icon', slot: 'location_icon', workspace_id: trailer.id });
  await linkMedia(store, { project_id, node: 'location_bar', media_id: media(5), role: 'reference', slot: 'location_final', workspace_id: trailer.id });
  for (const id of [tp(1), tp(2), tp(3), tp(4)]) {
    await linkMedia(store, { project_id, node: id, media_id: media(10), role: 'frame', workspace_id: trailer.id, time_point: id });
  }
  await linkMedia(store, { project_id, node: tp(1), media_id: media(20), role: 'clip', workspace_id: trailer.id, time_point: tp(1) });

  assert.deepEqual(await requiredMedia(store, project_id, trailer.id), []);

  const filmMissing = await requiredMedia(store, project_id, film.id);
  const filmKeys = filmMissing.map(i => `${i.node}:${i.slot}`);
  assert.ok(!filmKeys.includes('character_julie:cast_turnaround'));
  assert.ok(!filmKeys.includes('character_evan:cast_turnaround'));
  assert.ok(!filmKeys.includes('location_bar:location_draft'));
  assert.ok(!filmKeys.includes(`${tp(1)}:storyboard`), 'Board 1 storyboard is satisfied from shared pool');
  assert.ok(!filmKeys.includes(`${tp(1)}:clip`), 'Board 1 clip is satisfied from shared pool because board time_points match');
  assert.ok(filmKeys.includes(`${tp(5)}:storyboard`), 'Gap board tp(5) still needs storyboard');
  assert.ok(filmKeys.includes(`${tp(5)}:clip`), 'Gap board tp(5) still needs clip');

  const cut2 = await createWorkspace(store, { project_id, name: 'Short Teaser', output: 'trailer', time_points: [tp(1), tp(2)] });
  const cut2Missing = (await requiredMedia(store, project_id, cut2.id)).map(i => `${i.node}:${i.slot}`);
  assert.ok(!cut2Missing.includes(`${tp(1)}:storyboard`), 'Per-time-point frames satisfy any board subset');
  assert.ok(cut2Missing.includes(`${tp(1)}:clip`), 'Clip requires matching board time_points');
});

test('boards: a picked board stays whole when its time points are stored under different places; with no pick the place still splits', () => {
  const places = { 1: 'location_shop', 2: 'location_shop', 3: 'location_pavilion', 4: 'location_pavilion' };
  const tps = [1, 2, 3, 4].map(i => ({ id: tp(i), location: places[i] }));
  const locs = [{ id: 'location_shop', fields: {} }, { id: 'location_pavilion', fields: {} }];
  const ids = tps.map(t => t.id);
  assert.deepEqual(boardsOf(ids, tps, locs, { picks: [{ pick_id: 'pick_1', time_points: ids }] }), [ids]);
  assert.deepEqual(boardsOf(ids, tps, locs), [[tp(1), tp(2)], [tp(3), tp(4)]]);
});

test('reorder and arrangement resolve moments by quote/prose, strip invalid placeholders, and return readback', async () => {
  const { callTool } = await import('../../service/sa/tools.mjs');
  const { store, user, project_id } = await julie(8);
  await store.update('sa_time_points', { project_id, id: tp(5) }, { text: 'The courier places a silver coin on the counter and names the wager.' });
  await store.update('sa_time_points', { project_id, id: tp(6) }, { text: 'The innkeeper slides the wooden box across the table.' });
  await store.update('sa_time_points', { project_id, id: tp(7) }, { text: 'Inside the box rests a brass compass.' });
  await store.update('sa_time_points', { project_id, id: tp(8) }, { text: 'They shake hands to seal the deal.' });
  const ws = await createWorkspace(store, { project_id, name: 'Wager Cut', output: 'trailer' });
  const ctx = { store, deps: {} };

  const found = await callTool(ctx, user.id, 'story_atom_find', { project_id, query: 'places a silver coin on the counter and names the wager', kind: 'action' });
  assert.ok(found.source.some(s => s.time_point === tp(5)), 'story_atom_find matches time point text even when kind has no matching node');

  const reordered = await callTool(ctx, user.id, 'story_atom_workspace', {
    project_id,
    action: 'reorder',
    workspace_id: ws.id,
    time_points: ['time_point_0000'],
    query: 'silver coin on the counter and names the wager',
  });
  assert.deepEqual(reordered.time_points, [tp(5), tp(6), tp(7), tp(8)]);
  assert.equal(reordered.readback.stored_count, 4);
  assert.match(reordered.readback.first_moments[0].text, /silver coin/);

  const arranged = await callTool(ctx, user.id, 'story_atom_workspace', {
    project_id,
    action: 'arrangement',
    workspace_id: ws.id,
    arrangement: 'silver coin on the counter and names the wager',
  });
  assert.deepEqual(arranged.time_points, [tp(5), tp(6), tp(7), tp(8)]);
  assert.equal(arranged.arrangement.picks.length, 1);
  assert.deepEqual(arranged.arrangement.picks[0].time_points, [tp(5), tp(6), tp(7), tp(8)]);
});

test('workspace form overrides persist into board inputs without changing the canonical graph', async () => {
  const { store, project_id } = await julie(2);
  const submitted = await submitWorkspaceForm(store, { project_id, entries: [{
    name: 'Form trailer',
    output: 'trailer',
    overrides: {
      nodes: { character_julie: { name: 'Julie for this cut' } },
      time_points: { [tp(1)]: { action: 'Rain on the window.' } },
    },
  }] });
  assert.equal(submitted.rejected.length, 0);
  const workspace = await getWorkspace(store, project_id, submitted.written[0].workspace);
  assert.equal(workspace.arrangement.overrides.nodes.character_julie.name, 'Julie for this cut');
  const inputs = await boardInputs(store, { project_id, workspace_id: workspace.id, time_point: tp(1) });
  assert.equal(inputs.time_points[0].action, 'Rain on the window.');
  assert.ok(inputs.cast.some(c => c.node === 'character_julie' && c.name === 'Julie for this cut'));
  assert.equal((await store.get('sa_time_points', { project_id, id: tp(1) })).action, undefined);
  assert.equal((await store.get('sa_nodes', { project_id, id: 'character_julie' })).name, 'Julie');
});
