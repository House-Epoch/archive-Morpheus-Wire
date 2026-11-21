// NODE WRITES - create / update one node with its born_from edges and a version snapshot.
// Contract rule 13: FIRST WRITE WINS on graph nodes - an update names the version it read; a write against a
// stale version is rejected (the caller raises the flag). Every successful update makes its dependents stale.
import { levelOf } from './level_dag.mjs';
import { propagateStale, markMediaStale } from './stale.mjs';

const snapshot = n => ({ id: n.id, kind: n.kind, level: n.level, name: n.name, description: n.description, fields: n.fields,
  time_points: n.time_points, confidence: n.confidence, version: n.version });

async function writeEdges(store, project_id, child_id, edges) {
  await store.remove('sa_edges', { project_id, child_id });
  for (const e of edges) await store.insert('sa_edges', { project_id, child_id, relation: 'born_from', ...e });
}

export async function createNode(store, { project_id, id, kind, level = levelOf(kind), name, description = null, fields = {}, time_points = [], confidence = null, edges = [], written_by = 'system' }) {
  const node = await store.insert('sa_nodes', { project_id, id, kind, level, name, description, fields, time_points, confidence,
    version: 1, stale: false, stale_reason: null, stale_from: null, media: [] });
  await store.insert('sa_node_versions', { project_id, node_id: id, version: 1, data: snapshot(node), written_by });
  await writeEdges(store, project_id, id, edges);
  // edges that were waiting for this node as a parent are no longer pending
  for (const e of await store.list('sa_edges', { project_id, parent_id: id, status: 'pending' }))
    await store.update('sa_edges', e, { status: 'resolved', parent_kind: kind });
  return node;
}

// returns {node} on success or {conflict: current_version} when expected_version is not the current version
export async function updateNode(store, { project_id, id, expected_version, patch, edges, written_by = 'system', reason }) {
  const node = await store.update('sa_nodes', { project_id, id }, { ...patch, version: expected_version + 1 }, { version: expected_version });
  if (!node) {
    const cur = await store.get('sa_nodes', { project_id, id });
    return { conflict: cur ? cur.version : null };
  }
  await store.insert('sa_node_versions', { project_id, node_id: id, version: node.version, data: snapshot(node), written_by });
  if (edges) await writeEdges(store, project_id, id, edges);
  const why = reason || `changed to version ${node.version}`;
  const stale = await propagateStale(store, project_id, id, why);
  // the node's own media (and the frames it is in) were made from the old version; its base picture (a rebase link: the person's
  // own reference, or a picture chosen as the new base) is what the node is drawn from, not drawn from it, so a detail edit keeps it.
  // A media style's pictures (its style reference and the clean pick beside it) are the look itself: its style line is words read from
  // them, so a change to the words never makes them stale (a new picture replaces them instead).
  const lookPicture = l => node.kind === 'media_style' && (l.role === 'style_ref' || l.role === 'reference');
  await markMediaStale(store, project_id, [id], `${id}: ${why}`, { keep: l => l.rebase === true || lookPicture(l) });
  return { node, stale };
}

/**
 * Organic update: re-read the node, build the patch against its CURRENT version and write it; a lost race re-reads and
 * applies again until it lands. expected_version, when supplied, is only reported (rebased) and never refuses.
 * build(current) returns the patch, or null when nothing changes. edges may be a list or a function of the node.
 * returns {node, stale, rebased?, unchanged?} or {missing: true} when the node is gone.
 */
export async function updateNodeMerged(store, { project_id, id, build, edges, written_by = 'system', reason, expected_version }) {
  for (let attempt = 0; attempt < 100; attempt++) {
    const cur = await store.get('sa_nodes', { project_id, id });
    if (!cur) return { missing: true };
    const patch = build(cur);
    if (!patch) return { node: cur, stale: [], unchanged: true };
    const r = await updateNode(store, { project_id, id, expected_version: cur.version, patch, edges: typeof edges === 'function' ? edges(cur) : edges, written_by, reason });
    if (r.conflict === undefined) return { ...r, ...(Number.isInteger(expected_version) && expected_version !== cur.version ? { rebased: { expected_version, current_version: cur.version } } : {}) };
  }
  throw new Error('WRITE_CONTENTION');
}

export const nodeVersions = (store, project_id, node_id) =>
  store.list('sa_node_versions', { project_id, node_id }, { order: 'version.asc' });
