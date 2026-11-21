// Canonical connection contract; no project names or per-project exceptions.
export const CONTRACT = Object.freeze({
  id: 'storyatom.connection', version: '1.0.0',
  graph_authority: 'story_atom', media_authority: 'morpheus_wire',
  project_ids: 'opaque UUID-derived Story Atom ids; legacy name-derived IDs remain aliases',
  widget: 'graph-navigator',
  authentication: 'shared Story Atom token or resource-bound existing SDK OAuth token',
  completion: 'connection checks do not certify graph or media generation',
});
export const build = env => ({ contract: CONTRACT, git_sha: env.RAILWAY_GIT_COMMIT_SHA || null, version: '0.4.0' });
