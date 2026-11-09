import test from 'node:test';
import assert from 'node:assert/strict';
import {
  LEGACY_CONVERSATION_ID,
  WORKSPACE_PILLARS,
  conversationId,
  conversationKey,
  conversationStore,
  conversationInfrastructure,
  createConversationService,
  formatWorkspaceTitle,
  pillarsChanged,
} from './conversation-runtime.mjs';
import { turnGate, admitTurn } from './chat.mjs';
import { conversationWorkspace } from './tools.mjs';
const A = 'conversation_' + 'a'.repeat(32), B = 'conversation_' + 'b'.repeat(32), C = 'conversation_' + 'c'.repeat(32);
const person = { id: 'owner' }, project = 'project_one';
function fixture() {
  const rows = new Map(); let counter = 0; const calls = [];
  const ids = [A, B, C];
  const store = {
    getConversation: async (u, p, id) => rows.get(`${u}:${p}:${id}`),
    listConversations: async (u, p) => [...rows.entries()].filter(([key]) => key.startsWith(`${u}:${p}:`)).map(([, row]) => row),
    createConversation: async (u, p, opts = {}) => {
      const id = ids[counter++] || ('conversation_' + String(counter).padStart(32, '0'));
      const row = { id, title: opts.title || 'New chat', workspace_id: null };
      rows.set(`${u}:${p}:${row.id}`, row);
      return row;
    },
    setConversationWorkspace: async (u, p, id, value) => { const row = { ...rows.get(`${u}:${p}:${id}`), ...value }; rows.set(`${u}:${p}:${id}`, row); return row; },
  };
  // Story Atom's real story_atom_workspace (storyatom-cloud-mcp service/sa/tools.mjs): additionalProperties false, so a
  // conversation_id or runtime_seconds is refused; create returns the row with its id as `id`; aspect_ratio null means 16:9.
  const ALLOWED = new Set(['action', 'project_id', 'workspace_id', 'name', 'output', 'time_points', 'media_style', 'aspect_ratio', 'style_ref']);
  const workspaces = new Map();
  let wsCounter = 0;
  const workspace = async (_person, args) => {
    calls.push(args);
    const extra = Object.keys(args).filter(k => !ALLOWED.has(k));
    if (extra.length) throw new Error('INVALID_ARGUMENTS: ' + extra.join(', '));
    if (args.action === 'create') {
      const id = ++wsCounter === 1 ? 'workspace_bound' : `workspace_${wsCounter}`;
      const ws = { project_id: args.project_id, id, name: args.name, output: args.output, time_points: args.time_points ?? [], media_style: args.media_style ?? null, aspect_ratio: args.aspect_ratio ?? null, media: {} };
      workspaces.set(id, ws);
      return ws;
    }
    if (args.action === 'read') return workspaces.get(args.workspace_id) ?? { id: args.workspace_id };
    return {};
  };
  const service = createConversationService({ store, workspace, enabled: true, assertProject: async () => {} });
  return { rows, store, calls, service };
}
test('scope IDs are server shaped and legacy preserves its original gate key', () => {
  assert.equal(conversationId(), LEGACY_CONVERSATION_ID);
  assert.throws(() => conversationId('owner:project|other'));
  assert.equal(conversationKey('owner', project, LEGACY_CONVERSATION_ID), `owner:${project}`);
  assert.notEqual(conversationKey('owner', project, A), conversationKey('owner', project, B));
});
test('all transcript and pending methods bind scope while source remains shared', async () => {
  const calls = [];
  const base = Object.fromEntries(['appendChat','readChat','clearChat','readHeld','writeHeld','readGraphPlan','writeGraphPlan','putSource'].map(name => [name, (...args) => calls.push([name, ...args])]));
  const a = conversationStore(base, A), b = conversationStore(base, B);
  for (const name of ['appendChat','readChat','clearChat','readHeld','writeHeld','readGraphPlan','writeGraphPlan']) {
    a[name]('owner', project); b[name]('owner', project);
    assert.equal(calls.at(-2).at(-1), A); assert.equal(calls.at(-1).at(-1), B);
  }
  a.putSource('owner', project, 'script'); assert.deepEqual(calls.at(-1), ['putSource','owner',project,'script']);
});
test('real gate admission and busy map isolate conversations and retain global drain visibility', () => {
  const gate = turnGate(), busy = new Map();
  const a = conversationInfrastructure({ gate, busy, user: person.id, project, id: A });
  const b = conversationInfrastructure({ gate, busy, user: person.id, project, id: B });
  const key = `owner:${project}`;
  const one = admitTurn({ gate: a.gate, busy: a.busy, key, notice: null });
  const two = admitTurn({ gate: b.gate, busy: b.busy, key, notice: null });
  assert.ok(one.stop); assert.ok(two.stop); assert.equal(busy.size, 2);
  assert.equal(admitTurn({ gate: a.gate, busy: a.busy, key, notice: null }).state, 'busy');
  a.busy.delete(key); a.gate.finish(key); assert.equal(busy.size, 1); assert.ok(b.busy.has(key));
});
test('draft creation makes no workspace assumptions; configuration requires canonical readback', async () => {
  const f = fixture();
  const draft = await f.service.create(person, project, {});
  assert.equal(draft.conversation.workspace_id, null); assert.equal(f.calls.length, 0);
  const result = await f.service.configure(person, project, A, { output: 'music_video', aspect_ratio: '16:9', runtime_seconds: 150 });
  assert.equal(result.conversation.title, 'Music video · 16:9'); assert.equal(result.conversation.runtime_seconds, 150);
  // Only Story Atom's own fields reach it; the conversation link and the runtime stay on the Studio's conversation row.
  assert.equal(f.calls.length, 2); assert.ok(f.calls.every(call => !('conversation_id' in call) && !('runtime_seconds' in call)));
  assert.equal(f.calls[1].workspace_id, 'workspace_bound');
  await assert.rejects(f.service.resolve({ id: 'other' }, project, A), /conversation_not_found/);
  await assert.rejects(f.service.configure(person, project, A, { output: 'film', aspect_ratio: '16:9' }), /workspace_settings_update_required/);
});
test('unavailable migrations preserve original chat and refuse new conversations', async () => {
  const service = createConversationService({ store: {}, enabled: false });
  assert.equal((await service.resolve(person, project)).id, LEGACY_CONVERSATION_ID);
  assert.equal((await service.list(person, project)).available, false);
  await assert.rejects(service.create(person, project, {}), /conversations_unavailable/);
  await assert.rejects(service.resolve(person, project, A), /conversations_unavailable/);
});
test('workspace tools enforce host scope and drafts never fall back to the project selection', async () => {
  const calls = []; const ctx = { person, project, conversationId: A, workspaceId: null, sa: async (name, args) => { calls.push([name, args]); return {}; } };
  assert.equal((await conversationWorkspace(ctx, { action: 'read' })).status, 'workspace_not_configured');
  assert.equal(calls.length, 0);
  await assert.rejects(conversationWorkspace(ctx, { action: 'list', conversation_id: B }), /conversation_scope_mismatch/);
  await assert.rejects(conversationWorkspace(ctx, { action: 'read', project_id: 'project_other' }), /conversation_scope_mismatch/);
  ctx.workspaceId = 'workspace_a';
  await assert.rejects(conversationWorkspace(ctx, { action: 'read', workspace_id: 'workspace_b' }), /conversation_scope_mismatch/);
  await conversationWorkspace(ctx, { action: 'read' });
  assert.deepEqual(calls[0][1], { action: 'read', project_id: project, workspace_id: 'workspace_a' });
});
test('4-Pillar deferral spawns a new workspace conversation when any core pillar changes and auto-resumes last workspace', async () => {
  assert.deepEqual(WORKSPACE_PILLARS, ['output', 'aspect_ratio', 'scope', 'media_style']);
  assert.equal(formatWorkspaceTitle({ output: 'music_video', aspect_ratio: '9:16', media_style: 'anime', scope_label: 'Scene 1-3' }), 'Music video · 9:16 · Anime — Scene 1-3');
  assert.equal(formatWorkspaceTitle({ output: 'product_showcase', aspect_ratio: '9:16', media_style: 'live_action' }), 'Product showcase · 9:16 · Live Action');
  assert.equal(formatWorkspaceTitle({ output: 'custom', aspect_ratio: '16:9' }), 'Custom · 16:9');
  const f = fixture();
  // Initially no workspace conversation exists: list falls back to legacy
  const initialList = await f.service.list(person, project);
  assert.equal(initialList.default_conversation_id, LEGACY_CONVERSATION_ID);
  // Create unbound draft conversation A and bind in place via deferOrConfigure
  await f.service.create(person, project, {});
  const inPlace = await f.service.deferOrConfigure(person, project, A, {
    output: 'film', aspect_ratio: '16:9', runtime_seconds: 5400, media_style: 'live_action',
  });
  assert.equal(inPlace.deferred, false);
  assert.equal(inPlace.conversation.id, A);
  assert.equal(inPlace.conversation.title, 'Film · 16:9 · Live Action');
  // Calling deferOrConfigure with identical pillars stays on conversation A
  const same = await f.service.deferOrConfigure(person, project, A, {
    output: 'film', aspect_ratio: '16:9',
  });
  assert.equal(same.deferred, false);
  assert.equal(same.unchanged, true);
  assert.equal(same.conversation.id, A);
  // Requesting a Trailer on established Film conversation A defers/branches to conversation B
  const trailerDefer = await f.service.deferOrConfigure(person, project, A, {
    output: 'trailer', runtime_seconds: 60,
  });
  assert.equal(trailerDefer.deferred, true);
  assert.equal(trailerDefer.previous_conversation_id, A);
  assert.deepEqual(trailerDefer.changed_pillars, ['output', 'scope']);
  assert.equal(trailerDefer.conversation.id, B);
  assert.equal(trailerDefer.conversation.title, 'Trailer · 16:9 · Live Action');
  assert.equal(trailerDefer.conversation.workspace_id, 'workspace_2');
  // Requesting a major media_style change (Anime) on B defers/branches to conversation C
  const styleDefer = await f.service.deferOrConfigure(person, project, B, {
    media_style: 'anime',
  });
  assert.equal(styleDefer.deferred, true);
  assert.equal(styleDefer.previous_conversation_id, B);
  assert.deepEqual(styleDefer.changed_pillars, ['media_style']);
  assert.equal(styleDefer.conversation.id, C);
  assert.equal(styleDefer.conversation.title, 'Trailer · 16:9 · Anime');
  // Auto-resume picks up from the active workspace conversation instead of legacy
  const afterList = await f.service.list(person, project);
  assert.notEqual(afterList.default_conversation_id, LEGACY_CONVERSATION_ID);
  assert.ok([A, B, C].includes(afterList.default_conversation_id));
  assert.equal(pillarsChanged(inPlace.conversation, { aspect_ratio: '9:16' }).changed, true);
});

test('the first conversation shows the project current workspace: output, aspect, look and scope', async () => {
  const { projectWorkspaceFields } = await import('./conversation-runtime.mjs');
  assert.deepEqual(await projectWorkspaceFields(null), {});
  assert.deepEqual(await projectWorkspaceFields({ workspace: { id: 'not_a_workspace' }, time_points: 3 }), {});
  const whole = { workspace: { id: 'workspace_film', output: 'film', aspect_ratio: null, media_style: 'media_style_soft_ink', time_points: ['a', 'b', 'c'] }, time_points: 3 };
  assert.deepEqual(await projectWorkspaceFields(whole), { workspace_id: 'workspace_film', output: 'film', aspect_ratio: '16:9', media_style: 'media_style_soft_ink', style_label: null, style_ref: null, style_line: null, scope_label: 'Whole story' });
  const part = { workspace: { id: 'workspace_cut', output: 'trailer', aspect_ratio: '9:16', media_style: 'anime', time_points: ['a'] }, time_points: 3 };
  assert.deepEqual(await projectWorkspaceFields(part), { workspace_id: 'workspace_cut', output: 'trailer', aspect_ratio: '9:16', media_style: null, style_label: null, style_ref: null, style_line: null, scope_label: 'Part of the story' });

  const rows = new Map();
  const store = { listConversations: async () => [...rows.values()] };
  const current = { workspace: whole.workspace, time_points: 3 };
  const service = createConversationService({ store, workspace: async () => ({}), assertProject: async () => {}, enabled: true, currentWorkspace: async () => current });
  const listed = await service.list(person, project);
  const first = listed.conversations.find(c => c.id === LEGACY_CONVERSATION_ID);
  assert.equal(first.output, 'film');
  assert.equal(first.scope_label, 'Whole story');
  // A failed read leaves the first conversation unset, never fails the list.
  const failing = createConversationService({ store, workspace: async () => ({}), assertProject: async () => {}, enabled: true, currentWorkspace: async () => { throw new Error('down'); } });
  const quiet = (await failing.list(person, project)).conversations.find(c => c.id === LEGACY_CONVERSATION_ID);
  assert.equal(quiet.workspace_id, null);
  assert.equal(quiet.output, undefined);
});

// Live 2026-10-30 (Orchid Rebuild Oct29): the conversation migration is off in production (available: false), the chat set a full-story
// 16:9 film on the project's workspace, and the style reference sheet was approved later onto the story's look node. The header showed
// all four pillars "Not set": the list returned the bare first conversation without reading the project's workspace.
const LOOK = 'media_style_the_story_look', SHEET = 'media_' + 'f3845e81c90648d18018eac5f5565d4f';
const orchid = () => ({
  workspace: { id: 'workspace_the_orchids_gambit', output: 'film', aspect_ratio: '16:9', media_style: null, time_points: ['time_point_0001', 'time_point_0002'],
    style_reference: { media_style: LOOK, style_ref: SHEET, style_ref_source: 'media_style', style_line: '  Canal-town period drama, 35mm grain  ' } },
  time_points: 2,
});
test('the first conversation shows the style reference approved after the workspace was made', async () => {
  const { projectWorkspaceFields } = await import('./conversation-runtime.mjs');
  assert.deepEqual(await projectWorkspaceFields(orchid()), {
    workspace_id: 'workspace_the_orchids_gambit', output: 'film', aspect_ratio: '16:9', media_style: LOOK, style_label: null,
    style_ref: SHEET, style_line: 'Canal-town period drama, 35mm grain', scope_label: 'Whole story',
  });
  // A sheet with no look node still reads as set, from the picture.
  const bare = orchid(); bare.workspace.style_reference = { media_style: null, style_ref: SHEET, style_line: null };
  const fields = await projectWorkspaceFields(bare);
  assert.equal(fields.media_style, null);
  assert.equal(fields.style_label, 'From your picture');
  assert.equal(fields.style_ref, SHEET);
});
test('with the conversation migration off, the first conversation still carries the project workspace pillars', async () => {
  let reads = 0, clock = 1000;
  const service = createConversationService({ store: {}, enabled: false, now: () => clock, workspaceTtlMs: 30000,
    currentWorkspace: async (who, id) => { reads++; assert.equal(who, person); assert.equal(id, project); return orchid(); } });
  const listed = await service.list(person, project);
  assert.equal(listed.available, false);
  assert.equal(listed.default_conversation_id, LEGACY_CONVERSATION_ID);
  const [first] = listed.conversations;
  assert.equal(first.id, LEGACY_CONVERSATION_ID);
  assert.equal(first.output, 'film');
  assert.equal(first.aspect_ratio, '16:9');
  assert.equal(first.scope_label, 'Whole story');
  assert.equal(first.media_style, LOOK);
  assert.equal(first.style_ref, SHEET);
  // The page polls every 10 s: a read is kept, and forgetWorkspace (a workspace or look change) makes the next list read again.
  await service.list(person, project);
  assert.equal(reads, 1);
  service.forgetWorkspace(person, project);
  await service.list(person, project);
  assert.equal(reads, 2);
  clock += 30001;
  await service.list(person, project);
  assert.equal(reads, 3);
  // A failed read leaves the pillars unset and is not kept.
  const failing = createConversationService({ store: {}, enabled: false, currentWorkspace: async () => { reads++; throw new Error('down'); } });
  assert.equal((await failing.list(person, project)).conversations[0].output, undefined);
  const before = reads;
  await failing.list(person, project);
  assert.equal(reads, before + 1);
});
test('styleReference reads the first conversation from the project and a bound one from its own workspace', async () => {
  const service = createConversationService({ store: {}, enabled: false, currentWorkspace: async () => orchid() });
  assert.deepEqual(await service.styleReference(person, project), { media_id: SHEET, style_line: 'Canal-town period drama, 35mm grain' });
  const none = createConversationService({ store: {}, enabled: false, currentWorkspace: async () => null });
  assert.deepEqual(await none.styleReference(person, project), { media_id: null, style_line: null });
  await assert.rejects(none.styleReference(person, project, A), /conversations_unavailable/);

  const f = fixture();
  await f.service.create(person, project, { output: 'film', aspect_ratio: '16:9' });
  const bound = createConversationService({ store: f.store, enabled: true, assertProject: async () => {},
    workspace: async (_p, args) => {
      assert.deepEqual(args, { action: 'read', project_id: project, workspace_id: 'workspace_bound' });
      return { id: 'workspace_bound', style_reference: { style_ref: SHEET, style_line: 'Ink' } };
    } });
  assert.deepEqual(await bound.styleReference(person, project, A), { media_id: SHEET, style_line: 'Ink' });
});
test('without a conversation, a workspace the chat creates becomes current and the header reads it again', async () => {
  const calls = []; let changed = 0;
  const ctx = { person, project, workspaceChanged: async () => { changed++; },
    sa: async (name, args) => {
      calls.push([name, args.action ?? null]);
      if (name === 'story_atom_find') return { structuredContent: { nodes: [] } };
      if (name === 'story_atom_workspace' && args.action === 'create') return { structuredContent: { id: 'workspace_full_story', output: 'film' } };
      if (name === 'story_atom_projects') return { structuredContent: { current_workspace_id: 'workspace_old' } };
      return { structuredContent: {} };
    } };
  await conversationWorkspace(ctx, { action: 'create', project_id: project, output: 'film', aspect_ratio: '16:9', name: 'Full story' });
  assert.deepEqual(calls.filter(([n]) => n === 'story_atom_workspace'), [['story_atom_workspace', 'create'], ['story_atom_workspace', 'select']]);
  assert.equal(changed, 1);
  // A read or list changes nothing: no select, no re-read.
  calls.length = 0;
  await conversationWorkspace(ctx, { action: 'read', project_id: project });
  await conversationWorkspace(ctx, { action: 'list', project_id: project });
  assert.equal(changed, 1);
  assert.equal(calls.some(([, action]) => action === 'select'), false);
  // An aspect change on the current workspace re-reads the header without selecting anything.
  await conversationWorkspace(ctx, { action: 'aspect', project_id: project, aspect_ratio: '9:16' });
  assert.equal(changed, 2);
  assert.equal(calls.some(([, action]) => action === 'select'), false);
});
