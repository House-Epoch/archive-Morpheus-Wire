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
// Two backends behind the same interface: createFileStore (dev, tests, STUDIO_STORE=file) and createSupabaseStore (the cloud:
// studio_* tables, attachment bytes in the private Storage bucket studio-attachments). createStudioStore picks one (studioBackend).
import { appendFile, mkdir, readdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { randomBytes } from 'node:crypto';
import path from 'node:path';
import { createClient } from '@supabase/supabase-js';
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

// ---- Supabase backend ----------------------------------------------------------------------------------------------------
// The same interface as createFileStore, over a small db adapter: createSupabaseDb(client) in production, createMemoryDb() in tests.
// Tables (migration supabase/migrations/20261024170000_studio_stores.sql): studio_chat_entries, studio_sources, studio_attachments,
// studio_projects, studio_comic_orders, studio_held_notes, studio_graph_plans. Attachment bytes sit in the private Storage bucket
// studio-attachments under <user_id>/<project_id>/<att_id>. The converted text of a document is stored with its metadata at upload,
// so the file backend's lazy re-conversion has no counterpart here.
export const STUDIO_BUCKET = 'studio-attachments';
const iso = v => (v == null ? null : new Date(v).toISOString());

/** The Supabase db adapter: rows as plain objects, equality filters, one storage bucket. Errors carry the code only. */
export function createSupabaseDb(client) {
  const filter = (query, where) => Object.entries(where).reduce((q, [k, v]) => q.eq(k, v), query);
  const check = ({ data, error }) => {
    if (error) throw Object.assign(new Error('studio_store_' + (error.code || 'error')), { status: 500 });
    return data;
  };
  return {
    async select(table, where = {}, { order = [], limit } = {}) {
      let q = filter(client.from(table).select('*'), where);
      for (const [column, ascending] of order) q = q.order(column, { ascending });
      if (limit) q = q.limit(limit);
      return check(await q) ?? [];
    },
    async insert(table, rows) { if (rows.length) check(await client.from(table).insert(rows)); },
    async upsert(table, row, onConflict) { check(await client.from(table).upsert(row, { onConflict: onConflict.join(',') })); },
    async update(table, where, patch) { check(await filter(client.from(table).update(patch), where)); },
    async remove(table, where) { check(await filter(client.from(table).delete(), where)); },
    storage: {
      async upload(key, body, contentType) {
        check(await client.storage.from(STUDIO_BUCKET).upload(key, body, { contentType, upsert: true }));
      },
      async download(key) {
        const { data, error } = await client.storage.from(STUDIO_BUCKET).download(key);
        if (error) {
          if (error.statusCode === '404' || /not.?found/i.test(error.message || '')) return null;
          throw Object.assign(new Error('studio_store_storage'), { status: 500 });
        }
        return Buffer.from(await data.arrayBuffer());
      },
      async remove(key) { check(await client.storage.from(STUDIO_BUCKET).remove([key])); },
    },
  };
}

/** An in-memory db adapter with the same contract (tests). Rows get an increasing seq, as the identity column does. */
export function createMemoryDb() {
  const tables = new Map(), objects = new Map();
  let seq = 0;
  const rowsOf = table => { if (!tables.has(table)) tables.set(table, []); return tables.get(table); };
  const matches = (row, where) => Object.entries(where).every(([k, v]) => row[k] === v);
  const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const ordered = (rows, order) => rows.sort((a, b) => order.reduce((r, [col, asc]) => r || compare(a[col], b[col]) * (asc ? 1 : -1), 0));
  const copy = v => structuredClone(v);
  const bytesOf = async body => (body instanceof Blob ? Buffer.from(await body.arrayBuffer()) : Buffer.from(body));
  return {
    async select(table, where = {}, { order = [], limit } = {}) {
      const rows = ordered(rowsOf(table).filter(r => matches(r, where)).map(copy), order);
      return limit ? rows.slice(0, limit) : rows;
    },
    async insert(table, rows) { for (const r of rows) rowsOf(table).push({ ...copy(r), seq: ++seq }); },
    async upsert(table, row, onConflict) {
      const rows = rowsOf(table);
      const at = rows.findIndex(r => onConflict.every(c => r[c] === row[c]));
      if (at >= 0) rows[at] = { ...rows[at], ...copy(row) };
      else rows.push({ ...copy(row), seq: ++seq });
    },
    async update(table, where, patch) { for (const r of rowsOf(table)) if (matches(r, where)) Object.assign(r, copy(patch)); },
    async remove(table, where) { tables.set(table, rowsOf(table).filter(r => !matches(r, where))); },
    storage: {
      async upload(key, body) { objects.set(key, await bytesOf(body)); },
      async download(key) { return objects.has(key) ? Buffer.from(objects.get(key)) : null; },
      async remove(key) { objects.delete(key); },
    },
  };
}

/** Which backend: Supabase when SUPABASE_URL and SUPABASE_SECRET_KEY are set and STUDIO_STORE is not 'file'. */
export function studioBackend(env = {}) {
  return env.STUDIO_STORE !== 'file' && env.SUPABASE_URL && env.SUPABASE_SECRET_KEY ? 'supabase' : 'file';
}

let studioDbMemo = null;
/** The shared Supabase adapter for this process: one client per URL and key (the key is never logged). */
export function studioDb(env = {}) {
  if (!studioDbMemo || studioDbMemo.url !== env.SUPABASE_URL || studioDbMemo.key !== env.SUPABASE_SECRET_KEY) {
    const client = createClient(env.SUPABASE_URL, env.SUPABASE_SECRET_KEY, { auth: { persistSession: false, autoRefreshToken: false } });
    studioDbMemo = { url: env.SUPABASE_URL, key: env.SUPABASE_SECRET_KEY, db: createSupabaseDb(client) };
  }
  return studioDbMemo.db;
}

export function createSupabaseStore({ db }) {
  const serial = serializer();
  const attachmentKey = (user, project, id) => okUser(user) + '/' + okProject(project) + '/' + id;
  const findAttachment = async (user, project, id) => {
    const [row] = await db.select('studio_attachments', { user_id: okUser(user), project_id: okProject(project), id }, { limit: 1 });
    return row || null;
  };
  const entryOf = row => ({
    ...(row.name != null ? { name: row.name } : {}),
    ...(row.archived ? { archived: true } : {}),
    ...(row.project_created_at ? { created_at: iso(row.project_created_at) } : {}),
    ...(row.opened_at ? { opened_at: iso(row.opened_at) } : {}),
    ...(row.making ? { making: row.making } : {}),
    updated: iso(row.updated_at),
  });
  return {
    async appendChat(user, project, entries) {
      okUser(user); okProject(project);
      const rows = (entries || []).map(e => ({ user_id: user, project_id: project, entry: structuredClone(e) }));
      await db.insert('studio_chat_entries', rows);
    },
    async readChat(user, project) {
      const rows = await db.select('studio_chat_entries', { user_id: okUser(user), project_id: okProject(project) }, { order: [['seq', true]] });
      return rows.map(r => r.entry);
    },
    async clearChat(user, project) {
      await db.remove('studio_chat_entries', { user_id: okUser(user), project_id: okProject(project) });
    },
    async putSource(user, project, source) {
      okUser(user); okProject(project);
      const entry = sourceEntry(source);
      await db.upsert('studio_sources', { user_id: user, project_id: project, name: entry.name, body: entry.text, words: entry.words, source_at: entry.at }, ['user_id', 'project_id']);
      return { name: entry.name, words: entry.words };
    },
    async getSource(user, project) {
      const [row] = await db.select('studio_sources', { user_id: okUser(user), project_id: okProject(project) }, { limit: 1 });
      return row ? { name: row.name, text: row.body, words: row.words, at: iso(row.source_at) } : null;
    },
    async putAttachment(user, project, file) {
      const meta = { ...attachmentMeta(file), at: new Date().toISOString() };
      const id = 'att_' + randomBytes(8).toString('hex');
      const key = attachmentKey(user, project, id);
      let text = null;
      if (TEXT_KINDS.has(meta.kind)) {
        const conv = await convertFile({ name: meta.name, type: meta.type, bytes: file.bytes });
        if (conv) { text = conv.text; Object.assign(meta, { words: conv.words, text_chars: conv.text.length }); }
        else meta.convert_error = 'unreadable';
      }
      await db.storage.upload(key, Buffer.from(file.bytes), meta.type);
      // The row lands last: it marks a complete upload, as the metadata file does in the file backend.
      await db.upsert('studio_attachments', {
        user_id: user, project_id: project, id, name: meta.name, type: meta.type, size: meta.size, kind: meta.kind,
        words: meta.words ?? null, text_chars: meta.text_chars ?? null, convert_error: meta.convert_error ?? null, body: text, uploaded_at: meta.at,
      }, ['user_id', 'project_id', 'id']);
      return { id, ...meta };
    },
    async getAttachmentText(user, project, id) {
      okUser(user); okProject(project);
      if (!ATTACHMENT_ID.test(String(id))) return null;
      const row = await findAttachment(user, project, id);
      if (!row || !TEXT_KINDS.has(row.kind)) return null;
      if (row.convert_error) return { name: row.name, text: null, words: 0, convert_error: row.convert_error };
      return { name: row.name, text: row.body, words: row.words ?? 0 };
    },
    async latestDocumentAttachment(user, project) {
      okUser(user); okProject(project);
      const rows = await db.select('studio_attachments', { user_id: user, project_id: project }, { order: [['uploaded_at', false]] });
      const hit = rows.find(r => TEXT_KINDS.has(r.kind) && !r.convert_error && r.body != null);
      return hit ? { id: hit.id, name: hit.name, text: hit.body, words: hit.words } : null;
    },
    async attachMedia(user, project, id, media) {
      if (!ATTACHMENT_ID.test(String(id))) throw Object.assign(new Error('attachment_not_found'), { status: 404 });
      if (!(await findAttachment(user, project, id))) throw Object.assign(new Error('attachment_not_found'), { status: 404 });
      const patch = {};
      if ('media_id' in media) patch.media_id = media.media_id ?? null;
      if ('media_error' in media) patch.media_error = media.media_error ?? null;
      await db.update('studio_attachments', { user_id: user, project_id: project, id }, patch);
    },
    async getAttachment(user, project, id) {
      okUser(user); okProject(project);
      if (!ATTACHMENT_ID.test(String(id))) return null;
      const row = await findAttachment(user, project, id);
      if (!row) return null;
      const bytes = await db.storage.download(attachmentKey(user, project, id));
      if (!bytes) return null;
      return {
        name: row.name, type: row.type, size: row.size, kind: row.kind,
        ...(row.media_id ? { media_id: row.media_id } : {}), ...(row.media_error ? { media_error: row.media_error } : {}), bytes,
      };
    },
    async getComicOrder(user, project, workspace) {
      okUser(user); okProject(project); okWorkspace(workspace);
      const [row] = await db.select('studio_comic_orders', { user_id: user, project_id: project, workspace_id: workspace }, { limit: 1 });
      return row ? [...row.media_ids] : null;
    },
    async setComicOrder(user, project, workspace, media_ids) {
      okUser(user); okProject(project); okWorkspace(workspace);
      const ids = okOrder(media_ids);
      await db.upsert('studio_comic_orders', { user_id: user, project_id: project, workspace_id: workspace, media_ids: ids }, ['user_id', 'project_id', 'workspace_id']);
      return [...ids];
    },
    async readHeld(user, project) {
      const [row] = await db.select('studio_held_notes', { user_id: okUser(user), project_id: okProject(project) }, { limit: 1 });
      return row && Array.isArray(row.notes) ? row.notes : [];
    },
    async writeHeld(user, project, notes) {
      okUser(user); okProject(project);
      const list = okHeld(notes);
      await db.upsert('studio_held_notes', { user_id: user, project_id: project, notes: list }, ['user_id', 'project_id']);
      return structuredClone(list);
    },
    async readGraphPlan(user, project) {
      const [row] = await db.select('studio_graph_plans', { user_id: okUser(user), project_id: okProject(project) }, { limit: 1 });
      return row && row.plan && typeof row.plan === 'object' ? row.plan : null;
    },
    async writeGraphPlan(user, project, plan) {
      okUser(user); okProject(project);
      if (plan === null) { await db.remove('studio_graph_plans', { user_id: user, project_id: project }); return; }
      await db.upsert('studio_graph_plans', { user_id: user, project_id: project, plan }, ['user_id', 'project_id']);
    },
    async getProjects(user) {
      const rows = await db.select('studio_projects', { user_id: okUser(user) });
      return Object.fromEntries(rows.map(r => [r.project_id, entryOf(r)]));
    },
    async setProject(user, project_id, patch) {
      okProject(project_id); okUser(user);
      return serial('projects/' + user + '/' + project_id, async () => {
        const [row] = await db.select('studio_projects', { user_id: user, project_id }, { limit: 1 });
        const next = patchEntry(row ? entryOf(row) : undefined, patch);
        await db.upsert('studio_projects', {
          user_id: user, project_id, name: next.name ?? null, archived: Boolean(next.archived),
          project_created_at: next.created_at ?? null, opened_at: next.opened_at ?? null, making: next.making ?? null, updated_at: next.updated,
        }, ['user_id', 'project_id']);
        return next;
      });
    },
  };
}

/** The Studio's store for this process: Supabase or the file backend (dir), chosen by studioBackend(env). db overrides (tests). */
export function createStudioStore({ dir, env = {}, db } = {}) {
  if (db || studioBackend(env) === 'supabase') return createSupabaseStore({ db: db ?? studioDb(env) });
  return createFileStore(dir);
}
