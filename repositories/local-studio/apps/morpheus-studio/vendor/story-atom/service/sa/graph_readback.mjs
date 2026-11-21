import { ownedProject } from './projects.mjs';
import { foldedParentEdges } from './same-as.mjs';

const TABLES = ['sa_nodes', 'sa_edges', 'sa_time_points', 'sa_sources'];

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
