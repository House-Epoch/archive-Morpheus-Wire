import test from 'node:test';
import assert from 'node:assert/strict';
import { FORBIDDEN, SKILLS, TOOLS, conversationWorkspace, findMergedProject, listMerged, mergeProjects, mergeToolLists, modelTools, readSkill, runTool, validateArgs } from './tools.mjs';
import { CHAT_SKILL_TOOLS } from './chat-tools/index.mjs';
import { attachedSource } from './tool-helpers.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
/** A full-length script: 180 words, over the 150-word gate of build_graph. */
const LONG_SCRIPT = 'INT. FERRY - NIGHT. Julie stands at the rail while the engine hums below her. '.repeat(12).trim();
const MEDIA = 'media_' + 'a'.repeat(32);
const WAVE = 'wave_' + 'b'.repeat(32);
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });

function stubCtx(extra = {}) {
  const calls = [];
  const store = createMemoryStore();
  const ctx = {
    person: { id: 'u1', email: 'x@example.invalid' }, project: P, store, calls,
    async sa(name, args) {
      calls.push(['sa', name, args]);
      if (name === 'story_atom_projects' && args.action === 'list') return ok({ projects: [{ project_id: P, name: 'Julie Opening', source_name: 'julie.txt', cover_media_id: null }] });
      if (name === 'story_atom_projects' && args.action === 'open') return ok({ project_id: args.project_id, time_points: extra.time_points ?? 0 });
      return ok({ stub: name });
    },
    async morpheus(native, args) { calls.push(['morpheus', native, args]); return ok({ stub: native, url: 'https://x.invalid/a' }); },
    async startPregraph(args) { calls.push(['startPregraph', args]); return { run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }; },
    async pregraphView(id) { calls.push(['pregraphView', id]); return { id, project: P, status: 'running', events: [1, 2, 3, 4], result: null }; },
    async readSkill(name, offset, length) { calls.push(['readSkill', name]); return { name, offset, length }; },
    idempotencyKey: () => 'studio_fixed',
    ...extra,
  };
  return ctx;
}

test('validateArgs: required, enum, pattern, additionalProperties, types', () => {
  const schema = { type: 'object', properties: { a: { type: 'string', enum: ['x', 'y'] }, p: { type: 'string', pattern: '^p_[0-9]+$', maxLength: 5 }, n: { type: 'integer', minimum: 1, maximum: 3 },
    b: { type: 'boolean' }, l: { type: 'array', items: { type: 'string' } } }, required: ['a'], additionalProperties: false };
  assert.equal(validateArgs(schema, { a: 'x' }).ok, true);
  assert.equal(validateArgs(schema, {}).ok, false);
  assert.equal(validateArgs(schema, { a: 'z' }).ok, false);
  assert.equal(validateArgs(schema, { a: 'x', p: 'nope' }).ok, false);
  assert.equal(validateArgs(schema, { a: 'x', p: 'p_1234' }).ok, false);
  assert.equal(validateArgs(schema, { a: 'x', extra: 1 }).ok, false);
  assert.equal(validateArgs(schema, { a: 'x', n: 1.5 }).ok, false);
  assert.equal(validateArgs(schema, { a: 'x', n: 4 }).ok, false);
  assert.equal(validateArgs(schema, { a: 'x', b: 'true' }).ok, false);
  assert.equal(validateArgs(schema, { a: 'x', l: ['s', 2] }).ok, false);
  assert.equal(validateArgs(schema, { a: 'x', l: ['s'] }).ok, true);
  assert.equal(validateArgs(schema, []).ok, false);
});

test('every tool schema is a closed object and the model-tools JSON is small', () => {
  for (const t of TOOLS) {
    assert.equal(t.params.type, 'object', t.name);
    assert.equal(t.params.additionalProperties, false, t.name);
    assert.ok(t.description.length < 360, t.name); // 260 + the REVIEW ASSIST: sentence on review
    assert.equal(typeof t.handler, 'function');
  }
  const json = JSON.stringify(modelTools());
  // Cap 12500 (Debug Lead decision). chat-interview base measured 12741 (fails). chat-3 (Slice A): description trims in graph_note,
  // add_source, workspace, media, states, generate_image, wave cut 1293 chars; the new skill tool adds 405; total now 11854.
  // Slice B (cover, about 750) and Slice C (fill_fields, +150) add to this: see the round report for the sum.
  // 9000 before the states tool (8818 chars); states adds about 1550; merge with the story skill tools (chat-conversational) = 11866; cap 12500, Debug Lead decision.
  // review adds its three actions (about 1250 chars) on top of that. Chat Lead decision (w1b-hp-fix): the cap stays 12500; the review wording is kept short to fit.
  // Nik 2026-10-25 (TASK-215): 13000, for the full workspace tool (read, reorder, style, delete).
  // Phase 7 (2026-11-10): 13500, for the set_mode tool (the two-mode negotiation of the plan).
  assert.ok(json.length < 13500, 'model tools are ' + json.length + ' chars');
  assert.equal(modelTools()[0].type, 'function');
});

test('approval gate: no tool or action reaches a forbidden name', async () => {
  const ctx = stubCtx();
  const sample = { project_id: P, text: 'hello', name: 'N', node: 'n1', from: 0, to: 3, query: 'q', run_id: 'pg_1', media_id: MEDIA, wave_id: WAVE, workspace_id: 'ws_1', output: 'film', wave: 'output' };
  let ran = 0;
  for (const t of TOOLS) {
    const actions = t.params.properties.action?.enum || [undefined];
    for (const action of actions) {
      const args = {};
      for (const key of Object.keys(t.params.properties)) if (key in sample) args[key] = sample[key];
      if (action) args.action = action;
      if (t.name === 'read_skill') args.name = Object.keys(SKILLS)[0];
      await runTool(ctx, t.name, JSON.stringify(args));
      ran++;
    }
  }
  assert.ok(ran >= TOOLS.length, 'every tool and action ran: ' + ran);
  for (const [kind, name] of ctx.calls) {
    if (kind === 'sa') assert.ok(!FORBIDDEN.has(name), name);
    if (kind === 'morpheus') assert.ok(!FORBIDDEN.has(name) && !FORBIDDEN.has('morpheus_' + name), name);
  }
  assert.ok(ctx.calls.some(c => c[0] === 'morpheus'));
});

test('build_graph: approved or extra args rejected; a project-only build reads its overview then startPregraph, never morpheus', async () => {
  const ctx = stubCtx();
  for (const bad of [{ approved: true, project_id: P }, { project_id: P, extra: 1 }, { name: 'n', text: 't', approved: false }]) {
    const r = await runTool(ctx, 'build_graph', JSON.stringify(bad));
    assert.equal(r.ok, false);
    assert.equal(r.data.error, 'invalid_arguments');
  }
  assert.equal(ctx.calls.length, 0);
  // No project open: name and text make a new project, as before.
  const fresh = stubCtx({ project: null });
  const a = await runTool(fresh, 'build_graph', JSON.stringify({ name: 'Night', text: LONG_SCRIPT }));
  assert.equal(a.ok, true);
  assert.equal(a.data.status, 'awaiting_approval');
  assert.equal(a.data.run_id, 'pg_1');
  assert.deepEqual(fresh.calls, [['startPregraph', { name: 'Night', text: LONG_SCRIPT }]]);
  const b = await runTool(ctx, 'build_graph', '{}');
  assert.equal(b.ok, true);
  // The project's overview is read first: an unfinished graph resumes instead (pre-graph.mjs); this one is not, so it starts as before.
  assert.deepEqual(ctx.calls, [['sa', 'story_atom_projects', { action: 'open', project_id: P }], ['startPregraph', { project_id: P }]]);
  const s = await runTool(ctx, 'build_graph_status', '{"run_id":"pg_1"}');
  assert.equal(s.ok, true);
  assert.match(s.data.tell, /being built/);
});

test('skill tools: every chat skill tool is in TOOLS, and a skill tool replaces a base tool of the same name', () => {
  for (const t of CHAT_SKILL_TOOLS) assert.equal(TOOLS.find(x => x.name === t.name), t, t.name);
  const base = [{ name: 'a', v: 1 }, { name: 'b', v: 1 }];
  const skill = [{ name: 'a', v: 2 }];
  assert.deepEqual(mergeToolLists(base, skill), [{ name: 'b', v: 1 }, { name: 'a', v: 2 }]);
  assert.deepEqual(mergeToolLists(base, []), base);
  const names = TOOLS.map(t => t.name);
  assert.equal(new Set(names).size, names.length, 'no tool name is listed twice');
});

test('build_graph: text builds into the open project while it has no story; a storied project is refused', async () => {
  const empty = stubCtx();
  const a = await runTool(empty, 'build_graph', JSON.stringify({ text: LONG_SCRIPT }));
  assert.equal(a.ok, true);
  assert.deepEqual(empty.calls, [['sa', 'story_atom_projects', { action: 'open', project_id: P }], ['startPregraph', { project_id: P, text: LONG_SCRIPT }]]);
  const named = await runTool(empty, 'build_graph', JSON.stringify({ name: 'Ferry', text: LONG_SCRIPT }));
  assert.equal(named.ok, true);
  assert.deepEqual(empty.calls[empty.calls.length - 1], ['startPregraph', { project_id: P, text: LONG_SCRIPT, name: 'Ferry' }]);
  const nameOnly = await runTool(empty, 'build_graph', JSON.stringify({ name: 'Ferry' }));
  assert.equal(nameOnly.ok, false);
  assert.equal(nameOnly.data.error, 'name_and_text_required');

  const storied = stubCtx({ time_points: 4 });
  const e = await runTool(storied, 'build_graph', JSON.stringify({ text: LONG_SCRIPT }));
  assert.equal(e.ok, true);
  assert.equal(e.data.status, 'has_graph');
  assert.ok(!storied.calls.some(c => c[0] === 'startPregraph'), 'no run, and no new project, for a storied project');
  assert.ok(!storied.calls.some(c => c[0] === 'sa' && c[1] === 'story_atom_start'));
});

test('wave: no approve action; request_approval injects the idempotency key', async () => {
  const wave = TOOLS.find(t => t.name === 'wave');
  assert.deepEqual(wave.params.properties.action.enum, ['request_approval', 'read', 'compose_board']);
  assert.ok(!('idempotency_key' in wave.params.properties));
  const ctx = stubCtx();
  for (const action of ['approve', 'confirm', 'execute']) assert.equal((await runTool(ctx, 'wave', JSON.stringify({ action }))).ok, false);
  assert.equal((await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', idempotency_key: 'mine' }))).ok, false);
  assert.equal(ctx.calls.length, 0);
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'output', workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.deepEqual(ctx.calls[0], ['morpheus', 'request_wave_approval', { wave: 'output', workspace_id: 'ws_1', project_id: P, idempotency_key: 'studio_fixed' }]);
  assert.ok(!('approval_url' in r.data));
});

test('wave: a call without workspace_id goes out with the active workspace (conversation first, else the project current one)', async () => {
  const conv = stubCtx({ conversationId: 'conv_1', workspaceId: 'ws_conv' });
  assert.equal((await runTool(conv, 'wave', JSON.stringify({ action: 'request_approval', wave: 'output' }))).ok, true);
  assert.deepEqual(conv.calls.at(-1), ['morpheus', 'request_wave_approval', { wave: 'output', project_id: P, workspace_id: 'ws_conv', idempotency_key: 'studio_fixed' }]);
  const proj = stubCtx();
  const open = proj.sa;
  proj.sa = async (name, args) => (name === 'story_atom_projects' && args.action === 'open'
    ? (proj.calls.push(['sa', name, args]), ok({ project_id: args.project_id, current_workspace_id: 'ws_current' })) : open(name, args));
  assert.equal((await runTool(proj, 'wave', JSON.stringify({ action: 'read', wave_id: WAVE }))).ok, true);
  assert.deepEqual(proj.calls.at(-1), ['morpheus', 'read_wave', { wave_id: WAVE, project_id: P, workspace_id: 'ws_current' }]);
});

test('wave: request_approval returns a compact card binding for the chat card, never a ticket', async () => {
  const approve = { project_id: P, workspace_id: 'ws_1', wave_id: 'wave_' + 'a'.repeat(32), manifest_hash: 'f'.repeat(64), expected_version: 2, estimate_credits: 6 };
  const ctx = stubCtx({ async morpheus(native, args) { ctx.calls.push(['morpheus', native, args]);
    return ok({ ...approve, version: 2, state: 'pending_approval', title: 'Storyboards', items: Array.from({ length: 300 }, (_, i) => ({ label: 'frame ' + i, credits: 0.02 })), approve }); } });
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.deepEqual(r.data.approve, approve);
  assert.equal(r.data.items, 300);
  assert.match(r.data.note, /runs without a price approval; cost_info is information only/);
  assert.deepEqual(r.data.cost_info, { estimate_credits: 6 });
  assert.equal(r.data.run, undefined, 'no runWave on this ctx: the card comes back as information, never a refusal');
  assert.ok(JSON.stringify(r.data).length < 4000, 'small enough to be stored with the message');
  assert.ok(!/ticket/i.test(JSON.stringify(r.data)));
  const read = await runTool(ctx, 'wave', JSON.stringify({ action: 'read', wave_id: approve.wave_id, workspace_id: 'ws_1' }));
  assert.deepEqual(read.data.approve, approve);
});

test('wave: request_approval runs the wave through ctx.runWave: no price refusal, the result carries run and cost_info', async () => {
  const approve = { project_id: P, workspace_id: 'ws_1', wave_id: WAVE, manifest_hash: 'f'.repeat(64), expected_version: 2, estimate_credits: null };
  const runs = [];
  const ctx = stubCtx({
    async morpheus(native, args) { ctx.calls.push(['morpheus', native, args]); return ok({ wave_id: WAVE, workspace_id: 'ws_1', wave: 'references', state: 'pending_approval', approve }); },
    async runWave(args) { runs.push(args); return { outcome: 'approved', state: 'approved' }; },
  });
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'references', workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.deepEqual(runs, [{ project_id: P, workspace_id: 'ws_1', wave_id: WAVE }]);
  assert.deepEqual(r.data.run, { outcome: 'approved', state: 'approved' });
  assert.deepEqual(r.data.cost_info, { estimate_credits: null }, 'an unknown cost is information, not a stop');
  assert.equal(r.data.wave_id, WAVE);
});

test('wave: a runWave error comes back as run.outcome failed with its code, not thrown', async () => {
  const approve = { project_id: P, workspace_id: 'ws_1', wave_id: WAVE, manifest_hash: 'f'.repeat(64), expected_version: 2, estimate_credits: 6 };
  const ctx = stubCtx({
    async morpheus() { return ok({ wave_id: WAVE, workspace_id: 'ws_1', state: 'pending_approval', approve }); },
    async runWave() { throw Object.assign(new Error('payer_not_connected'), { code: 'payer_not_connected' }); },
  });
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.deepEqual(r.data.run, { outcome: 'failed', error: 'payer_not_connected' });
  assert.deepEqual(r.data.cost_info, { estimate_credits: 6 });
});

test('wave: in build-with-me mode (the default) the chat presses the wave itself: a yes in words is the press, the card is optional', async () => {
  const approve = { project_id: P, workspace_id: 'ws_1', wave_id: WAVE, manifest_hash: 'f'.repeat(64), expected_version: 2, estimate_credits: 6 };
  const runs = [];
  const ctx = stubCtx({
    async morpheus() { return ok({ wave_id: WAVE, workspace_id: 'ws_1', state: 'pending_approval', approve }); },
    async runWave(args) { runs.push(args); return { outcome: 'approved', state: 'approved' }; },
  });
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.deepEqual(runs, [{ project_id: P, workspace_id: 'ws_1', wave_id: WAVE }], 'the chat presses conversationally in either mode');
  assert.deepEqual(r.data.run, { outcome: 'approved', state: 'approved' });
  assert.deepEqual(r.data.approve, approve, 'the card binding still comes back as optional UI');
});

test('wave: a Studio notice turn never presses: the card comes back for the person', async () => {
  const approve = { project_id: P, workspace_id: 'ws_1', wave_id: WAVE, manifest_hash: 'f'.repeat(64), expected_version: 2, estimate_credits: 6 };
  const runs = [];
  const ctx = stubCtx({
    noticeTurn: true,
    async morpheus() { return ok({ wave_id: WAVE, workspace_id: 'ws_1', state: 'pending_approval', approve }); },
    async runWave(args) { runs.push(args); return { outcome: 'approved', state: 'approved' }; },
  });
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.deepEqual(runs, [], 'no self-press on a turn the Studio started itself');
  assert.equal(r.data.run, undefined);
  assert.deepEqual(r.data.approve, approve);
});

test('workspace tool: aspect_ratio passes through on create and on the aspect action; unknown shapes are refused', async () => {
  const ctx = stubCtx();
  const set = await runTool(ctx, 'workspace', JSON.stringify({ action: 'aspect', workspace_id: 'workspace_social', aspect_ratio: '9:16' }));
  assert.equal(set.ok, true);
  assert.deepEqual(ctx.calls.at(-1), ['sa', 'story_atom_workspace', { action: 'aspect', workspace_id: 'workspace_social', aspect_ratio: '9:16', project_id: P }]);
  const made = await runTool(ctx, 'workspace', JSON.stringify({ action: 'create', name: 'Social', output: 'social', aspect_ratio: '9:16' }));
  assert.equal(made.ok, true);
  assert.equal(ctx.calls.at(-1)[2].aspect_ratio, '9:16');
  assert.equal((await runTool(ctx, 'workspace', JSON.stringify({ action: 'create', name: 'X', output: 'film', aspect_ratio: '7:3' }))).ok, false);
});

test('guarded ctx throws forbidden_tool for sa and morpheus', async () => {
  const ctx = stubCtx();
  const sneaky = [
    { name: 'a', params: { type: 'object', additionalProperties: false, properties: {} }, handler: c => c.sa('story_atom_approval', {}) },
    { name: 'b', params: { type: 'object', additionalProperties: false, properties: {} }, handler: c => c.morpheus('execute_provider_job', {}) },
    { name: 'c', params: { type: 'object', additionalProperties: false, properties: {} }, handler: c => c.morpheus('prepare_provider_job', {}) },
  ];
  for (const name of ['a', 'b', 'c']) {
    const r = await runTool(ctx, name, '{}', sneaky);
    assert.equal(r.ok, false);
    assert.equal(r.data.error, 'forbidden_tool');
  }
  assert.equal(ctx.calls.length, 0);
});

test('runTool: unknown tool, bad json, handler error, isError unwrap', async () => {
  const ctx = stubCtx({ sa: async () => ({ isError: true, content: [{ type: 'text', text: 'boom' }] }) });
  assert.equal((await runTool(ctx, 'nope', '{}')).ok, false);
  assert.equal((await runTool(ctx, 'graph_flags', '{bad')).ok, false);
  const r = await runTool(ctx, 'graph_flags', '{}');
  assert.equal(r.ok, false);
  assert.equal(r.data.error, 'boom');
  const noProject = await runTool(stubCtx({ project: null }), 'graph_flags', '{}');
  assert.equal(noProject.ok, false);
});

test('projects: making is recorded per project; a value outside comic, storyboard, video is refused', async () => {
  const ctx = stubCtx();
  const r = await runTool(ctx, 'projects', JSON.stringify({ action: 'making', project_id: P, making: 'storyboard' }));
  assert.equal(r.ok, true);
  assert.deepEqual(r.data, { project_id: P, making: 'storyboard' });
  assert.equal((await ctx.store.getProjects('u1'))[P].making, 'storyboard');
  assert.equal((await runTool(ctx, 'projects', JSON.stringify({ action: 'making', project_id: P, making: 'podcast' }))).ok, false);
  assert.equal((await runTool(ctx, 'projects', JSON.stringify({ action: 'making', project_id: 'project_not_mine', making: 'comic' }))).ok, false);
  assert.equal((await ctx.store.getProjects('u1'))[P].making, 'storyboard');
});

test('projects: list merge, hide archived, rename and archive ownership', async () => {
  const ctx = stubCtx();
  let r = await runTool(ctx, 'projects', '{"action":"list"}');
  assert.equal(r.data.projects[0].name, 'Julie Opening');
  assert.equal(r.data.projects[0].source_name, 'julie.txt');
  assert.equal((await runTool(ctx, 'projects', JSON.stringify({ action: 'rename', project_id: P, name: 'Julie 2' }))).ok, true);
  r = await runTool(ctx, 'projects', '{"action":"list"}');
  assert.equal(r.data.projects[0].name, 'Julie 2');
  assert.equal(r.data.projects[0].source_name, 'julie.txt');
  await runTool(ctx, 'projects', JSON.stringify({ action: 'archive', project_id: P }));
  assert.equal((await runTool(ctx, 'projects', '{"action":"list"}')).data.projects.length, 0);
  assert.equal((await runTool(ctx, 'projects', '{"action":"list","include_archived":true}')).data.projects[0].archived, true);
  const foreign = await runTool(ctx, 'projects', JSON.stringify({ action: 'archive', project_id: 'project_not_mine' }));
  assert.equal(foreign.ok, false);
  assert.equal(foreign.data.error, 'not_found');
  assert.equal((await listMerged(ctx))[0].archived, true);
  assert.deepEqual(mergeProjects([{ project_id: P, name: 'N' }], {})[0], { project_id: P, identity_id: P, name: 'N', source_name: 'N', cover_media_id: null, archived: false, added_rank: 0, created_at: null, opened_at: null });
  const two = mergeProjects([{ project_id: 'project_x', name: 'X' }, { project_id: P, name: 'N' }], { [P]: { created_at: '2026-01-01T00:00:00.000Z', opened_at: '2026-02-01T00:00:00.000Z' } });
  assert.deepEqual(two.map(p => p.added_rank), [0, 1]);
  assert.equal(two[1].created_at, '2026-01-01T00:00:00.000Z');
  assert.equal(two[1].opened_at, '2026-02-01T00:00:00.000Z');
  assert.equal(two[0].opened_at, null);

  const uuid = 'project_' + 'a'.repeat(32);
  const legacy = 'project_the_orchids_gambit';
  const restored = mergeProjects([{
    project_id: legacy, identity_id: uuid, storage_project_id: legacy, legacy_project_id: legacy, name: 'The Orchids Gambit',
  }], { [legacy]: { name: 'Original display name', created_at: '2026-01-01T00:00:00.000Z' } })[0];
  assert.equal(restored.project_id, legacy, 'the picked Studio project keeps its existing storage key');
  assert.equal(restored.identity_id, uuid, 'the UUID remains available as an alias');
  assert.equal(findMergedProject([restored], uuid), restored, 'a UUID direct link resolves to its saved Studio project');
  assert.equal(restored.name, 'Original display name', 'existing Studio project metadata joins by storage key');
  const listedAgain = await listMerged({
    person: { id: 'u1' },
    async sa() { return ok({ projects: [{ project_id: legacy, identity_id: uuid, storage_project_id: legacy, legacy_project_id: legacy, name: 'The Orchids Gambit' }] }); },
    store: { async getProjects(user) { assert.equal(user, 'u1'); return { [legacy]: { name: 'Original display name' } }; } },
  });
  assert.equal(listedAgain[0].project_id, legacy, 'the API adapter returns the legacy key used by Studio chat and media records');
  const newProjectId = 'project_' + 'b'.repeat(32);
  const newProject = mergeProjects([{
    project_id: newProjectId, identity_id: newProjectId, storage_project_id: newProjectId, legacy_project_id: 'project_new_story', name: 'New Story',
  }], {})[0];
  assert.equal(newProject.project_id, newProjectId, 'new Studio projects keep their actual storage key');
});

test('skills: each guide is read through its own service tool, never a file', async () => {
  assert.deepEqual(Object.keys(SKILLS), ['story-atom', 'morpheus-agents', 'morpheus-skills']);
  const text = 'x'.repeat(250);
  const ctx = stubCtx({ async sa(name, args) { ctx.calls.push(['sa', name, args]); return ok({ text }); } });
  const a = await readSkill(ctx, 'story-atom', 0, 100);
  assert.deepEqual(ctx.calls.at(-1), ['sa', 'story_atom_skill', {}]);
  assert.equal(a.content.length, 100);
  assert.ok(a.next_offset === 100 && a.total_characters === 250);
  await readSkill(ctx, 'morpheus-skills', 0, 500, 'generate_references');
  assert.deepEqual(ctx.calls.at(-1), ['morpheus', 'get_skill', { name: 'generate_references', offset: 0, length: 500 }]);
  await readSkill(ctx, 'morpheus-agents');
  assert.deepEqual(ctx.calls.at(-1), ['morpheus', 'get_agent_policy', { offset: 0, length: 8000 }]);
  await assert.rejects(() => readSkill(ctx, 'nope'), /skill_unavailable/);
});

test('attached script: the helper returns the stored text byte-for-byte; none attached, or another person\'s, fails', async () => {
  const script = '  JULIE\n\t(quietly)\nIt’s fine.  Really.\r\n\nINT. KITCHEN - NIGHT\n';
  const ctx = stubCtx();
  await assert.rejects(attachedSource(ctx), { message: 'no_attached_script' }); // nothing attached yet
  await ctx.store.putSource('u1', P, { name: 'julie.txt', text: script });
  assert.equal((await attachedSource(ctx)).text, script);
  assert.equal((await runTool(ctx, 'build_graph', JSON.stringify({ attached: true }))).ok, true);
  assert.deepEqual(ctx.calls.find(c => c[0] === 'startPregraph')[1], { project_id: P, text: script }); // the open, empty project
  const other = stubCtx({ person: { id: 'u2', email: 'y@example.invalid' }, store: ctx.store });
  await assert.rejects(attachedSource(other), { message: 'no_attached_script' }); // another person's attachment is not visible
});

test('states tool: every action is forwarded to story_atom_states for the open project, with only the fields the person gave', async () => {
  const ctx = stubCtx();
  const suggest = await runTool(ctx, 'states', JSON.stringify({ action: 'suggest', decide: false }));
  assert.equal(suggest.ok, true);
  assert.deepEqual(ctx.calls.at(-1), ['sa', 'story_atom_states', { action: 'suggest', decide: false, project_id: P }]);
  await runTool(ctx, 'states', JSON.stringify({ action: 'accept', suggestions: [1, 'key_wet_hair'] }));
  assert.deepEqual(ctx.calls.at(-1)[2], { action: 'accept', suggestions: [1, 'key_wet_hair'], project_id: P });
  await runTool(ctx, 'states', JSON.stringify({ action: 'decline', suggestions: [2] }));
  assert.deepEqual(ctx.calls.at(-1)[2], { action: 'decline', suggestions: [2], project_id: P });
  await runTool(ctx, 'states', JSON.stringify({ action: 'confirm', states: ['state_a'] }));
  assert.deepEqual(ctx.calls.at(-1)[2], { action: 'confirm', states: ['state_a'], project_id: P });
  await runTool(ctx, 'states', JSON.stringify({ action: 'drop', states: ['state_b'] }));
  assert.deepEqual(ctx.calls.at(-1)[2], { action: 'drop', states: ['state_b'], project_id: P });
  await runTool(ctx, 'states', JSON.stringify({ action: 'add', of_node: 'cast_julie', differences: 'broken arm', time_points: ['time_point_0012'] }));
  assert.deepEqual(ctx.calls.at(-1)[2], { action: 'add', of_node: 'cast_julie', differences: 'broken arm', time_points: ['time_point_0012'], project_id: P });
  await runTool(ctx, 'states', JSON.stringify({ action: 'swap', state: 'state_a', differences: 'wet hair' }));
  assert.deepEqual(ctx.calls.at(-1)[2], { action: 'swap', state: 'state_a', differences: 'wet hair', project_id: P });
  await runTool(ctx, 'states', JSON.stringify({ action: 'list', project_id: 'project_other_one' }));
  assert.deepEqual(ctx.calls.at(-1)[2], { action: 'list', project_id: 'project_other_one' }, 'an explicit project wins');
});

test('states tool: refuses unknown actions, bad ids, empty differences and a missing action before any service call', async () => {
  const ctx = stubCtx();
  for (const bad of [{ action: 'approve' }, { action: 'suggest', extra: 1 }, { action: 'add', of_node: 'Cast Julie' }, { action: 'swap', differences: '' }, {}]) {
    assert.equal((await runTool(ctx, 'states', JSON.stringify(bad))).ok, false, JSON.stringify(bad));
  }
  assert.equal(ctx.calls.length, 0);
  const none = stubCtx({ project: null });
  const r = await runTool(none, 'states', JSON.stringify({ action: 'list' }));
  assert.equal(r.ok, false);
  assert.match(r.data.error, /project_id_required/);
  assert.equal(none.calls.length, 0);
});

test('states tool: a Story Atom refusal comes back as a tool error, not a crash', async () => {
  const ctx = stubCtx({ sa: async () => ({ isError: true, content: [{ type: 'text', text: 'STATES_NOT_READY: graph is not complete' }] }) });
  const r = await runTool(ctx, 'states', JSON.stringify({ action: 'suggest' }));
  assert.equal(r.ok, false);
  assert.match(r.data.error, /graph is not complete/);
});

test('states tool: the model sees it with an action enum and a short description that says ids are never read aloud', () => {
  const tool = modelTools().find(t => t.function.name === 'states');
  assert.ok(tool, 'states is registered');
  assert.deepEqual(tool.function.parameters.properties.action.enum, ['list', 'suggest', 'accept', 'decline', 'confirm', 'drop', 'add', 'swap']);
  assert.deepEqual(tool.function.parameters.required, ['action']);
  assert.match(tool.function.description, /plain words/);
  assert.match(tool.function.description, /Never read ids aloud/);
  assert.ok(tool.function.description.length < 260);
});

test('review tool: results reads the wave through review_results and passes the whole list through', async () => {
  const list = { title: 'References', rows: [{ item: 'julie:front', decision: null }, { item: 'julie:back', decision: null }], total: { rows: 2, flagged: 0, credits_spent: 0 } };
  const ctx = stubCtx({ morpheus: async (native, args) => { ctx.calls.push(['morpheus', native, args]); return ok(list); } });
  const r = await runTool(ctx, 'review', JSON.stringify({ action: 'results', wave_id: WAVE }));
  assert.equal(r.ok, true);
  assert.deepEqual(ctx.calls.at(-1), ['morpheus', 'review_results', { project_id: P, wave_id: WAVE }]);
  assert.equal(r.data.rows.length, 2);
  assert.equal(r.data.total.rows, 2);
});

test('review tool: submit sends one decision per item and surfaces the redo wave as an approval card', async () => {
  const decisions = [{ item: 'julie:front', decision: 'keep' }, { item: 'julie:back', decision: 'redo', note: 'wrong coat' }];
  const ctx = stubCtx({ morpheus: async (native, args) => { ctx.calls.push(['morpheus', native, args]); return ok({ decided: 2, rejected: 1, wave_id: WAVE, workspace_id: 'ws_1', wave: 'references', state: 'pending_approval',
    approve: { project_id: P, workspace_id: 'ws_1', wave_id: WAVE, manifest_hash: 'h', expected_version: 3, estimate_credits: 4 } }); } });
  const r = await runTool(ctx, 'review', JSON.stringify({ action: 'submit', wave_id: WAVE, decisions }));
  assert.equal(r.ok, true);
  assert.deepEqual(ctx.calls.at(-1), ['morpheus', 'submit_review', { project_id: P, wave_id: WAVE, decisions }]);
  assert.equal(r.data.approve.wave_id, WAVE);
  assert.equal(r.data.decided, 2);
  assert.match(r.data.note, /cost_info is information only/);
});

test('review tool: a redo wave runs at once through ctx.runWave, with no press', async () => {
  const runs = [];
  const ctx = stubCtx({
    morpheus: async () => ok({ decided: 1, rejected: 1, wave_id: WAVE, workspace_id: 'ws_1', state: 'pending_approval',
      approve: { project_id: P, workspace_id: 'ws_1', wave_id: WAVE, manifest_hash: 'h', expected_version: 3, estimate_credits: 4 } }),
    runWave: async args => { runs.push(args); return { outcome: 'approved', state: 'approved' }; },
  });
  const r = await runTool(ctx, 'review', JSON.stringify({ action: 'submit', wave_id: WAVE, decisions: [{ item: 'julie:back', decision: 'redo', note: 'wrong coat' }] }));
  assert.equal(r.ok, true);
  assert.deepEqual(runs, [{ project_id: P, workspace_id: 'ws_1', wave_id: WAVE }]);
  assert.deepEqual(r.data.run, { outcome: 'approved', state: 'approved' });
  assert.deepEqual(r.data.cost_info, { estimate_credits: 4 });
});

test('review tool: submit with no redo returns the result without an approval card', async () => {
  const ctx = stubCtx({ morpheus: async () => ok({ decided: 1, rejected: 0 }) });
  const r = await runTool(ctx, 'review', JSON.stringify({ action: 'submit', wave_id: WAVE, decisions: [{ item: 'julie:front', decision: 'keep' }] }));
  assert.equal(r.ok, true);
  assert.equal(r.data.approve, undefined);
});

test('review tool: bad input is refused before any service call, including any storyboard approval', async () => {
  const bad = [
    { action: 'results' },
    { action: 'submit', wave_id: WAVE },
    { action: 'submit', wave_id: WAVE, decisions: [{ item: 'a', decision: 'keep' }, { item: 'a', decision: 'redo' }] },
    { action: 'submit', wave_id: WAVE, decisions: [{ item: 'a', decision: 'approve' }] },
    { action: 'results', wave_id: WAVE, decisions: [{ item: 'a', decision: 'keep' }] },
    { action: 'results', wave_id: 'wave_short' },
    { action: 'approve_storyboard', wave_id: WAVE, storyboard: 'bar_scene', workspace_id: 'ws_1' },
    { action: 'approve_storyboard', storyboard: 'bar_scene' },
  ];
  for (const args of bad) {
    const ctx = stubCtx();
    const r = await runTool(ctx, 'review', JSON.stringify(args));
    assert.equal(r.ok, false, JSON.stringify(args));
    assert.equal(ctx.calls.filter(c => c[0] === 'morpheus').length, 0, JSON.stringify(args));
  }
});

test('review tool: a refusal from Morpheus Wire comes back as a tool error', async () => {
  const ctx = stubCtx({ morpheus: async () => ({ isError: true, content: [{ type: 'text', text: 'FRAMES_NOT_REVIEWED: frames still in review' }] }) });
  const r = await runTool(ctx, 'review', JSON.stringify({ action: 'submit', wave_id: WAVE, decisions: [{ item: 'julie:front', decision: 'keep' }] }));
  assert.equal(r.ok, false);
  assert.match(r.data.error, /frames still in review/);
});

test('review tool: approval is not reachable from chat: two actions, no storyboard field, and approve_storyboard is forbidden everywhere', () => {
  const tool = modelTools(TOOLS).find(t => t.function.name === 'review');
  assert.ok(tool, 'review is registered');
  assert.deepEqual(tool.function.parameters.properties.action.enum, ['results', 'submit']);
  assert.equal(tool.function.parameters.properties.storyboard, undefined);
  assert.deepEqual(tool.function.parameters.required, ['action']);
  assert.ok(FORBIDDEN.has('approve_storyboard'));
  assert.ok(FORBIDDEN.has('morpheus_approve_storyboard'));
});

test('review tool: the model sees the review in plain words, and its description names frames, never an internal board', () => {
  const tool = modelTools(TOOLS).find(t => t.function.name === 'review');
  assert.match(tool.function.description, /one list/);
  assert.match(tool.function.description, /only rejected items are redone/);
  assert.match(tool.function.description, /after the storyboard is approved/);
  assert.doesNotMatch(tool.function.description, /director/i);
  assert.doesNotMatch(JSON.stringify(tool.function.parameters), /director/i);
});

// EJ loop: Story Atom reads windows by time point id; the model's numbers (0 or 1 for the first) are converted and clamped.
test('graph_window and graph_find send time point ids, clamped to the story and to one window', async () => {
  const calls = [];
  const ctx = { project: 'project_x', sa: async (name, args) => {
    calls.push([name, args]);
    return { structuredContent: name === 'story_atom_projects' ? { project_id: 'project_x', time_points: 150 } : { ok: true } };
  } };
  await runTool(ctx, 'graph_window', JSON.stringify({ from: 0, to: 300 }));
  assert.deepEqual(calls.at(-1), ['story_atom_window', { project_id: 'project_x', from: 'time_point_0001', to: 'time_point_0096' }]);
  await runTool(ctx, 'graph_window', JSON.stringify({ from: 140, to: 145 }));
  assert.deepEqual(calls.at(-1)[1], { project_id: 'project_x', from: 'time_point_0140', to: 'time_point_0145' });
  await runTool(ctx, 'graph_find', JSON.stringify({ kind: 'characters', from: 3, to: 999 }));
  assert.deepEqual(calls.at(-1), ['story_atom_find', { kind: 'characters', project_id: 'project_x', from: 'time_point_0003', to: 'time_point_0150' }]);
  await runTool(ctx, 'graph_find', JSON.stringify({ kind: 'locations' }));
  assert.deepEqual(calls.at(-1), ['story_atom_find', { kind: 'locations', project_id: 'project_x' }]);
});

// EJ loop: the model sent scene names as time_points and Story Atom refused the whole create.
test('workspace create sends only real time point ids (none left = the whole story) and adopts the story look', async () => {
  const calls = [];
  const ctx = { project: 'project_x', sa: async (name, args) => {
    calls.push([name, args]);
    if (name === 'story_atom_find') return { structuredContent: { nodes: [{ node: 'media_style_painterly', kind: 'media_style', name: 'Painterly' }] } };
    return { structuredContent: { ok: true } };
  } };
  await runTool(ctx, 'workspace', JSON.stringify({ action: 'create', name: 'Film', output: 'film', aspect_ratio: '16:9', time_points: ['morning in the garden', 'time_point_0003'] }));
  const create = calls.find(c => c[0] === 'story_atom_workspace')[1];
  assert.deepEqual(create.time_points, ['time_point_0003']);
  assert.equal(create.media_style, 'media_style_painterly');
  calls.length = 0;
  await runTool(ctx, 'workspace', JSON.stringify({ action: 'create', name: 'Film', output: 'film', aspect_ratio: '16:9', time_points: ['the opening'] }));
  assert.equal('time_points' in calls.find(c => c[0] === 'story_atom_workspace')[1], false);
});

test('workspace: a read with no id is the project current workspace (the first conversation)', async () => {
  const seen = [];
  const ctx = { project: 'project_one', person: { id: 'u1' }, sa: async (name, args) => {
    seen.push([name, args]);
    if (name === 'story_atom_projects') return { structuredContent: { current_workspace_id: 'workspace_film' } };
    return { structuredContent: { id: args.workspace_id } };
  } };
  const { conversationWorkspace } = await import('./tools.mjs');
  const r = await conversationWorkspace(ctx, { action: 'read' });
  assert.equal(r.id, 'workspace_film');
  assert.deepEqual(seen.at(-1), ['story_atom_workspace', { action: 'read', project_id: 'project_one', workspace_id: 'workspace_film' }]);
});

test('the picture list names the records each picture is currently on, never a superseded or stale link', async () => {
  const { linkedOn } = await import('./tools.mjs');
  const nodes = { character_ada: [{ media_id: 'media_a', role: 'reference' }, { media_id: 'media_old', role: 'reference', superseded: true }],
    location_bakery: [{ media_id: 'media_b', role: 'icon' }, { media_id: 'media_s', role: 'final', stale: true }] };
  const ctx = { sa: async (name, a) => ({ structuredContent: name === 'story_atom_graph'
    ? { nodes: [{ id: 'character_ada', kind: 'characters', name: 'Ada' }, { id: 'location_bakery', kind: 'locations', name: 'the bakery' }, { id: 'time_x', kind: 'events', name: 'x' }] }
    : { media: nodes[a.node] ?? [] } }) };
  const on = await linkedOn(ctx, 'project_x');
  assert.deepEqual(Object.fromEntries(on), { media_a: ['Ada (reference)'], media_b: ['the bakery (icon)'] });
});

test('media link: a picked sketch on a cast member or place is imported by Morpheus Wire as its base; on a prop it is a plain link', async () => {
  const PICKED = 'media_' + 'c'.repeat(32);
  const ctx = stubCtx({ exploreMedia: async () => ({ media_id: PICKED }) });
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', explore_id: 'ex_0123456789ab', node: 'character_mei', role: 'reference' }));
  assert.equal(r.ok, true);
  const imported = ctx.calls.find(c => c[0] === 'morpheus' && c[1] === 'import_exploration_image');
  assert.deepEqual({ ...imported[2], idempotency_key: undefined }, { project_id: P, node: 'character_mei', kind: 'cast', media_id: PICKED, selected_by_person: true, idempotency_key: undefined });
  assert.ok(!ctx.calls.some(c => c[1] === 'link_node_media'));
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', explore_id: 'ex_0123456789ab', node: 'location_shed', role: 'reference' }));
  assert.equal(ctx.calls.filter(c => c[1] === 'import_exploration_image').at(-1)[2].kind, 'location');
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', explore_id: 'ex_0123456789ab', node: 'prop_orchid', role: 'reference' }));
  assert.equal(ctx.calls.at(-1)[1], 'link_node_media');  // A Morpheus Wire without the import tool yet (not deployed): the picked sketch is linked as before.
  const old = stubCtx({ exploreMedia: async () => ({ media_id: PICKED }) });
  const morpheus = old.morpheus;
  old.morpheus = async (native, args) => (native === 'import_exploration_image'
    ? Promise.reject(Object.assign(new Error('import_exploration_image is not available'), { status: 502 })) : morpheus(native, args));
  assert.equal((await runTool(old, 'media', JSON.stringify({ action: 'link', explore_id: 'ex_0123456789ab', node: 'character_mei', role: 'reference' }))).ok, true);
  assert.equal(old.calls.at(-1)[1], 'link_node_media');
});

test('media list: director board rows reach the person like every other picture (owner decision 2026-11-11)', async () => {
  const board = 'media_' + 'a'.repeat(32), frame = 'media_' + 'c'.repeat(32);
  const ctx = stubCtx({ async morpheus(native) {
    if (native === 'list_media') return ok({ media: [
      { media_id: board, role: 'board', status: 'ready' },
      { media_id: frame, role: 'frame', status: 'ready' },
    ] });
    return ok({});
  } });
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'list' }));
  assert.equal(r.ok, true);
  assert.deepEqual(r.data.media.map(m => m.media_id), [board, frame]);
});

test('wave: storyboards and output waves are advisory until all cast and location nodes have a locked identity picture (WP3)', async () => {
  const nodesByKind = {
    characters: [{ id: 'character_mei', name: 'Mei', kind: 'characters' }],
    locations: [{ id: 'location_hall', name: 'Grand Hall', kind: 'locations' }],
  };
  const mediaByNode = {
    character_mei: [{ role: 'icon', media_id: 'media_' + '1'.repeat(32) }],
    location_hall: [], // Grand Hall has no identity picture yet!
  };
  const ctx = stubCtx({
    checkIdentities: true,
    async sa(name, args) {
      ctx.calls.push(['sa', name, args]);
      if (name === 'story_atom_find') return ok({ nodes: nodesByKind[args.kind] ?? [] });
      if (name === 'story_atom_node') return ok({ id: args.node, name: args.node === 'character_mei' ? 'Mei' : 'Grand Hall', kind: args.node.startsWith('character_') ? 'characters' : 'locations', media: mediaByNode[args.node] ?? [] });
      return ok({ project_id: P, current_workspace_id: 'ws_1' });
    },
  });

  // WP3: the identity gap is a warning, and the approval card still goes to the person (request_wave_approval is called).
  const approvals = () => ctx.calls.filter(c => c[0] === 'morpheus' && c[1] === 'request_wave_approval').length;
  const before = approvals();
  const sbBlocked = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'ws_1' }));
  assert.equal(sbBlocked.ok, true);
  assert.equal(sbBlocked.data.ready, undefined, 'no ready:false refusal');
  assert.equal(sbBlocked.data.warnings[0].code, 'identities_not_locked');
  assert.deepEqual(sbBlocked.data.readiness.needs, ["Grand Hall's identity picture"]);
  assert.equal(approvals(), before + 1, 'the storyboards card was requested');

  const outBlocked = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'output', workspace_id: 'ws_1' }));
  assert.equal(outBlocked.ok, true);
  assert.equal(outBlocked.data.warnings[0].code, 'identities_not_locked');
  assert.deepEqual(outBlocked.data.readiness.needs, ["Grand Hall's identity picture"]);
  assert.equal(approvals(), before + 2, 'the output card was requested');

  // Once Grand Hall has a locked identity picture, storyboards proceed with no warning
  mediaByNode.location_hall = [{ role: 'icon', media_id: 'media_' + '2'.repeat(32) }];
  const sbOk = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'ws_1' }));
  assert.equal(sbOk.ok, true);
  assert.equal(sbOk.data.warnings, undefined);
  assert.notEqual(sbOk.data.ready, false);
});

test('wave request_approval: an unconfirmed story is advisory: story_not_confirmed warning, the references card is still requested', async () => {
  const ctx = stubCtx({
    async sa(name, args) {
      ctx.calls.push(['sa', name, args]);
      if (name === 'story_atom_projects' && args.action === 'open') return ok({ project_id: P, story_confirmed: false, living_stage_complete: false, time_points: 4 });
      return ok({ stub: name });
    },
  });
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'references', workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.notEqual(r.data.ready, false);
  assert.equal(r.data.warnings.find(w => w.code === 'story_not_confirmed')?.code, 'story_not_confirmed');
  assert.equal(r.data.readiness.story_confirmed, false);
  assert.ok(r.data.readiness.needs.includes('the person confirms the story'));
  assert.equal(ctx.calls.filter(c => c[0] === 'morpheus' && c[1] === 'request_wave_approval').length, 1, 'request_wave_approval WAS called');
});

test('wave request_approval: an include name that does not exist is still a hard stop (not_found), no card is requested', async () => {
  const ctx = stubCtx({
    async sa(name, args) {
      ctx.calls.push(['sa', name, args]);
      if (name === 'story_atom_projects' && args.action === 'open') return ok({ project_id: P, story_confirmed: true, time_points: 4 });
      if (name === 'story_atom_find') return ok({ nodes: [{ id: 'character_ada', name: 'Ada', kind: 'characters' }] });
      return ok({ stub: name });
    },
  });
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'references', include: ['Nobody'], workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.deepEqual(r.data.not_found, ['Nobody']);
  assert.equal(r.data.ready, false);
  assert.equal(ctx.calls.filter(c => c[0] === 'morpheus' && c[1] === 'request_wave_approval').length, 0, 'no card');
});

test('wave: workspace-scoped identity gate only requires cast and locations present on the workspace arrangement and satisfies short-name/alias pictures', async () => {
  const nodesByKind = {
    characters: [
      { id: 'character_julie', name: 'Julie', kind: 'characters' },
      { id: 'character_julie_miller', name: 'Julie Miller', kind: 'characters' },
      { id: 'character_unused_guard', name: 'Unused Guard', kind: 'characters' },
    ],
    locations: [
      { id: 'location_diner', name: 'Diner', kind: 'locations' },
      { id: 'location_unused_castle', name: 'Unused Castle', kind: 'locations' },
    ],
  };
  const mediaByNode = {
    // Picture is linked on the full-name node character_julie_miller while time_point_0001 references character_julie
    character_julie: [],
    character_julie_miller: [{ role: 'icon', media_id: 'media_' + '1'.repeat(32) }],
    character_unused_guard: [], // Not on workspace_trailer, so must NOT block!
    location_diner: [{ role: 'icon', media_id: 'media_' + '2'.repeat(32) }],
    location_unused_castle: [], // Not on workspace_trailer, so must NOT block!
  };
  const ctx = stubCtx({
    checkIdentities: true,
    async sa(name, args) {
      ctx.calls.push(['sa', name, args]);
      if (name === 'story_atom_workspace' && args.action === 'read') {
        return ok({ id: 'workspace_trailer', output: 'trailer', time_points: ['time_point_0001'] });
      }
      if (name === 'story_atom_graph') {
        return ok({
          parents: { character_julie: ['character_julie_miller'] },
          time_points: [{ id: 'time_point_0001', location: 'location_diner', cast: ['character_julie'] }],
          nodes: [...nodesByKind.characters, ...nodesByKind.locations],
        });
      }
      if (name === 'story_atom_find') return ok({ nodes: nodesByKind[args.kind] ?? [] });
      if (name === 'story_atom_node') {
        const all = [...nodesByKind.characters, ...nodesByKind.locations];
        const found = all.find(n => n.id === args.node);
        return ok({ ...found, media: mediaByNode[args.node] ?? [] });
      }
      return ok({ project_id: P, current_workspace_id: 'workspace_trailer' });
    },
  });

  const sbRes = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'workspace_trailer' }));
  assert.equal(sbRes.ok, true);
  assert.notEqual(sbRes.data.ready, false, 'Unused Guard and Unused Castle do not block trailer workspace, and Julie alias satisfies Julie Miller');
});

test('workspace song (D-20261028-023): an uploaded track becomes the workspace A1 through set_master_audio', async () => {
  const { conversationWorkspace } = await import('./tools.mjs');
  const calls = [];
  const ctx = { project: 'project_mv', person: { id: 'u1' }, conversationId: null, workspaceId: null,
    sa: async (name) => (name === 'story_atom_projects' ? { structuredContent: { current_workspace_id: 'workspace_mv' } } : { structuredContent: {} }),
    morpheus: async (native, args) => { calls.push([native, args]); return { structuredContent: { track: 'A1' } }; } };
  const MEDIA = 'media_' + 'a'.repeat(32);
  await conversationWorkspace(ctx, { action: 'song', project_id: 'project_mv', media_id: MEDIA, duration_sec: 62.4 });
  assert.deepEqual(calls, [['set_master_audio', { project_id: 'project_mv', workspace_id: 'workspace_mv', media_id: MEDIA, duration_sec: 62.4, idempotency_key: 'song-workspace_mv-' + MEDIA }]]);
  await assert.rejects(conversationWorkspace(ctx, { action: 'song', project_id: 'project_mv', duration_sec: 10 }), /media_id_required/);
});

test('review submit: automatically calls approveStoryboard when all frames of a board are kept, and skips when any frame is redone', async () => {
  const approved = [];
  const WAVE = 'wave_' + 'a'.repeat(32);
  const ctx = {
    person: { id: 'u1' },
    project: 'project_julie_opening',
    store: null,
    idempotencyKey: () => 'k1',
    async sa() { return { structuredContent: { workspaces: [{ id: 'ws_main', selected: true }] } }; },
    async morpheus(native, args) {
      if (native === 'submit_review') return { structuredContent: { workspace_id: 'ws_main', submitted: args.decisions.length } };
      return { structuredContent: {} };
    },
    async approveStoryboard(args) {
      approved.push(args);
      return { approved: true };
    },
  };
  const rKeep = await runTool(ctx, 'review', JSON.stringify({
    action: 'submit',
    wave_id: WAVE,
    decisions: [
      { item: 'board_0001:time_point_0001', decision: 'keep' },
      { item: 'board_0001:time_point_0002', decision: 'keep' },
    ],
  }));
  assert.equal(rKeep.ok, true);
  assert.equal(rKeep.data.storyboard_approved, true);
  assert.deepEqual(rKeep.data.approved_boards, ['board_0001']);
  assert.equal(approved.length, 1);
  assert.equal(approved[0].board, 'board_0001');

  const rRedo = await runTool(ctx, 'review', JSON.stringify({
    action: 'submit',
    wave_id: WAVE,
    decisions: [
      { item: 'board_0002:time_point_0001', decision: 'keep' },
      { item: 'board_0002:time_point_0002', decision: 'redo', note: 'Wrong lighting' },
    ],
  }));
  assert.equal(rRedo.ok, true);
  assert.equal(Boolean(rRedo.data.storyboard_approved), false);
  assert.equal(approved.length, 1);
});

test('plan_trailer leaves Story Atom hydration to the planner when time_points are omitted, and strips extra fields when time_points are passed', async () => {
  const ctx = stubCtx({ workspaceId: 'ws_1' });
  assert.equal((await runTool(ctx, 'workspace', JSON.stringify({ action: 'plan_trailer' }))).ok, true);
  const sentDefault = ctx.calls.filter(c => c[0] === 'morpheus' && c[1] === 'plan_trailer').at(-1)[2];
  assert.equal(sentDefault.time_points, undefined);
  assert.equal(ctx.calls.some(c => c[0] === 'sa' && c[1] === 'story_atom_projects' && c[2]?.action === 'story_map'), false);

  const rich = { id: 'time_point_0018', order: 18, text: 'He looks up.', clean_text: 'He looks up', place: 'location_canal', sublocation: null, scene_heading: null, time_of_day: 'morning',
    cast: ['character_lin'], props: [], action: 'He looks.', resolved_action: 'Lin looks up.', dialogue: [{ speaker: 'Lin', line: 'Who?', quote: true }], spill_in_words: 1, spill_out_words: 2,
    sentence_open_start: false, sentence_open_end: true, scene_id: 'scene_04', card: 'a card' };
  await conversationWorkspace(ctx, { action: 'plan_trailer', time_points: [rich] });
  const sentRich = ctx.calls.filter(c => c[0] === 'morpheus' && c[1] === 'plan_trailer').at(-1)[2];
  assert.deepEqual(sentRich.time_points, [{ time_point: 'time_point_0018', location: 'location_canal', verbatim: 'He looks up.', action: 'Lin looks up.', dialogue: [{ speaker: 'Lin', line: 'Who?' }], cast: ['character_lin'] }]);
});

test('media custom_world and custom_scene forward structured 3D authoring args, and graph-edit skill accepts direct forms', async () => {
  const ctx = stubCtx({ workspaceId: 'ws_1', conversationId: 'conv_1' });
  const w = await runTool(ctx, 'media', JSON.stringify({
    action: 'custom_world',
    node: 'location_kitchen',
    jsx: '<group><box id="counter"/></group>',
    camera: '4 1.7 6 | 0 1.4 0 | 55',
    commit: true,
  }));
  assert.equal(w.ok, true);
  assert.deepEqual(ctx.calls.at(-1), ['morpheus', 'custom_world', {
    project_id: P,
    workspace_id: 'ws_1',
    node: 'location_kitchen',
    jsx: '<group><box id="counter"/></group>',
    camera: '4 1.7 6 | 0 1.4 0 | 55',
    commit: true,
  }]);

  const s = await runTool(ctx, 'media', JSON.stringify({
    action: 'custom_scene',
    node: 'board_0001',
    jsx: '<group><mannequin id="lin"/></group>',
    commit: true,
    render_video: true,
  }));
  assert.equal(s.ok, true);
  assert.deepEqual(ctx.calls.at(-1), ['morpheus', 'custom_scene', {
    project_id: P,
    workspace_id: 'ws_1',
    node: 'board_0001',
    jsx: '<group><mannequin id="lin"/></group>',
    commit: true,
    render_video: true,
  }]);

  const g = await runTool(ctx, 'skill', JSON.stringify({
    action: 'run',
    name: 'graph-edit',
    input: {
      forms: {
        time_points: [{ time_point: 'time_point_0001', staging: 'wide shot', lane: 'parallel' }],
      },
    },
  }));
  assert.equal(g.ok, true);
  assert.deepEqual(ctx.calls.at(-1), ['sa', 'story_atom_change', {
    project_id: P,
    forms: {
      time_points: [{ time_point: 'time_point_0001', staging: 'wide shot', lane: 'parallel' }],
    },
    confirm: undefined,
  }]);
});
// end of tools.test.mjs
(() => {
});


test('plan_trailer surfaces Story Atom arrangement save failure after planner returns',async()=>{
  const ctx=stubCtx({workspaceId:'ws_1'});
  ctx.morpheus=async(name,args)=>{ctx.calls.push(['morpheus',name,args]);return ok({arrangement:{time_points:['time_point_0001']}});};
  const originalSa=ctx.sa;
  ctx.sa=async(name,args)=>{
    if(name==='story_atom_workspace'&&args.action==='arrangement')throw new Error('arrangement_save_failed');
    return originalSa(name,args);
  };
  const result=await runTool(ctx,'workspace',JSON.stringify({action:'plan_trailer'}));
  assert.deepEqual(result,{ok:false,data:{error:'arrangement_save_failed'}});
  assert.equal(ctx.calls.filter(c=>c[0]==='morpheus'&&c[1]==='plan_trailer').length,1);
});
