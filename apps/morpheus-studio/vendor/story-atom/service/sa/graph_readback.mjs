import { ownedProject } from './projects.mjs';

const TABLES = ['sa_nodes', 'sa_edges', 'sa_time_points', 'sa_sources'];

/** Owner-scoped counts from the backing store, after the commit store has applied queued writes. */
export async function graphReadback(store, user, projectId, { waitMs = 8000 } = {}) {
  await ownedProject(store, user, projectId);
  if (typeof store.canonicalGraphReadback === 'function') {
    return { project_id: projectId, ...(await store.canonicalGraphReadback(projectId, { waitMs })) };
  }
  const rows = await Promise.all(TABLES.map(table => store.list(table, { project_id: projectId })));
  const counts = Object.fromEntries(TABLES.map((table, i) => [table.slice(3), rows[i].length]));
  return { project_id: projectId, status: counts.nodes > 0 ? 'saved' : 'empty', pending_commits: 0, counts };
}
