// PROJECTS + USERS - Story Atom owns both (DECIDED Oct 19). Ids are code-built: user_<name>, project_<name>.
import { projectId, userId } from './ids.mjs';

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

export const createProject = (store, { owner_id, name }) =>
  insertWithSuffix(store, 'sa_projects', projectId(name), { owner_id, name, living_stage_completed_at: null, default_media_style: null, cover_media_id: null });

export async function getProject(store, id) {
  const p = await store.get('sa_projects', { id });
  if (!p) throw new Error('NO_SUCH_PROJECT');
  return p;
}

// After the LIVING STAGE has run, born_from must be complete (rule 15); from then on a missing parent = flag.
export const markLivingStageComplete = (store, id, at = new Date().toISOString()) =>
  store.update('sa_projects', { id }, { living_stage_completed_at: at });

export const bornFromMayBePending = project => !project.living_stage_completed_at;
