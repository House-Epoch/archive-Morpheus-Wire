// CAST LISTS: a cast node exposes identities[] (base + age variants) and each identity exposes states[] in the node read
// and in the navigator graph props. Storage stays as nodes. State media never becomes a dot icon (A12).
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitStateForm } from '../../service/sa/states.mjs';
import { linkMedia } from '../../service/sa/media.mjs';
import { readNode } from '../../service/sa/reads.mjs';
import { decorateGraphMedia, decorateCastIdentities } from '../../service/sdk/graph-media.mjs';

const at = ['time_point_0001', 'time_point_0002'];
const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');

test('story_atom_node: base cast shows identities[] with states[] lists; state links never become the icon', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const base = (await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Ren', time_points: at }] })).written[0].node;
  const age = (await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Ren older', identity_of: base, time_points: [at[1]] }] })).written[0].node;
  const s = await submitStateForm(store, { project_id, entries: [
    { of_node: base, differences: 'wet hair', time_points: [at[0]] },
    { of_node: base, differences: 'torn sleeve', time_points: [at[1]] },
    { of_node: age, differences: 'stooped', time_points: [at[0]] },
    { of_node: age, differences: 'grey beard', time_points: [at[1]] },
  ] });
  const [s1, s2, s3, s4] = s.written.map(w => w.node);
  await linkMedia(store, { project_id, link_id: link(1), node: base, media_id: media(1), role: 'icon' });
  await linkMedia(store, { project_id, link_id: link(2), node: age, media_id: media(2), role: 'reference' });
  await linkMedia(store, { project_id, link_id: link(3), node: s1, media_id: media(3), role: 'state' });

  const r = await readNode(store, project_id, base);
  assert.equal(r.node.identities.length, 2, 'base first, then one age identity');
  const [me, older] = r.node.identities;
  assert.deepEqual([me.id, me.is_base, me.icon_media_id, me.sheet_media_id], [base, true, media(1), null]);
  assert.deepEqual(me.states.map(x => x.id), [s1, s2]);
  assert.deepEqual(me.states.map(x => x.differences), ['wet hair', 'torn sleeve']);
  assert.deepEqual(me.states[0].media_ids, [media(3)], 'state media stays on the state');
  assert.deepEqual([older.id, older.is_base, older.icon_media_id, older.sheet_media_id, older.age], [age, false, null, media(2), null]);
  assert.deepEqual(older.states.map(x => x.id), [s3, s4]);
  assert.ok(me.states.every(x => x.confirmed === false), 'no CONFIRM STATES gate writes confirmed yet');
  assert.equal(me.icon_media_id === media(3) || older.icon_media_id === media(3), false, 'a state link is never an icon');
  const ageRead = await readNode(store, project_id, age);
  assert.equal('identities' in ageRead.node, false, 'an age identity is not itself a cast base');

  // C3 (enforced in code): a state built from another state is never a state node; it lands as a loose node
  const bad = await submitStateForm(store, { project_id, entries: [{ of_node: s1, differences: 'state from state', time_points: [at[1]] }] });
  assert.notEqual((await store.get('sa_nodes', { project_id, id: bad.written[0].node })).kind, 'state');
});

test('navigator graph: cast node props carry identities[] with states[]; dot icon never comes from a state', () => {
  const tp = [{ id: 'time_point_0001', index: 0 }, { id: 'time_point_0002', index: 1 }];
  const rows = [
    { id: 'character_ren', kind: 'characters', fields: {}, time_points: at },
    { id: 'character_ren_older', kind: 'characters', fields: { identity_of: 'character_ren' }, time_points: [at[1]] },
    { id: 'state_character_ren_1', kind: 'state', fields: { of_node: 'character_ren', differences: 'wet' }, time_points: [at[0]] },
    { id: 'state_character_ren_2', kind: 'state', fields: { of_node: 'character_ren', differences: 'torn' }, time_points: [at[1]] },
    { id: 'state_character_ren_older_3', kind: 'state', fields: { of_node: 'character_ren_older', differences: 'stooped' }, time_points: [at[0]] },
    { id: 'state_character_ren_older_4', kind: 'state', fields: { of_node: 'character_ren_older', differences: 'grey' }, time_points: [at[1]] },
    { id: 'character_bare', kind: 'characters', fields: {}, time_points: [] },
    { id: 'state_character_bare_1', kind: 'state', fields: { of_node: 'character_bare', differences: 'bloody' }, time_points: [] },
  ];
  const graph = { nodes: rows.map(r => ({ id: r.id, type: 'L4', label: r.id, props: { ...r.fields } })), timepoints: tp, edges: [] };
  const mk = (id, node, role, time_point = null) => ({ media_id: media(id), node, role, slot: role, variant: 'clean', time_point });
  const media_rows = [1, 2, 3, 4, 5, 6].map(id => ({ media_id: media(id), status: 'ready', variant: 'clean', mime_type: 'image/png', width: 512, height: 768 }));
  const previews = Object.fromEntries(media_rows.map(m => [m.media_id, 'https://cdn.invalid/' + m.media_id.slice(-2) + '.webp']));
  const links = [
    mk(1, 'character_ren', 'icon'),            // base icon
    mk(2, 'character_ren_older', 'reference'), // age identity sheet
    mk(3, 'state_character_ren_1', 'state'),   // state media: never the dot icon
    mk(4, 'state_character_ren_older_3', 'state'),
    mk(5, 'state_character_bare_1', 'state'),  // base has no image at all: the state gets no dot icon
    mk(6, 'state_character_ren_2', 'state'),
  ];
  decorateGraphMedia(graph, { media: media_rows, links, previews }, [], rows, []);
  decorateCastIdentities(graph, rows);   // the bridge's single call (after the media try)
  const node = id => graph.nodes.find(n => n.id === id);

  const ren = node('character_ren').props.identities;
  assert.deepEqual(ren.map(x => [x.id, x.is_base, x.icon_media_id, x.sheet_media_id]), [
    ['character_ren', true, media(1), null],
    ['character_ren_older', false, null, media(2)],
  ]);
  assert.deepEqual(ren[0].states.map(x => [x.id, x.media_ids]), [
    ['state_character_ren_1', [media(3)]],
    ['state_character_ren_2', [media(6)]],
  ]);
  assert.deepEqual(ren[1].states.map(x => x.id), ['state_character_ren_older_3', 'state_character_ren_older_4']);
  assert.equal(node('character_ren_older').props.identities, undefined, 'only base cast nodes carry identities[]');

  assert.match(node('character_ren').thumbnail_url, /\/01\.webp$/, 'cast icon = base icon');
  assert.match(node('state_character_ren_1').thumbnail_url, /\/01\.webp$/, 'state with only its own media falls back to the base icon');
  assert.match(node('state_character_ren_older_3').thumbnail_url, /\/02\.webp$/, 'age state falls back to the age identity sheet');
  assert.equal(node('state_character_bare_1').thumbnail_url, undefined, 'a state link never becomes the dot icon');
  for (const id of ['state_character_ren_1', 'state_character_ren_2', 'state_character_ren_older_3', 'state_character_ren_older_4', 'state_character_bare_1'])
    assert.doesNotMatch(node(id).thumbnail_url || '', /\/0[3456]\.webp$/, id + ' never shows a state image');
});

// REGRESSION (live shape, project "Loop Lead location pyramid julie v3", read 2026-10-24): a pre-graph cast row is
// kind 'characters', level 4, with fields {} or {notes, appearance}, no identity_of, and its own time points. The bridge
// maps it to graph type 'L4.CAST' (so the snapshot never contains the string "characters"), and decorateCastIdentities
// must still give it a base identities[] entry. Built exactly as bridge.graph() builds nodes.
test('regression: live cast row (kind characters, level 4, fields, no identity_of) gets a base identities[] entry', () => {
  const rows = [
    { id: 'character_evan_mercer', kind: 'characters', level: 4, name: 'EVAN MERCER', version: 2, stale: false, fields: {}, time_points: ['time_point_0005'], media: [] },
    { id: 'character_julie', kind: 'characters', level: 4, name: 'JULIE', version: 2, stale: false, fields: { appearance: 'auburn hair' }, time_points: ['time_point_0068'], media: [] },
    { id: 'state_character_evan_mercer_1', kind: 'state', level: 4, name: null, fields: { of_node: 'character_evan_mercer', differences: 'wet coat' }, time_points: ['time_point_0005'], media: [] },
  ];
  const graph = { project: {}, timepoints: [], edges: [], nodes: rows.map(n => ({
    id: n.id, type: 'L' + n.level + '.' + ({ characters: 'CAST', locations: 'LOCATION', props: 'PROP', beats: 'BEAT' }[n.kind] || n.kind.toUpperCase()),
    label: n.name || n.id, props: { ...n.fields, version: n.version, stale: n.stale },
  })) };
  decorateCastIdentities(graph, rows);
  const evan = graph.nodes.find(n => n.id === 'character_evan_mercer');
  assert.equal(evan.type, 'L4.CAST');
  const [base] = evan.props.identities;
  assert.deepEqual([base.id, base.name, base.is_base, base.sheet_media_id, base.icon_media_id], ['character_evan_mercer', 'EVAN MERCER', true, null, null],
    'a cast row with no media still shows its base identity');
  assert.deepEqual(base.states.map(x => x.id), ['state_character_evan_mercer_1'], 'its state row is listed under the base');
  assert.equal(graph.nodes.find(n => n.id === 'character_julie').props.identities[0].name, 'JULIE');
  assert.equal(graph.nodes.find(n => n.id === 'state_character_evan_mercer_1').props.identities, undefined, 'a state row is never a cast base');
});
