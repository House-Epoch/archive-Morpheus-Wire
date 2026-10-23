// Editor storage, per person under <dataDir>/editor/<user>/:
//   media.json + media/<em_id>.<ext>, timelines/<project>.json, transcripts/<em_id>.json, renders/<rnd_id>.mp4 + renders.json
// Every write is atomic (tmp + rename) and serialized per person. All ids are validated, so no path can leave the person's folder;
// every async method rejects (never throws synchronously) on a bad id. renderPath is the one synchronous lookup.
import { randomBytes } from 'node:crypto';
import { copyFile, mkdir, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';

export const USER = /^[A-Za-z0-9_-]{1,80}$/;
export const PROJECT = /^project_[a-z0-9_]{1,160}$/;
export const MEDIA_ID = /^em_[0-9a-f]{24}$/;
export const RENDER_ID = /^rnd_[0-9a-f]{24}$/;
const EXT = /^[a-z0-9]{1,5}$/;
const fail = (status, message) => Object.assign(new Error(message), { status });

export const newMediaId = () => 'em_' + randomBytes(12).toString('hex');
export const newRenderId = () => 'rnd_' + randomBytes(12).toString('hex');

export function createEditorStore(dataDir) {
  const chains = new Map();
  const serial = (user, task) => {
    const run = (chains.get(user) || Promise.resolve()).catch(() => undefined).then(task);
    chains.set(user, run);
    run.finally(() => { if (chains.get(user) === run) chains.delete(user); }).catch(() => undefined);
    return run;
  };
  const okUser = u => { if (typeof u !== 'string' || !USER.test(u)) throw fail(400, 'invalid_user'); return u; };
  const okProject = p => { if (typeof p !== 'string' || !PROJECT.test(p)) throw fail(400, 'invalid_project'); return p; };
  const okMedia = id => { if (typeof id !== 'string' || !MEDIA_ID.test(id)) throw fail(400, 'invalid_media'); return id; };
  const okRender = id => { if (typeof id !== 'string' || !RENDER_ID.test(id)) throw fail(400, 'invalid_render'); return id; };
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
  async function moveIn(from, to) {
    await mkdir(path.dirname(to), { recursive: true });
    try { await rename(from, to); } catch (e) {
      if (e.code !== 'EXDEV') throw e;
      await copyFile(from, to); await rm(from, { force: true });
    }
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
