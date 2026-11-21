// PROJECTS + USERS - Story Atom owns both (DECIDED Oct 19). User ids remain namespaced; project ids are opaque UUIDs.
// User ids are authoritative for Story Atom and Morpheus Wire alike (the shared token carries them).
import { newProjectId, projectId, userId } from './ids.mjs';
import { validateProject } from './validator.mjs';

const missingProjectIdentityColumn = error => ['42703', 'PGRST204'].includes(error?.code)
  || /(?:identity_id|legacy_id).*(?:does not exist|schema cache|column)|column .*?(?:identity_id|legacy_id).*?(?:does not exist|schema cache)/i.test(error?.message || '');

async function insertWithSuffix(store, table, base, row, resolveConflict = null) {
  for (let n = 1; n < 1000; n++) {
    const id = n === 1 ? base : `${base}_${n}`;
    try { return await store.insert(table, { ...row, id }); }
    catch (e) {
      if (e.message !== 'CONFLICT') throw e;
      const resolved = await resolveConflict?.();
      if (resolved) return resolved;
    }
  }
  throw new Error('ID_EXHAUSTED');
}

const missingAuthUserIdColumn = error => ['42703', 'PGRST204'].includes(error?.code)
  || /auth_user_id.*(?:does not exist|schema cache|column)|column .*auth_user_id.*(?:does not exist|schema cache)/i.test(error?.message || '');

export async function createUser(store, { name, email = null, auth_subject = null, auth_user_id = null }) {
  const row = { email, display_name: name || null, auth_subject, ...(auth_user_id ? { auth_user_id } : {}) };
  try {
    return await insertWithSuffix(store, 'sa_users', userId(name || email), row, async () => {
      if (!auth_user_id) return null;
      const hits = await store.list('sa_users', { auth_user_id }, { limit: 2 });
      if (hits.length > 1) throw new Error('AMBIGUOUS_AUTH_USER_MAPPING');
      return hits[0] ?? null;
    });
  }
  catch (error) {
    if (!auth_user_id || !missingAuthUserIdColumn(error)) throw error;
    const { auth_user_id: _ignored, ...legacyRow } = row;
    return insertWithSuffix(store, 'sa_users', userId(name || email), legacyRow);
  }
}

export async function getUser(store, id) {
  const u = await store.get('sa_users', { id });
  if (!u) throw new Error('NO_SUCH_USER');
  return u;
}

// web-home user setup: the same sign-in subject always maps to the same user_<name>
export async function findOrCreateUser(store, { name, email = null, auth_subject = null, auth_user_id = null }) {
  // OAuth can supply both fields. Prefer the canonical Supabase auth mapping
  // because old rows may share the same auth_subject but own a different project set.
  if (auth_user_id) {
    try {
      const hits = await store.list('sa_users', { auth_user_id }, { limit: 2 });
      if (hits.length > 1) throw new Error('AMBIGUOUS_AUTH_USER_MAPPING');
      if (hits[0]) return hits[0];
    } catch (error) {
      if (error.message === 'AMBIGUOUS_AUTH_USER_MAPPING') throw error;
      if (!missingAuthUserIdColumn(error)) throw error;
    }
  }
  if (auth_subject) {
    const hits = await store.list('sa_users', { auth_subject }, { limit: 2 });
    if (hits.length > 1) throw new Error('AMBIGUOUS_AUTH_SUBJECT_MAPPING');
    if (hits[0]) return hits[0];
  }
  // Email is only a fallback for callers without an authenticated identity.
  // An authenticated person with no mapping gets a new account, never another
  // person's row just because the email happens to match.
  if (!auth_user_id && !auth_subject && email) {
    const hits = await store.list('sa_users', { email }, { limit: 2 });
    if (hits.length > 1) throw new Error('AMBIGUOUS_USER_EMAIL_MAPPING');
    if (hits[0]) return hits[0];
  }
  return createUser(store, { name, email, auth_subject, auth_user_id });
}

export async function createProject(store, { owner_id, name }) {
  const baseAlias = projectId(name);
  let identityColumns = true;
  for (let suffix = 1; suffix < 1000; suffix++) {
    const legacy_id = suffix === 1 ? baseAlias : `${baseAlias}_${suffix}`;
    let existingAlias = null;
    if (identityColumns) {
      try { [existingAlias] = await store.list('sa_projects', { legacy_id }, { limit: 1 }); }
      catch (error) {
        if (!missingProjectIdentityColumn(error)) throw error;
        identityColumns = false;
      }
    }
    if (existingAlias || await store.get('sa_projects', { id: legacy_id })) continue;
    try {
      const id = newProjectId();
      return await store.insert('sa_projects', { id, ...(identityColumns ? { identity_id: id, legacy_id } : {}), owner_id, name,
        living_stage_completed_at: null, default_media_style: null, cover_media_id: null, current_workspace_id: null });
    } catch (error) {
      if (error.message !== 'CONFLICT') throw error;
      // A concurrent same-name create can claim this alias after the read above.
    }
  }
  throw new Error('PROJECT_ALIAS_EXHAUSTED');
}

export async function resolveProject(store, id) {
  if (typeof id !== 'string') return null;
  const exact = store.projectMetadata ? await store.projectMetadata(id) : await store.get('sa_projects', { id });
  if (exact) return exact;
  try {
    const [identity] = await store.list('sa_projects', { identity_id: id }, { limit: 1 });
    if (identity) return identity;
  } catch (error) {
    if (!missingProjectIdentityColumn(error)) throw error;
  }
  try {
    const [alias] = await store.list('sa_projects', { legacy_id: id }, { limit: 1 });
    return alias ?? null;
  } catch (error) {
    if (missingProjectIdentityColumn(error)) return null;
    throw error;
  }
}

// `project_id` is the key persisted by existing consumers (Studio chats, media,
// and project metadata). UUIDs remain accepted as aliases, but must not replace
// that storage key in public responses.
export const publicProjectId = project => project?.id;

export async function publicizeProjectReferences(store, userId, value) {
  const resolved = new Map();
  const projectOf = async id => {
    if (typeof id !== 'string') return null;
    if (resolved.has(id)) return resolved.get(id);
    const pending = resolveProject(store, id).catch(error => {
      if (missingProjectIdentityColumn(error)) return null;
      throw error;
    }).then(project => project?.owner_id === userId ? project : null);
    resolved.set(id, pending);
    return pending;
  };
  const publicId = async id => {
    if (typeof id !== 'string') return id;
    return (await projectOf(id))?.id ?? id;
  };
  const visit = async item => {
    if (Array.isArray(item)) return Promise.all(item.map(value => visit(value)));
    if (!item || typeof item !== 'object') return item;
    const projectId = typeof item.project_id === 'string' ? await publicId(item.project_id) : null;
    const project = typeof item.project_id === 'string' ? await projectOf(item.project_id) : null;
    const identityId = project?.identity_id && project.identity_id !== project.id ? project.identity_id : null;
    const out = {};
    for (const [field, child] of Object.entries(item)) {
      if (field === 'project_id') out[field] = await publicId(child);
      else if (field === 'content_text' && typeof child === 'string' && typeof item.project_id === 'string')
        out[field] = child.replaceAll(item.project_id, projectId);
      else if (field === 'project' && child && typeof child === 'object' && typeof child.id === 'string')
        out[field] = { ...await visit(child), id: await publicId(child.id) };
      else out[field] = await visit(child, field);
    }
    if (identityId && !Object.hasOwn(out, 'identity_id')) out.identity_id = identityId;
    const contentText = Object.getOwnPropertyDescriptor(item, 'content_text');
    if (contentText && typeof contentText.value === 'string' && typeof item.project_id === 'string' && !Object.hasOwn(out, 'content_text'))
      Object.defineProperty(out, 'content_text', { ...contentText, value: contentText.value.replaceAll(item.project_id, projectId) });
    return out;
  };
  return visit(value);
}

export async function getProject(store, id) {
  const p = await resolveProject(store, id);
  if (!p) throw new Error('NO_SUCH_PROJECT');
  return p;
}

// Ownership check for every served call: a project that is not the user's reads as missing (never leaks that it exists).
export async function ownedProject(store, user_id, project_id, {allowDeleting = false} = {}) {
  const p = await resolveProject(store, project_id);
  if (!p || !user_id || p.owner_id !== user_id) throw new Error('NO_SUCH_PROJECT');
  if (p.deletion_started_at && !allowDeleting) throw new Error('PROJECT_DELETING');
  return p;
}

export const listProjects = (store, owner_id) => store.list('sa_projects', { owner_id }, { order: 'created_at.asc' });

export async function projectDeletionPhase(store, owner, id, confirmation, action) {
  const p=await ownedProject(store,owner,id,{allowDeleting:true});
  const okConfirm=typeof confirmation==='string'&&[p.id,p.identity_id,p.legacy_id].filter(Boolean).includes(confirmation);
  if(!okConfirm)throw new Error('PROJECT_DELETE_CONFIRMATION_REQUIRED');
  let receipt=await store.get('sa_project_deletions',{project_id:p.id});
  if(action==='delete_abort') {
    if(receipt?.phase==='deleted')throw new Error('PROJECT_CLEANUP_ALREADY_STARTED');
    await store.update('sa_projects',{id:p.id},{deletion_started_at:null});
    await store.remove('sa_project_deletions',{project_id:p.id,owner_id:owner});
    return {project_id:p.id,aborted:true};
  }
  if(!p.deletion_started_at)await store.update('sa_projects',{id:p.id},{deletion_started_at:new Date().toISOString()});
  if(!receipt) {
    try {receipt=await store.insert('sa_project_deletions',{project_id:p.id,owner_id:owner,phase:'preparing'});}
    catch(e){if(e.message!=='CONFLICT')throw e;receipt=await store.get('sa_project_deletions',{project_id:p.id});}
  }
  if((await store.list('sa_runs',{project_id:p.id})).some(r=>r.status==='running')) {
    if(receipt.phase==='preparing')await projectDeletionPhase(store,owner,p.id,p.id,'delete_abort');
    throw new Error('PROJECT_HAS_ACTIVE_RUN');
  }
  if(action==='delete_commit')receipt=await store.update('sa_project_deletions',{project_id:p.id},{phase:'cleaning'});
  return {project_id:p.id,phase:receipt.phase};
}

// Lifecycle deletion only; semantic graph content is never rewritten.
// agent: Roxy
export async function deleteProject(store, owner, id, confirmation, dryRun = false) {
  const project = await ownedProject(store, owner, id, {allowDeleting:true});
  const okConfirm = typeof confirmation === 'string' && [project.id, project.identity_id, project.legacy_id].filter(Boolean).includes(confirmation);
  if (!okConfirm) throw new Error('PROJECT_DELETE_CONFIRMATION_REQUIRED');
  if ((await store.list('sa_runs', { project_id: project.id })).some(r => r.status === 'running'))
    throw new Error('PROJECT_HAS_ACTIVE_RUN');
  if (dryRun) return {project_id:project.id,ready:true,permanent:true};
  await projectDeletionPhase(store,owner,project.id,project.id,'delete_commit');
  for (const table of ['sa_connection_checks', 'sa_presses', 'sa_provider_tasks', 'sa_runs',
    'sa_edges', 'sa_node_versions', 'sa_flags', 'sa_workspaces', 'sa_nodes', 'sa_time_points',
    'sa_sources', 'sa_graph_revisions', 'sh_observations'])
    await store.remove(table, { project_id: project.id });
  await store.remove('sa_projects', { id: project.id, owner_id: owner });
  await store.update('sa_project_deletions',{project_id:project.id},{phase:'deleted'});
  return { project_id: project.id, deleted: true, permanent: true, scope: 'story',
    note: 'Studio and media cleanup must complete before this final story deletion.' };
}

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
  let project = await ownedProject(store, user_id, project_id);   // not theirs reads as NO_SUCH_PROJECT
  if (!project.living_stage_completed_at) { const [s, t, n] = await Promise.all([store.list('sa_sources', { project_id: project.id }), store.list('sa_time_points', { project_id: project.id }), store.list('sa_nodes', { project_id: project.id })]); if ((s.length === 0 || t.some(tp => tp.source_span?.direct === true)) && t.length > 0 && n.length > 0) project = await store.update('sa_projects', { id: project.id }, { living_stage_completed_at: at }); else throw new Error('GRAPH_NOT_MATURE'); }
  if (storyConfirmed(project)) return project;
  return store.update('sa_projects', { id: project.id }, { story_confirmed_at: at });
}

// Missing parents are never rejected (client order): a node without a parent stays as it is, a reference to a node
// that does not exist yet stays pending. validateProject still reports gaps, as information only.
export const bornFromMayBePending = _project => true;
