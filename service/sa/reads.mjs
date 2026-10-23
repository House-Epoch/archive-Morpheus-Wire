// READS - story_atom_find / node / window / source over the store. Every read returns the verbatim 25-token source
// slices of the time points it touches (capped), so the agent always works from the source words.
import { levelOf } from './level_dag.mjs';
import { isTimePoint } from './ids.mjs';
import { currentLinks } from './stale.mjs';
import { castBilling, resolveTimeOfDay } from './time_points.mjs';

export const MAX_NODES = 60;
export const MAX_SLICES = 24;
const fail = code => { throw new Error(code); };
const brief = n => ({ node: n.id, kind: n.kind, level: n.level, name: n.name, version: n.version, stale: Boolean(n.stale), time_points: (n.time_points || []).length });
const slice = t => ({ time_point: t.id, order: t.order, text: t.text });

async function timePoints(store, project_id) {
  const tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  return { tps, byId: new Map(tps.map(t => [t.id, t])) };
}
function range(byId, from, to) {
  const a = from ? byId.get(from) : null, b = to ? byId.get(to) : null;
  if ((from && !a) || (to && !b)) fail('NO_SUCH_TIME_POINT');
  return { lo: a ? a.order : -Infinity, hi: b ? b.order : Infinity };
}
const slicesOf = (ids, byId) => [...new Set(ids)].map(id => byId.get(id)).filter(Boolean).sort((a, b) => a.order - b.order).slice(0, MAX_SLICES).map(slice);

/** find: query matches id / name / description; filter by kind, level, or a time point range (from/to). */
export async function find(store, project_id, { query, kind, level, from, to } = {}) {
  const [{ byId }, nodes] = await Promise.all([timePoints(store, project_id), store.list('sa_nodes', { project_id }, { order: 'id.asc' })]);
  const { lo, hi } = range(byId, from, to);
  const q = typeof query === 'string' ? query.toLowerCase().trim() : '';
  const lvl = level == null ? null : Number(String(level).replace(/^l/i, ''));
  const hits = nodes.filter(n => (!kind || n.kind === kind) && (lvl == null || n.level === lvl)
    && (!q || [n.id, n.name, n.description].some(s => String(s || '').toLowerCase().includes(q)))
    && (lo === -Infinity && hi === Infinity ? true : (n.time_points || []).some(id => { const o = byId.get(id)?.order; return o >= lo && o <= hi; })));
  const shown = hits.slice(0, MAX_NODES);
  return { project_id, total: hits.length, nodes: shown.map(brief), source: slicesOf(shown.flatMap(n => n.time_points || []), byId) };
}

/** node: one node, its born_from parents and children, current media, version count and its source slices. */
export async function readNode(store, project_id, id) {
  if (isTimePoint(id)) return readWindow(store, project_id, id, id);
  const n = typeof id === 'string' ? await store.get('sa_nodes', { project_id, id }, {includeRetired:true}) : null;
  if (!n) fail('NO_SUCH_NODE');
  const [{ byId }, up, down, versions] = await Promise.all([timePoints(store, project_id), store.list('sa_edges', { project_id, child_id: id }),
    store.list('sa_edges', { project_id, parent_id: id }), store.list('sa_node_versions', { project_id, node_id: id })]);
  const children=[];
  const childIds=[...new Set(down.map(e=>e.child_id))];
  // Keep historical edges for audit, but never surface a retired child as an active traversal result.
  for(let i=0;i<childIds.length;i+=25)
    children.push(...(await store.list('sa_nodes',{project_id,id:childIds.slice(i,i+25)})).map(child=>child.id));
  const billing = n.kind === 'characters' ? (await castBilling(store, project_id)).find(b => b.node === id) : null;
  return {
    project_id, node: { ...brief(n), retired:Boolean(n.fields?._retired), description: n.description, fields: n.fields, confidence: n.confidence, stale_reason: n.stale_reason, time_point_ids: n.time_points || [] },
    born_from: up.map(e => ({ node: e.parent_id, kind: e.parent_kind, status: e.status })),
    children: children.sort(),
    media: currentLinks(n.media).map(l => ({ media_id: l.media_id, role: l.role, workspace_id: l.workspace_id, time_point: l.time_point, stale: Boolean(l.stale) })),
    versions: versions.length,
    semantic_relations:n.fields?._semantic_relations||[],
    ...(billing ? { billing: billing.billing } : {}),
    source: slicesOf(n.time_points || [], byId),
  };
}

/** window: the time points from..to with verbatim text and their TIME POINT fields, plus the nodes touching them. */
export async function readWindow(store, project_id, from, to) {
  const [{ tps, byId }, nodes] = await Promise.all([timePoints(store, project_id), store.list('sa_nodes', { project_id }, { order: 'id.asc' })]);
  const { lo, hi } = range(byId, from, to);
  const inRange = tps.filter(t => t.order >= lo && t.order <= hi);
  if (inRange.length > MAX_SLICES * 4) fail('WINDOW_TOO_LARGE');
  const ids = new Set(inRange.map(t => t.id));
  const tod = new Map(resolveTimeOfDay(tps).map(r => [r.time_point, r.time_of_day]));
  return {
    project_id,
    time_points: inRange.map(t => ({ ...slice(t), location: t.location, cast: t.cast || [], props: t.props || [], action: t.action, dialogue: t.dialogue || [],
      time_of_day: tod.get(t.id), source_span: t.source_span })),
    nodes: nodes.filter(n => (n.time_points || []).some(id => ids.has(id))).slice(0, MAX_NODES * 2).map(brief),
  };
}

/** source: the verbatim 25-token slices for the given time point ids, in story order. */
export async function readSource(store, project_id, ids) {
  if (!Array.isArray(ids) || !ids.length) fail('TIME_POINTS_REQUIRED');
  if (ids.length > MAX_SLICES * 4) fail('WINDOW_TOO_LARGE');
  const { byId } = await timePoints(store, project_id);
  const missing = ids.filter(id => !byId.has(id));
  if (missing.length) fail('NO_SUCH_TIME_POINT');
  return { project_id, source: [...new Set(ids)].map(id => byId.get(id)).sort((a, b) => a.order - b.order).map(t => ({ ...slice(t), source_span: t.source_span })) };
}

// project overview (navigator / first contact): counts per level, time points, open flags, workspaces
export async function overview(store, project_id) {
  const [nodes, tps, flags, wss, project] = await Promise.all([store.list('sa_nodes', { project_id }), store.list('sa_time_points', { project_id }),
    store.list('sa_flags', { project_id, status: 'open' }), store.list('sa_workspaces', { project_id }), store.get('sa_projects', { id: project_id })]);
  const levels = {};
  for (const n of nodes) { const l = `l${n.level ?? levelOf(n.kind)}`; levels[l] = (levels[l] || 0) + 1; }
  return { project_id, name: project.name, time_points: tps.length, nodes: nodes.length, levels, open_flags: flags.length,
    workspaces: wss.map(w => ({ workspace_id: w.id, name: w.name, output: w.output, time_points: w.time_points.length })),
    current_workspace_id: project.current_workspace_id ?? null, living_stage_complete: Boolean(project.living_stage_completed_at) };
}
