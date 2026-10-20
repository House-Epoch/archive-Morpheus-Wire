// LEVEL DAG VALIDATOR (code) - docs/samo/02 "Validator" + contract rules 10 and 15.
// Rejects: DAG-disallowed born_from edge · cycle · missing time point link (except genre / theme).
// born_from may be PENDING (parent not written yet, or born_from still empty) until the living stage has run;
// after it, a missing parent is a rejection. The caller turns every problem into a flag; nothing is fixed silently.
import * as LEVEL_DAG from './level_dag.mjs';

export async function loadGraph(store, project_id) {
  const [nodes, edges, tps] = await Promise.all([
    store.list('sa_nodes', { project_id }),
    store.list('sa_edges', { project_id }),
    store.list('sa_time_points', { project_id }),
  ]);
  const parents = new Map();
  for (const e of edges) { if (!parents.has(e.child_id)) parents.set(e.child_id, []); parents.get(e.child_id).push(e.parent_id); }
  return { nodes: new Map(nodes.map(n => [n.id, n])), parents, timePoints: new Set(tps.map(t => t.id)) };
}

// would child -> each parent close a loop? true when child is already an ancestor of one of the parents
function closesCycle(childId, parentIds, parents) {
  const seen = new Set(), stack = [...parentIds];
  while (stack.length) {
    const id = stack.pop();
    if (id === childId) return true;
    if (seen.has(id)) continue;
    seen.add(id);
    stack.push(...(parents.get(id) || []));
  }
  return false;
}

/**
 * entry: {id, kind, born_from: [node ids], time_points: [time point ids]}
 * graph: from loadGraph (the entry's own current edges are ignored: a write replaces them)
 * returns {problems: [{kind, message}], edges: [{parent_id, parent_kind, status: resolved|pending}]}
 */
export function validateNode(entry, graph, { pendingAllowed, dag = LEVEL_DAG } = {}) {
  const problems = [], edges = [];
  const { id, kind } = entry, bornFrom = [...new Set(entry.born_from || [])], tps = [...new Set(entry.time_points || [])];

  if (dag.needsTimePoints(kind) && tps.length === 0)
    problems.push({ kind: 'missing_time_point_link', message: `${id}: a ${kind} node must link to the time points where it appears` });
  for (const tp of tps) if (!graph.timePoints.has(tp))
    problems.push({ kind: 'missing_time_point_link', message: `${id}: time point ${tp} does not exist` });

  for (const parentId of bornFrom) {
    if (parentId === id) { problems.push({ kind: 'born_from_cycle', message: `${id}: a node cannot be born from itself` }); continue; }
    const parent = graph.nodes.get(parentId);
    const parentKind = parent ? parent.kind : dag.kindFromId(parentId);
    if (!parentKind || !dag.isAllowedEdge(kind, parentKind)) {
      problems.push({ kind: 'disallowed_born_from', message: `${id}: ${kind} may not be born from ${parentKind || 'unknown kind'} (${parentId}); allowed: ${dag.allowedParents(kind).join(', ') || 'time points only'}` });
      continue;
    }
    if (!parent && !pendingAllowed) {
      problems.push({ kind: 'missing_born_from', message: `${id}: parent ${parentId} does not exist and the living stage has run` });
      continue;
    }
    edges.push({ parent_id: parentId, parent_kind: parentKind, status: parent ? 'resolved' : 'pending' });
  }

  if (!pendingAllowed && !dag.isRootKind(kind) && bornFrom.length === 0)
    problems.push({ kind: 'missing_born_from', message: `${id}: born_from is empty; a ${kind} node needs parents from: ${dag.allowedParents(kind).join(', ')}` });

  const others = new Map(graph.parents); others.delete(id);
  if (closesCycle(id, edges.map(e => e.parent_id), others))
    problems.push({ kind: 'born_from_cycle', message: `${id}: born_from would close a cycle` });

  return { problems, edges };
}
