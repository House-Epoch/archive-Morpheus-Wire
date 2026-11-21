// THE PROJECT COVER (Rule-Clear-Authority detail 10): the cover lives in Story Atom, owned by the project, input directly from
// the chat's explore pick with no media-service hop. story_atom_projects {action: 'cover', project_id, cover: {media_id}}.
// Story Atom keeps the reference (sa_projects.cover_media_id), not the bytes. Authorization on the caller's input: the media id
// must already be linked to this project (a node, time point or workspace link, or its current cover), so a caller can never
// put someone else's picture on a project. The tool's caller already owns the project (owner-scoped).
import { MEDIA_ID_RE } from './workspaces.mjs';
const fail = code => { throw new Error(code); };
// The one written cover route (the tool description, the skill's cover step and the COVER_NOT_IN_PROJECT refusal all quote it).
export const COVER_FIX = 'A picture not yet linked to this project (an exploration picture) is linked first: morpheus_link_node_media {project_id, node: <workspace id>, media_id, role: "cover"}, then story_atom_projects cover {media_id}.';

export async function projectMediaIds(store, project_id) {
  const [nodes, tps, wss, project] = await Promise.all([store.list('sa_nodes', { project_id }), store.list('sa_time_points', { project_id }),
    store.list('sa_workspaces', { project_id }), store.get('sa_projects', { id: project_id })]);
  const ids = new Set([...nodes, ...tps].flatMap(r => (r.media || []).map(l => l.media_id)));
  for (const ws of wss) for (const v of Object.values(ws.media || {})) ids.add(v);
  if (project?.cover_media_id) ids.add(project.cover_media_id);
  return ids;
}

export async function setCover(store, project_id, cover) {
  if (cover?.url !== undefined) fail('COVER_URL_NOT_ACCEPTED');   // only a picture already linked to the project
  const media_id = typeof cover?.media_id === 'string' ? cover.media_id.trim() : '';
  if (!MEDIA_ID_RE.test(media_id)) fail('COVER_REQUIRED');
  if (!(await projectMediaIds(store, project_id)).has(media_id)) throw Object.assign(new Error('COVER_NOT_IN_PROJECT'), { problems: [COVER_FIX] });
  const row = await store.update('sa_projects', { id: project_id }, { cover_media_id: media_id });
  return { project_id, cover_media_id: row.cover_media_id };
}
