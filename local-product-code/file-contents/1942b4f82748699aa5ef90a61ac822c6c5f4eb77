// ONE place that completes MCP tool annotations for every tool this service advertises: its own story_atom_* tools, the SDK aliases,
// the Studio operations and the bridged morpheus_* media catalog. Hosts (Claude) skip the per-call approval prompt only for
// readOnlyHint:true, so every advertised tool carries all four hints. Fields a tool already declares win; only gaps are filled.
// Enforcement (write scope, transactions) reads the declared readOnlyHint and is not changed by this file.

// Tools that act on external providers or models (generation, submit, execute, URL fetch).
const OPEN_WORLD = new Set(['story_atom_start', 'story_atom_add_source', 'story_atom_addsource_build', 'story_atom_pregraph_start', 'story_atom_pregraph_recover',
  'story_atom_pregraph_retry', 'story_atom_timegraph_start', 'story_atom_graphbinding_start', 'story_atom_enrich_start', 'story_atom_graph_note_inbox',
  'story_atom_graph_note_investigate', 'story_atom_states', 'story_atom_approval', 'story_atom_press']);
// Writes that are safe to repeat with the same input (they record an answer or look up a frozen object).
const IDEMPOTENT = new Set(['story_atom_rebase', 'story_atom_frame_review', 'story_atom_approval']);
// Tools with an action that deletes (story_atom_workspace action delete).
const DESTRUCTIVE = new Set(['story_atom_workspace', 'story_atom_projects', 'studio_projects']);
// Name-based fallback for a tool that declares nothing (a media or Studio catalog entry from an older service).
const READ_NAME = /^(?:morpheus_|studio_)?(?:get|list|read|review_results|service_status|plan_boards|refresh_media_preview|graph_(?:find|node|window)|build_graph_status)(?:_|$)/;
const DELETE_NAME = /(?:^|_)(?:delete|remove|cancel|unlink|retire|purge)(?:_|$)/;

export function completeAnnotations(tool) {
  const a = tool.annotations || {}, name = String(tool.name || '');
  const readOnlyHint = typeof a.readOnlyHint === 'boolean' ? a.readOnlyHint : READ_NAME.test(name);
  const destructiveHint = readOnlyHint ? false : (a.destructiveHint === true || DESTRUCTIVE.has(name) || DELETE_NAME.test(name));
  return { ...tool, annotations: {
    ...(a.title || tool.title ? { title: a.title || tool.title } : {}),
    readOnlyHint, destructiveHint,
    idempotentHint: typeof a.idempotentHint === 'boolean' ? a.idempotentHint : (readOnlyHint || IDEMPOTENT.has(name)),
    openWorldHint: typeof a.openWorldHint === 'boolean' ? a.openWorldHint : OPEN_WORLD.has(name),
  } };
}
