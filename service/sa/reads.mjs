// READS - story_atom_find / node / window / source over the store. Every read returns the verbatim 25-word source
// slices of the time points it touches (capped), so the agent always works from the source words.
import { levelOf } from './level_dag.mjs';
import { isTimePoint } from './ids.mjs';
import { currentLinks } from './stale.mjs';
import { loadGraph, STATE_KIND } from './validator.mjs';
import { castBilling, resolveTimeOfDay } from './time_points.mjs';
import { buildStoryMap, compileStoryMap } from './story-map.mjs';
import { foldSameAs, foldedParentEdges } from './same-as.mjs';

export const MAX_NODES = 60;
export const MAX_SLICES = 24;
const fail = code => { throw new Error(code); };
const brief = n => ({ node: n.id, kind: n.kind, level: n.level, name: n.name, version: n.version, stale: Boolean(n.stale), time_points: (n.time_points || []).length });
const slice = t => ({ time_point: t.id, order: t.order, text: t.text });
const byId = (a, b) => (a.id < b.id ? -1 : 1);

/**
 * CAST LISTS (read projection, storage unchanged): a base cast node exposes identities[] = itself (is_base) followed by its
 * age variants (identity_of), and each identity exposes states[] = the state nodes whose of_node is that identity.
 * Icon and sheet come only from the identity's own non-state links; a state link never becomes an icon or a sheet.
 * mediaOf(row) returns that row's current links; the default reads the stored node media.
 */
export function castIdentities(base, rows, mediaOf = row => currentLinks(row.media)) {
  const entry = (row, is_base) => {
    const links = mediaOf(row).filter(l => !l.stale && l.role !== 'state');
    const sheet = links.find(l => l.role === 'sheet') ?? links.find(l => l.role === 'reference');
    const icon = links.find(l => l.role === 'icon');
    const states = rows.filter(r => r.kind === STATE_KIND && r.fields?.of_node === row.id).sort(byId).map(s => ({
      id: s.id, differences: s.fields?.differences ?? null, time_points: s.time_points || [],
      confirmed: s.fields?.confirmed === true, media_ids: mediaOf(s).filter(l => !l.stale).map(l => l.media_id),
    }));
    return { id: row.id, name: row.name ?? null, age: row.fields?.age ?? null, is_base, sheet_media_id: sheet?.media_id ?? null, icon_media_id: icon?.media_id ?? null, states };
  };
  const ages = rows.filter(r => r.kind === 'characters' && r.fields?.identity_of === base.id && r.id !== base.id).sort(byId);
  return [entry(base, true), ...ages.map(r => entry(r, false))];
}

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

/** find: query matches id / name / description / notes; filter by kind, level, or a time point range (from/to). */
export async function find(store, project_id, { query, kind, level, from, to } = {}) {
  const [{ byId }, rawNodes, edges] = await Promise.all([
    timePoints(store, project_id),
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_edges', { project_id }),
  ]);
  const { nodes } = foldSameAs(rawNodes, [], edges);
  const { lo, hi } = range(byId, from, to);
  const q = typeof query === 'string' ? query.toLowerCase().trim() : '';
  const lvl = level == null ? null : Number(String(level).replace(/^l/i, ''));
  const hits = nodes.filter(n => (!kind || n.kind === kind) && (lvl == null || n.level === lvl)
    && (!q || [n.id, n.name, n.description, n.fields?.notes, ...(n.same_as_members || []), ...(n.folded_names || [])].some(s => String(s || '').toLowerCase().includes(q)))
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
  const identities = n.kind === 'characters' && !n.fields?.identity_of ? castIdentities(n, await store.list('sa_nodes', { project_id })) : null;
  return {
    project_id, node: { ...brief(n), retired:Boolean(n.fields?._retired), description: n.description, fields: n.fields, confidence: n.confidence, stale_reason: n.stale_reason, time_point_ids: n.time_points || [],
      ...(identities ? { identities } : {}) },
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
  const [{ tps: rawTps, byId }, rawNodes, edges] = await Promise.all([
    timePoints(store, project_id),
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_edges', { project_id }),
  ]);
  const { nodes, timePoints: tps } = foldSameAs(rawNodes, rawTps, edges);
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

/** graph: the whole active graph in one read (time points, nodes, born_from parents, semantic facts, counts, story_map). */
export async function readGraph(store, project_id) {
  const [graph, { tps }, sources] = await Promise.all([
    loadGraph(store, project_id),
    timePoints(store, project_id),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  const nodes = [...graph.nodes.values()].sort((a, b) => (a.id < b.id ? -1 : 1));
  const parents = {}, semantic = [], by_kind = {}, edges = [];
  let born_from = 0;
  for (const n of nodes) {
    by_kind[n.kind] = (by_kind[n.kind] || 0) + 1;
    const ps = graph.parents.get(n.id);
    if (ps?.length) {
      parents[n.id] = [...ps];
      born_from += ps.length;
      for (const p of ps) edges.push({ child_id: n.id, parent_id: p, relation: 'born_from' });
    }
    for (const r of Array.isArray(n.fields?._semantic_relations) ? n.fields._semantic_relations : [])
      semantic.push({ node: n.id, relation: r.relation, target: r.target, time_points: r.time_points || [], ...(r.position !== undefined ? { position: r.position } : {}) });
  }
  // Surface folded alias parent links in `folded_parents` and `counts.folded_parent_links` without mutating explicit `parents`/`born_from`
  const folded_parents = {};
  let folded_parent_links = 0;
  for (const fe of foldedParentEdges(nodes, edges)) {
    const cur = folded_parents[fe.child_id] || [];
    if (!cur.includes(fe.parent_id)) {
      folded_parents[fe.child_id] = [...cur, fe.parent_id];
      folded_parent_links += 1;
      edges.push(fe);
    }
  }
  const map = buildStoryMap({ project_id, nodes, timePoints: tps, edges, sources });
  const out = {
    project_id,
    time_points: tps.map(t => ({
      id: t.id,
      order: t.order,
      text: t.text,
      ...(t.location ? { location: t.location } : {}),
      ...(Array.isArray(t.cast) && t.cast.length ? { cast: t.cast } : {}),
      ...(Array.isArray(t.props) && t.props.length ? { props: t.props } : {}),
      ...(t.action ? { action: t.action } : {}),
      ...(Array.isArray(t.dialogue) && t.dialogue.length ? { dialogue: t.dialogue } : {}),
      ...(t.time_of_day ? { time_of_day: t.time_of_day } : {}),
    })),
    nodes: nodes.map(n => ({ id: n.id, kind: n.kind, level: n.level, name: n.name, version: n.version, description: n.description, fields: n.fields,
      time_points: n.time_points || [], ...(n.fields?._retired ? { retired: true } : {}) })),
    parents, folded_parents, semantic,
    counts: { nodes: nodes.length, by_kind, born_from, folded_parent_links, semantic: semantic.length, scenes: map.scenes.length, board_candidates: map.board_candidates.length },
  };
  Object.defineProperty(out, 'story_map', {
    value: {
      spoiler_line: map.spoiler_line,
      scenes: map.scenes,
      board_candidates: map.board_candidates,
      output_guides: map.output_guides,
    },
    enumerable: false,
    configurable: true,
    writable: true,
  });
  // one-line text for the MCP content (non-enumerable: the payload travels in structuredContent only)
  Object.defineProperty(out, 'content_text', { value: `Graph ${project_id}: ${tps.length} time points, ${nodes.length} nodes, ${born_from} born_from, ${semantic.length} semantic facts.` });
  return out;
}

/** story_map: the compiled Scene & 4-Cell Board Candidate index for the project. */
export async function readStoryMap(store, project_id) {
  const out = await compileStoryMap(store, project_id);
  Object.defineProperty(out, 'content_text', {
    value: `Story map ${project_id}: ${out.scenes.length} scenes, ${out.board_candidates.length} board candidates (${out.total_time_points} time points).`,
  });
  return out;
}

/** source: the verbatim 25-word slices for the given time point ids, in story order. */
export async function readSource(store, project_id, ids) {
  if (!Array.isArray(ids) || !ids.length) fail('TIME_POINTS_REQUIRED');
  if (ids.length > MAX_SLICES * 4) fail('WINDOW_TOO_LARGE');
  const { byId } = await timePoints(store, project_id);
  const missing = ids.filter(id => !byId.has(id));
  if (missing.length) fail('NO_SUCH_TIME_POINT');
  return { project_id, source: [...new Set(ids)].map(id => byId.get(id)).sort((a, b) => a.order - b.order).map(t => ({ ...slice(t), source_span: t.source_span })) };
}

// project overview (navigator / first contact): counts per level, time points, open flags, workspaces, and story_map_summary
export async function overview(store, project_id) {
  const [nodes, tps, flags, wss, project, edges, sources] = await Promise.all([
    store.list('sa_nodes', { project_id }),
    store.list('sa_time_points', { project_id }),
    store.list('sa_flags', { project_id, status: 'open' }),
    store.list('sa_workspaces', { project_id }),
    store.get('sa_projects', { id: project_id }),
    store.list('sa_edges', { project_id }),
    store.list('sa_sources', { project_id }).catch(() => []),
  ]);
  const levels = {};
  for (const n of nodes) { const l = `l${n.level ?? levelOf(n.kind)}`; levels[l] = (levels[l] || 0) + 1; }
  const map = tps.length ? buildStoryMap({ project_id, nodes, timePoints: tps, edges, sources }) : null;
  return {
    project_id, name: project.name, time_points: tps.length, nodes: nodes.length, levels, open_flags: flags.length,
    workspaces: wss.map(w => ({ workspace_id: w.id, name: w.name, output: w.output, time_points: w.time_points.length })),
    current_workspace_id: project.current_workspace_id ?? null,
    living_stage_complete: Boolean(project.living_stage_completed_at),
    ...(map ? {
      story_map_summary: {
        scenes: map.scenes.length,
        board_candidates: map.board_candidates.length,
        full_boards: map.board_candidates.filter(b => b.full_board).length,
        spoiler_line: map.spoiler_line?.before_time_point ?? null,
      },
    } : {}),
  };
}
