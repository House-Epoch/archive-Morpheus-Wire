// PROJECTS + USERS - Story Atom owns both (DECIDED Oct 19). Ids are code-built: user_<name>, project_<name>.
// User ids are authoritative for Story Atom and Morpheus Wire alike (the shared token carries them).
import { projectId, userId } from './ids.mjs';
import { validateProject } from './validator.mjs';

async function insertWithSuffix(store, table, base, row) {
  for (let n = 1; n < 1000; n++) {
    const id = n === 1 ? base : `${base}_${n}`;
    try { return await store.insert(table, { ...row, id }); }
    catch (e) { if (e.message !== 'CONFLICT') throw e; }
  }
  throw new Error('ID_EXHAUSTED');
}

export const createUser = (store, { name, email = null, auth_subject = null }) =>
  insertWithSuffix(store, 'sa_users', userId(name || email), { email, display_name: name || null, auth_subject });

export async function getUser(store, id) {
  const u = await store.get('sa_users', { id });
  if (!u) throw new Error('NO_SUCH_USER');
  return u;
}

// web-home user setup: the same sign-in subject always maps to the same user_<name>
export async function findOrCreateUser(store, { name, email = null, auth_subject = null }) {
  if (auth_subject) { const [hit] = await store.list('sa_users', { auth_subject }, { limit: 1 }); if (hit) return hit; }
  if (email) { const [hit] = await store.list('sa_users', { email }, { limit: 1 }); if (hit) return hit; }
  return createUser(store, { name, email, auth_subject });
}

export const createProject = (store, { owner_id, name }) =>
  insertWithSuffix(store, 'sa_projects', projectId(name), { owner_id, name, living_stage_completed_at: null, default_media_style: null,
    cover_media_id: null, current_workspace_id: null });

export async function getProject(store, id) {
  const p = await store.get('sa_projects', { id });
  if (!p) throw new Error('NO_SUCH_PROJECT');
  return p;
}

// Ownership check for every served call: a project that is not the user's reads as missing (never leaks that it exists).
export async function ownedProject(store, user_id, project_id) {
  const p = typeof project_id === 'string' ? await store.get('sa_projects', { id: project_id }) : null;
  if (!p || !user_id || p.owner_id !== user_id) throw new Error('NO_SUCH_PROJECT');
  return p;
}

export const listProjects = (store, owner_id) => store.list('sa_projects', { owner_id }, { order: 'created_at.asc' });

// Marking the LIVING STAGE complete ends the pass. The validator re-runs over every node as information:
// each finding is a flag, never a gate, never a repair loop, never a silent fix.
export async function markLivingStageComplete(store, id, at = new Date().toISOString()) {
  const project = await store.update('sa_projects', { id }, { living_stage_completed_at: at });
  if (!project) throw new Error('NO_SUCH_PROJECT');
  const validation = await validateProject(store, id);
  return { project, validation };
}

// New source re-opens the living stage for the new time points: born_from may be pending again until it has run (rule 15).
export const reopenLivingStage = (store, id) => store.update('sa_projects', { id }, { living_stage_completed_at: null });

// STORY CONFIRMED (MEDIA_LOCKED 2.0): the person confirms the story in conversation once the pre-graph is complete. The marker is
// sa_projects.story_confirmed_at. It counts only while it is not older than the living stage completion, so a new source (which
// re-opens the living stage) un-confirms the story without any write to the reopen path.
export const storyConfirmed = p => Boolean(p?.story_confirmed_at && p.living_stage_completed_at
  && Date.parse(p.story_confirmed_at) >= Date.parse(p.living_stage_completed_at));

export async function markStoryConfirmed(store, user_id, project_id, at = new Date().toISOString()) {
  const project = await ownedProject(store, user_id, project_id);   // not theirs reads as NO_SUCH_PROJECT
  if (!project.living_stage_completed_at) throw new Error('GRAPH_NOT_MATURE');
  if (storyConfirmed(project)) return project;
  return store.update('sa_projects', { id: project_id }, { story_confirmed_at: at });
}

// Missing parents are never rejected (client order): a node without a parent stays as it is, a reference to a node
// that does not exist yet stays pending. validateProject still reports gaps, as information only.
export const bornFromMayBePending = _project => true;
