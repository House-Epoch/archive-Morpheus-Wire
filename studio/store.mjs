// Studio chat and project store. The interface is small so Supabase can replace the dev file backend later:
//   appendChat(user, project, entries[]), readChat(user, project), clearChat(user, project),
//   getProjects(user) -> { [project_id]: { name?, archived?, created_at?, opened_at?, updated } },
//   setProject(user, project_id, { name?, archived?, created_at?, opened_at?, making? }) (created_at/opened_at are server-only ISO strings; making is comic, storyboard, video or null),
//   getComicOrder(user, project, workspace) -> string[] | null, setComicOrder(user, project, workspace, media_ids[]) (a person's comic page order),
//   putSource(user, project, { name, text }), getSource(user, project) -> { name, text, words, at } | null (the attached script),
//   putAttachment(user, project, { name, type, bytes }) -> { id, name, type, size, kind, words?, convert_error? }, getAttachment(user, project, id) -> { name, type, size, kind, bytes } | null (a chat file),
//   getAttachmentText(user, project, id) -> { name, text, words } | { name, text: null, words: 0, convert_error } | null (the converted text of a document file),
//   latestDocumentAttachment(user, project) -> { id, name, text, words } | null (the newest readable document file of the project).
//   readHeld(user, project) -> notes[] (empty when none), writeHeld(user, project, notes[]) replaces the list (the answers held while a build runs).
//   readGraphPlan(user, project) -> { op, nodes, turns, at } | null, writeGraphPlan(user, project, plan | null) (the graph-edit plan awaiting a yes; null clears it).
// A document file (pdf, doc, text) is converted once at upload (studio/convert.mjs); the text sits beside the file as <id>.txt.
import { appendFile, mkdir, readdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { randomBytes } from 'node:crypto';
import path from 'node:path';
import { ATTACHMENT_ID, TEXT_KINDS, attachmentMeta } from './attachments.mjs';
import { toPlainText } from './convert.mjs';
import { MAKING } from './build-facts.mjs';

const wordsOf = text => text.trim().split(/\s+/).filter(Boolean).length;
/** Converts one chat file: { text, words } when it can be read, null when not (the file is kept either way). */
async function convertFile(file) {
  try {
    const { text } = await toPlainText(file);
    return { text, words: wordsOf(text) };
  } catch { return null; }
}
/** The newest first: a file without a time (uploaded before times were kept) sorts last. */
const newestFirst = (a, b) => String(b.at ?? '').localeCompare(String(a.at ?? ''));

const USER = /^[A-Za-z0-9_-]{1,80}$/;
const PROJECT = /^project_[a-z0-9_]{1,160}$/;
const bad = message => Object.assign(new Error(message), { status: 400 });
const okUser = user => { if (typeof user !== 'string' || !USER.test(user)) throw bad('invalid_user'); return user; };
const WORKSPACE = /^workspace_[a-z0-9_]{1,160}$/;
const MEDIA_ID = /^[A-Za-z0-9_.:-]{1,200}$/;
const okWorkspace = workspace => { if (typeof workspace !== 'string' || !WORKSPACE.test(workspace)) throw bad('invalid_workspace'); return workspace; };
const okOrder = ids => {
  if (!Array.isArray(ids) || ids.length > 300 || ids.some(i => typeof i !== 'string' || !MEDIA_ID.test(i)) || new Set(ids).size !== ids.length) throw bad('invalid_order');
  return [...ids];
};
const okProject = project => { if (typeof project !== 'string' || !PROJECT.test(project)) throw bad('invalid_project'); return project; };
const HELD_ID = /^held_\d{1,6}$/;
const HELD_MAX = 100;
/** Held notes: at most HELD_MAX per project, each with a held id. Copied, so the caller cannot change the stored list. */
const okHeld = notes => {
  if (!Array.isArray(notes) || notes.length > HELD_MAX || notes.some(n => !n || typeof n !== 'object' || !HELD_ID.test(String(n.id)))) throw bad('invalid_held');
  return structuredClone(notes);
};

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
  for (const field of ['created_at', 'opened_at']) {
    if (patch && field in patch) {
      const v = patch[field];
      if (typeof v !== 'string' || Number.isNaN(Date.parse(v))) throw bad('invalid_' + field);
      next[field] = v;
    }
  }
  if (patch && 'making' in patch) {
    if (patch.making === null) delete next.making;
    else if (MAKING.includes(patch.making)) next.making = patch.making;
    else throw bad('invalid_making');
  }
  next.updated = new Date().toISOString();
  return next;
}

/** A validated attached script: the text is kept exactly as given (no trim or normalization). */
export function sourceEntry(source) {
  const name = typeof source?.name === 'string' ? source.name.trim().slice(0, 160) : '';
  const text = source?.text;
  if (typeof text !== 'string' || !text.trim()) throw bad('invalid_source');
  if (text.length > 600000) throw Object.assign(new Error('source_too_long'), { status: 413 });
  return { name: name || 'Script', text, words: text.trim().split(/\s+/).length, at: new Date().toISOString() };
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
  const sourceFile = (user, project) => path.join(dir, 'sources', okUser(user), okProject(project) + '.json');
  const orderFile = (user, project) => path.join(dir, 'comic-order', okUser(user), okProject(project) + '.json');
  const heldFile = (user, project) => path.join(dir, 'held', okUser(user), okProject(project) + '.json');
  const planFile = (user, project) => path.join(dir, 'graph-plans', okUser(user), okProject(project) + '.json');
  // Ids are generated here and checked again on read, so a file path never comes from the request or the file name.
  const attachmentFile = (user, project, id, ext) => path.join(dir, 'attachments', okUser(user), okProject(project), id + ext);
  const readOrders = async file => {
    try { const v = JSON.parse(await readFile(file, 'utf8')); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; }
    catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return {}; throw error; }
  };
  const readProjects = async user => {
    try { const v = JSON.parse(await readFile(projectsFile(user), 'utf8')); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; }
    catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return {}; throw error; }
  };
  // The converted text of a document file. A file from before conversion ran is converted now, once, and its text kept.
  const attachmentText = async (user, project, id) => {
    okUser(user); okProject(project);
    if (!ATTACHMENT_ID.test(String(id))) return null;
    const txt = attachmentFile(user, project, id, '.txt');
    return serial(txt, async () => {
      const jsonFile = attachmentFile(user, project, id, '.json');
      let meta;
      try { meta = JSON.parse(await readFile(jsonFile, 'utf8')); }
      catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return null; throw error; }
      if (!TEXT_KINDS.has(meta.kind)) return null;
      if (meta.convert_error) return { name: meta.name, text: null, words: 0, convert_error: meta.convert_error };
      try {
        const text = await readFile(txt, 'utf8');
        return { name: meta.name, text, words: meta.words ?? wordsOf(text) };
      } catch (error) { if (error.code !== 'ENOENT') throw error; }
      let bytes;
      try { bytes = await readFile(attachmentFile(user, project, id, '.bin')); }
      catch (error) { if (error.code === 'ENOENT') return null; throw error; }
      const conv = await convertFile({ name: meta.name, type: meta.type, bytes });
      if (!conv) {
        await writeFile(jsonFile + '.tmp', JSON.stringify({ ...meta, convert_error: 'unreadable' }));
        await rename(jsonFile + '.tmp', jsonFile);
        return { name: meta.name, text: null, words: 0, convert_error: 'unreadable' };
      }
      await writeFile(txt + '.tmp', conv.text);
      await rename(txt + '.tmp', txt);
      await writeFile(jsonFile + '.tmp', JSON.stringify({ ...meta, words: conv.words, text_chars: conv.text.length }));
      await rename(jsonFile + '.tmp', jsonFile);
      return { name: meta.name, text: conv.text, words: conv.words };
    });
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
    async putSource(user, project, source) {
      const file = sourceFile(user, project), entry = sourceEntry(source);
      await serial(file, async () => {
        await mkdir(path.dirname(file), { recursive: true });
        await writeFile(file + '.tmp', JSON.stringify(entry));
        await rename(file + '.tmp', file);
      });
      return { name: entry.name, words: entry.words };
    },
    async getSource(user, project) {
      const file = sourceFile(user, project);
      try { return JSON.parse(await serial(file, () => readFile(file, 'utf8'))); }
      catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return null; throw error; }
    },
    async putAttachment(user, project, file) {
      const meta = { ...attachmentMeta(file), at: new Date().toISOString() };
      const id = 'att_' + randomBytes(8).toString('hex');
      const bin = attachmentFile(user, project, id, '.bin');
      await mkdir(path.dirname(bin), { recursive: true });
      await writeFile(bin, file.bytes);
      if (TEXT_KINDS.has(meta.kind)) {
        const conv = await convertFile({ name: meta.name, type: meta.type, bytes: file.bytes });
        if (conv) {
          await writeFile(attachmentFile(user, project, id, '.txt'), conv.text);
          Object.assign(meta, { words: conv.words, text_chars: conv.text.length });
        } else meta.convert_error = 'unreadable';
      }
      await writeFile(attachmentFile(user, project, id, '.json'), JSON.stringify(meta)); // the metadata lands last: it marks a complete file
      return { id, ...meta };
    },
    async getAttachmentText(user, project, id) { return attachmentText(user, project, id); },
    // The newest document file of this project whose text can be read (the chat's fallback when no script was pasted).
    async latestDocumentAttachment(user, project) {
      okUser(user); okProject(project);
      let names;
      try { names = await readdir(path.join(dir, 'attachments', okUser(user), okProject(project))); }
      catch (error) { if (error.code === 'ENOENT') return null; throw error; }
      const candidates = [];
      for (const n of names) {
        const id = n.endsWith('.json') ? n.slice(0, -5) : '';
        if (!ATTACHMENT_ID.test(id)) continue;
        try {
          const meta = JSON.parse(await readFile(attachmentFile(user, project, id, '.json'), 'utf8'));
          if (TEXT_KINDS.has(meta.kind) && !meta.convert_error) candidates.push({ id, at: meta.at });
        } catch { /* a partial or unreadable entry is skipped */ }
      }
      for (const { id } of candidates.sort(newestFirst)) {
        const doc = await attachmentText(user, project, id);
        if (doc?.text) return { id, name: doc.name, text: doc.text, words: doc.words };
      }
      return null;
    },
    // Records where the file went in Morpheus Wire (media_id), or why it did not (media_error). The metadata is rewritten whole.
    async attachMedia(user, project, id, media) {
      if (!ATTACHMENT_ID.test(String(id))) throw Object.assign(new Error('attachment_not_found'), { status: 404 });
      const file = attachmentFile(user, project, id, '.json');
      let meta;
      try { meta = JSON.parse(await readFile(file, 'utf8')); }
      catch (error) { throw error.code === 'ENOENT' || error instanceof SyntaxError ? Object.assign(new Error('attachment_not_found'), { status: 404 }) : error; }
      await writeFile(file + '.tmp', JSON.stringify({ ...meta, ...media }));
      await rename(file + '.tmp', file);
    },
    async getAttachment(user, project, id) {
      okUser(user); okProject(project);
      if (!ATTACHMENT_ID.test(String(id))) return null;
      try {
        const meta = JSON.parse(await readFile(attachmentFile(user, project, id, '.json'), 'utf8'));
        const bytes = await readFile(attachmentFile(user, project, id, '.bin'));
        return { name: meta.name, type: meta.type, size: meta.size, kind: meta.kind, ...(meta.media_id ? { media_id: meta.media_id } : {}), ...(meta.media_error ? { media_error: meta.media_error } : {}), bytes };
      } catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return null; throw error; }
    },
    async getComicOrder(user, project, workspace) {
      const file = orderFile(user, project); okWorkspace(workspace);
      const all = await serial(file, () => readOrders(file));
      return Array.isArray(all[workspace]) ? all[workspace] : null;
    },
    async setComicOrder(user, project, workspace, media_ids) {
      const file = orderFile(user, project); okWorkspace(workspace);
      const ids = okOrder(media_ids);
      await serial(file, async () => {
        const all = await readOrders(file);
        all[workspace] = ids;
        await mkdir(path.dirname(file), { recursive: true });
        const tmp = file + '.tmp';
        await writeFile(tmp, JSON.stringify(all));
        await rename(tmp, file);
      });
      return [...ids];
    },
    // The answers held while a build runs: one list per person and project, replaced whole (atomic: tmp file, then rename).
    async readHeld(user, project) {
      const file = heldFile(user, project);
      try { const v = JSON.parse(await serial(file, () => readFile(file, 'utf8'))); return Array.isArray(v) ? v : []; }
      catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return []; throw error; }
    },
    async writeHeld(user, project, notes) {
      const file = heldFile(user, project), list = okHeld(notes);
      await serial(file, async () => {
        await mkdir(path.dirname(file), { recursive: true });
        await writeFile(file + '.tmp', JSON.stringify(list));
        await rename(file + '.tmp', file);
      });
      return structuredClone(list);
    },
    async readGraphPlan(user, project) {
      const file = planFile(user, project);
      try { const v = JSON.parse(await serial(file, () => readFile(file, 'utf8'))); return v && typeof v === 'object' ? v : null; }
      catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return null; throw error; }
    },
    async writeGraphPlan(user, project, plan) {
      const file = planFile(user, project);
      await serial(file, async () => {
        if (plan === null) { await rm(file, { force: true }); return; }
        await mkdir(path.dirname(file), { recursive: true });
        await writeFile(file + '.tmp', JSON.stringify(plan));
        await rename(file + '.tmp', file);
      });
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
  const chats = new Map(), projects = new Map(), sources = new Map(), orders = new Map(), attachments = new Map(), held = new Map(), plans = new Map();
  const key = (user, project) => okUser(user) + '/' + okProject(project);
  return {
    async putAttachment(user, project, file) {
      const meta = { ...attachmentMeta(file), at: new Date().toISOString() };
      const id = 'att_' + randomBytes(8).toString('hex');
      let text = null;
      if (TEXT_KINDS.has(meta.kind)) {
        const conv = await convertFile({ name: meta.name, type: meta.type, bytes: file.bytes });
        if (conv) { text = conv.text; Object.assign(meta, { words: conv.words, text_chars: conv.text.length }); }
        else meta.convert_error = 'unreadable';
      }
      attachments.set(key(user, project) + '/' + id, { meta, bytes: Buffer.from(file.bytes), text });
      return { id, ...meta };
    },
    async getAttachmentText(user, project, id) {
      if (!ATTACHMENT_ID.test(String(id))) return null;
      const held = attachments.get(key(user, project) + '/' + id);
      if (!held || !TEXT_KINDS.has(held.meta.kind)) return null;
      if (held.meta.convert_error) return { name: held.meta.name, text: null, words: 0, convert_error: held.meta.convert_error };
      return { name: held.meta.name, text: held.text, words: held.meta.words };
    },
    // The newest document file of this project whose text can be read (the chat's fallback when no script was pasted).
    async latestDocumentAttachment(user, project) {
      const prefix = key(user, project) + '/';
      const held = [...attachments].filter(([k, v]) => k.startsWith(prefix) && TEXT_KINDS.has(v.meta.kind) && v.text !== null)
        .sort(([, a], [, b]) => newestFirst(a.meta, b.meta))[0];
      return held ? { id: held[0].slice(prefix.length), name: held[1].meta.name, text: held[1].text, words: held[1].meta.words } : null;
    },
    async attachMedia(user, project, id, media) {
      const held = attachments.get(key(user, project) + '/' + id);
      if (!held) throw Object.assign(new Error('attachment_not_found'), { status: 404 });
      Object.assign(held.meta, media);
    },
    async getAttachment(user, project, id) {
      if (!ATTACHMENT_ID.test(String(id))) return null;
      const held = attachments.get(key(user, project) + '/' + id);
      return held ? { ...held.meta, bytes: Buffer.from(held.bytes) } : null;
    },
    async appendChat(user, project, entries) { const k = key(user, project); chats.set(k, [...(chats.get(k) || []), ...structuredClone(entries || [])]); },
    async readChat(user, project) { return structuredClone(chats.get(key(user, project)) || []); },
    async clearChat(user, project) { chats.delete(key(user, project)); },
    async putSource(user, project, source) { const e = sourceEntry(source); sources.set(key(user, project), e); return { name: e.name, words: e.words }; },
    async getSource(user, project) { return structuredClone(sources.get(key(user, project)) || null); },
    async getComicOrder(user, project, workspace) { okWorkspace(workspace); return structuredClone(orders.get(key(user, project) + '/' + workspace) || null); },
    async setComicOrder(user, project, workspace, media_ids) {
      const k = key(user, project) + '/' + okWorkspace(workspace), ids = okOrder(media_ids);
      orders.set(k, ids);
      return [...ids];
    },
    async readHeld(user, project) { return structuredClone(held.get(key(user, project)) || []); },
    async writeHeld(user, project, notes) { const list = okHeld(notes); held.set(key(user, project), list); return structuredClone(list); },
    async readGraphPlan(user, project) { return structuredClone(plans.get(key(user, project)) || null); },
    async writeGraphPlan(user, project, plan) { if (plan === null) plans.delete(key(user, project)); else plans.set(key(user, project), structuredClone(plan)); },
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
