import { test } from 'node:test';
import assert from 'node:assert/strict';
import { assertSavable, bible, categoryOf, check, context, emptyGraph, linkMedia, normalize, removeNodes, upsertNode, view } from '../src/core/graph.js';

test('upsert mirrors the desktop graph_node action', () => {
  const g = emptyGraph();
  assert.equal(upsertNode(g, { cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } }).created, true);
  upsertNode(g, { cid: 'loc_harbor', type: 'loc', fields: { name: 'Harbor' }, edges: [{ to_cid: 'cast_ren', type: 'appears_in' }] });
  assert.equal(upsertNode(g, { cid: 'cast_ren', fields: { age: 30, name: null } }).created, false);
  upsertNode(g, { cid: 'loc_harbor', edges: [{ to_cid: 'cast_ren', type: 'appears_in' }] });
  assert.deepEqual(g.nodes[0].fields, { age: 30 });
  assert.equal(g.nodes[0].wave, 2);
  assert.equal(g.edges.length, 1);
  assert.throws(() => upsertNode(g, { cid: 'new_one' }), /node_type_required/);
  assert.throws(() => upsertNode(g, { cid: '../bad', type: 'cast' }), /invalid_cid/);
});

test('views, media links and verification', () => {
  const g = normalize({ nodes: { cast_ren: { type: 'cast', fields: { name: 'Ren' } }, scene_one: { type: 'scene', fields: { title: 'Opening' } } }, edges: [{ from_cid: 'cast_ren', to_cid: 'scene_one', type: 'participates_in' }] });
  linkMedia(g, 'cast_ren', 'a1');
  const v = view(g);
  assert.deepEqual(v.nodes.map(n => [n.label, n.category, n.media_id, n.links]), [['Ren', 'Characters', 'a1', 1], ['Opening', 'Story', null, 1]]);
  assert.deepEqual(check(g, [{ asset_id: 'a1', status: 'pending' }]).map(i => i.kind), ['media_not_ready']);
  assert.deepEqual(check(g, []).map(i => i.kind), ['missing_media']);
  assert.deepEqual(check(g, [{ asset_id: 'a1', status: 'ready' }]), []);
  g.edges.push({ from_cid: 'cast_ren', to_cid: 'missing' });
  assert.throws(() => assertSavable(g), /dangling_edge/);
  removeNodes(g, ['scene_one']);
  assert.deepEqual(g.edges.map(e => e.to_cid), ['missing']);
  assert.doesNotThrow(() => { g.edges = []; assertSavable(g); });
  assert.throws(() => linkMedia(g, 'nope', 'a1'), /not_found/);
});

test('project context and story bible', () => {
  const g = emptyGraph();
  for (const [cid, type, name] of [['cast_ren', 'cast', 'Ren'], ['loc_bay', 'loc', 'Bay'], ['prop_key', 'prop', 'Key'], ['scene_a', 'scene', 'A'], ['syn_main', 'syn', 'Main']]) upsertNode(g, { cid, type, fields: { name } });
  g.nodes.find(n => n.cid === 'syn_main').body = 'A story.';
  const c = context(g);
  assert.deepEqual([c.cast.length, c.locations.length, c.props.length, c.scenes.length], [1, 1, 1, 1]);
  const b = bible(g);
  assert.equal(b.summary.synopsis, 'A story.');
  assert.equal(b.cast[0].name, 'Ren');
});

test('categories follow the desktop GRAPH_CATEGORIES; edge scopes survive the view', () => {
  const pairs = [['arc', 'Characters'], ['state_trigger', 'Characters'], ['xtr', 'Characters'], ['crd', 'Characters'], ['cho', 'Places'], ['spc', 'World'],
    ['lore', 'World'], ['fac', 'World'], ['cul', 'World'], ['rel', 'Story'], ['thm', 'Story'], ['mov', 'Story'], ['vw', 'Story'], ['speech_tag', 'Dialogue'],
    ['scene', 'Story'], ['beat', 'Story'], ['something_new', 'World']];
  assert.deepEqual(pairs.map(([t]) => [t, categoryOf(t)]), pairs);
  const g = normalize({ nodes: [{ cid: 'scene_0001', scope: 'comic', type: 'scene' }, { cid: 'scene_0001', scope: 'trailer', type: 'scene' }, { cid: 'chr_0001', type: 'chr' }],
    edges: [{ from_cid: 'scene_0001', from_scope: 'comic', to_cid: 'chr_0001', type: 'cites', derived: true }, { from_cid: 'scene_0001', from_scope: 'trailer', to_cid: 'chr_0001', type: 'cites', derived: true }] });
  const v = view(g);
  assert.deepEqual(v.edges.map(e => e.from_scope), ['comic', 'trailer']);
  assert.deepEqual(v.nodes.map(n => n.scope), ['comic', 'trailer', null]);
  assert.deepEqual(check(g), []);
});
