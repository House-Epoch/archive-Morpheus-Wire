// Studio chat and project store. The interface is small so Supabase can replace the dev file backend later:
//   appendChat(user, project, entries[]), readChat(user, project), clearChat(user, project),
//   getProjects(user) -> { [project_id]: { name?, archived?, updated } }, setProject(user, project_id, { name?, archived? }).
import { appendFile, mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';

const USER = /^[A-Za-z0-9_-]{1,80}$/;
const PROJECT = /^project_[a-z0-9_]{1,160}$/;
const bad = message => Object.assign(new Error(message), { status: 400 });
const okUser = user => { if (typeof user !== 'string' || !USER.test(user)) throw bad('invalid_user'); return user; };
const okProject = project => { if (typeof project !== 'string' || !PROJECT.test(project)) throw bad('invalid_project'); return project; };

/** Applies a patch to one project entry (shared by both backends). */
function patchEntry(current, patch) {
  const next = { ...(current || {}) };
  if (patch && 'name' in patch) {
    if (patch.name !== null && typeof patch.name !== 'string') throw bad('invalid_name');
    const name = (patch.name ?? '').trim();
    if (name.length > 120) throw bad('name_too_long');
    if (name) next.name = name; else delete next.name;
  }
  if (patch && 'archived' in patch) {
    if (typeof patch.archived !== 'boolean') throw bad('invalid_archived');
    if (patch.archived) next.archived = true; else delete next.archived;
  }
  next.updated = new Date().toISOString();
  return next;
}

/** One promise chain per key: writes to the same file never interleave. */
function serializer() {
  const chains = new Map();
  return (key, task) => {
    const run = (chains.get(key) || Promise.resolve()).catch(() => undefined).then(task);
    chains.set(key, run);
    run.finally(() => { if (chains.get(key) === run) chains.delete(key); }).catch(() => undefined);
    return run;
  };
}

export function createFileStore(dir) {
  const serial = serializer();
  const chatFile = (user, project) => path.join(dir, 'chats', okUser(user), okProject(project) + '.jsonl');
  const projectsFile = user => path.join(dir, 'projects', okUser(user) + '.json');
  const readProjects = async user => {
    try { const v = JSON.parse(await readFile(projectsFile(user), 'utf8')); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; }
    catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return {}; throw error; }
  };
  return {
    async appendChat(user, project, entries) {
      const file = chatFile(user, project);
      const lines = (entries || []).map(e => JSON.stringify(e) + '\n').join('');
      if (!lines) return;
      await serial(file, async () => { await mkdir(path.dirname(file), { recursive: true }); await appendFile(file, lines); });
    },
    async readChat(user, project) {
      const file = chatFile(user, project);
      let text;
      try { text = await serial(file, () => readFile(file, 'utf8')); }
      catch (error) { if (error.code === 'ENOENT') return []; throw error; }
      const out = [];
      for (const line of text.split('\n')) {
        if (!line.trim()) continue;
        try { out.push(JSON.parse(line)); } catch { /* a partial or corrupt line is skipped */ }
      }
      return out;
    },
    async clearChat(user, project) {
      const file = chatFile(user, project);
      await serial(file, () => rm(file, { force: true }));
    },
    async getProjects(user) {
      const file = projectsFile(user);
      return serial(file, () => readProjects(user));
    },
    async setProject(user, project_id, patch) {
      okProject(project_id);
      const file = projectsFile(user);
      return serial(file, async () => {
        const all = await readProjects(user);
        all[project_id] = patchEntry(all[project_id], patch);
        await mkdir(path.dirname(file), { recursive: true });
        const tmp = file + '.tmp';
        await writeFile(tmp, JSON.stringify(all, null, 1));
        await rename(tmp, file);
        return all[project_id];
      });
    },
  };
}

export function createMemoryStore() {
  const chats = new Map(), projects = new Map();
  const key = (user, project) => okUser(user) + '/' + okProject(project);
  return {
    async appendChat(user, project, entries) { const k = key(user, project); chats.set(k, [...(chats.get(k) || []), ...structuredClone(entries || [])]); },
    async readChat(user, project) { return structuredClone(chats.get(key(user, project)) || []); },
    async clearChat(user, project) { chats.delete(key(user, project)); },
    async getProjects(user) { return structuredClone(projects.get(okUser(user)) || {}); },
    async setProject(user, project_id, patch) {
      okProject(project_id);
      const all = projects.get(okUser(user)) || {};
      all[project_id] = patchEntry(all[project_id], patch);
      projects.set(user, all);
      return structuredClone(all[project_id]);
    },
  };
}
