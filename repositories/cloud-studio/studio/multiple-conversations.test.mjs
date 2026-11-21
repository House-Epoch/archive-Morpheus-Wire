import test from 'node:test';
import assert from 'node:assert/strict';
import { cp, mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const temp = await mkdtemp(path.join(os.tmpdir(), 'studio-conversations-'));
const studioDir = path.join(temp, 'studio');
await mkdir(path.join(studioDir, 'db'), { recursive: true });
await cp(path.join(here, 'store.mjs'), path.join(studioDir, 'store.mjs'));
await cp(path.join(here, 'operation-receipts.mjs'), path.join(studioDir, 'operation-receipts.mjs'));
await writeFile(path.join(studioDir, 'db', 'client.mjs'), "export const studioBackend = () => 'file'; export const studioClient = () => ({});\n");
await writeFile(path.join(studioDir, 'attachments.mjs'), "export const ATTACHMENT_ID = /^att_[a-f0-9]+$/; export const TEXT_KINDS = new Set(['pdf','text']); export const attachmentMeta = x => x;\n");
await writeFile(path.join(studioDir, 'convert.mjs'), "export const toPlainText = async () => ({text:''});\n");
await writeFile(path.join(studioDir, 'build-facts.mjs'), "export const MAKING = ['comic','storyboard','video'];\n");
const { createFileStore, createSupabaseStore, createSupabaseDb } = await import(pathToFileURL(path.join(studioDir, 'store.mjs')).href);
const { createSupabaseOperationReceipts, parseOperationScopeKey } = await import(pathToFileURL(path.join(studioDir, 'operation-receipts.mjs')).href);

const copy = value => structuredClone(value);
function memoryDb() {
  const rows = {
    studio_conversations: [], studio_chat_entries: [], studio_attachments: [],
    studio_sources: [], studio_projects: [], studio_comic_orders: [], studio_held_notes: [], studio_graph_plans: [],
  };
  let seq = 1;
  const matches = (row, where) => Object.entries(where).every(([key, value]) => row[key] === value);
  return {
    rows,
    async select(table, where = {}, { order = [], limit } = {}) {
      let found = rows[table].filter(row => matches(row, where)).map(copy);
      for (const [field, ascending] of [...order].reverse()) found.sort((a, b) => (a[field] < b[field] ? -1 : a[field] > b[field] ? 1 : 0) * (ascending ? 1 : -1));
      return limit ? found.slice(0, limit) : found;
    },
    async insert(table, items) { for (const item of items) rows[table].push({ ...(table === 'studio_chat_entries' ? { seq: seq++ } : {}), ...copy(item) }); },
    async update(table, where, patch) { for (const row of rows[table].filter(item => matches(item, where))) Object.assign(row, copy(patch)); },
    async remove(table, where) { rows[table] = rows[table].filter(row => !matches(row, where)); },
    async upsert(table, item, onConflict = []) {
      const existing = rows[table].find(row => onConflict.length && onConflict.every(field => row[field] === item[field]));
      if (existing) Object.assign(existing, copy(item)); else rows[table].push(copy(item));
    },
  };
}

const owner = 'person_7', outsider = 'person_8', project = 'project_story', legacy = 'conversation_legacy';
const seedLegacy = db => {
  db.rows.studio_conversations.push({ id: legacy, user_id: owner, project_id: project, workspace_id: null, title: 'Legacy conversation', created_at: '2026-01-01T00:00:00.000Z', updated_at: '2026-01-01T00:00:00.000Z' });
  db.rows.studio_chat_entries.push({ seq: 1, user_id: owner, project_id: project, conversation_id: legacy, entry: { role: 'user', content: 'Keep this history' } });
};

test('new conversations are owner-scoped and isolated while default reads preserve legacy history', async () => {
  const db = memoryDb(); seedLegacy(db);
  const store = createSupabaseStore({ db });
  const first = await store.createConversation(owner, project, { title: 'First' });
  const second = await store.createConversation(owner, project, { title: 'Second' });
  assert.match(first.id, /^conversation_[a-f0-9]{32}$/u);
  assert.equal(first.workspace_id, null);
  await store.appendChat(owner, project, [{ role: 'user', content: 'only first' }], first.id);
  await store.appendChat(owner, project, [{ role: 'user', content: 'only second' }], second.id);
  assert.deepEqual(await store.readChat(owner, project), [{ role: 'user', content: 'Keep this history' }]);
  assert.deepEqual(await store.readChat(owner, project, first.id), [{ role: 'user', content: 'only first' }]);
  assert.deepEqual(await store.readChat(owner, project, second.id), [{ role: 'user', content: 'only second' }]);
  assert.equal(await store.getConversation(outsider, project, first.id), null);
  await assert.rejects(store.readChat(outsider, project, first.id), error => error.message === 'conversation_not_found');
});

test('operation receipts for two conversations resolve only their own durable chat row', async () => {
  const db = memoryDb(); seedLegacy(db);
  const store = createSupabaseStore({ db });
  const first = await store.createConversation(owner, project, { title: 'First' });
  const second = await store.createConversation(owner, project, { title: 'Second' });
  const makeReceipt = (conversation, turn) => {
    const action = 'create_prop', target_identity = 'Hero';
    const operation_key = [project, owner, conversation, turn, action, target_identity].join('|');
    return { operation_key, target_identity, fingerprint: 'fingerprint-' + turn, project, project_id: project, actor_id: owner, conversation_id: conversation, turn_id: turn, action, status: 'submitting' };
  };
  for (const r of [makeReceipt(first.id, 'turn-a'), makeReceipt(second.id, 'turn-b')]) {
    db.rows.studio_chat_entries.push({
      seq: db.rows.studio_chat_entries.length + 1, user_id: owner, project_id: project, conversation_id: r.conversation_id,
      entry: { role: 'system', kind: 'operation_receipt', operation_key: r.operation_key, actor_id: owner, project_id: project, conversation_id: r.conversation_id, turn_id: r.turn_id, action: r.action, target_identity: r.target_identity, status: r.status, receipt: r },
    });
  }
  const keyA = [project, owner, first.id, 'turn-a', 'create_prop', 'Hero'].join('|');
  const keyB = [project, owner, second.id, 'turn-b', 'create_prop', 'Hero'].join('|');
  assert.equal((await store.operationReceipts.get(keyA)).conversation_id, first.id);
  assert.equal((await store.operationReceipts.get(keyB)).conversation_id, second.id);
  assert.equal(await store.operationReceipts.get([project, outsider, first.id, 'turn-a', 'create_prop', 'Hero'].join('|')), null);
});

test('legacy actor:project receipt key maps relationally to conversation_legacy while preserving receipt bytes', async () => {
  const alias = `${owner}:${project}`;
  const key = [project, owner, alias, 'turn-legacy', 'create_prop', 'Hero'].join('|');
  const parsed = parseOperationScopeKey(key);
  assert.equal(parsed.conversationId, legacy);
  assert.equal(parsed.receiptConversationId, alias);
  const receipt = { operation_key: key, target_identity: 'Hero', fingerprint: 'legacy-fingerprint', project, project_id: project, actor_id: owner, conversation_id: alias, turn_id: 'turn-legacy', action: 'create_prop', status: 'submitting' };
  const row = { user_id: owner, project_id: project, conversation_id: legacy, entry: { role: 'system', kind: 'operation_receipt', operation_key: key, actor_id: owner, project_id: project, conversation_id: alias, turn_id: 'turn-legacy', action: 'create_prop', target_identity: 'Hero', status: 'submitting', receipt } };
  const selected = [];
  const db = {
    async rpc(name, args) { return { data: name === 'studio_claim_operation_receipt' ? { claimed: true, receipt: args.p_receipt } : { receipt: args.p_receipt }, error: null }; },
    async select(table, where) { selected.push({ table, where: copy(where) }); return table === 'studio_chat_entries' && where.conversation_id === legacy ? [copy(row)] : []; },
  };
  const receipts = createSupabaseOperationReceipts({ db });
  assert.deepEqual(await receipts.claim(key, receipt), { owner: true, receipt });
  assert.deepEqual(await receipts.get(key), receipt);
  const progressed = { ...receipt, status: 'unknown' };
  assert.deepEqual(await receipts.put(key, progressed), progressed);
  assert.ok(selected.every(call => call.where.conversation_id === legacy));
  assert.equal(row.entry.operation_key, key);
  assert.equal(row.entry.conversation_id, alias);
  assert.equal(row.conversation_id, legacy);
});

test('receipt RPC adapter accepts object and one-row table results, rejects empty or multiple rows', async () => {
  const conversation = 'conversation_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
  const key = [project, owner, conversation, 'turn-rpc', 'create_prop', 'Hero'].join('|');
  const receipt = { operation_key: key, target_identity: 'Hero', fingerprint: 'rpc-fingerprint', project, project_id: project, actor_id: owner, conversation_id: conversation, turn_id: 'turn-rpc', action: 'create_prop', status: 'submitting' };
  const row = { claimed: true, receipt };
  const claim = async data => createSupabaseOperationReceipts({ db: { async rpc() { return data; } } }).claim(key, receipt);
  assert.deepEqual(await claim({ claimed: true, receipt }), { owner: true, receipt });
  assert.deepEqual(await claim([{ claimed: true, receipt }]), { owner: true, receipt });
  assert.deepEqual(await claim({ data: [{ claimed: true, receipt }], error: null }), { owner: true, receipt });
  const productionAdapter = createSupabaseDb({ async rpc() { return { data: [{ claimed: true, receipt }], error: null }; } });
  assert.deepEqual(await createSupabaseOperationReceipts({ db: productionAdapter }).claim(key, receipt), { owner: true, receipt });
  await assert.rejects(claim([]), error => error.code === 'operation_receipt_atomic_unavailable');
  await assert.rejects(claim([row, row]), error => error.code === 'operation_receipt_atomic_unavailable');
  await assert.rejects(claim({ data: [], error: null }), error => error.code === 'operation_receipt_atomic_unavailable');
  await assert.rejects(claim({ data: [row, row], error: null }), error => error.code === 'operation_receipt_atomic_unavailable');
});

test('held answers and graph plans stay inside each conversation; canonical workspace setter validates and binds', async () => {
  const db = memoryDb(); seedLegacy(db);
  const scopedReads = [], scopedWrites = [];
  const select = db.select.bind(db), upsert = db.upsert.bind(db);
  db.select = async (table, where, options) => { if (table === 'studio_held_notes' || table === 'studio_graph_plans') scopedReads.push({ table, where: copy(where) }); return select(table, where, options); };
  db.upsert = async (table, item, conflict) => { if (table === 'studio_held_notes' || table === 'studio_graph_plans') scopedWrites.push({ table, item: copy(item), conflict: [...conflict] }); return upsert(table, item, conflict); };
  const store = createSupabaseStore({ db });
  const first = await store.createConversation(owner, project);
  const second = await store.createConversation(owner, project);
  await store.writeHeld(owner, project, [{ id: 'held_1', answer: 'legacy pending' }]);
  await store.writeHeld(owner, project, [{ id: 'held_2', answer: 'first pending' }], first.id);
  await store.writeHeld(owner, project, [{ id: 'held_3', answer: 'second pending' }], second.id);
  await store.writeGraphPlan(owner, project, { id: 'legacy plan' });
  await store.writeGraphPlan(owner, project, { id: 'first plan' }, first.id);
  await store.writeGraphPlan(owner, project, { id: 'second plan' }, second.id);
  assert.equal((await store.readHeld(owner, project))[0].answer, 'legacy pending');
  assert.equal((await store.readHeld(owner, project, first.id))[0].answer, 'first pending');
  assert.equal((await store.readHeld(owner, project, second.id))[0].answer, 'second pending');
  assert.deepEqual(await store.readGraphPlan(owner, project), { id: 'legacy plan' });
  assert.deepEqual(await store.readGraphPlan(owner, project, first.id), { id: 'first plan' });
  assert.deepEqual(await store.readGraphPlan(owner, project, second.id), { id: 'second plan' });
  assert.ok(scopedReads.filter(call => call.table === 'studio_held_notes' || call.table === 'studio_graph_plans').every(call => call.where.conversation_id));
  assert.ok(scopedWrites.every(call => call.item.conversation_id && call.conflict.includes('conversation_id')));
  const bound = await store.setConversationWorkspace(owner, project, first.id, {
    workspace_id: 'workspace_canonical_1', title: 'Canonical title', output: 'video', aspect_ratio: '16:9', runtime_seconds: 45,
  });
  assert.deepEqual({ workspace_id: bound.workspace_id, title: bound.title, output: bound.output, aspect_ratio: bound.aspect_ratio, runtime_seconds: bound.runtime_seconds }, {
    workspace_id: 'workspace_canonical_1', title: 'Canonical title', output: 'video', aspect_ratio: '16:9', runtime_seconds: 45,
  });
  assert.equal((await store.getConversation(owner, project, second.id)).workspace_id, null);
  await assert.rejects(store.setConversationWorkspace(outsider, project, first.id, {
    workspace_id: 'workspace_canonical_1', title: 'Canonical title', output: 'video', aspect_ratio: '16:9', runtime_seconds: 45,
  }), error => error.message === 'conversation_not_found');
  await assert.rejects(store.setConversationWorkspace(owner, project, first.id, {
    workspace_id: 'workspace_canonical_1', title: 'Canonical title', output: 'video', aspect_ratio: '16:9', runtime_seconds: 0,
  }), error => error.message === 'invalid_canonical_runtime');
});

test('file backend keeps the existing project transcript path as legacy and isolates new conversation files', async () => {
  const dataDir = path.join(temp, 'file-data');
  const store = createFileStore(dataDir);
  await store.appendChat(owner, project, [{ role: 'user', content: 'legacy file history' }]);
  const conversation = await store.createConversation(owner, project, { title: 'Separate file chat' });
  await store.appendChat(owner, project, [{ role: 'user', content: 'new file history' }], conversation.id);
  await store.writeHeld(owner, project, [{ id: 'held_1', answer: 'new pending' }], conversation.id);
  await store.writeGraphPlan(owner, project, { id: 'new plan' }, conversation.id);
  assert.deepEqual(await store.readChat(owner, project), [{ role: 'user', content: 'legacy file history' }]);
  assert.deepEqual(await store.readChat(owner, project, conversation.id), [{ role: 'user', content: 'new file history' }]);
  assert.deepEqual(await store.readHeld(owner, project), []);
  assert.equal((await store.readHeld(owner, project, conversation.id))[0].answer, 'new pending');
  assert.equal(await store.readGraphPlan(owner, project), null);
  assert.deepEqual(await store.readGraphPlan(owner, project, conversation.id), { id: 'new plan' });
  await store.clearChat(owner, project, conversation.id);
  assert.deepEqual(await store.readChat(owner, project, conversation.id), []);
  assert.deepEqual(await store.readChat(owner, project), [{ role: 'user', content: 'legacy file history' }]);
});

test('pre-migration Supabase schema keeps legacy transcript and pending state usable', async () => {
  const rows = {
    studio_chat_entries: [{ seq: 1, user_id: owner, project_id: project, entry: { role: 'user', content: 'old history' } }],
    studio_held_notes: [{ user_id: owner, project_id: project, notes: [{ id: 'held_9', answer: 'old pending' }] }],
    studio_graph_plans: [{ user_id: owner, project_id: project, plan: { id: 'old plan' } }],
  };
  const db = {
    async select(table, where = {}) {
      if (table === 'studio_conversations') throw Object.assign(new Error('studio_store_42P01'), { code: '42P01' });
      if (table === 'studio_chat_entries' && 'conversation_id' in where) throw Object.assign(new Error('studio_store_42703'), { code: '42703' });
      if (['studio_held_notes', 'studio_graph_plans'].includes(table) && 'conversation_id' in where) throw Object.assign(new Error('studio_store_42703'), { code: '42703' });
      return (rows[table] || []).filter(row => Object.entries(where).every(([key, value]) => row[key] === value)).map(copy);
    },
    async insert(table, items) {
      if (table === 'studio_conversations') throw Object.assign(new Error('studio_store_42P01'), { code: '42P01' });
      if (table === 'studio_chat_entries' && items.some(item => 'conversation_id' in item)) throw Object.assign(new Error('studio_store_42703'), { code: '42703' });
      rows[table].push(...copy(items));
    },
    async update() {},
    async remove(table, where) { rows[table] = rows[table].filter(row => !Object.entries(where).every(([key, value]) => row[key] === value)); },
    async upsert(table, item) {
      if ('conversation_id' in item) throw Object.assign(new Error('studio_store_42703'), { code: '42703' });
      const existing = rows[table].find(row => row.user_id === item.user_id && row.project_id === item.project_id);
      if (existing) Object.assign(existing, copy(item)); else rows[table].push(copy(item));
    },
  };
  const store = createSupabaseStore({ db });
  assert.deepEqual(await store.readChat(owner, project), [{ role: 'user', content: 'old history' }]);
  await store.appendChat(owner, project, [{ role: 'assistant', content: 'still works' }]);
  assert.deepEqual(await store.readChat(owner, project), [{ role: 'user', content: 'old history' }, { role: 'assistant', content: 'still works' }]);
  assert.equal((await store.getConversation(owner, project)).id, legacy);
  assert.equal((await store.listConversations(owner, project))[0].id, legacy);
  assert.equal((await store.readHeld(owner, project))[0].answer, 'old pending');
  await store.writeHeld(owner, project, [{ id: 'held_9', answer: 'updated pending' }]);
  assert.equal((await store.readHeld(owner, project))[0].answer, 'updated pending');
  assert.deepEqual(await store.readGraphPlan(owner, project), { id: 'old plan' });
  await store.writeGraphPlan(owner, project, { id: 'updated plan' });
  assert.deepEqual(await store.readGraphPlan(owner, project), { id: 'updated plan' });
  await assert.rejects(store.createConversation(owner, project), error => error.message === 'conversation_schema_unavailable');
  await assert.rejects(store.readChat(owner, project, 'conversation_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'), error => error.message === 'conversation_not_found');
});

test.after(async () => { await rm(temp, { recursive: true, force: true }); });
