// Story Atom graph helpers. Same document shape as the desktop app's graph/project_graph.json:
// { schema, nodes: [{ cid, type, wave, authored_by, fields, body }], edges: [{ from_cid, to_cid, type, authored_by, evidence }] }
// Since v0.6 the canonical graph lives in the scoped story tables; this document is their export and adds
// scope, node_id, version and a read-only fields.media_id (the primary thumbnail) to each node.
import { KINDS, atomClass, bandOf, isKind } from './vault/kinds.js';
export { atomClass };

export const GRAPH_SCHEMA = 'storyatom.graph/v1.5';
export const GRAPH_PATH = 'graph/project_graph.json';
export const CID = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$/;

const WAVES = {
  1: ['syn', 'aes', 'vis', 'cul', 'spc'],
  2: ['cast', 'age', 'loc', 'subloc', 'prop', 'mode'],
  2.5: ['dlg'],
  3: ['chr', 'lane', 'rel', 'fac', 'nar', 'ke', 'cfl', 'thm', 'lore'],
  3.2: ['dlgx'],
  3.5: ['arc', 'vw', 'mov', 'state', 'state_trigger', 'xtr', 'crd'],
  4: ['scene', 'page', 'cut', 'beat', 'evt', 'panel', 'frame'],
  8: ['media', 'image', 'sound', 'video', 'comic_page'],
};
const WAVE_OF = Object.fromEntries(Object.entries(WAVES).flatMap(([wave, types]) => types.map(t => [t, Number(wave)])));
// Vault kinds take their level. Types that already have a desktop wave (prop, arc, sound) keep it; a vault write stores fields.level.
for (const [kind, spec] of Object.entries(KINDS)) if (WAVE_OF[kind] == null) WAVE_OF[kind] = spec.level;

// The desktop graph's categories: storyGraph.ts GRAPH_CATEGORIES (Electron origin/main 49b5ca9); anything unlisted is World.
// One cloud addition: the wave-4 units (scene, page, cut, beat, evt, panel, frame), which the desktop graph never draws,
// stay with Story so existing projects keep their grouping.
const GRAPH_CATEGORIES = {
  Characters: ['cast', 'age', 'state', 'state_trigger', 'xtr', 'crd', 'arc'],
  Places: ['loc', 'subloc', 'cho'],
  Props: ['prop', 'mode'],
  World: ['syn', 'aes', 'vis', 'cul', 'spc', 'lore', 'fac'],
  Story: ['chr', 'lane', 'nar', 'ke', 'cfl', 'thm', 'rel', 'mov', 'vw', 'scene', 'page', 'cut', 'beat', 'evt', 'panel', 'frame'],
  Dialogue: ['dlg', 'dlgx', 'speech_tag'],
};
const CATEGORY_OF = Object.fromEntries(Object.entries(GRAPH_CATEGORIES).flatMap(([category, types]) => types.map(t => [t, category])));
export const CATEGORIES = ['Characters', 'Places', 'Props', 'World', 'Story', 'Dialogue'];
// Leftover v1.5 types keep the desktop's bands; vault kinds take theirs from the skeleton (vault/kinds.js).
export const categoryOf = type => CATEGORY_OF[type] || (isKind(type) ? bandOf(type) : null) || 'World';
export const labelOf = node => node.fields?.name || node.fields?.title || node.title || node.cid;
export const mediaOf = node => node.fields?.media_id || null;

const invalid = message => Object.assign(Error(message), { status: 400, category: 'invalid_input' });
const edgeKey = e => e.from_cid + '\u0000' + e.to_cid + '\u0000' + (e.type || 'related_to');

export const emptyGraph = () => ({ schema: GRAPH_SCHEMA, nodes: [], edges: [] });

export function normalize(doc) {
  if (!doc || typeof doc !== 'object') return emptyGraph();
  const nodes = Array.isArray(doc.nodes) ? doc.nodes : Object.entries(doc.nodes || {}).map(([cid, n]) => ({ cid, ...n }));
  const edges = Array.isArray(doc.edges) ? doc.edges : Object.values(doc.edges || {});
  return { ...doc, schema: doc.schema || GRAPH_SCHEMA, nodes: nodes.map(n => ({ ...n, fields: n.fields || {} })), edges };
}

export function view(graph) {
  const degree = new Map();
  for (const e of graph.edges) for (const cid of [e.from_cid, e.to_cid]) degree.set(cid, (degree.get(cid) || 0) + 1);
  const nodes = graph.nodes.map(n => ({
    cid: n.cid, scope: n.scope ?? null, node_id: n.node_id ?? null, version: n.version ?? null, is_stale: Boolean(n.is_stale),
    type: n.type, wave: n.wave ?? WAVE_OF[n.type] ?? null, category: categoryOf(n.type), label: labelOf(n),
    media_id: mediaOf(n), links: degree.get(n.cid) || 0, summary: typeof n.body === 'string' ? n.body.slice(0, 160) : null,
    // Timeline position when the author set one; otherwise the inspector keeps graph order.
    order: Number.isFinite(n.fields?.order) ? n.fields.order : Number.isFinite(n.fields?.sequence) ? n.fields.sequence : null,
  }));
  const counts = Object.fromEntries(CATEGORIES.map(c => [c, nodes.filter(n => n.category === c).length]));
  // Scopes ride along when present, so scene_0001 in the comic and in the trailer stay apart.
  const edges = graph.edges.map(e => ({ from_cid: e.from_cid, to_cid: e.to_cid, type: e.type || 'related_to',
    ...(e.from_scope ? { from_scope: e.from_scope } : {}), ...(e.to_scope ? { to_scope: e.to_scope } : {}), ...(e.derived ? { derived: true } : {}) }));
  return { nodes, edges, counts };
}

// Upserts one node and its outgoing edges, like the desktop's morpheus_graph_node / chat graph_node action.
// A field set to null is removed.
export function upsertNode(graph, { cid, type, fields = {}, body, edges = [] }, author = 'chat') {
  if (!CID.test(cid || '')) throw invalid('invalid_cid');
  let node = graph.nodes.find(n => n.cid === cid);
  const created = !node;
  if (created) {
    if (!type) throw invalid('node_type_required');
    node = { cid, type, wave: WAVE_OF[type] ?? null, authored_by: author, fields: {} };
    graph.nodes.push(node);
  } else if (type && type !== node.type) {
    // A node's type never changes within its identity (docs/contracts/node-identity.md).
    throw Object.assign(Error('TYPE_IMMUTABLE'), { status: 409, category: 'invalid_input', details: { cid, scope: node.scope ?? null, stored_type: node.type, requested_type: type } });
  }
  for (const [key, value] of Object.entries(fields)) {
    if (value === null) delete node.fields[key];
    else node.fields[key] = value;
  }
  if (body !== undefined) node.body = body;
  const known = new Set(graph.edges.map(edgeKey));
  for (const e of edges) {
    const edge = { from_cid: cid, to_cid: e.to_cid, type: e.type || 'related_to', authored_by: author };
    if (!CID.test(edge.to_cid || '')) throw invalid('invalid_cid');
    if (!known.has(edgeKey(edge))) { graph.edges.push(edge); known.add(edgeKey(edge)); }
  }
  return { graph, created };
}

export function removeNodes(graph, cids) {
  const gone = new Set(cids);
  graph.nodes = graph.nodes.filter(n => !gone.has(n.cid));
  graph.edges = graph.edges.filter(e => !gone.has(e.from_cid) && !gone.has(e.to_cid));
  return graph;
}

export function linkMedia(graph, cid, assetId) {
  const node = graph.nodes.find(n => n.cid === cid);
  if (!node) throw Object.assign(Error('not_found'), { status: 404 });
  if (assetId) node.fields.media_id = assetId;
  else delete node.fields.media_id;
  return graph;
}

// The verification step of the guided loop: what would break a save or leave a frame empty.
export function check(graph, media = []) {
  const issues = [];
  const cids = new Set();
  // Identity is (cid, scope): a comic and a feature may each hold scene_0001.
  const identities = new Set();
  for (const n of graph.nodes) {
    const identity = n.cid + '|' + (n.scope ?? '');
    if (identities.has(identity)) issues.push({ kind: 'duplicate_cid', cid: n.cid });
    identities.add(identity);
    cids.add(n.cid);
    if (!n.type) issues.push({ kind: 'missing_type', cid: n.cid });
  }
  for (const e of graph.edges) {
    if (!cids.has(e.from_cid) || !cids.has(e.to_cid)) issues.push({ kind: 'dangling_edge', from_cid: e.from_cid, to_cid: e.to_cid });
  }
  const assets = new Map(media.map(a => [a.asset_id, a]));
  for (const n of graph.nodes) {
    const id = mediaOf(n);
    if (!id) continue;
    const asset = assets.get(id);
    if (!asset) issues.push({ kind: 'missing_media', cid: n.cid, media_id: id });
    else if (asset.status !== 'ready') issues.push({ kind: 'media_not_ready', cid: n.cid, media_id: id });
  }
  return issues;
}

// Only structural problems stop a save; media findings are for verify_workspace to report.
export function assertSavable(graph) {
  const blocking = check(graph).filter(i => i.kind === 'dangling_edge' || i.kind === 'duplicate_cid');
  if (blocking.length) throw invalid(blocking[0].kind);
}

const entry = n => ({ cid: n.cid, label: labelOf(n), media_id: mediaOf(n) });
// By atom class, so a vault character and a leftover cast node are both cast.
const ofClass = (graph, classes, extra = []) => graph.nodes.filter(n => classes.includes(atomClass(n.type)) || extra.includes(n.type));
const ofTypes = (graph, classes, extra) => ofClass(graph, classes, extra).map(entry);

// Mirrors the desktop's morpheus_get_project_context: cast, locations, props, scenes and beats.
export function context(graph) {
  return {
    cast: ofTypes(graph, ['character']),
    locations: ofTypes(graph, ['location'], ['subloc']),
    props: ofTypes(graph, ['prop']),
    scenes: ofTypes(graph, ['scene']),
    beats: ofTypes(graph, ['beat']),
    themes: ofTypes(graph, ['theme']),
    points: ofTypes(graph, ['point']),
  };
}

// Mirrors morpheus_generate_story_bible: one document per entity class plus a summary.
export function bible(graph) {
  const full = (classes, extra) => ofClass(graph, classes, extra).map(n => ({ cid: n.cid, name: labelOf(n), fields: n.fields, body: n.body ?? null }));
  const synopsis = graph.nodes.find(n => n.type === 'syn') || graph.nodes.find(n => n.type === 'span' && n.fields?.root === true);
  return {
    schema: 'morpheus.bible/v1',
    cast: full(['character']),
    locations: full(['location'], ['subloc']),
    props: full(['prop']),
    summary: {
      synopsis: synopsis ? synopsis.body ?? labelOf(synopsis) : null,
      counts: view(graph).counts,
      nodes: graph.nodes.length,
      edges: graph.edges.length,
    },
  };
}
