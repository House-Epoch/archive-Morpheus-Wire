// STORE INTERFACE - the one storage seam for Story Atom (07 build step 6: fs JSON -> Supabase sa_*).
// Every implementation is async and exposes exactly:
//   insert(table, row)               -> row            throws Error('CONFLICT') when the primary key exists
//   get(table, key)                  -> row | null     key = the primary key columns
//   list(table, where?, {order, limit}?) -> rows       where: {col: value} = equals, {col: [a, b]} = one of
//   update(table, key, patch, match?) -> row | null    null when the row is gone or `match` (e.g. {version}) differs
//   remove(table, where)             -> number         rows removed
// Implementations: memory.mjs (tests, local) and supabase.mjs (PostgREST over fetch, no SDK dependency).

export const TABLES = Object.freeze({
  sa_users: ['id'],
  sa_projects: ['id'],
  sa_project_deletions: ['project_id'],
  sa_sources: ['project_id', 'id'],
  sa_time_points: ['project_id', 'id'],
  sa_nodes: ['project_id', 'id'],
  sa_edges: ['project_id', 'child_id', 'parent_id'],
  sa_node_versions: ['project_id', 'node_id', 'version'],
  sa_workspaces: ['project_id', 'id'],
  sa_flags: ['project_id', 'id'],
  sa_runs: ['id'],
  sa_provider_tasks: ['project_id', 'task_key'],
  sa_tokens: ['id'],
  sa_presses: ['id'],
  sh_observations: ['id'],
  sa_connection_checks: ['id'],
  sa_graph_revisions: ['project_id'],
});

export function keyCols(table) {
  const cols = TABLES[table]; if (!cols) throw new Error('UNKNOWN_TABLE');
  return cols;
}
export function pickKey(table, row) {
  return Object.fromEntries(keyCols(table).map(c => [c, row[c]]));
}

// Retired nodes remain stored for audit/history but are never active graph or production inputs.
export const isActiveNode = row => !row?.fields?._retired;
export const visibleRow = (table,row,includeRetired=false) => table!=='sa_nodes'||includeRetired||isActiveNode(row);
