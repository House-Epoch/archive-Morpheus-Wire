// The Graph Navigator's input shape ({project, timepoints, nodes, edges}) from the store. One source for the cloud widget
// (sdk/bridge.mjs) and local hosts (the Morpheus Wire app engine). Media decoration is the caller's (graph-media.mjs).
export async function navigatorGraph(store, project_id, project = null) {
  project ??= await store.get('sa_projects', { id: project_id });
  const [nodes, tps, edges, workspaces] = await Promise.all([
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_time_points', { project_id }, { order: 'order.asc' }),
    store.list('sa_edges', { project_id }),
    store.list('sa_workspaces', { project_id }),
  ]);
  const ids = new Set([...nodes, ...tps].map(n => n.id));
  const graph = {
    project: { id: project_id, name: project?.name },
    timepoints: tps.map(t => ({ id: t.id, index: t.order, label: t.action || t.id,
      props: { location: t.location, cast: t.cast, props: t.props, action: t.action, dialogue: t.dialogue, time_of_day: t.time_of_day, source_span: t.source_span, text: t.text } })),
    nodes: nodes.map(n => ({ id: n.id, type: 'L' + n.level + '.' + ({ characters: 'CAST', locations: 'LOCATION', props: 'PROP', beats: 'BEAT' }[n.kind] || n.kind.toUpperCase()), label: n.name || n.id,
      props: { ...n.fields, description: n.description, version: n.version, stale: n.stale } })),
    edges: [
      ...edges.filter(e => ids.has(e.child_id) && ids.has(e.parent_id)).map(e => ({ source: e.child_id, target: e.parent_id, kind: 'born_from' })),
      ...nodes.flatMap(n => (n.time_points || []).filter(t => ids.has(t)).map(t => ({ source: n.id, target: t, kind: 'time_point' }))),
    ],
  };
  return { graph, nodes, tps, workspaces };
}
