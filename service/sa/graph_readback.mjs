import { ownedProject } from './projects.mjs';
import { foldedParentEdges } from './same-as.mjs';

const TABLES = ['sa_nodes', 'sa_edges', 'sa_time_points', 'sa_sources'];

/**
 * Why a graph save is stuck, in words for the agent: {persistence_error: {detail, status, attempts, since, message}} once
 * the commit applier has failed 3 times in a row (readback.apply_error, see store/commit.mjs), else {} (to spread into a
 * result). It reports only: the applier keeps retrying and no status value changes.
 */
export function persistenceError(readback) {
  const e = readback?.apply_error;
  if (!e || !(e.attempts >= 3)) return {};
  const refused = e.status >= 400 && e.status < 500;
  return { persistence_error: { ...e, message: refused
    ? `The graph is built but its save to the database is being rejected: ${e.detail}. It will retry; a schema or migration fix is needed.`
    : `The graph is built but its save to the database is failing: ${e.detail}. It will keep retrying.`,
  next_action: refused
    ? 'Fix the database or schema cause above, then call story_atom_graph_save_recover for this project.'
    : 'Call story_atom_graph_save_recover for this project to retry the save now, or wait for the automatic retry.' } };
}

/** Owner-scoped counts from the backing store, after the commit store has applied queued writes. */
export async function graphReadback(store, user, projectId, { waitMs = 8000 } = {}) {
  await ownedProject(store, user, projectId);
  if (typeof store.canonicalGraphReadback === 'function') {
    const res = await store.canonicalGraphReadback(projectId, { waitMs });
    if (res?.counts && (res.counts.semantic_edges === undefined || res.counts.folded_parent_links === undefined)) {
      const [nodes, edges] = await Promise.all([
        store.list('sa_nodes', { project_id: projectId }),
        store.list('sa_edges', { project_id: projectId }),
      ]);
      const foldedEdges = foldedParentEdges(nodes, edges);
      const semanticEdges = nodes.reduce((acc, n) => acc + (Array.isArray(n.fields?._semantic_relations) ? n.fields._semantic_relations.length : 0), 0);
      res.counts.folded_parent_links = edges.length + foldedEdges.length;
      res.counts.semantic_edges = semanticEdges;
    }
    return { project_id: projectId, ...res };
  }
  const rows = await Promise.all(TABLES.map(table => store.list(table, { project_id: projectId })));
  const [nodes, edges] = rows;
  const foldedEdges = foldedParentEdges(nodes, edges);
  const semanticEdges = nodes.reduce((acc, n) => acc + (Array.isArray(n.fields?._semantic_relations) ? n.fields._semantic_relations.length : 0), 0);
  const counts = Object.fromEntries(TABLES.map((table, i) => [table.slice(3), rows[i].length]));
  counts.folded_parent_links = edges.length + foldedEdges.length;
  counts.semantic_edges = semanticEdges;
  return { project_id: projectId, status: counts.nodes > 0 ? 'saved' : 'empty', pending_commits: 0, counts };
}

/**
 * Agent-callable save recovery (audit B4): owner-scoped. Asks the commit store to apply this project's durable
 * unapplied commits now (or wake its retry), then re-reads the canonical tables so the answer is the state after
 * the attempt - never a promise. It changes no graph meaning and calls no provider: it only moves already-committed
 * rows into the backing tables. graph_status and next_action always name the next move, so persistence_pending
 * is never a dead end an agent can only stare at.
 */
export async function graphSaveRecovery(store, user, projectId) {
  await ownedProject(store, user, projectId);
  const recovery = typeof store.recoverProject === 'function'
    ? await store.recoverProject(projectId)
    : { outcome: 'not_applicable', records: 0 };
  const readback = await graphReadback(store, user, projectId, { waitMs: 0 });
  const graph_status = readback.status === 'saved' ? 'satisfied' : readback.status === 'empty' ? 'empty' : 'persistence_pending';
  const applyError = readback.apply_error ?? recovery.apply_error;
  const refused = applyError?.status >= 400 && applyError?.status < 500;
  const next_action = graph_status === 'satisfied'
    ? 'The graph is saved and readable; continue.'
    : graph_status === 'empty'
      ? 'No graph rows are saved yet; build or add a source first, then read back again.'
      : refused
        ? 'Fix the database or schema cause named in persistence_error, then call story_atom_graph_save_recover again.'
        : 'The save is retrying; call story_atom_graph_save_recover again, or poll story_atom_graph_readback.';
  return { ...readback, graph_status, recovery, next_action, ...persistenceError(readback) };
}
