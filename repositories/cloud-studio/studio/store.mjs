// Studio chat and project store. The interface is small so Supabase can replace the dev file backend later:
//   appendChat(user, project, entries[], conversationId?), readChat(user, project, conversationId?), clearChat(user, project, conversationId?),
//   createConversation(user, project), listConversations(user, project), getConversation(user, project, id?) (legacy transcript/state is the default),
//   setConversationWorkspace(user, project, id, canonicalReadback) (host calls this only after canonical readback),
//   getProjects(user) -> { [project_id]: { name?, archived?, created_at?, opened_at?, updated } },
//   setProject(user, project_id, { name?, archived?, created_at?, opened_at?, making?, mode? }) (mode is build or make: the project working mode, Phase 7), (created_at/opened_at are server-only ISO strings; making is comic, storyboard, video or null),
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
import { studioBackend, studioClient } from './db/client.mjs';
import { ATTACHMENT_ID, TEXT_KINDS, attachmentMeta } from './attachments.mjs';
import { toPlainText } from './convert.mjs';
import { MAKING } from './build-facts.mjs';
import { createSupabaseOperationReceipts, createUnavailableOperationReceipts } from './operation-receipts.mjs';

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
const CONVERSATION = /^conversation_[a-f0-9]{32}$/;
export const LEGACY_CONVERSATION_ID = 'conversation_legacy';
const LEGACY_CONVERSATION = LEGACY_CONVERSATION_ID;
const isMissingConversationSchema = error => /(?:studio_store_)?(?:42P01|42703|42P10|PGRST204|PGRST205)/u.test(String(error?.message || error?.code || ''));
const legacyConversation = (user, project) => ({ id: LEGACY_CONVERSATION, user_id: user, project_id: project, workspace_id: null, title: 'Legacy conversation', output: null, aspect_ratio: null, runtime_seconds: null, legacy: true });
const bad = message => Object.assign(new Error(message), { status: 400 });
const okUser = user => { if (typeof user !== 'string' || !USER.test(user)) throw bad('invalid_user'); return user; };
const WORKSPACE = /^workspace_[a-z0-9_]{1,160}$/;
const MEDIA_ID = /^[A-Za-z0-9_.:-]{1,200}$/;
const okWorkspace = workspace => { if (typeof workspace !== 'string' || !WORKSPACE.test(workspace)) throw bad('invalid_workspace'); return workspace; };
const canonicalConversationFields = value => {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw bad('invalid_canonical_workspace_readback');
  const title = conversationTitle(value.title);
  const workspace_id = okWorkspace(value.workspace_id);
  if (typeof value.output !== 'string' || !value.output.trim() || value.output.length > 80) throw bad('invalid_canonical_output');
  if (typeof value.aspect_ratio !== 'string' || !/^\d{1,4}:\d{1,4}$/u.test(value.aspect_ratio) || value.aspect_ratio.split(':').some(part => Number(part) < 1)) throw bad('invalid_canonical_aspect_ratio');
  const runtime_seconds = value.runtime_seconds === undefined || value.runtime_seconds === null ? null : value.runtime_seconds;
  if (runtime_seconds !== null && (!Number.isInteger(runtime_seconds) || runtime_seconds < 1 || runtime_seconds > 86400)) throw bad('invalid_canonical_runtime');
  const extra = {};
  if (value.media_style !== undefined) {
    if (value.media_style !== null && (typeof value.media_style !== 'string' || !value.media_style.trim() || value.media_style.length > 160)) throw bad('invalid_canonical_media_style');
    extra.media_style = value.media_style ? value.media_style.trim() : null;
  }
  if (value.scope_label !== undefined) {
    if (value.scope_label !== null && (typeof value.scope_label !== 'string' || !value.scope_label.trim() || value.scope_label.length > 120)) throw bad('invalid_canonical_scope_label');
    extra.scope_label = value.scope_label ? value.scope_label.trim() : null;
  }
  return { workspace_id, title, output: value.output.trim(), aspect_ratio: value.aspect_ratio, runtime_seconds, ...extra };
};
const okOrder = ids => {
  if (!Array.isArray(ids) || ids.length > 300 || ids.some(i => typeof i !== 'string' || !MEDIA_ID.test(i)) || new Set(ids).size !== ids.length) throw bad('invalid_order');
  return [...ids];
};
const okProject = project => { if (typeof project !== 'string' || !PROJECT.test(project)) throw bad('invalid_project'); return project; };
const okConversation = id => {
  if (id !== LEGACY_CONVERSATION && (typeof id !== 'string' || !CONVERSATION.test(id))) throw bad('invalid_conversation');
  return id;
};
const conversationTitle = title => {
  if (title == null) return 'New chat';
  if (typeof title !== 'string') throw bad('invalid_conversation_title');
  const value = title.trim();
  if (!value || value.length > 120) throw bad('invalid_conversation_title');
  return value;
};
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
  if (patch && 'mode' in patch) {
    if (patch.mode === null) delete next.mode;
    else if (patch.mode === 'build' || patch.mode === 'make') next.mode = patch.mode;
    else throw bad('invalid_mode');
  }
  if (patch && 'cover_media_id' in patch) {
    if (patch.cover_media_id === null) delete next.cover_media_id;
    else if (typeof patch.cover_media_id === 'string' && patch.cover_media_id.trim()) next.cover_media_id = patch.cover_media_id.trim();
    else throw bad('invalid_cover_media_id');
  }
  if (patch && 'style_preset_prompt' in patch) {
    if (patch.style_preset_prompt === null) delete next.style_preset_prompt;
    else if (typeof patch.style_preset_prompt === 'string') {
      const p = patch.style_preset_prompt.trim().slice(0, 2000);
      if (p) next.style_preset_prompt = p; else delete next.style_preset_prompt;
    } else throw bad('invalid_style_preset_prompt');
  }
  if (patch && 'approved_style_explore_ids' in patch) {
    if (patch.approved_style_explore_ids === null) delete next.approved_style_explore_ids;
    else if (Array.isArray(patch.approved_style_explore_ids)) {
      const ids = [...new Set(patch.approved_style_explore_ids.filter(x => typeof x === 'string' && x.trim()).map(x => x.trim()))];
      if (ids.length) next.approved_style_explore_ids = ids; else delete next.approved_style_explore_ids;
    } else throw bad('invalid_approved_style_explore_ids');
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
  const chatThreadsDir = (user, project) => path.join(dir, 'chats', okUser(user), okProject(project) + '.conversations');
  const conversationFile = (user, project, id) => id === LEGACY_CONVERSATION ? chatFile(user, project) : path.join(chatThreadsDir(user, project), okConversation(id) + '.jsonl');
  const conversationsFile = (user, project) => path.join(chatThreadsDir(user, project), 'index.json');
  const projectsFile = user => path.join(dir, 'projects', okUser(user) + '.json');
  const sourceFile = (user, project) => path.join(dir, 'sources', okUser(user), okProject(project) + '.json');
  const orderFile = (user, project) => path.join(dir, 'comic-order', okUser(user), okProject(project) + '.json');
  const heldFile = (user, project, id = LEGACY_CONVERSATION) => id === LEGACY_CONVERSATION
    ? path.join(dir, 'held', okUser(user), okProject(project) + '.json')
    : path.join(dir, 'held', okUser(user), okProject(project) + '.conversations', okConversation(id) + '.json');
  const planFile = (user, project, id = LEGACY_CONVERSATION) => id === LEGACY_CONVERSATION
    ? path.join(dir, 'graph-plans', okUser(user), okProject(project) + '.json')
    : path.join(dir, 'graph-plans', okUser(user), okProject(project) + '.conversations', okConversation(id) + '.json');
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
  const readConversationIndex = async (user, project) => {
    try {
      const rows = JSON.parse(await readFile(conversationsFile(user, project), 'utf8'));
      return Array.isArray(rows) ? rows.filter(row => row && (row.id === LEGACY_CONVERSATION || CONVERSATION.test(row.id)) && row.user_id === user && row.project_id === project) : [];
    } catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return []; throw error; }
  };
  const legacyConversation = (user, project) => ({ id: LEGACY_CONVERSATION, user_id: user, project_id: project, workspace_id: null, title: 'Legacy conversation', legacy: true });
  const findConversation = async (user, project, id) => {
    okUser(user); okProject(project); okConversation(id);
    const stored = await serial(conversationsFile(user, project), async () => (await readConversationIndex(user, project)).find(row => row.id === id) ?? null);
    return stored ?? (id === LEGACY_CONVERSATION ? legacyConversation(user, project) : null);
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
    operationReceipts: createUnavailableOperationReceipts(),
    async createConversation(user, project) {
      okUser(user); okProject(project);
      const file = conversationsFile(user, project), id = 'conversation_' + randomBytes(16).toString('hex');
      const now = new Date().toISOString();
      const conversation = { id, user_id: user, project_id: project, workspace_id: null, title: 'New chat', output: null, aspect_ratio: null, runtime_seconds: null, created_at: now, updated_at: now };
      await serial(file, async () => {
        const rows = await readConversationIndex(user, project);
        await mkdir(path.dirname(file), { recursive: true });
        await writeFile(file + '.tmp', JSON.stringify([...rows, conversation]));
        await rename(file + '.tmp', file);
      });
      return structuredClone(conversation);
    },
    async listConversations(user, project) {
      okUser(user); okProject(project);
      const rows = await serial(conversationsFile(user, project), () => readConversationIndex(user, project));
      if (!rows.some(row => row.id === LEGACY_CONVERSATION)) rows.unshift(legacyConversation(user, project));
      return rows.map(row => structuredClone(row));
    },
    async getConversation(user, project, id = LEGACY_CONVERSATION) { return structuredClone(await findConversation(user, project, id)); },
    async setConversationWorkspace(user, project, id, canonicalReadback) {
      okUser(user); okProject(project); okConversation(id);
      const current = await findConversation(user, project, id);
      if (!current) throw bad('conversation_not_found');
      const bound = canonicalConversationFields(canonicalReadback);
      if (current.workspace_id && current.workspace_id !== bound.workspace_id) throw Object.assign(new Error('conversation_workspace_mismatch'), { status: 409 });
      const file = conversationsFile(user, project);
      let updated;
      await serial(file, async () => {
        const rows = await readConversationIndex(user, project);
        const at = rows.findIndex(row => row.id === id);
        const next = { ...current, ...bound, updated_at: new Date().toISOString() };
        if (at >= 0) rows[at] = next; else rows.push(next);
        await mkdir(path.dirname(file), { recursive: true });
        await writeFile(file + '.tmp', JSON.stringify(rows));
        await rename(file + '.tmp', file);
        updated = next;
      });
      return structuredClone(updated);
    },
    async appendChat(user, project, entries, conversationId) {
      okUser(user); okProject(project);
      const id = conversationId == null ? LEGACY_CONVERSATION : okConversation(conversationId);
      if (!await findConversation(user, project, id)) throw bad('conversation_not_found');
      const file = conversationFile(user, project, id);
      const lines = (entries || []).map(e => JSON.stringify(e) + '\n').join('');
      if (!lines) return;
      await serial(file, async () => { await mkdir(path.dirname(file), { recursive: true }); await appendFile(file, lines); });
    },
    async readChat(user, project, conversationId) {
      okUser(user); okProject(project);
      const id = conversationId == null ? LEGACY_CONVERSATION : okConversation(conversationId);
      if (!await findConversation(user, project, id)) throw bad('conversation_not_found');
      const file = conversationFile(user, project, id);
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
    async clearChat(user, project, conversationId) {
      okUser(user); okProject(project);
      const id = conversationId == null ? LEGACY_CONVERSATION : okConversation(conversationId);
      if (!await findConversation(user, project, id)) throw bad('conversation_not_found');
      const file = conversationFile(user, project, id);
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
        return { name: meta.name, type: meta.type, size: meta.size, kind: meta.kind, ...(meta.media_id ? { media_id: meta.media_id } : {}), ...(meta.media_error ? { media_error: meta.media_error } : {}), ...(meta.vision_summary ? { vision_summary: meta.vision_summary } : {}), bytes };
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
    async readHeld(user, project, conversationId = LEGACY_CONVERSATION) {
      okUser(user); okProject(project); okConversation(conversationId);
      if (!await findConversation(user, project, conversationId)) throw bad('conversation_not_found');
      const file = heldFile(user, project, conversationId);
      try { const v = JSON.parse(await serial(file, () => readFile(file, 'utf8'))); return Array.isArray(v) ? v : []; }
      catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return []; throw error; }
    },
    async writeHeld(user, project, notes, conversationId = LEGACY_CONVERSATION) {
      okUser(user); okProject(project); okConversation(conversationId);
      if (!await findConversation(user, project, conversationId)) throw bad('conversation_not_found');
      const file = heldFile(user, project, conversationId), list = okHeld(notes);
      await serial(file, async () => {
        await mkdir(path.dirname(file), { recursive: true });
        await writeFile(file + '.tmp', JSON.stringify(list));
        await rename(file + '.tmp', file);
      });
      return structuredClone(list);
    },
    async readGraphPlan(user, project, conversationId = LEGACY_CONVERSATION) {
      okUser(user); okProject(project); okConversation(conversationId);
      if (!await findConversation(user, project, conversationId)) throw bad('conversation_not_found');
      const file = planFile(user, project, conversationId);
      try { const v = JSON.parse(await serial(file, () => readFile(file, 'utf8'))); return v && typeof v === 'object' ? v : null; }
      catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return null; throw error; }
    },
    async writeGraphPlan(user, project, plan, conversationId = LEGACY_CONVERSATION) {
      okUser(user); okProject(project); okConversation(conversationId);
      if (!await findConversation(user, project, conversationId)) throw bad('conversation_not_found');
      const file = planFile(user, project, conversationId);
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
  const chats = new Map(), projects = new Map(), sources = new Map(), orders = new Map(), attachments = new Map(), held = new Map(), plans = new Map(), conversations = new Map();
  const key = (user, project) => okUser(user) + '/' + okProject(project);
  const conversationKey = (user, project, id) => key(user, project) + '/' + okConversation(id);
  const legacyRow = (user, project) => ({ id: LEGACY_CONVERSATION, user_id: okUser(user), project_id: okProject(project), workspace_id: null, title: 'Legacy conversation', output: null, aspect_ratio: null, runtime_seconds: null, legacy: true });
  const findConversation = (user, project, id = LEGACY_CONVERSATION) => structuredClone(conversations.get(conversationKey(user, project, id)) || (id === LEGACY_CONVERSATION ? legacyRow(user, project) : null));
  const requireConversation = (user, project, id) => { const row = findConversation(user, project, id); if (!row) throw bad('conversation_not_found'); return row; };
  const scopedKey = (user, project, id = LEGACY_CONVERSATION) => id === LEGACY_CONVERSATION ? key(user, project) : conversationKey(user, project, id);
  return {
    operationReceipts: createUnavailableOperationReceipts(),
    async createConversation(user, project) {
      okUser(user); okProject(project);
      const now = new Date().toISOString();
      const row = { id: 'conversation_' + randomBytes(16).toString('hex'), user_id: user, project_id: project, workspace_id: null, title: 'New chat', output: null, aspect_ratio: null, runtime_seconds: null, created_at: now, updated_at: now };
      conversations.set(conversationKey(user, project, row.id), row);
      return structuredClone(row);
    },
    async listConversations(user, project) { return [findConversation(user, project), ...[...conversations.values()].filter(row => row.user_id === user && row.project_id === project && row.id !== LEGACY_CONVERSATION).map(row => structuredClone(row))]; },
    async getConversation(user, project, id = LEGACY_CONVERSATION) { return findConversation(user, project, id); },
    async setConversationWorkspace(user, project, id, canonicalReadback) {
      const current = requireConversation(user, project, id), bound = canonicalConversationFields(canonicalReadback);
      if (current.workspace_id && current.workspace_id !== bound.workspace_id) throw Object.assign(new Error('conversation_workspace_mismatch'), { status: 409 });
      const next = { ...current, ...bound, updated_at: new Date().toISOString() };
      conversations.set(conversationKey(user, project, id), next);
      return structuredClone(next);
    },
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
    async appendChat(user, project, entries, conversationId = LEGACY_CONVERSATION) { requireConversation(user, project, conversationId); const k = scopedKey(user, project, conversationId); chats.set(k, [...(chats.get(k) || []), ...structuredClone(entries || [])]); },
    async readChat(user, project, conversationId = LEGACY_CONVERSATION) { requireConversation(user, project, conversationId); return structuredClone(chats.get(scopedKey(user, project, conversationId)) || []); },
    async clearChat(user, project, conversationId = LEGACY_CONVERSATION) { requireConversation(user, project, conversationId); chats.delete(scopedKey(user, project, conversationId)); },
    async putSource(user, project, source) { const e = sourceEntry(source); sources.set(key(user, project), e); return { name: e.name, words: e.words }; },
    async getSource(user, project) { return structuredClone(sources.get(key(user, project)) || null); },
    async getComicOrder(user, project, workspace) { okWorkspace(workspace); return structuredClone(orders.get(key(user, project) + '/' + workspace) || null); },
    async setComicOrder(user, project, workspace, media_ids) {
      const k = key(user, project) + '/' + okWorkspace(workspace), ids = okOrder(media_ids);
      orders.set(k, ids);
      return [...ids];
    },
    async readHeld(user, project, conversationId = LEGACY_CONVERSATION) { requireConversation(user, project, conversationId); return structuredClone(held.get(scopedKey(user, project, conversationId)) || []); },
    async writeHeld(user, project, notes, conversationId = LEGACY_CONVERSATION) { requireConversation(user, project, conversationId); const list = okHeld(notes); held.set(scopedKey(user, project, conversationId), list); return structuredClone(list); },
    async readGraphPlan(user, project, conversationId = LEGACY_CONVERSATION) { requireConversation(user, project, conversationId); return structuredClone(plans.get(scopedKey(user, project, conversationId)) || null); },
    async writeGraphPlan(user, project, plan, conversationId = LEGACY_CONVERSATION) { requireConversation(user, project, conversationId); if (plan === null) plans.delete(scopedKey(user, project, conversationId)); else plans.set(scopedKey(user, project, conversationId), structuredClone(plan)); },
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
    if (error) throw Object.assign(new Error('studio_store_' + (error.code || 'error')), { status: 500, code: error.code || 'error' });
    return data;
  };
  return {
    async rpc(name, args) { return check(await client.rpc(name, args)); },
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

/** The Studio's Supabase db adapter for this process (the shared client in db/client.mjs). */
export function studioDb(env = {}) {
  return createSupabaseDb(studioClient(env));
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
    ...(row.cover_media_id ? { cover_media_id: row.cover_media_id } : {}),
    ...(row.style_preset_prompt ? { style_preset_prompt: row.style_preset_prompt } : {}),
    ...(Array.isArray(row.approved_style_explore_ids) && row.approved_style_explore_ids.length ? { approved_style_explore_ids: [...row.approved_style_explore_ids] } : {}),
    updated: iso(row.updated_at),
  });
  const conversationOf = row => row ? ({
    id: row.id, user_id: row.user_id, project_id: row.project_id,
    workspace_id: row.workspace_id ?? null, title: row.title,
    output: row.output ?? null, aspect_ratio: row.aspect_ratio ?? null, runtime_seconds: row.runtime_seconds ?? null,
    media_style: row.media_style ?? null, scope_label: row.scope_label ?? null,
    created_at: iso(row.created_at), updated_at: iso(row.updated_at),
  }) : null;
  const getConversation = async (user, project, id = LEGACY_CONVERSATION) => {
    try {
      const [row] = await db.select('studio_conversations', {
        user_id: okUser(user), project_id: okProject(project), id: okConversation(id),
      }, { limit: 1 });
      return conversationOf(row);
    } catch (error) {
      if (!isMissingConversationSchema(error)) throw error;
      return id === LEGACY_CONVERSATION ? legacyConversation(user, project) : null;
    }
  };
  const requireConversation = async (user, project, id) => {
    const row = await getConversation(user, project, id);
    if (!row) throw bad('conversation_not_found');
    return row;
  };
  // The legacy conversation row is made on first use when the conversation schema exists but the project has none yet (a project
  // created after the migration, or one the backfill did not cover), so the original single chat never fails for a missing row.
  const legacyConversationRow = async (user, project) => {
    const row = await getConversation(user, project, LEGACY_CONVERSATION);
    if (row) return row;
    const now = new Date().toISOString();
    try {
      await db.insert('studio_conversations', [{ id: LEGACY_CONVERSATION, user_id: okUser(user), project_id: okProject(project), workspace_id: null, title: 'Original chat', created_at: now, updated_at: now }]);
    } catch (error) {
      if (isMissingConversationSchema(error)) return legacyConversation(user, project);
      // A concurrent first use inserted it already (unique key): read it back below.
    }
    const made = await getConversation(user, project, LEGACY_CONVERSATION);
    if (!made) throw Object.assign(new Error('legacy_conversation_missing'), { status: 503 });
    return made;
  };
  return {
    operationReceipts: createSupabaseOperationReceipts({ db }),
    async createConversation(user, project) {
      okUser(user); okProject(project);
      const now = new Date().toISOString();
      const row = { id: 'conversation_' + randomBytes(16).toString('hex'), user_id: user, project_id: project, workspace_id: null, title: 'New chat', output: null, aspect_ratio: null, runtime_seconds: null, created_at: now, updated_at: now };
      try { await db.insert('studio_conversations', [row]); }
      catch (error) { if (isMissingConversationSchema(error)) throw Object.assign(new Error('conversation_schema_unavailable'), { status: 503 }); throw error; }
      return await requireConversation(user, project, row.id);
    },
    async listConversations(user, project) {
      let rows;
      try { rows = await db.select('studio_conversations', { user_id: okUser(user), project_id: okProject(project) }, { order: [['created_at', false]] }); }
      catch (error) { if (isMissingConversationSchema(error)) return [legacyConversation(user, project)]; throw error; }
      const out = rows.map(conversationOf);
      if (!out.some(row => row.id === LEGACY_CONVERSATION)) out.unshift(await legacyConversationRow(user, project));
      return out;
    },
    async getConversation(user, project, id = LEGACY_CONVERSATION) { return getConversation(user, project, id); },
    async setConversationWorkspace(user, project, id, canonicalReadback) {
      okUser(user); okProject(project); okConversation(id);
      const current = await requireConversation(user, project, id);
      const bound = canonicalConversationFields(canonicalReadback);
      if (current.legacy) throw Object.assign(new Error('conversation_schema_unavailable'), { status: 503 });
      if (current.workspace_id && current.workspace_id !== bound.workspace_id) throw Object.assign(new Error('conversation_workspace_mismatch'), { status: 409 });
      await db.update('studio_conversations', { user_id: user, project_id: project, id }, { ...bound, updated_at: new Date().toISOString() });
      return await requireConversation(user, project, id);
    },
    async appendChat(user, project, entries, conversationId) {
      okUser(user); okProject(project);
      const id = conversationId == null ? LEGACY_CONVERSATION : okConversation(conversationId);
      const owner = await (id === LEGACY_CONVERSATION ? legacyConversationRow(user, project) : requireConversation(user, project, id));
      const rows = (entries || []).map(e => ({ user_id: user, project_id: project, ...(owner.legacy ? {} : { conversation_id: id }), entry: structuredClone(e) }));
      await db.insert('studio_chat_entries', rows);
      if (owner.legacy) return;
      if (rows.length) await db.update('studio_conversations', { user_id: user, project_id: project, id }, { updated_at: new Date().toISOString() });
    },
    async readChat(user, project, conversationId) {
      okUser(user); okProject(project);
      const id = conversationId == null ? LEGACY_CONVERSATION : okConversation(conversationId);
      const owner = await (id === LEGACY_CONVERSATION ? legacyConversationRow(user, project) : requireConversation(user, project, id));
      let rows;
      if (owner.legacy) {
        try { rows = await db.select('studio_chat_entries', { user_id: user, project_id: project, conversation_id: id }, { order: [['seq', true]] }); }
        catch (error) { if (!isMissingConversationSchema(error)) throw error; rows = await db.select('studio_chat_entries', { user_id: user, project_id: project }, { order: [['seq', true]] }); }
      } else rows = await db.select('studio_chat_entries', { user_id: user, project_id: project, conversation_id: id }, { order: [['seq', true]] });
      return rows.map(r => r.entry);
    },
    async clearChat(user, project, conversationId) {
      okUser(user); okProject(project);
      const id = conversationId == null ? LEGACY_CONVERSATION : okConversation(conversationId);
      const owner = await (id === LEGACY_CONVERSATION ? legacyConversationRow(user, project) : requireConversation(user, project, id));
      if (owner.legacy) {
        try { await db.remove('studio_chat_entries', { user_id: user, project_id: project, conversation_id: id }); }
        catch (error) { if (!isMissingConversationSchema(error)) throw error; await db.remove('studio_chat_entries', { user_id: user, project_id: project }); }
      } else await db.remove('studio_chat_entries', { user_id: user, project_id: project, conversation_id: id });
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
      if ('vision_summary' in media) patch.body = media.vision_summary ?? null;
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
        ...(row.media_id ? { media_id: row.media_id } : {}), ...(row.media_error ? { media_error: row.media_error } : {}),
        ...((row.kind === 'image' || row.kind === 'audio') && (row.vision_summary || row.body) ? { vision_summary: row.vision_summary || row.body } : {}), bytes,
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
    async readHeld(user, project, conversationId = LEGACY_CONVERSATION) {
      okUser(user); okProject(project); okConversation(conversationId);
      const owner = await (conversationId === LEGACY_CONVERSATION ? legacyConversationRow(user, project) : requireConversation(user, project, conversationId));
      let row;
      try { [row] = await db.select('studio_held_notes', { user_id: user, project_id: project, conversation_id: conversationId }, { limit: 1 }); }
      catch (error) { if (conversationId !== LEGACY_CONVERSATION || !isMissingConversationSchema(error)) throw error; [row] = await db.select('studio_held_notes', { user_id: user, project_id: project }, { limit: 1 }); }
      return row && Array.isArray(row.notes) ? row.notes : [];
    },
    async writeHeld(user, project, notes, conversationId = LEGACY_CONVERSATION) {
      okUser(user); okProject(project); okConversation(conversationId);
      const owner = await (conversationId === LEGACY_CONVERSATION ? legacyConversationRow(user, project) : requireConversation(user, project, conversationId));
      const list = okHeld(notes);
      try {
        await db.upsert('studio_held_notes', { user_id: user, project_id: project, conversation_id: conversationId, notes: list }, ['user_id', 'project_id', 'conversation_id']);
      } catch (error) {
        if (conversationId !== LEGACY_CONVERSATION || !isMissingConversationSchema(error)) throw error;
        await db.upsert('studio_held_notes', { user_id: user, project_id: project, notes: list }, ['user_id', 'project_id']);
      }
      return structuredClone(list);
    },
    async readGraphPlan(user, project, conversationId = LEGACY_CONVERSATION) {
      okUser(user); okProject(project); okConversation(conversationId);
      const owner = await (conversationId === LEGACY_CONVERSATION ? legacyConversationRow(user, project) : requireConversation(user, project, conversationId));
      let row;
      try { [row] = await db.select('studio_graph_plans', { user_id: user, project_id: project, conversation_id: conversationId }, { limit: 1 }); }
      catch (error) { if (conversationId !== LEGACY_CONVERSATION || !isMissingConversationSchema(error)) throw error; [row] = await db.select('studio_graph_plans', { user_id: user, project_id: project }, { limit: 1 }); }
      return row && row.plan && typeof row.plan === 'object' ? row.plan : null;
    },
    async writeGraphPlan(user, project, plan, conversationId = LEGACY_CONVERSATION) {
      okUser(user); okProject(project); okConversation(conversationId);
      const owner = await (conversationId === LEGACY_CONVERSATION ? legacyConversationRow(user, project) : requireConversation(user, project, conversationId));
      const scope = { user_id: user, project_id: project, conversation_id: conversationId };
      if (plan === null) {
        try { await db.remove('studio_graph_plans', scope); }
        catch (error) { if (conversationId !== LEGACY_CONVERSATION || !isMissingConversationSchema(error)) throw error; await db.remove('studio_graph_plans', { user_id: user, project_id: project }); }
        return;
      }
      try { await db.upsert('studio_graph_plans', { ...scope, plan }, ['user_id', 'project_id', 'conversation_id']); }
      catch (error) {
        if (conversationId !== LEGACY_CONVERSATION || !isMissingConversationSchema(error)) throw error;
        await db.upsert('studio_graph_plans', { user_id: user, project_id: project, plan }, ['user_id', 'project_id']);
      }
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
        const baseRow = {
          user_id: user, project_id, name: next.name ?? null, archived: Boolean(next.archived),
          project_created_at: next.created_at ?? null, opened_at: next.opened_at ?? null, making: next.making ?? null, updated_at: next.updated,
        };
        const hasExt = next.cover_media_id !== undefined || next.style_preset_prompt !== undefined || next.approved_style_explore_ids !== undefined;
        if (hasExt) {
          const extRow = {
            ...baseRow,
            cover_media_id: next.cover_media_id ?? null,
            style_preset_prompt: next.style_preset_prompt ?? null,
            approved_style_explore_ids: next.approved_style_explore_ids ?? [],
          };
          try { await db.upsert('studio_projects', extRow, ['user_id', 'project_id']); }
          catch { await db.upsert('studio_projects', baseRow, ['user_id', 'project_id']); }
        } else {
          await db.upsert('studio_projects', baseRow, ['user_id', 'project_id']);
        }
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
