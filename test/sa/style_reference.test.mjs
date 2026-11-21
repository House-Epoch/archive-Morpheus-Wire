// Round 2 (r5-sa): the style reference lives on the L6 media_style node; the STYLE LINE, a location's full slice and a cast
// identity's fields are read for Morpheus Wire through POST /internal/graph_fields; board media never reaches the navigator.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { createWorkspace, setWorkspaceStyle } from '../../service/sa/workspaces.mjs';
import { linkMedia } from '../../service/sa/media.mjs';
import { createStore } from '../../service/sa/store/index.mjs';
import { styleReference, locationSlice, identityFields, stripPeople } from '../../service/sa/media-inputs.mjs';
import { handleInternal } from '../../service/sa/internal.mjs';
import { decorateGraphMedia } from '../../service/sdk/graph-media.mjs';

const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');
const tp = n => `time_point_${String(n).padStart(4, '0')}`;
const TOKEN = 'style_reference_service_secret';
const INK = 'Ink wash illustration, muted palette, soft grain.';

// a project with a style, two characters, a wardrobe, a location with a sub-location and a prop, and a street
async function fixture() {
  const fx = await projectWithTimePoints(4);
  const { store, project_id } = fx;
  const put = (id, kind, level, name, fields = {}, extra = {}) =>
    store.insert('sa_nodes', { project_id, id, kind, level, name, version: 1, fields, time_points: [], media: [], description: null, ...extra });
  await put('media_style_ink_wash', 'media_style', 6, 'Ink wash', { style_line: INK });
  await put('media_style_neon', 'media_style', 6, 'Neon', {});
  await put('character_ren', 'characters', 4, 'Ren', { appearance: 'age 34, dark hair, scar over left eye', marks: ['scar over left eye'] }, { time_points: [tp(1), tp(2)] });
  await put('character_ren_young', 'characters', 4, 'Ren young', { identity_of: 'character_ren', age: 19 }, { time_points: [tp(3)] });
  await put('character_julie', 'characters', 4, 'Julie', { appearance: 'red coat' }, { time_points: [tp(1)] });
  await put('wardrobe_navy_coat', 'wardrobe', 6, 'Navy coat', { appearance: 'long wool coat', worn_by: ['character_ren'] });
  await put('location_lantern_room', 'locations', 4, 'Lantern room', {
    interior_exterior: 'interior', appearance: 'Brass lamps on the walls. Ren stands by the window.',
    contents: ['Oak table', 'Julie keeps the ledger on the table.', 'Iron stove'],
  }, { description: 'A round room at the top of the tower. Julie and Ren argue here.' });
  await put('location_stair', 'locations', 4, 'Stair', { parent: 'location_lantern_room', interior_exterior: 'interior', contents: ['Spiral stone steps'] });
  await put('location_street', 'locations', 4, 'Street', { interior_exterior: 'exterior' });
  await put('prop_lamp', 'props', 4, 'Brass lamp', { appearance: 'tarnished, lit', owner: 'character_julie' }, { time_points: [tp(1)] });
  await put('prop_cart', 'props', 4, 'Cart', { appearance: 'wooden' }, { time_points: [tp(4)] });
  await store.update('sa_time_points', { project_id, id: tp(1) }, { location: 'location_lantern_room', props: ['prop_lamp'], cast: ['character_ren', 'character_julie'] });
  await store.update('sa_time_points', { project_id, id: tp(2) }, { location: 'location_stair', cast: ['character_ren'] });
  await store.update('sa_time_points', { project_id, id: tp(4) }, { location: 'location_street', props: ['prop_cart'] });
  return fx;
}

test('the style reference lives on the media_style node: a workspace link lands there and the newest replaces the last', async () => {
  const { store, project_id } = await fixture();
  const ws = await createWorkspace(store, { project_id, name: 'Film', output: 'film', media_style: 'media_style_ink_wash' });
  assert.deepEqual(await styleReference(store, project_id, ws.id), { media_style: 'media_style_ink_wash', style_ref: null, style_ref_source: null, style_line: INK });

  await linkMedia(store, { project_id, link_id: link(1), node: ws.id, media_id: media(1), role: 'style_ref', workspace_id: ws.id, slot: 'style_reference' });
  let node = await store.get('sa_nodes', { project_id, id: 'media_style_ink_wash' });
  assert.equal(node.media.length, 1);
  assert.equal(node.media[0].node, 'media_style_ink_wash', 'the link is stored on the media style, not on the workspace');
  assert.equal((await styleReference(store, project_id, ws.id)).style_ref, media(1));
  assert.equal((await styleReference(store, project_id, ws.id)).style_ref_source, 'media_style');

  await linkMedia(store, { project_id, link_id: link(2), node: 'media_style_ink_wash', media_id: media(2), role: 'style_ref', slot: 'style_reference' });
  assert.equal((await styleReference(store, project_id, ws.id)).style_ref, media(2));
  node = await store.get('sa_nodes', { project_id, id: 'media_style_ink_wash' });
  assert.deepEqual(node.media.filter(l => !l.superseded).map(l => l.media_id), [media(2)], 'one current style reference per media style');
  assert.equal((await store.get('sa_workspaces', { project_id, id: ws.id })).style_ref, undefined, 'the workspace keeps no style reference of its own');
});

test('a style reference needs a media style node; the workspace style is only which media style it uses', async () => {
  const { store, project_id } = await fixture();
  const bare = await createWorkspace(store, { project_id, name: 'Bare', output: 'film' });
  assert.equal(bare.media_style, null);
  await assert.rejects(linkMedia(store, { project_id, link_id: link(4), node: 'location_lantern_room', media_id: media(4), role: 'style_ref', slot: 'style_reference' }), /NO_STYLE_NODE/);
  // the workspace refuses a style reference of its own, and picks the media style node instead
  await assert.rejects(setWorkspaceStyle(store, { project_id, workspace_id: bare.id, style_ref: media(5) }), /INVALID_WORKSPACE/);
  const styled = await setWorkspaceStyle(store, { project_id, workspace_id: bare.id, media_style: 'media_style_neon' });
  assert.equal(styled.media_style, 'media_style_neon');
});

test('a fresh story with no media style: the first workspace style_ref link files the look node and points the workspace at it', async () => {
  const fx = await projectWithTimePoints(2);
  const { store, project_id } = fx;
  assert.equal((await store.list('sa_nodes', { project_id, kind: 'media_style' })).length, 0);
  const ws = await createWorkspace(store, { project_id, name: 'Film', output: 'film' });
  const out = await linkMedia(store, { project_id, link_id: link(30), node: ws.id, media_id: media(30), role: 'style_ref', workspace_id: ws.id, slot: 'style_reference' });
  const styles = await store.list('sa_nodes', { project_id, kind: 'media_style' });
  assert.equal(styles.length, 1);
  assert.equal(out.node, styles[0].id);
  assert.equal((await store.get('sa_workspaces', { project_id, id: ws.id })).media_style, styles[0].id);
  const read = await styleReference(store, project_id, ws.id);
  assert.equal(read.style_ref, media(30));
  assert.equal(read.media_style, styles[0].id);
  // a second link reuses the node (no duplicate look) and replaces the picture
  await linkMedia(store, { project_id, link_id: link(31), node: ws.id, media_id: media(31), role: 'style_ref', workspace_id: ws.id, slot: 'style_reference' });
  assert.equal((await store.list('sa_nodes', { project_id, kind: 'media_style' })).length, 1);
  assert.equal((await styleReference(store, project_id, ws.id)).style_ref, media(31));
  // the same call by the media-intake door (assign.node = the workspace id), as Morpheus Wire hands it over
  const { mediaIntake } = await import('../../service/sa/media-intake.mjs');
  const ws2 = await createWorkspace(store, { project_id, name: 'Second', output: 'film' });
  const viaIntake = await mediaIntake(store, { project_id, link_id: link(32), media_id: media(32), role: 'style_ref', slot: 'style_reference', workspace_id: ws2.id, assign: { node: ws2.id } });
  assert.equal(viaIntake.ok, true);
  assert.equal((await styleReference(store, project_id, ws2.id)).style_ref, media(32), 'a later workspace uses the project default look');
  // Morpheus Wire records the link under the node named in resolved_node: the workspace id re-homes onto the media_style node, on both doors and on a re-hand.
  assert.equal(out.resolved_node, styles[0].id);
  assert.equal(viaIntake.node, ws2.id, 'node keeps the assign node');
  assert.equal(viaIntake.resolved_node, styles[0].id, 'the intake answer names the media_style node');
  const again = await linkMedia(store, { project_id, link_id: link(32), node: ws2.id, media_id: media(32), role: 'style_ref', workspace_id: ws2.id, slot: 'style_reference' });
  assert.equal(again.resolved_node, styles[0].id);
});

test('legacy workspace style_ref is read only when the media style holds no style reference', async () => {
  const { store, project_id } = await fixture();
  const ws = await createWorkspace(store, { project_id, name: 'Old', output: 'film', media_style: 'media_style_ink_wash' });
  await store.update('sa_workspaces', { project_id, id: ws.id }, { style_ref: media(9) });
  assert.deepEqual(await styleReference(store, project_id, ws.id), { media_style: 'media_style_ink_wash', style_ref: media(9), style_ref_source: 'legacy_workspace', style_line: INK });
  await linkMedia(store, { project_id, link_id: link(5), node: ws.id, media_id: media(5), role: 'style_ref', workspace_id: ws.id, slot: 'style_reference' });
  assert.deepEqual([(await styleReference(store, project_id, ws.id)).style_ref, (await styleReference(store, project_id, ws.id)).style_ref_source], [media(5), 'media_style']);
});

test('the STYLE LINE is a field of the media_style node form', async () => {
  const { store, project_id } = await fixture();
  await submitForm(store, { project_id, kind: 'media_style', entries: [{ name: 'Gouache', style_line: 'Gouache, flat colour, matte.', time_points: [tp(1)] }] });
  const row = (await store.list('sa_nodes', { project_id, kind: 'media_style' })).find(n => n.name === 'Gouache');
  assert.equal(row.fields.style_line, 'Gouache, flat colour, matte.');
});

test('stripPeople drops every sentence that names a person and keeps the rest', () => {
  assert.equal(stripPeople('Brass lamps. Ren stands by the window. Iron stove.', ['Ren']), 'Brass lamps. Iron stove.');
  assert.equal(stripPeople('Renaissance frescoes on the ceiling.', ['Ren']), 'Renaissance frescoes on the ceiling.', 'whole words only');
  assert.equal(stripPeople('Julie waits.', ['Julie']), null);
  assert.equal(stripPeople('  ', ['Julie']), null);
});

test('a location slice is the full place (fields, description, sub-locations, contained props, fixtures, layout) with every person stripped', async () => {
  const { store, project_id } = await fixture();
  const out = await locationSlice(store, project_id, 'location_lantern_room');
  const s = out.slice;
  assert.equal(s.interior_exterior, 'interior');
  assert.equal(s.description, 'A round room at the top of the tower.');
  assert.equal(s.appearance, 'Brass lamps on the walls.');
  assert.deepEqual(s.fixtures, ['Oak table', 'Iron stove']);
  assert.deepEqual(s.sub_locations.map(x => x.node), ['location_stair']);
  assert.deepEqual(s.sub_locations[0].fixtures, ['Spiral stone steps']);
  assert.deepEqual(s.props.map(p => p.node), ['prop_lamp'], 'only props placed at this location; the owner is not carried');
  assert.doesNotMatch(JSON.stringify(out), /\bRen\b|\bJulie\b/, 'no person name anywhere in the slice');
  assert.ok(out.contents.includes('Object: Brass lamp (tarnished, lit)'));
  assert.ok(out.contents.includes('Sub-location: Stair'));
  assert.ok(out.contents.includes('Spiral stone steps'));
  assert.ok(!out.contents.some(t => /Julie|Ren/.test(t)));
  assert.equal(out.lighting, 'Brass lamps on the walls.', 'a place lit only in its appearance still has lighting');
  assert.equal(await locationSlice(store, project_id, 'character_ren'), null, 'a cast node is not a location');
  const subSlice = await locationSlice(store, project_id, 'location_stair');
  assert.ok(subSlice.slice.parent_slice, 'sub-location carries its parent_slice on the outside');
  assert.equal(subSlice.slice.parent_slice.parents[0].node, 'location_lantern_room');
  assert.ok(subSlice.contents.some(t => t.startsWith('Surrounding parent environment (Lantern room):')));
});

test('an identity maps CHARACTER NAME, APPEARANCE, AGE, WARDROBE and NOTABLE MARK; an age variant keeps its own age and its base wardrobe', async () => {
  const { store, project_id } = await fixture();
  assert.deepEqual(await identityFields(store, project_id, 'character_ren'), {
    node: 'character_ren', character_name: 'Ren', appearance: 'age 34, dark hair, scar over left eye', age: 34,
    wardrobe: 'Navy coat: long wool coat', notable_mark: 'scar over left eye',
  });
  assert.deepEqual(await identityFields(store, project_id, 'character_ren_young'), {
    node: 'character_ren_young', character_name: 'Ren young', appearance: 'age 34, dark hair, scar over left eye', age: 19,
    wardrobe: 'Navy coat: long wool coat', notable_mark: null,
  });
  assert.equal(await identityFields(store, project_id, 'location_street'), null);
});

test('POST /internal/graph_fields: style reference, STYLE LINE, location slice or identity, for the owner only', async () => {
  const { store, project_id, user } = await fixture();
  const ws = await createWorkspace(store, { project_id, name: 'Film', output: 'film', media_style: 'media_style_ink_wash' });
  await linkMedia(store, { project_id, link_id: link(6), node: ws.id, media_id: media(6), role: 'style_ref', workspace_id: ws.id, slot: 'style_reference' });
  const call = (body, who = user.id) => handleInternal({ store, serviceToken: TOKEN },
    { method: 'POST', path: '/internal/graph_fields', headers: { authorization: 'Bearer ' + TOKEN, 'x-user-id': who }, body: { project_id, ...body } });

  const style = await call({ workspace_id: ws.id });
  assert.equal(style.status, 200);
  assert.deepEqual([style.body.media_style, style.body.style_ref, style.body.style_line], ['media_style_ink_wash', media(6), INK]);

  const location = await call({ workspace_id: ws.id, node: 'location_lantern_room' });
  assert.equal(location.body.style_ref, media(6));
  assert.equal(location.body.location.node, 'location_lantern_room');
  assert.ok(location.body.contents.includes('Oak table'));
  assert.doesNotMatch(JSON.stringify(location.body), /\bRen\b|\bJulie\b/);

  const cast = await call({ workspace_id: ws.id, node: 'character_ren' });
  assert.equal(cast.body.identity.age, 34);
  assert.equal(cast.body.identity.character_name, 'Ren');

  assert.equal((await call({ workspace_id: ws.id, node: 'no_such_node' })).status, 404);
  const stranger = await createUser(store, { name: 'Stranger' });
  assert.equal((await call({ workspace_id: ws.id }, stranger.id)).status, 404, 'another owner gets the same answer as a missing project');
});

test('board media (role board, slot director_board) is shown like any other: node galleries and time points keep it beside frames', () => {
  const graph = { nodes: [{ id: 'location_lantern_room', type: 'L4.LOCATION', label: 'Lantern room' }],
    timepoints: [{ id: tp(1), index: 0, label: 'Entering' }], edges: [] };
  const nodes = [{ id: 'location_lantern_room', kind: 'locations', time_points: [tp(1)], fields: {} }];
  const tps = [{ id: tp(1), cast: [] }];
  const asset = id => ({ media_id: media(id), status: 'ready', variant: 'clean', mime_type: 'image/webp', width: 1200, height: 675 });
  const media_ = [1, 2, 3, 4].map(asset);
  const previews = Object.fromEntries(media_.map(m => [m.media_id, 'https://cdn.invalid/' + m.media_id + '.webp']));
  const links = [
    { media_id: media(1), node: tp(1), role: 'frame', slot: 'frame', time_point: tp(1), variant: 'clean' },
    { media_id: media(2), node: tp(1), role: 'board', slot: 'storyboard', time_point: tp(1), variant: 'clean' },
    { media_id: media(3), node: 'location_lantern_room', role: 'reference', slot: 'director_board', variant: 'clean' },
    { media_id: media(4), node: 'location_lantern_room', role: 'board', slot: 'storyboard', variant: 'clean' },
  ];
  const data = decorateGraphMedia(graph, { media: media_, links, previews }, [], nodes, tps);
  const ids = list => list.map(x => x.media_id);
  assert.deepEqual(ids(data.nodes[0].media || []), [media(3), media(4)], 'director board and board links reach the node gallery');
  assert.ok(data.nodes[0].thumbnail_url);
  assert.deepEqual(ids(data.timepoints[0].media), [media(1), media(2)], 'the frame and the board are both time point media');
  assert.match(data.timepoints[0].thumbnail_url, /media_0{31}1\.webp/);
});

test('a place keeps its description when one clause names a person, and its bookkeeping notes never reach a prompt', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_place_words';
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_hall', kind: 'locations', name: 'the hall', fields: {
      appearance: 'Long room with oak benches and a stone hearth; it hosts Ren and the choir. Chairs stack at closing.',
      notes: 'mention time_point_0010: possibly the hall (location_hall) - not resolved: "INT. HALL"\nrefers_to time_point_0011: the hall (location_hall) - "INT. HALL"\nparent (Binding Round 1): room (location_room) - "in the room" at time_point_0010\nparent (Binding Round 1) candidate: location_other not kept\nThe hearth sits on the north wall.',
    } },
    { id: 'character_ren', kind: 'characters', name: 'Ren', fields: {} },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], time_points: [], ...n });
  const { slice, contents } = await locationSlice(store, P, 'location_hall');
  assert.equal(slice.appearance, 'Long room with oak benches and a stone hearth; Chairs stack at closing.');
  assert.equal(slice.layout_notes, 'The hearth sits on the north wall.');
  for (const tag of contents) assert.doesNotMatch(String(tag), /time_point_|Binding Round|location_hall|Ren\b/);
});

test('stripPeople cuts at a clause as well as a sentence', () => {
  assert.equal(stripPeople('Brass lamps; Ren waits. Iron stove.', ['Ren']), 'Brass lamps; Iron stove.');
});
