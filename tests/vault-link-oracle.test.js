import test from 'node:test';
import assert from 'node:assert/strict';
import { auditVaultLinks } from './support/vault-link-oracle.mjs';

const project = '11111111-1111-4111-8111-111111111111';
function fixture() {
  const nodes = [
    { node_id: 'n1', cid: 'span_root', atom_class: 'span', fields: { level: 1, root: true } },
    { node_id: 'n2', cid: 'point_0001', atom_class: 'point', fields: { level: 1, order: 1, during: ['span_root'] } },
    { node_id: 'n3', cid: 'tone_warm', atom_class: 'tone', fields: { level: 2, during: ['span_root'], depends_on: ['span_root'] } },
    { node_id: 'n4', cid: 'world_harbor', atom_class: 'world', fields: { level: 3, during: ['span_root'], depends_on: ['tone_warm'] } },
    { node_id: 'n5', cid: 'character_ren', atom_class: 'character', fields: { level: 4, at: ['point_0001'], depends_on: ['world_harbor'] } },
    { node_id: 'n6', cid: 'wardrobe_coat', atom_class: 'wardrobe', fields: { level: 5, at: ['point_0001'], depends_on: ['character_ren'] } },
    { node_id: 'n7', cid: 'dialogue_arrival', atom_class: 'dialogue', fields: { level: 6, at: ['point_0001'], depends_on: ['character_ren', 'wardrobe_coat'] } },
  ].map(n => ({ project_id: project, scope: null, ...n }));
  // Explicit edges are deliberately independent of the oracle's derivation.
  const rows = [
    ['n2','n1','belongs_to'], ['n3','n1','belongs_to'], ['n3','n1','depends_on'],
    ['n4','n1','belongs_to'], ['n4','n3','depends_on'], ['n5','n2','participates_in'],
    ['n5','n4','depends_on'], ['n6','n2','participates_in'], ['n6','n5','depends_on'],
    ['n7','n5','depends_on'], ['n7','n6','depends_on'],
  ];
  const edges = rows.map(([from_node_id, to_node_id, type], i) => ({
    edge_id: 'e' + i, project_id: project, from_node_id, to_node_id, type, derived: true, derived_from: from_node_id,
  }));
  return full({ project_id: project, complete: true, nodes, edges });
}
function full(s) { return { ...s, total_nodes: s.nodes.length, total_edges: s.edges.length }; }
function codes(s) { return auditVaultLinks(full(s)).issues.map(i => i.code); }
function edge(s, from, to, type = 'depends_on') {
  s.edges.push({ edge_id: 'added-' + s.edges.length, project_id: project, from_node_id: from, to_node_id: to, type, derived: true, derived_from: from });
}

test('complete six-level fixture has resolvable links and non-mutating backlinks', () => {
  const s = fixture(), before = structuredClone(s), result = auditVaultLinks(s);
  assert.equal(result.ok, true); assert.deepEqual(result.issues, []);
  assert.deepEqual(result.counts, { nodes: 7, edges: 11 });
  assert.ok(result.incoming.get('n5').some(e => e.from_node_id === 'n7'));
  assert.ok(result.outgoing.get('n7').some(e => e.to_node_id === 'n5'));
  assert.ok(!result.outgoing.get('n5').some(e => e.to_node_id === 'n7'));
  assert.deepEqual(s, before);
});
test('refuses partial or truncated results rather than treating counts as proof', () => {
  for (const patch of [{ complete: false }, { truncated: true }, { has_more: true }, { total_nodes: 8 }, { total_edges: 12 }])
    assert.throws(() => auditVaultLinks({ ...fixture(), ...patch }), /complete/);
});
test('detects dangling stored edges and unresolved declared pointers', () => {
  const s = fixture(); s.nodes = s.nodes.filter(n => n.node_id !== 'n5');
  assert.ok(codes(s).includes('DANGLING_EDGE')); assert.ok(codes(s).includes('UNRESOLVED_POINTER'));
});
test('rejects a cross-project node even when the pointer cid matches', () => {
  const s = fixture(); s.nodes[4].project_id = 'another-project';
  assert.ok(codes(s).includes('CROSS_PROJECT_NODE')); assert.ok(codes(s).includes('UNRESOLVED_POINTER'));
});
test('rejects cross-project edges', () => {
  const s = fixture(); s.edges[0].project_id = 'another-project'; assert.ok(codes(s).includes('CROSS_PROJECT_EDGE'));
});
test('detects duplicate identity, duplicate pointers, and duplicate edge', () => {
  const s = fixture(); s.nodes.push(structuredClone(s.nodes[0]));
  s.nodes[6].fields.depends_on.push('character_ren'); s.edges.push(structuredClone(s.edges[0]));
  for (const code of ['DUPLICATE_NODE_IDENTITY', 'DUPLICATE_POINTER', 'DUPLICATE_EDGE']) assert.ok(codes(s).includes(code));
});
test('dependency removal must remove the derived edge too', () => {
  const s = fixture(); s.nodes[6].fields.depends_on = ['character_ren'];
  assert.ok(codes(s).includes('OBSOLETE_ENVELOPE_EDGE'));
  s.edges = s.edges.filter(e => !(e.from_node_id === 'n7' && e.to_node_id === 'n6'));
  assert.equal(auditVaultLinks(full(s)).ok, true);
});
test('missing derived edge and wrong provenance are detected', () => {
  const s = fixture(); s.edges.shift(); s.edges[0].derived_from = 'n7';
  assert.ok(codes(s).includes('MISSING_ENVELOPE_EDGE')); assert.ok(codes(s).includes('ENVELOPE_EDGE_PROVENANCE'));
});
test('unresolved dependencies and forward-level dependencies are detected', () => {
  const s = fixture(); s.nodes[4].fields.unresolved = true; s.nodes[0].fields.depends_on = ['dialogue_arrival']; edge(s, 'n1', 'n7');
  assert.ok(codes(s).includes('DEPENDENCY_ON_UNRESOLVED')); assert.ok(codes(s).includes('INVALID_DEPENDENCY_LEVEL'));
});
test('L6 cannot depend on L6, even with valid stored edges', () => {
  const s = fixture(); s.nodes.push({ ...structuredClone(s.nodes[6]), node_id: 'n8', cid: 'dialogue_reply', fields: { level: 6, at: ['point_0001'], depends_on: ['dialogue_arrival'] } });
  edge(s, 'n8', 'n7'); assert.ok(codes(s).includes('INVALID_DEPENDENCY_LEVEL'));
});
test('detects same-level dependency cycles rather than adding reverse links', () => {
  const s = fixture(); s.nodes[0].fields.depends_on = ['point_0001']; s.nodes[1].fields.depends_on = ['span_root'];
  edge(s, 'n1', 'n2'); edge(s, 'n2', 'n1'); assert.ok(codes(s).includes('DEPENDENCY_CYCLE'));
});
test('peer links are not dependency cycles', () => {
  const s = fixture(); s.nodes[4].fields.relates_to = ['wardrobe_coat']; s.nodes[5].fields.depends_on = [];
  s.nodes[5].fields.relates_to = ['character_ren']; s.edges = s.edges.filter(e => !(e.from_node_id === 'n6' && e.type === 'depends_on'));
  edge(s, 'n5', 'n6', 'relates_to'); edge(s, 'n6', 'n5', 'relates_to'); assert.equal(auditVaultLinks(full(s)).ok, true);
});
test('time pointers require points or spans as appropriate', () => {
  const s = fixture(); s.nodes[6].fields.at = ['character_ren']; s.nodes[2].fields.during = ['point_0001'];
  assert.ok(codes(s).includes('AT_TARGET_NOT_POINT')); assert.ok(codes(s).includes('DURING_TARGET_NOT_SPAN'));
});
test('shared vault pointers do not guess a same-cid node in a medium scope', () => {
  const s = fixture(); s.nodes[4].scope = 'trailer';
  assert.ok(codes(s).includes('SCOPED_VAULT_NOTE')); assert.ok(codes(s).includes('UNRESOLVED_POINTER'));
});
test('does not infer atom class from cid or type', () => {
  const s = fixture(); delete s.nodes[4].atom_class; s.nodes[4].type = 'character';
  assert.ok(codes(s).includes('MISSING_ATOM_CLASS'));
});
test('unrelated production scopes with equal cid keep distinct identities', () => {
  const s = fixture();
  for (const scope of ['trailer', 'comic']) s.nodes.push({ project_id: project, node_id: scope, cid: 'scene_intro', scope, fields: {} });
  assert.equal(auditVaultLinks(full(s)).ok, true);
});

test('unlisted authored dependencies cannot hide outside the envelope', () => {
  const s = fixture(); edge(s, 'n7', 'n1');
  Object.assign(s.edges.at(-1), { derived: false, derived_from: null });
  assert.ok(codes(s).includes('UNDECLARED_ENVELOPE_EDGE'));
});
test('rejects invented provenance even when both edge endpoints exist', () => {
  const s = fixture(); s.edges[0].derived_from = 'missing';
  assert.ok(codes(s).includes('DANGLING_DERIVED_FROM'));
});
test('malformed pointer arrays are diagnostic failures', () => {
  const s = fixture(); s.nodes[5].fields.at = 'point_0001';
  assert.ok(codes(s).includes('INVALID_POINTER_ARRAY'));
});

test('malformed level fields cannot hide vault pointers or return a false pass', () => {
  for (const level of ['4', 7, -1, 0, null]) {
    const s = fixture(); s.nodes[4].fields.level = level;
    assert.ok(codes(s).includes('INVALID_VAULT_LEVEL'), `level: ${String(level)}`);
  }
  // Legitimate production rows have no vault-level field.
  const production = fixture();
  production.nodes.push({ project_id: project, node_id: 'media', cid: 'scene_intro', scope: 'trailer', fields: {} });
  assert.equal(auditVaultLinks(full(production)).ok, true);
});
test('malformed peer pointer yields diagnostics without throwing', () => {
  const s = fixture(); s.nodes[6].fields.relates_to = { includes: true };
  const result = auditVaultLinks(full(s));
  assert.equal(result.ok, false);
  assert.ok(result.issues.some(i => i.code === 'INVALID_POINTER_ARRAY'));
});
test('aggregate pointer count and characters are bounded before an audit can pass', () => {
  const count = fixture(); count.nodes[5].fields.at = Array(50_001).fill('point_0001');
  assert.throws(() => auditVaultLinks(full(count)), /pointer budget exceeded/);
  const chars = fixture(); chars.nodes[5].fields.at = ['x'.repeat(4_000_001)];
  assert.throws(() => auditVaultLinks(full(chars)), /pointer budget exceeded/);
});
test('unexpected dialogue participation is not mistaken for a legitimate time binding', () => {
  const s = fixture(); edge(s, 'n7', 'n2', 'participates_in');
  assert.ok(codes(s).includes('OBSOLETE_ENVELOPE_EDGE'));
});
test('perspective participation is conditionally accepted only for an explicit at pointer', () => {
  const s = fixture();
  s.nodes.push({ project_id: project, node_id: 'n8', cid: 'perspective_audience', scope: null,
    atom_class: 'perspective', fields: { level: 5, at: ['point_0001'] } });
  edge(s, 'n8', 'n2', 'participates_in');
  assert.equal(auditVaultLinks(full(s)).ok, true);
  edge(s, 'n8', 'n4', 'participates_in');
  assert.ok(codes(s).includes('OBSOLETE_ENVELOPE_EDGE'));
});

test('perspective at-link provenance is checked when the optional edge exists', () => {
  const s = fixture();
  s.nodes.push({ project_id: project, node_id: 'n8', cid: 'perspective_audience', scope: null,
    atom_class: 'perspective', fields: { level: 5, at: ['point_0001'] } });
  edge(s, 'n8', 'n2', 'participates_in');
  const e = s.edges.at(-1);
  e.derived = false;
  e.derived_from = null;
  assert.ok(codes(s).includes('ENVELOPE_EDGE_PROVENANCE'));
  e.derived = true;
  e.derived_from = 'n5';
  assert.ok(codes(s).includes('ENVELOPE_EDGE_PROVENANCE'));
  e.derived_from = 'n8';
  assert.equal(auditVaultLinks(full(s)).ok, true);
});
