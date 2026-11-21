// LEVEL DAG VALIDATOR (code) - docs/samo/02 "Validator" + contract rules 10 and 15.
// Reports (information only; no submit path refuses on it): DAG-disallowed born_from edge · cycle · missing time point link (except genre / theme).
// born_from may be PENDING (parent not written yet, or born_from still empty) until the living stage has run;
// after it, a missing parent is a rejection. The caller turns every problem into a flag; nothing is fixed silently.
import * as LEVEL_DAG from './level_dag.mjs';
import { raiseFlagOnce } from './flags.mjs';
import {isActiveNode} from './store/tables.mjs';
import {semanticProblems} from './semantics.mjs';

export async function loadGraph(store, project_id) {
  const [nodes, edges, tps] = await Promise.all([
    store.list('sa_nodes', { project_id }, {includeRetired:true}),
    store.list('sa_edges', { project_id }),
    store.list('sa_time_points', { project_id }),
  ]);
  const parents = new Map();
  for (const e of edges) { if (!parents.has(e.child_id)) parents.set(e.child_id, []); parents.get(e.child_id).push(e.parent_id); }
  return { nodes: new Map(nodes.filter(isActiveNode).map(n => [n.id, n])), reservedIds: new Set(nodes.map(n=>n.id)), parents, timePoints: new Set(tps.map(t => t.id)) };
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

// STATE FORM nodes (kind `state`) sit outside the 40 LEVEL kinds: differences only, pinned to time points, born from
// exactly one base node (cast, location, prop or wardrobe). Never state-from-state.
export const STATE_KIND = 'state';
export const STATE_BASE_KINDS = Object.freeze(['characters', 'locations', 'props', 'wardrobe']);

/**
 * entry: {id, kind, born_from: [node ids], time_points: [time point ids]}
 * graph: from loadGraph (the entry's own current edges are ignored: a write replaces them)
 * returns {problems: [{kind, message}], edges: [{parent_id, parent_kind, status: resolved|pending}]}
 */
export function validateNode(entry, graph, { pendingAllowed, dag = LEVEL_DAG } = {}) {
  const problems = [], edges = [];
  const { id, kind } = entry, bornFrom = [...new Set(entry.born_from || [])], tps = [...new Set(entry.time_points || [])];
  const isState = kind === STATE_KIND;
  const allowed = isState ? STATE_BASE_KINDS : dag.allowedParents(kind);

  if ((isState || dag.needsTimePoints(kind)) && tps.length === 0)
    problems.push({ kind: 'missing_time_point_link', message: `${id}: a ${kind} node must link to the time points where it appears` });
  for (const tp of tps) if (!graph.timePoints.has(tp))
    problems.push({ kind: 'missing_time_point_link', message: `${id}: time point ${tp} does not exist` });

  for (const parentId of bornFrom) {
    if (parentId === id) { problems.push({ kind: 'born_from_cycle', message: `${id}: a node cannot be born from itself` }); continue; }
    if (dag.isTimePointId(parentId)) {
      problems.push({ kind: 'disallowed_born_from', message: `${id}: ${parentId} is a time point; time points are roots and go in time_points[], never in born_from` });
      continue;
    }
    const parent = graph.nodes.get(parentId);
    if(!parent && graph.reservedIds?.has(parentId)) {
      problems.push({kind:'missing_born_from',message:id+': parent '+parentId+' is retired; select an active parent, never a pending tombstone'});
      continue;
    }
    const parentKind = parent ? parent.kind : dag.kindFromId(parentId);
    if (!parentKind || !(isState ? allowed.includes(parentKind) : dag.isAllowedEdge(kind, parentKind))) {
      problems.push({ kind: 'disallowed_born_from', message: `${id}: ${kind} may not be born from ${parentKind || 'unknown kind'} (${parentId}); allowed: ${allowed.join(', ') || 'time points only'}` });
      continue;
    }
    if (!parent && (!pendingAllowed || isState)) {
      problems.push({ kind: 'missing_born_from', message: `${id}: parent ${parentId} does not exist${isState ? '' : ' and the living stage has run'}` });
      continue;
    }
    edges.push({ parent_id: parentId, parent_kind: parentKind, status: parent ? 'resolved' : 'pending' });
  }

  if (isState && bornFrom.length !== 1)
    problems.push({ kind: 'missing_born_from', message: `${id}: a state is born from exactly one base node (of_node)` });
  else if (!isState && !pendingAllowed && !dag.isRootKind(kind) && bornFrom.length === 0)
    // no_candidates: the graph holds no active node of any allowed parent kind other than its own (same-kind parents are identity links, not the hierarchy), so nothing could have been linked (a graph
    // built only from the lower levels, e.g. a Time Graph of cast / places / props). Still reported, but told apart from a
    // node that skipped parents which exist.
    problems.push({ kind: 'missing_born_from', no_candidates: ![...graph.nodes.values()].some(n => n.kind !== kind && allowed.includes(n.kind)),
      message: `${id}: born_from is empty; a ${kind} node needs parents from: ${allowed.join(', ')}` });

  const others = new Map(graph.parents); others.delete(id);
  if (closesCycle(id, edges.map(e => e.parent_id), others))
    problems.push({ kind: 'born_from_cycle', message: `${id}: born_from would close a cycle` });

  return { problems, edges };
}

/**
 * Re-run the validator over every node of a project with born_from enforced (pendingAllowed: false), and raise one
 * flag per problem (never a silent fix). Run when the living stage is marked complete, and on REHYDRATE / migration.
 * Each node is checked against the graph without itself, so its stored edges are judged like a fresh write.
 * returns {checked, problems: [{node, kind, message}], flags: [flag ids]}
 */
export async function validateProject(store, project_id, { raiseFlags = true } = {}) {
  const graph = await loadGraph(store, project_id);
  const problems = [], flags = [];
  for (const node of [...graph.nodes.values()].sort((a, b) => (a.id < b.id ? -1 : 1))) {
    const baseParents = graph.parents.get(node.id) || [];
    const semParents = Array.isArray(node.fields?._semantic_relations)
      ? node.fields._semantic_relations
          .map(r => r?.target)
          .filter(tid => typeof tid === 'string' && graph.nodes.has(tid) && LEVEL_DAG.isAllowedEdge(node.kind, graph.nodes.get(tid).kind))
      : [];
    const fieldParents = ['worn_by', 'parent', 'location', 'character', 'speaker']
      .flatMap(k => Array.isArray(node.fields?.[k]) ? node.fields[k] : (typeof node.fields?.[k] === 'string' ? [node.fields[k]] : []))
      .filter(tid => typeof tid === 'string' && graph.nodes.has(tid) && LEVEL_DAG.isAllowedEdge(node.kind, graph.nodes.get(tid).kind));
    const effectiveBornFrom = [...new Set([...baseParents, ...semParents, ...fieldParents])];
    const v = validateNode({ id: node.id, kind: node.kind, born_from: effectiveBornFrom, time_points: node.time_points || [] },
      graph, { pendingAllowed: false });
    if(node.fields?._semantic_relations!==undefined) {
      if(!Array.isArray(node.fields._semantic_relations))v.problems.push({kind:'invalid_form',message:node.id+': semantic relations must be a list'});
      else for(const relation of node.fields._semantic_relations)for(const message of semanticProblems(node,relation,graph))v.problems.push({kind:'invalid_form',message:node.id+': '+message});
    }
    for (const p of v.problems) {
      problems.push({ node: node.id, ...p });
      if (raiseFlags) { const f = await raiseFlagOnce(store, { project_id, kind: p.kind, node: node.id, message: p.message }); if (f.id) flags.push(f.id); }
    }
  }
  // Missing optional capture remains a notice, but a supplied reference must resolve to an active node of the right kind.
  for(const tp of await store.list('sa_time_points',{project_id})) {
    for(const [field,kind,many] of [['location','locations',false],['cast','characters',true],['props','props',true]]) {
      const value=tp[field]; if(value==null||value==='')continue;
      const values=many?(Array.isArray(value)?value:[value]):[value];
      if((many&&!Array.isArray(value))||values.some(id=>typeof id!=='string'||graph.nodes.get(id)?.kind!==kind)) {
        const p={node:tp.id,kind:'invalid_form',message:tp.id+': '+field+' must reference active same-project '+kind+' nodes'};
        problems.push(p); if(raiseFlags)flags.push((await raiseFlagOnce(store,{project_id,...p})).id);
      }
    }
  }
  return { checked: graph.nodes.size, problems, flags };
}
