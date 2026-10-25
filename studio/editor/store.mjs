// Editor storage, per person. Two backends behind one interface (studio/store.mjs studioBackend):
//   file (dev, tests): <dataDir>/editor/<user>/media.json + media/<em_id>.<ext>, timelines/<project>.json, transcripts/<em_id>.json,
//     renders/<rnd_id>.mp4 + renders.json. Every write is atomic (tmp + rename) and serialized per person.
//   supabase (cloud): studio_editor_media, studio_editor_timelines, studio_editor_transcripts, studio_editor_renders; the bytes of
//     media and renders sit in the private bucket studio-attachments under <user_id>/editor/. ffmpeg needs real files, so each media
//     file and render is also kept in a scratch folder (os.tmpdir(), never a volume). The scratch copy is downloaded the first time
//     the store hands out its path (mediaList, mediaGet, mediaByMorpheusId, renderGet); a scratch copy is a cache, not the record.
// All ids are validated, so no path can leave the person's folder; every async method rejects (never throws synchronously) on a
// bad id. renderPath and workDir are the synchronous lookups.
import { randomBytes } from 'node:crypto';
import { openAsBlob } from 'node:fs';
import { copyFile, mkdir, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { studioDb } from '../store.mjs';
import { studioBackend } from '../db/client.mjs';

export const USER = /^[A-Za-z0-9_-]{1,80}$/;
export const PROJECT = /^project_[a-z0-9_]{1,160}$/;
export const MEDIA_ID = /^em_[0-9a-f]{24}$/;
export const RENDER_ID = /^rnd_[0-9a-f]{24}$/;
const EXT = /^[a-z0-9]{1,5}$/;
const fail = (status, message) => Object.assign(new Error(message), { status });

export const newMediaId = () => 'em_' + randomBytes(12).toString('hex');
export const newRenderId = () => 'rnd_' + randomBytes(12).toString('hex');

const okUser = u => { if (typeof u !== 'string' || !USER.test(u)) throw fail(400, 'invalid_user'); return u; };
const okProject = p => { if (typeof p !== 'string' || !PROJECT.test(p)) throw fail(400, 'invalid_project'); return p; };
const okMedia = id => { if (typeof id !== 'string' || !MEDIA_ID.test(id)) throw fail(400, 'invalid_media'); return id; };
const okRender = id => { if (typeof id !== 'string' || !RENDER_ID.test(id)) throw fail(400, 'invalid_render'); return id; };

/** One promise chain per key: writes for the same person never interleave. */
function perKey() {
  const chains = new Map();
  return (key, task) => {
    const run = (chains.get(key) || Promise.resolve()).catch(() => undefined).then(task);
    chains.set(key, run);
    run.finally(() => { if (chains.get(key) === run) chains.delete(key); }).catch(() => undefined);
    return run;
  };
}

async function moveIn(from, to) {
  await mkdir(path.dirname(to), { recursive: true });
  try { await rename(from, to); } catch (e) {
    if (e.code !== 'EXDEV') throw e;
    await copyFile(from, to); await rm(from, { force: true });
  }
}

/** Makes sure a scratch copy exists: returns the path, downloading the bytes once when the copy is missing. */
async function materialize(file, fetchBytes) {
  try { await stat(file); return file; } catch (e) { if (e.code !== 'ENOENT') throw e; }
  const bytes = await fetchBytes();
  if (!bytes) return file;
  await mkdir(path.dirname(file), { recursive: true });
  const tmp = file + '.' + randomBytes(4).toString('hex') + '.tmp';
  await writeFile(tmp, bytes);
  await rename(tmp, file);
  return file;
}

export function createEditorStore(dataDir, { env = {}, db, scratchDir } = {}) {
  if (db || studioBackend(env) === 'supabase') {
    return createEditorSupabaseStore({ db: db ?? studioDb(env), scratchDir: scratchDir ?? path.join(os.tmpdir(), 'morpheus-studio-editor') });
  }
  return createEditorFileStore(dataDir);
}

function createEditorFileStore(dataDir) {
  const serial = perKey();
  const root = user => path.join(dataDir, 'editor', okUser(user));
  const sub = (user, ...parts) => path.join(root(user), ...parts);

  async function readJson(file, fallback) {
    try { return JSON.parse(await readFile(file, 'utf8')); } catch (e) { if (e.code === 'ENOENT') return fallback; throw e; }
  }
  async function writeJson(file, value) {
    await mkdir(path.dirname(file), { recursive: true });
    const tmp = file + '.' + randomBytes(4).toString('hex') + '.tmp';
    await writeFile(tmp, JSON.stringify(value));
    await rename(tmp, file);
  }

  const view = (user, item) => ({ ...item, path: sub(user, 'media', item.id + '.' + item.ext) });

  return {
    userDir: root,
    workDir: user => sub(user, 'work'),
    newMediaId, newRenderId,

    async addMedia(user, meta, tmpFile) {
      okUser(user);
      const ext = String(meta?.ext || '').toLowerCase().replace(/^\./, '');
      if (!EXT.test(ext)) throw fail(400, 'invalid_ext');
      const id = newMediaId();
      return serial(user, async () => {
        const list = await readJson(sub(user, 'media.json'), []);
        const dest = sub(user, 'media', id + '.' + ext);
        await moveIn(tmpFile, dest);
        const size = meta.size ?? (await stat(dest)).size;
        const item = {
          id, name: String(meta.name || 'media').slice(0, 120), ext, kind: meta.kind,
          duration: meta.duration ?? null, width: meta.width ?? null, height: meta.height ?? null,
          has_audio: Boolean(meta.has_audio), has_video: Boolean(meta.has_video), size,
          source: meta.source || 'local', ...(meta.media_id ? { media_id: meta.media_id } : {}),
          ...(meta.project ? { project: meta.project } : {}), created_at: new Date().toISOString(),
        };
        list.push(item);
        await writeJson(sub(user, 'media.json'), list);
        return view(user, item);
      });
    },
    async mediaList(user) {
      okUser(user);
      return (await readJson(sub(user, 'media.json'), [])).map(i => view(user, i));
    },
    async mediaGet(user, id) {
      okMedia(id);
      const item = (await readJson(sub(okUser(user), 'media.json'), [])).find(i => i.id === id);
      return item ? view(user, item) : null;
    },
    async mediaByMorpheusId(user, mediaId) {
      const item = (await readJson(sub(okUser(user), 'media.json'), [])).find(i => i.media_id === mediaId);
      return item ? view(user, item) : null;
    },

    async saveTimeline(user, project, timeline) {
      okProject(project); okUser(user);
      return serial(user, () => writeJson(sub(user, 'timelines', project + '.json'), timeline));
    },
    async loadTimeline(user, project) { return readJson(sub(okUser(user), 'timelines', okProject(project) + '.json'), null); },

    async getTranscript(user, emId) { return readJson(sub(okUser(user), 'transcripts', okMedia(emId) + '.json'), null); },
    async saveTranscript(user, emId, transcript) {
      okMedia(emId); okUser(user);
      return serial(user, () => writeJson(sub(user, 'transcripts', emId + '.json'), transcript));
    },

    /** Records a finished render: its file is already at renderPath(user, id). */
    async addRender(user, render) {
      okUser(user); okRender(render?.id); okProject(render.project);
      return serial(user, async () => {
        const list = await readJson(sub(user, 'renders.json'), []);
        list.push(render);
        await writeJson(sub(user, 'renders.json'), list);
        return render;
      });
    },
    async listRenders(user, project) {
      const all = await readJson(sub(okUser(user), 'renders.json'), []);
      return (project ? all.filter(r => r.project === okProject(project)) : all).slice().reverse();
    },
    async renderGet(user, id) {
      okRender(id);
      return (await readJson(sub(okUser(user), 'renders.json'), [])).find(r => r.id === id) || null;
    },
    renderPath(user, id) { return sub(okUser(user), 'renders', okRender(id) + '.mp4'); },
  };
}

function createEditorSupabaseStore({ db, scratchDir }) {
  const serial = perKey();
  const local = (user, ...parts) => path.join(scratchDir, okUser(user), ...parts);
  const mediaKey = (user, id, ext) => okUser(user) + '/editor/media/' + id + '.' + ext;
  const renderKey = (user, id) => okUser(user) + '/editor/renders/' + id + '.mp4';
  const iso = v => (v == null ? null : new Date(v).toISOString());

  const itemOf = row => ({
    id: row.id, name: row.name, ext: row.ext, kind: row.kind, duration: row.duration, width: row.width, height: row.height,
    has_audio: row.has_audio, has_video: row.has_video, size: row.size, source: row.source,
    ...(row.morpheus_media_id ? { media_id: row.morpheus_media_id } : {}),
    ...(row.project_id ? { project: row.project_id } : {}),
    created_at: iso(row.created_at),
  });
  // The item plus its scratch path (the file is fetched from the bucket when the scratch copy is missing).
  const viewOf = async (user, item) => {
    const file = await materialize(local(user, 'media', item.id + '.' + item.ext), () => db.storage.download(mediaKey(user, item.id, item.ext)));
    return { ...item, path: file };
  };
  const mediaRow = async (user, where) => {
    const [row] = await db.select('studio_editor_media', { user_id: okUser(user), ...where }, { order: [['seq', true]], limit: 1 });
    return row || null;
  };

  return {
    userDir: user => local(user),
    workDir: user => local(user, 'work'),
    newMediaId, newRenderId,

    async addMedia(user, meta, tmpFile) {
      okUser(user);
      const ext = String(meta?.ext || '').toLowerCase().replace(/^\./, '');
      if (!EXT.test(ext)) throw fail(400, 'invalid_ext');
      const id = newMediaId();
      return serial(user, async () => {
        const size = meta.size ?? (await stat(tmpFile)).size;
        const item = {
          id, name: String(meta.name || 'media').slice(0, 120), ext, kind: meta.kind,
          duration: meta.duration ?? null, width: meta.width ?? null, height: meta.height ?? null,
          has_audio: Boolean(meta.has_audio), has_video: Boolean(meta.has_video), size,
          source: meta.source || 'local', ...(meta.media_id ? { media_id: meta.media_id } : {}),
          ...(meta.project ? { project: meta.project } : {}), created_at: new Date().toISOString(),
        };
        await db.storage.upload(mediaKey(user, id, ext), await openAsBlob(tmpFile), 'application/octet-stream');
        await db.insert('studio_editor_media', [{
          user_id: user, id, name: item.name, ext, kind: item.kind, duration: item.duration, width: item.width, height: item.height,
          has_audio: item.has_audio, has_video: item.has_video, size, source: item.source,
          morpheus_media_id: item.media_id ?? null, project_id: item.project ?? null, created_at: item.created_at,
        }]);
        await moveIn(tmpFile, local(user, 'media', id + '.' + ext));
        return viewOf(user, item);
      });
    },
    async mediaList(user) {
      okUser(user);
      const rows = await db.select('studio_editor_media', { user_id: user }, { order: [['seq', true]] });
      const out = [];
      for (const row of rows) out.push(await viewOf(user, itemOf(row)));
      return out;
    },
    async mediaGet(user, id) {
      okMedia(id);
      const row = await mediaRow(user, { id });
      return row ? viewOf(user, itemOf(row)) : null;
    },
    async mediaByMorpheusId(user, mediaId) {
      const row = await mediaRow(user, { morpheus_media_id: mediaId });
      return row ? viewOf(user, itemOf(row)) : null;
    },

    async saveTimeline(user, project, timeline) {
      okProject(project); okUser(user);
      return serial(user, () => db.upsert('studio_editor_timelines', { user_id: user, project_id: project, timeline }, ['user_id', 'project_id']));
    },
    async loadTimeline(user, project) {
      const [row] = await db.select('studio_editor_timelines', { user_id: okUser(user), project_id: okProject(project) }, { limit: 1 });
      return row ? row.timeline : null;
    },

    async getTranscript(user, emId) {
      const [row] = await db.select('studio_editor_transcripts', { user_id: okUser(user), editor_media_id: okMedia(emId) }, { limit: 1 });
      return row ? row.transcript : null;
    },
    async saveTranscript(user, emId, transcript) {
      okMedia(emId); okUser(user);
      return serial(user, () => db.upsert('studio_editor_transcripts', { user_id: user, editor_media_id: emId, transcript }, ['user_id', 'editor_media_id']));
    },

    /** Records a finished render: its file is already at renderPath(user, id); the bytes go to the bucket, the scratch copy stays. */
    async addRender(user, render) {
      okUser(user); okRender(render?.id); okProject(render.project);
      return serial(user, async () => {
        await db.storage.upload(renderKey(user, render.id), await openAsBlob(local(user, 'renders', render.id + '.mp4')), 'video/mp4');
        await db.insert('studio_editor_renders', [{ user_id: user, id: render.id, project_id: render.project, render }]);
        return render;
      });
    },
    async listRenders(user, project) {
      const where = { user_id: okUser(user) };
      if (project) where.project_id = okProject(project);
      const rows = await db.select('studio_editor_renders', where, { order: [['seq', false]] });
      return rows.map(r => r.render);
    },
    async renderGet(user, id) {
      okRender(id);
      const [row] = await db.select('studio_editor_renders', { user_id: okUser(user), id }, { limit: 1 });
      if (!row) return null;
      await materialize(local(user, 'renders', id + '.mp4'), () => db.storage.download(renderKey(user, id)));
      return row.render;
    },
    renderPath(user, id) { return local(okUser(user), 'renders', okRender(id) + '.mp4'); },
  };
}
