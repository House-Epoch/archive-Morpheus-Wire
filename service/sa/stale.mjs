// STALE - contract rule 11: stale follows born_from edges only, upward from the changed node.
// Arrow = child -> parent, so "upward" = every node that is (transitively) born from the changed node.
// Media sits above the DAG and never moves it; media staleness is read through stale_set by Morpheus Wire.

// ids of every node born (directly or transitively) from `changedId`, nearest first; edges only, nothing else
export async function dependentsOf(store, project_id, changedId) {
  const edges = await store.list('sa_edges', { project_id, status: 'resolved' });
  const children = new Map();
  for (const e of edges) { if (!children.has(e.parent_id)) children.set(e.parent_id, []); children.get(e.parent_id).push(e.child_id); }
  const out = [], seen = new Set([changedId]), queue = [changedId];
  while (queue.length) {
    for (const c of children.get(queue.shift()) || []) if (!seen.has(c)) { seen.add(c); out.push(c); queue.push(c); }
  }
  return out;
}

export async function propagateStale(store, project_id, changedId, reason = 'base changed') {
  const ids = await dependentsOf(store, project_id, changedId);
  for (const id of ids)
    await store.update('sa_nodes', { project_id, id }, { stale: true, stale_from: changedId, stale_reason: `${changedId}: ${reason}` });
  return ids;
}

export const clearStale = (store, project_id, id) =>
  store.update('sa_nodes', { project_id, id }, { stale: false, stale_from: null, stale_reason: null });

// SA -> MW stale_set(workspace_id) -> [{node, media_id, reason}]: stale nodes on the workspace's time points.
// media_id is null here: media rows live in Morpheus Wire, which joins them onto these nodes.
export async function staleSet(store, project_id, workspace_id) {
  const ws = await store.get('sa_workspaces', { project_id, id: workspace_id });
  if (!ws) throw new Error('NO_SUCH_WORKSPACE');
  const inWs = new Set(ws.time_points);
  return (await store.list('sa_nodes', { project_id, stale: true }, { order: 'id.asc' }))
    .filter(n => (n.time_points || []).some(tp => inWs.has(tp)))
    .map(n => ({ node: n.id, media_id: null, reason: n.stale_reason }));
}
