// STALE - contract rule 11: stale follows born_from edges only, upward from the changed node.
// Arrow = child -> parent, so "upward" = every node that is (transitively) born from the changed node.
// Media sits above the DAG and never moves it. A node's media links (handed over by Morpheus Wire through link_media)
// are marked stale when the node's base changes: its own change, a rebase, or a parent change reaching it.
// Frames and clips hang on their original time point (snap-back), so they go stale with any node present there.
// stale_set(workspace) reads the stale current links, scoped to the workspace.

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

// "current" link = the newest for the same role / slot / workspace / time point; older ones are version history.
// The slot keeps assets of one role apart (location_draft and location_final are both top-down references; a turnaround's
// crops are all references). A rebase link supersedes every older link of its role + slot on that node.
export const linkKey = l => [l.role, l.slot || '', l.workspace_id || '', l.time_point || '', l.node || ''].join('|');
export function currentLinks(media = []) {
  const last = new Map();
  for (const l of media) if (!l.superseded) last.set(linkKey(l), l);
  return [...last.values()];
}
const markLinks = (media = [], reason, keep = () => false) => {
  const current = new Set(currentLinks(media));
  let changed = false;
  const next = media.map(l => {
    if (!current.has(l) || keep(l) || l.stale) return l;
    changed = true;
    return { ...l, stale: true, stale_reason: reason };
  });
  return changed ? next : null;
};

// Is this location the place, or a sublocation inside it?
const withinPlace = (location, place, byId) => {
  const seen = new Set();
  for (let at = location; at && !seen.has(at); at = byId.get(at)?.fields?.parent) {
    if (at === place) return true;
    seen.add(at);
  }
  return false;
};
// time points where a node appears: its own time_points plus TIME POINT rows that list it (cast, location or a sublocation of it, props)
const appearsAt = (node, tps, byId = new Map()) => new Set([...(node.time_points || []),
  ...tps.filter(t => withinPlace(t.location, node.id, byId) || (t.cast || []).includes(node.id) || (t.props || []).includes(node.id)).map(t => t.id)]);

/**
 * Mark the current media of these nodes stale, and the frames/clips/boards on every time point they appear at.
 * keep(link) spares a link (the rebase link that is the new base). Returns the number of links marked.
 */
export async function markMediaStale(store, project_id, nodeIds, reason, { keep = () => false } = {}) {
  if (!nodeIds.length) return 0;
  const ids = new Set(nodeIds);
  const [nodes, tps] = await Promise.all([store.list('sa_nodes', { project_id }), store.list('sa_time_points', { project_id })]);
  let marked = 0;
  const touched = new Set(), byId = new Map(nodes.map(n => [n.id, n]));
  for (const n of nodes.filter(x => ids.has(x.id))) {
    const next = markLinks(n.media, reason, keep);
    if (next) { marked += next.filter((l, i) => l !== n.media[i]).length; await store.update('sa_nodes', { project_id, id: n.id }, { media: next }); }
    for (const tp of appearsAt(n, tps, byId)) touched.add(tp);
  }
  for (const t of tps.filter(x => touched.has(x.id))) {
    const next = markLinks(t.media, reason, keep);
    if (next) { marked += next.filter((l, i) => l !== t.media[i]).length; await store.update('sa_time_points', { project_id, id: t.id }, { media: next }); }
  }
  return marked;
}

// Media made from a world or scene that was edited. The graph did not change, so no node goes stale: only what the old
// version made. A place: the named slots on it, and the frames, clips and boards where it appears. A scene: those on its time points.
const MADE_ON_TIME_POINTS = new Set(['frame', 'clip', 'board']);
export async function markChangedMedia(store, { project_id, node, slots = [], time_points = [], reason }) {
  let marked = 0;
  const keep = l => !(slots.includes(l.slot) || MADE_ON_TIME_POINTS.has(l.role));
  if (node) marked += await markMediaStale(store, project_id, [node], reason, { keep });
  for (const id of time_points) {
    const t = await store.get('sa_time_points', { project_id, id });
    const next = t && markLinks(t.media, reason, keep);
    if (next) { marked += next.filter((l, i) => l !== t.media[i]).length; await store.update('sa_time_points', { project_id, id }, { media: next }); }
  }
  return { marked };
}

export async function propagateStale(store, project_id, changedId, reason = 'base changed') {
  const ids = await dependentsOf(store, project_id, changedId);
  const why = `${changedId}: ${reason}`;
  for (const id of ids)
    await store.update('sa_nodes', { project_id, id }, { stale: true, stale_from: changedId, stale_reason: why });
  await markMediaStale(store, project_id, ids, why);
  return ids;
}

export const clearStale = (store, project_id, id) =>
  store.update('sa_nodes', { project_id, id }, { stale: false, stale_from: null, stale_reason: null });

/**
 * SA -> MW stale_set(workspace_id) -> [{node, media_id, reason}], scoped to the workspace's time points:
 * - every stale current media link of a node that appears there (core links, or links of this workspace)
 * - every stale frame / clip / board on the workspace's time points (links of this workspace or core)
 * - a stale node with nothing linked yet: one item with media_id null (nothing to rebuild, but the person should know)
 */
export async function staleSet(store, project_id, workspace_id) {
  const ws = await store.get('sa_workspaces', { project_id, id: workspace_id });
  if (!ws) throw new Error('NO_SUCH_WORKSPACE');
  const inWs = new Set(ws.time_points);
  const inScope = l => !l.workspace_id || l.workspace_id === workspace_id;
  const [nodes, tps] = await Promise.all([store.list('sa_nodes', { project_id }, { order: 'id.asc' }), store.list('sa_time_points', { project_id }, { order: 'order.asc' })]);
  const out = [], byId = new Map(nodes.map(n => [n.id, n]));
  for (const n of nodes) {
    if (![...appearsAt(n, tps, byId)].some(tp => inWs.has(tp))) continue;
    const stale = currentLinks(n.media).filter(l => l.stale && inScope(l));
    for (const l of stale) out.push({ node: n.id, media_id: l.media_id, reason: l.stale_reason });
    if (n.stale && !currentLinks(n.media).some(inScope)) out.push({ node: n.id, media_id: null, reason: n.stale_reason });
  }
  for (const t of tps.filter(x => inWs.has(x.id)))
    for (const l of currentLinks(t.media).filter(l => l.stale && inScope(l))) out.push({ node: l.node || t.id, media_id: l.media_id, reason: l.stale_reason });
  // a frame linked on a node is also on its time point (snap-back): one item per node + media
  const seen = new Set();
  return out.filter(i => { const k = i.node + '|' + i.media_id; if (i.media_id && seen.has(k)) return false; seen.add(k); return true; });
}
