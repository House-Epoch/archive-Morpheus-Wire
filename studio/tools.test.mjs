import test from 'node:test';
import assert from 'node:assert/strict';
import { pipelineStep, FORBIDDEN, SKILLS, TOOLS, listMerged, mergeProjects, modelTools, readSkillFile, runTool, validateArgs } from './tools.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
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
    assert.ok(t.description.length < 260, t.name);
    assert.equal(typeof t.handler, 'function');
  }
  const json = JSON.stringify(modelTools());
  assert.ok(json.length < 9000, 'model tools are ' + json.length + ' chars');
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
  assert.ok(ran > 20);
  for (const [kind, name] of ctx.calls) {
    if (kind === 'sa') assert.ok(!FORBIDDEN.has(name), name);
    if (kind === 'morpheus') assert.ok(!FORBIDDEN.has(name) && !FORBIDDEN.has('morpheus_' + name), name);
  }
  assert.ok(ctx.calls.some(c => c[0] === 'morpheus'));
});

test('build_graph: approved or extra args rejected; always startPregraph, never sa or morpheus', async () => {
  const ctx = stubCtx();
  for (const bad of [{ approved: true, project_id: P }, { project_id: P, extra: 1 }, { name: 'n', text: 't', approved: false }]) {
    const r = await runTool(ctx, 'build_graph', JSON.stringify(bad));
    assert.equal(r.ok, false);
    assert.equal(r.data.error, 'invalid_arguments');
  }
  assert.equal(ctx.calls.length, 0);
  const a = await runTool(ctx, 'build_graph', JSON.stringify({ name: 'Night', text: 'INT. FERRY' }));
  assert.equal(a.ok, true);
  assert.equal(a.data.status, 'awaiting_approval');
  assert.equal(a.data.run_id, 'pg_1');
  const b = await runTool(ctx, 'build_graph', '{}');
  assert.equal(b.ok, true);
  assert.deepEqual(ctx.calls.map(c => c[0]), ['startPregraph', 'startPregraph']);
  assert.deepEqual(ctx.calls[1][1], { project_id: P });
  const s = await runTool(ctx, 'build_graph_status', '{"run_id":"pg_1"}');
  assert.equal(s.data.latest.length, 3);
});

test('wave: no approve action; request_approval injects the idempotency key', async () => {
  const wave = TOOLS.find(t => t.name === 'wave');
  assert.deepEqual(wave.params.properties.action.enum, ['estimate', 'request_approval', 'read']);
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

test('wave: request_approval returns a compact card binding for the chat card, never a ticket', async () => {
  const approve = { project_id: P, workspace_id: 'ws_1', wave_id: 'wave_' + 'a'.repeat(32), manifest_hash: 'f'.repeat(64), expected_version: 2, estimate_credits: 6 };
  const ctx = stubCtx({ async morpheus(native, args) { ctx.calls.push(['morpheus', native, args]);
    return ok({ ...approve, version: 2, state: 'pending_approval', title: 'Storyboards', items: Array.from({ length: 300 }, (_, i) => ({ label: 'frame ' + i, credits: 0.02 })), approve }); } });
  const r = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.deepEqual(r.data.approve, approve);
  assert.equal(r.data.items, 300);
  assert.match(r.data.note, /card/);
  assert.ok(JSON.stringify(r.data).length < 4000, 'small enough to be stored with the message');
  assert.ok(!/ticket/i.test(JSON.stringify(r.data)));
  const read = await runTool(ctx, 'wave', JSON.stringify({ action: 'read', wave_id: approve.wave_id, workspace_id: 'ws_1' }));
  assert.deepEqual(read.data.approve, approve);
});

test('generate_image only creates a pending request: no hold, no submit, no approval reachable', async () => {
  const requests = [];
  const ctx = stubCtx({ async requestImage(args) { requests.push(args); return { image_id: 'img_' + '0'.repeat(32), status: 'awaiting_approval', estimate_credits: 0.5, resolution: '1k', quality: 'medium' }; } });
  const r = await runTool(ctx, 'generate_image', JSON.stringify({ prompt: 'a lighthouse at dusk', resolution: '1k', quality: 'medium' }));
  assert.equal(r.ok, true);
  assert.equal(r.data.status, 'awaiting_approval');
  assert.match(r.data.note, /Approve/);
  assert.deepEqual(requests, [{ prompt: 'a lighthouse at dusk', resolution: '1k', quality: 'medium', project_id: P }]);
  assert.equal(ctx.calls.length, 0, 'no service call at request time');
  for (const bad of [{ prompt: 'x', resolution: '4k' }, { prompt: 'x', quality: 'max' }, { prompt: '' }, { prompt: 'x', approve: true }, { prompt: 'x', reference_media_ids: ['nope'] }]) {
    assert.equal((await runTool(ctx, 'generate_image', JSON.stringify(bad))).ok, false, JSON.stringify(bad));
  }
  assert.equal(requests.length, 1);
  for (const t of TOOLS) assert.ok(!/approve|press/i.test(t.name), t.name);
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
  assert.deepEqual(mergeProjects([{ project_id: P, name: 'N' }], {})[0], { project_id: P, name: 'N', source_name: 'N', cover_media_id: null, archived: false, added_rank: 0, created_at: null, opened_at: null });
  const two = mergeProjects([{ project_id: 'project_x', name: 'X' }, { project_id: P, name: 'N' }], { [P]: { created_at: '2026-01-01T00:00:00.000Z', opened_at: '2026-02-01T00:00:00.000Z' } });
  assert.deepEqual(two.map(p => p.added_rank), [0, 1]);
  assert.equal(two[1].created_at, '2026-01-01T00:00:00.000Z');
  assert.equal(two[1].opened_at, '2026-02-01T00:00:00.000Z');
  assert.equal(two[0].opened_at, null);
});

test('skills: registry and slices', () => {
  assert.ok(SKILLS['story-atom'] && SKILLS['story-atom-loop'] && SKILLS['story-atom-add-source'] && SKILLS['morpheus-agents']);
  assert.ok(Object.keys(SKILLS).every(n => !n.includes('_')));
  assert.ok(!Object.values(SKILLS).some(f => f.replaceAll('\\', '/').includes('/prompts/')));
  const a = readSkillFile('story-atom', 0, 100);
  assert.equal(a.content.length, 100);
  assert.ok(a.next_offset === 100 && a.total_characters > 100);
  assert.throws(() => readSkillFile('nope'), /skill_unavailable/);
});

test('attached script: add_source and build_graph pass the stored text byte-for-byte; none attached fails', async () => {
  const script = '  JULIE\n\t(quietly)\nIt’s fine.  Really.\r\n\nINT. KITCHEN - NIGHT\n';
  const ctx = stubCtx();
  assert.equal((await runTool(ctx, 'add_source', JSON.stringify({ attached: true }))).ok, false); // nothing attached yet
  await ctx.store.putSource('u1', P, { name: 'julie.txt', text: script });
  assert.equal((await runTool(ctx, 'add_source', JSON.stringify({ attached: true }))).ok, true);
  assert.equal(ctx.calls.find(c => c[1] === 'story_atom_add_source')[2].text, script);
  // On the open project, build_graph puts the script into that project (only while it has no time points) and builds there.
  ctx.calls.length = 0;
  assert.equal((await runTool(ctx, 'build_graph', JSON.stringify({ attached: true }))).ok, true);
  assert.equal(ctx.calls.find(c => c[1] === 'story_atom_add_source')[2].text, script);
  assert.deepEqual(ctx.calls.find(c => c[0] === 'startPregraph')[1], { project_id: P });
  // With a name it is a new project from the exact text.
  assert.equal((await runTool(ctx, 'build_graph', JSON.stringify({ attached: true, name: 'Julie copy' }))).ok, true);
  assert.deepEqual(ctx.calls.filter(c => c[0] === 'startPregraph')[1][1], { name: 'Julie copy', text: script });
  const other = stubCtx({ person: { id: 'u2', email: 'y@example.invalid' }, store: ctx.store });
  assert.equal((await runTool(other, 'build_graph', JSON.stringify({ attached: true }))).ok, false); // another person's attachment is not visible
});

test('graph_note: status, resume, note and attached source go to the one loop; nothing without a project', async () => {
  const seen = [];
  const graphNote = {
    status: async p => { seen.push(['status', p]); return { started: true, running: true, current_level: 2, completed: [{ level: 1 }], queue: [{ level: 3 }, { level: 4 }], failed: [], inbox: [] }; },
    resume: async p => { seen.push(['resume', p]); return { started: true, running: true, queue: [], completed: [], failed: [], inbox: [] }; },
    inbox: async (p, item) => { seen.push(['inbox', p, item]); return { id: 'inbox_1', status: { started: true, running: true, current_level: 2, queue: [], completed: [], failed: [], inbox: [{ id: 'inbox_1', kind: item.kind, status: 'pending', text: 'x' }] } }; },
  };
  const ctx = stubCtx({ graphNote });
  const st = await runTool(ctx, 'graph_note', JSON.stringify({ action: 'status' }));
  assert.deepEqual(st.data, { started: true, running: true, current_level: 2, completed_levels: [1], queued_levels: [3, 4], failed_levels: [], inbox: [] });
  assert.equal((await runTool(ctx, 'graph_note', JSON.stringify({ action: 'resume' }))).ok, true);
  const n = await runTool(ctx, 'graph_note', JSON.stringify({ action: 'note', text: 'June Bell is Julie in disguise.' }));
  assert.equal(n.ok, true);
  assert.equal(n.data.inbox_id, 'inbox_1');
  assert.deepEqual(seen.at(-1), ['inbox', P, { kind: 'note', text: 'June Bell is Julie in disguise.' }]);
  assert.equal((await runTool(ctx, 'graph_note', JSON.stringify({ action: 'note' }))).ok, false); // no text
  assert.equal((await runTool(ctx, 'graph_note', JSON.stringify({ action: 'add_source', attached: true }))).ok, false); // nothing attached
  await ctx.store.putSource('u1', P, { name: 'more.txt', text: 'EXT. ROOF - NIGHT' });
  assert.equal((await runTool(ctx, 'graph_note', JSON.stringify({ action: 'add_source', attached: true }))).ok, true);
  assert.deepEqual(seen.at(-1), ['inbox', P, { kind: 'source', text: 'EXT. ROOF - NIGHT', name: 'more.txt' }]);
  const none = stubCtx({ graphNote, project: null });
  assert.equal((await runTool(none, 'graph_note', JSON.stringify({ action: 'status' }))).ok, false);
});

test('build_graph_status names the skill step: Time Graph, Binding, Graph Note', async () => {
  assert.equal(pipelineStep({ status: 'awaiting_approval' }), 'waiting_for_approve');
  assert.equal(pipelineStep({ status: 'running' }, [{ type: 'progress' }]), 'time_graph');
  assert.equal(pipelineStep({ status: 'running' }, [{ type: 'stage2_mode' }]), 'binding');
  assert.equal(pipelineStep({ status: 'done', mvg: true }, []), 'graph_note');
});
