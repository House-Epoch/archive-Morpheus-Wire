import { createHash } from 'node:crypto';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS } from './pre-graph.mjs';
import { activeBuildOf } from '../build-facts.mjs';
import { approveRun } from '../pregraph-resume.mjs';

const tool = name => TOOLS.find(t => t.name === name);

/** A full treatment: 200 words, over the 150-word gate. */
const TREATMENT = 'Julie waits in the kitchen while the rain keeps falling. '.repeat(20).trim();
/** A two-sentence idea: far under the gate. */
const IDEA = 'A woman waits for someone who never comes. It rains all night.';

/** A fake chat ctx: records the calls the tools make and returns canned Story Atom-side answers. */
function fakeCtx({ project = null, source = null, views = {}, overviews = {}, resume, message, startStatus, resumeStatus, staged = false } = {}) {
  const calls = { start: [], view: [], sa: [], resume: [], resumeRun: [], promote: [] };
  return {
    calls,
    person: { id: 'person_1', email: 'nik@example.test' },
    project,
    message,
    store: { async getSource(personId, projectId) { return source && projectId === project ? source : null; } },
    async sa(name, args) {
      calls.sa.push({ name, args });
      if (name === 'story_atom_projects') return { structuredContent: overviews[args.project_id] ?? {} };
      return { structuredContent: { ok: true } };
    },
    async startPregraph(args) {
      calls.start.push(args);
      return { run_id: 'run_abc', project_id: args.project_id ?? 'project_new', ...(startStatus ? { status: startStatus } : {}),
        ...(staged ? { staging_project_id: 'project_staging' } : {}) };
    },
    async promotePregraph(run_id, nodes) {
      calls.promote.push([run_id, nodes]);
      return { id: run_id, project: project ?? 'project_new', staging_project: 'project_staging', status: nodes ? 'awaiting_review' : 'done',
        result: {}, promotion: { partial: Boolean(nodes), promoted_nodes: nodes ?? ['character_child'], copied: { nodes: 1 } } };
    },
    async pregraphView(id) {
      calls.view.push(id);
      return views[id] ?? { run_id: id, status: 'running' };
    },
    // Resume by project id answers like server.mjs resumeRun (approved: false): { run } held for the press, { blocked } when a build is in hand.
    async resumeProject(project) {
      calls.resume.push(project);
      return resume ?? { run: { id: 'pg_resumed', project, status: 'awaiting_approval' } };
    },
    // Resume by run id answers like server.mjs resumePregraph (approved: false): the held run itself.
    async resumePregraph(id) {
      calls.resumeRun.push(id);
      return { id, project: 'project_x', status: resumeStatus ?? 'awaiting_approval' };
    },
  };
}

test('new project from pasted text starts unapproved and asks for Approve', async () => {
  const ctx = fakeCtx();
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.deepEqual(ctx.calls.start, [{ name: 'Julie', text: TREATMENT }]);
  assert.deepEqual(ctx.calls.sa, []);
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.run_id, 'run_abc');
  assert.equal(out.tell, 'Your story is ready to build. It starts as soon as the person says yes (the card\'s Approve button does the same).');
});

test('a staged build reports its staging project, so the agent can review and correct that graph', async () => {
  const ctx = fakeCtx({ startStatus: 'running', staged: true });
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.equal(out.staging_project_id, 'project_staging');
  assert.equal(out.project_id, 'project_new', 'the canonical project stays the address of the run');
});

test('promote: build_graph with run_id and promote promotes the reviewed staging graph, whole or by nodes', async () => {
  const whole = fakeCtx({ project: 'project_open' });
  const done = await tool('build_graph').handler(whole, { run_id: 'pg_11111111-1111-4111-8111-111111111111', promote: true });
  assert.deepEqual(whole.calls.promote, [['pg_11111111-1111-4111-8111-111111111111', null]]);
  assert.deepEqual(whole.calls.start, [], 'promoting starts no build');
  assert.equal(done.status, 'done');
  assert.equal(done.partial, false);
  assert.match(done.tell, /in place/);

  const partial = fakeCtx({ project: 'project_open' });
  const part = await tool('build_graph').handler(partial, { run_id: 'pg_11111111-1111-4111-8111-111111111111', promote_nodes: ['character_child'] });
  assert.deepEqual(partial.calls.promote, [['pg_11111111-1111-4111-8111-111111111111', ['character_child']]]);
  assert.equal(part.partial, true);
  assert.deepEqual(part.promoted_nodes, ['character_child']);
  assert.match(part.tell, /now in your story/);
  await assert.rejects(tool('build_graph').handler(fakeCtx(), { promote: true }), /promote_run_id_required/);
});

test('a conversationally launched build (start returns running) is told as building, never as a card press', async () => {
  const ctx = fakeCtx({ startStatus: 'running' });
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.equal(out.status, 'running');
  assert.match(out.tell, /being built/);
  assert.doesNotMatch(out.tell, /Press Approve|card/);
});

test('a conversationally launched resume (resume returns running) is told as building, never as Continue building', async () => {
  const ctx = fakeCtx({ resumeStatus: 'running' });
  const out = await tool('build_graph').handler(ctx, { run_id: 'pg_11111111-1111-4111-8111-111111111111' });
  assert.equal(out.status, 'running');
  assert.equal(out.resume, true);
  assert.match(out.tell, /being built/);
  assert.doesNotMatch(out.tell, /Continue building|card/);
});

test('build_graph retries exactly one reported model task for its project and waits for the person\'s yes', async () => {
  const key = 'a'.repeat(64);
  const ctx = fakeCtx({ project: 'project_open' });
  const out = await tool('build_graph').handler(ctx, { project_id: 'project_open', retry_task_key: key });
  assert.deepEqual(ctx.calls.start, [{ project_id: 'project_open', retry_task_key: key }]);
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.retry_task_key, key);
  assert.match(out.tell, /says yes/);
  assert.doesNotMatch(out.tell, /Press Approve/);
});

test('build_graph_status exposes only failed task ids and counts for the retry flow', async () => {
  const key = 'b'.repeat(64);
  const ctx = fakeCtx({ views: { run_1: { run_id: 'run_1', project_id: 'project_open', status: 'blocked',
    result: { provider_task_failures: [
      { task_key: key, state: 'failed', attempts: 2, total_attempts: 2, error: 'private detail' },
      { task_key: 'bad', state: 'failed', attempts: 1 },
      { task_key: 'c'.repeat(64), state: 'succeeded', attempts: 1 },
    ] } } } });
  const out = await tool('build_graph_status').handler(ctx, { run_id: 'run_1' });
  assert.deepEqual(out.failed_tasks, [{ task_key: key, state: 'failed', attempts: 2, total_attempts: 2 }]);
  assert.equal(JSON.stringify(out).includes('private detail'), false);
});

test('open empty project + pasted script: the script goes into that project and it builds there, no new project', async () => {
  const ctx = fakeCtx({ project: 'project_open', overviews: { project_open: { project_id: 'project_open', time_points: 0 } } });
  const out = await tool('build_graph').handler(ctx, { name: 'Mara and Tom', text: TREATMENT });
  assert.deepEqual(ctx.calls.sa, [
    { name: 'story_atom_projects', args: { action: 'open', project_id: 'project_open' } },
  ]);
  assert.deepEqual(ctx.calls.start, [{ project_id: 'project_open', text: TREATMENT, name: 'Mara and Tom' }]);
  assert.deepEqual(out, {
    run_id: 'run_abc',
    project_id: 'project_open',
    status: 'awaiting_approval',
    tell: 'Your story is ready to build. It starts as soon as the person says yes (the card\'s Approve button does the same).',
  });
});

test('open empty project + attached script: the attached text is the project\'s source and it builds there', async () => {
  const source = { name: 'julie.txt', text: 'Exact attached text.' };
  const ctx = fakeCtx({ project: 'project_open', source, overviews: { project_open: { time_points: 0 } } });
  const out = await tool('build_graph').handler(ctx, { attached: true });
  assert.deepEqual(ctx.calls.sa.map(c => c.name), ['story_atom_projects']);
  assert.deepEqual(ctx.calls.start, [{ project_id: 'project_open', text: 'Exact attached text.' }]);
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.project_id, 'project_open');
});

test('open project that already has time points is not rebuilt: the model is told to add a scene instead', async () => {
  const ctx = fakeCtx({ project: 'project_open', overviews: { project_open: { time_points: 14 } } });
  const out = await tool('build_graph').handler(ctx, { name: 'Mara and Tom', text: TREATMENT });
  assert.deepEqual(out, {
    status: 'has_graph',
    tell: 'This project already has a story. Shall I add these pages as a new scene instead?',
  });
  assert.deepEqual(ctx.calls.sa.map(c => c.name), ['story_atom_projects']);
  assert.deepEqual(ctx.calls.start, []);
});

test('open project whose time-point count cannot be read is refused, nothing is added or built', async () => {
  const ctx = fakeCtx({ project: 'project_open', overviews: { project_open: {} } });
  await assert.rejects(tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT }), /project_state_unknown/);
  assert.deepEqual(ctx.calls.sa.map(c => c.name), ['story_atom_projects']);
  assert.deepEqual(ctx.calls.start, []);
});

test('name without text, or text without name, is refused before any run starts', async () => {
  const ctx = fakeCtx();
  await assert.rejects(tool('build_graph').handler(ctx, { name: 'Julie' }), /name_and_text_required/);
  await assert.rejects(tool('build_graph').handler(ctx, { text: TREATMENT }), /name_and_text_required/);
  assert.deepEqual(ctx.calls.start, []);
});

test('a two-sentence idea is advisory (WP3): a card still waits for Approve, with a short_text warning', async () => {
  const ctx = fakeCtx();
  const out = await tool('build_graph').handler(ctx, { name: 'Rain', text: IDEA });
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.run_id, 'run_abc');
  assert.equal(out.warnings.length, 1);
  assert.equal(out.warnings[0].code, 'short_text');
  assert.deepEqual(ctx.calls.start, [{ name: 'Rain', text: IDEA }]);
  assert.deepEqual(ctx.calls.sa, []);
});

test('an idea with a project open is advisory too: the card is built on Approve, with the short_text warning', async () => {
  const ctx = fakeCtx({ project: 'project_open', overviews: { project_open: { time_points: 0 } } });
  const out = await tool('build_graph').handler(ctx, { text: IDEA });
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.warnings[0].code, 'short_text');
  assert.deepEqual(ctx.calls.start, [{ project_id: 'project_open', text: IDEA }]);
});

test('the word gate is advisory, counting words split on whitespace: 149 words warns, 150 words does not', async () => {
  const words = n => Array.from({ length: n }, (_, i) => 'word' + i).join('\n  ');
  const short = fakeCtx();
  const warned = await tool('build_graph').handler(short, { name: 'Edge', text: words(149) });
  assert.equal(warned.status, 'awaiting_approval');
  assert.equal(warned.warnings[0].code, 'short_text');
  assert.equal(short.calls.start.length, 1);
  const exact = fakeCtx();
  const clean = await tool('build_graph').handler(exact, { name: 'Edge', text: words(150) });
  assert.equal(clean.status, 'awaiting_approval');
  assert.equal(clean.warnings, undefined);
  assert.equal(exact.calls.start.length, 1);
});

test('attached: true with no project open is refused: an attachment belongs to the open project', async () => {
  const ctx = fakeCtx({ project: null, source: { name: 'julie.txt', text: 'Exact attached text.' } });
  await assert.rejects(tool('build_graph').handler(ctx, { attached: true }), /no_attached_script/);
  assert.deepEqual(ctx.calls.start, []);
  assert.deepEqual(ctx.calls.sa, []);
});

test('attached: true with no attached script is refused', async () => {
  const ctx = fakeCtx({ project: 'project_old', source: null });
  await assert.rejects(tool('build_graph').handler(ctx, { attached: true }), /no_attached_script/);
  assert.deepEqual(ctx.calls.start, []);
});

test('existing project_id starts that project and no new text is sent', async () => {
  const ctx = fakeCtx();
  const out = await tool('build_graph').handler(ctx, { project_id: 'project_abc' });
  assert.deepEqual(ctx.calls.start, [{ project_id: 'project_abc' }]);
  assert.equal(out.project_id, 'project_abc');
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.tell, 'Your story is ready to build. It starts as soon as the person says yes (the card\'s Approve button does the same).');
});

test('existing project falls back to the open project when project_id is omitted', async () => {
  const ctx = fakeCtx({ project: 'project_open' });
  await tool('build_graph').handler(ctx, {});
  assert.deepEqual(ctx.calls.start, [{ project_id: 'project_open' }]);
});

test('no approval input is exposed: calling build_graph is the launch, approval is not a tool argument', () => {
  const params = tool('build_graph').params;
  assert.equal(params.properties.approved, undefined);
  assert.equal(params.properties.approve, undefined);
  assert.match(tool('build_graph').description, /Calling launches; no card press/);
});

test('status mapping: each run status gets its plain sentence', async () => {
  const cases = [
    ['running', 'Your story for your project is being built. Meanwhile, let\'s work on the details.'],
    ['stopped', 'The build stopped before it finished. Do you want me to try again?'],
    ['blocked', 'The build stopped before it finished. Do you want me to try again?'],
    ['needs_repair', 'The build stopped before it finished. Do you want me to try again?'],
    ['failed', 'The build stopped before it finished. Do you want me to try again?'],
    ['expired', 'That card ran out, so nothing was built. Shall I put up a fresh one?'],
    ['declined', 'The build was declined, so nothing was built.'],
    ['awaiting_approval', 'Your story is ready to build. It starts as soon as the person says yes (the card\'s Approve button does the same).'],
  ];
  for (const [status, tell] of cases) {
    const ctx = fakeCtx({ views: { run_1: { run_id: 'run_1', status } } });
    const out = await tool('build_graph_status').handler(ctx, { run_id: 'run_1' });
    assert.equal(out.status, status);
    assert.equal(out.tell, tell, status);
  }
});

test('done reports the counts in the structured result, never in the tell', async () => {
  const ctx = fakeCtx({
    views: {
      run_2: { run_id: 'run_2', project_id: 'project_x', name: 'Julie', status: 'done', counts: { characters: 4, places: 3 }, result: { time_points: 12 } },
    },
  });
  const out = await tool('build_graph_status').handler(ctx, { run_id: 'run_2' });
  assert.deepEqual(out.counts, { scenes: 12, characters: 4, places: 3 });
  assert.equal(out.tell, 'Your story for Julie is ready.');
  assert.doesNotMatch(out.tell, /\d/);
});

test('done with no counts in the status says only that it is ready', async () => {
  const ctx = fakeCtx({ views: { run_3: { run_id: 'run_3', name: 'Julie', status: 'done' } } });
  const out = await tool('build_graph_status').handler(ctx, { run_id: 'run_3' });
  assert.deepEqual(out.counts, {});
  assert.equal(out.tell, 'Your story for Julie is ready.');
});

test('tell strings never carry run ids, project ids or internal terms', async () => {
  const views = {
    r1: { run_id: 'run_1', project_id: 'project_zz', name: 'Julie', status: 'done', counts: { characters: 2, places: 1, scenes: 5 } },
    r2: { run_id: 'run_2', project_id: 'project_zz', name: 'Julie', status: 'stopped' },
  };
  const ctx = fakeCtx({ views });
  for (const run_id of ['r1', 'r2']) {
    const { tell } = await tool('build_graph_status').handler(ctx, { run_id });
    assert.doesNotMatch(tell, /run_|project_|\.mjs|\.md|binding|stage|investigator|round/i);
  }
  const started = await tool('build_graph').handler(fakeCtx(), { project_id: 'project_zz' });
  assert.doesNotMatch(started.tell, /run_|project_/);
});

// One build per person: while a build is awaiting approval or running, build_graph starts nothing.
const sha = s => createHash('sha256').update(s).digest('hex');
const withBuild = (ctx, build) => ({ ...ctx, activeBuild: () => build });

test('a build already running in this project: already_building, no run starts, no Story Atom call', async () => {
  const ctx = withBuild(fakeCtx({ project: 'project_julie' }), { run_id: 'pg_1', project: 'project_julie', status: 'running', source_hash: sha('other'), started: 'x', requested: 'x' });
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.deepEqual(out, { status: 'already_building', run_id: 'pg_1', project_id: 'project_julie', tell: "Your story is already being built. Let's keep going on the details meanwhile." });
  assert.deepEqual(ctx.calls.start, []);
  assert.deepEqual(ctx.calls.sa, []);
});

test('unfinished project (time points saved, living stage not completed): build_graph resumes it, no approval, no add-scene offer', async () => {
  const ctx = fakeCtx({ project: 'project_830', overviews: { project_830: { time_points: 830, living_stage_complete: false } } });
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.deepEqual(ctx.calls.resume, ['project_830']);
  assert.deepEqual(ctx.calls.start, []);
  assert.deepEqual(out, { run_id: 'pg_resumed', project_id: 'project_830', status: 'awaiting_approval', resume: true, tell: 'Your story is ready to continue where it stopped. It picks up as soon as the person says yes (the card\'s Continue building button does the same).' });
});

test('unfinished project, project_id only (try again / continue): resumes the same project', async () => {
  const ctx = fakeCtx({ overviews: { project_830: { time_points: 830, living_stage_complete: false } } });
  const out = await tool('build_graph').handler(ctx, { project_id: 'project_830' });
  assert.deepEqual(ctx.calls.resume, ['project_830']);
  assert.deepEqual(ctx.calls.start, []);
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.resume, true);
  assert.equal(out.run_id, 'pg_resumed');
});

test('unfinished project, no project_id and no text: the open project resumes', async () => {
  const ctx = fakeCtx({ project: 'project_830', overviews: { project_830: { time_points: 830, living_stage_complete: false } } });
  const out = await tool('build_graph').handler(ctx, {});
  assert.deepEqual(ctx.calls.resume, ['project_830']);
  assert.equal(out.run_id, 'pg_resumed');
  assert.equal(out.status, 'awaiting_approval');
});

test('unfinished project already running for this person: the existing run id is returned, nothing new starts', async () => {
  const build = { run_id: 'pg_live', project: 'project_830', status: 'running', source_hash: null, started: 'x', requested: 'x' };
  const ctx = withBuild(fakeCtx({ project: 'project_830', overviews: { project_830: { time_points: 830, living_stage_complete: false } } }), build);
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.deepEqual(out, { status: 'already_building', run_id: 'pg_live', project_id: 'project_830', tell: "Your story is already being built. Let's keep going on the details meanwhile." });
  assert.deepEqual(ctx.calls.resume, []);
  assert.deepEqual(ctx.calls.start, []);
});

test('resume answers busy without an id (another person slot or source is busy): busy, nothing started', async () => {
  const ctx = fakeCtx({ project: 'project_830', overviews: { project_830: { time_points: 830, living_stage_complete: false } }, resume: { blocked: { error: 'pregraph_already_running' } } });
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.deepEqual(out, { status: 'busy', tell: 'Another story is being built right now. I can start this one when it is done.' });
  assert.deepEqual(ctx.calls.start, []);
});

test('unfinished project while another project builds: busy, no resume, no run', async () => {
  const build = { run_id: 'pg_other', project: 'project_mara', status: 'running', source_hash: null, started: 'x', requested: 'x' };
  const ctx = withBuild(fakeCtx({ project: 'project_830', overviews: { project_830: { time_points: 830, living_stage_complete: false } } }), build);
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.equal(out.status, 'busy');
  assert.deepEqual(ctx.calls.resume, []);
  assert.deepEqual(ctx.calls.start, []);
});

test('finished project (living stage completed): has_graph, no resume, unchanged', async () => {
  const ctx = fakeCtx({ project: 'project_done', overviews: { project_done: { time_points: 830, living_stage_complete: true } } });
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.equal(out.status, 'has_graph');
  assert.deepEqual(ctx.calls.resume, []);
  assert.deepEqual(ctx.calls.start, []);
});

test('finished project by project_id only: no resume; it goes on to the approval path as before', async () => {
  const ctx = fakeCtx({ overviews: { project_done: { time_points: 830, living_stage_complete: true } } });
  const out = await tool('build_graph').handler(ctx, { project_id: 'project_done' });
  assert.deepEqual(ctx.calls.resume, []);
  assert.deepEqual(ctx.calls.start, [{ project_id: 'project_done' }]);
  assert.equal(out.status, 'awaiting_approval');
});

test('the same text sent to another project while building: already_building (source hash equal)', async () => {
  const ctx = withBuild(fakeCtx({ project: 'project_other' }), { run_id: 'pg_2', project: 'project_julie', status: 'awaiting_approval', source_hash: sha(TREATMENT), started: null, requested: 'x' });
  const out = await tool('build_graph').handler(ctx, { text: TREATMENT });
  assert.equal(out.status, 'already_building');
  assert.deepEqual(ctx.calls.start, []);
});

test('another story while a build runs (other project, other text): busy, nothing started', async () => {
  const ctx = withBuild(fakeCtx({ project: 'project_other' }), { run_id: 'pg_3', project: 'project_julie', status: 'running', source_hash: sha(TREATMENT), started: 'x', requested: 'x' });
  const out = await tool('build_graph').handler(ctx, { name: 'Mara', text: TREATMENT.replace('Julie', 'Mara') });
  assert.deepEqual(out, { status: 'busy', tell: 'Another story is being built right now. I can start this one when it is done.' });
  assert.deepEqual(ctx.calls.start, []);
});

test('project_id-only call for the project that is building: already_building; for another one: busy', async () => {
  const build = { run_id: 'pg_4', project: 'project_julie', status: 'running', source_hash: null, started: 'x', requested: 'x' };
  const same = withBuild(fakeCtx(), build);
  assert.equal((await tool('build_graph').handler(same, { project_id: 'project_julie' })).status, 'already_building');
  const other = withBuild(fakeCtx(), build);
  assert.equal((await tool('build_graph').handler(other, { project_id: 'project_mara' })).status, 'busy');
  assert.deepEqual(same.calls.start, []);
  assert.deepEqual(other.calls.start, []);
});

test('no build running (activeBuild returns null or is absent): the build starts as before', async () => {
  const withNull = withBuild(fakeCtx(), null);
  const out = await tool('build_graph').handler(withNull, { name: 'Julie', text: TREATMENT });
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(withNull.calls.start.length, 1);
  const absent = fakeCtx();
  await tool('build_graph').handler(absent, { name: 'Julie', text: TREATMENT });
  assert.equal(absent.calls.start.length, 1);
});

test('the build_graph description does not grow (still under 260 characters)', () => {
  assert.ok(tool('build_graph').description.length <= 260, String(tool('build_graph').description.length));
});

// The overview exactly as Story Atom returned it live for the unfinished 830-point project (dev 3236, 2026-10-24).
const LIVE_830 = {
  project_id: 'project_chat_lead_test_5_never_dies', name: 'Chat Lead test 5 never dies', time_points: 830, nodes: 3054,
  levels: { l6: 1905, l3: 11, l5: 25, l4: 1087, l1: 16, l2: 10 }, open_flags: 208, workspaces: [], current_workspace_id: null,
  living_stage_complete: false, job: 'cleanup_time_point_0002',
};

test('live unfinished overview (living_stage_complete false, cursor job open): build_graph resumes, nothing new starts', async () => {
  const ctx = fakeCtx({ overviews: { project_chat_lead_test_5_never_dies: LIVE_830 } });
  const out = await tool('build_graph').handler(ctx, { project_id: 'project_chat_lead_test_5_never_dies' });
  assert.deepEqual(ctx.calls.resume, ['project_chat_lead_test_5_never_dies']);
  assert.deepEqual(ctx.calls.start, []);
  assert.equal(out.status, 'awaiting_approval');
});

test('overview without living_stage_complete (unknown): not treated as unfinished, the approval path as before', async () => {
  const { living_stage_complete, ...unknown } = LIVE_830;
  const ctx = fakeCtx({ overviews: { project_chat_lead_test_5_never_dies: unknown } });
  const out = await tool('build_graph').handler(ctx, { project_id: 'project_chat_lead_test_5_never_dies' });
  assert.deepEqual(ctx.calls.resume, []);
  assert.equal(out.status, 'awaiting_approval');
});

test('expired card, never built (no time points): the tell offers a fresh card, and yes starts it for the same project', async () => {
  const overviews = { project_new: { time_points: 0 } };
  const ctx = fakeCtx({ views: { run_e: { run_id: 'run_e', project: 'project_new', status: 'expired' } }, overviews });
  const out = await tool('build_graph_status').handler(ctx, { run_id: 'run_e' });
  assert.equal(out.status, 'expired');
  assert.equal(out.tell, 'That card ran out, so nothing was built. Shall I put up a fresh one?');
  const again = fakeCtx({ project: 'project_new', overviews });
  const fresh = await tool('build_graph').handler(again, {});
  assert.equal(fresh.status, 'awaiting_approval');
  assert.deepEqual(again.calls.start, [{ project_id: 'project_new' }]);
  assert.deepEqual(again.calls.resume, []);
});

test('expired card on a project cut off earlier (unfinished): the tell offers to pick it up, and yes offers the card again, nothing launches', async () => {
  const overviews = { project_830: { time_points: 830, living_stage_complete: false } };
  const ctx = fakeCtx({ views: { run_u: { run_id: 'run_u', project: 'project_830', status: 'expired' } }, overviews });
  const out = await tool('build_graph_status').handler(ctx, { run_id: 'run_u' });
  assert.equal(out.tell, 'That card ran out before anything was built, and your story was cut off earlier. Shall I pick it up where it stopped?');
  const again = fakeCtx({ project: 'project_830', overviews });
  const r = await tool('build_graph').handler(again, {});
  assert.deepEqual(again.calls.resume, ['project_830']);
  assert.deepEqual(again.calls.start, []);
  assert.equal(r.status, 'awaiting_approval');
  assert.equal(r.resume, true);
});

test('expired card on a finished project: the tell offers no scene; only new pages get the add-scene answer', async () => {
  const overviews = { project_done: { time_points: 830, living_stage_complete: true } };
  const ctx = fakeCtx({ views: { run_d: { run_id: 'run_d', project: 'project_done', status: 'expired' } }, overviews });
  const out = await tool('build_graph_status').handler(ctx, { run_id: 'run_d' });
  assert.equal(out.tell, 'That card ran out, so nothing new was built. Your story is already built. What would you like to change?');
  assert.doesNotMatch(out.tell, /scene/);
  const pages = await tool('build_graph').handler(fakeCtx({ project: 'project_done', overviews }), { name: 'Julie', text: TREATMENT });
  assert.equal(pages.status, 'has_graph');
});

// Resume is an offer: the model never launches a cut-off build. The card's Continue building press does (approve route).
test('build_graph with run_id: the run is offered for the press (awaiting_approval, resume: true), nothing launches', async () => {
  const ctx = fakeCtx();
  const out = await tool('build_graph').handler(ctx, { run_id: 'pg_11111111-1111-4111-8111-111111111111' });
  assert.deepEqual(ctx.calls.resumeRun, ['pg_11111111-1111-4111-8111-111111111111']);
  assert.deepEqual(ctx.calls.start, []);
  assert.deepEqual(out, { run_id: 'pg_11111111-1111-4111-8111-111111111111', project_id: 'project_x', status: 'awaiting_approval', resume: true, tell: 'Your story is ready to continue where it stopped. It picks up as soon as the person says yes (the card\'s Continue building button does the same).' });
});

test('build_graph with run_id while a build is in hand: already_building, the offer is not made', async () => {
  const build = { run_id: 'pg_live', project: 'project_830', status: 'awaiting_approval', source_hash: null, started: null, requested: 'x' };
  const ctx = withBuild(fakeCtx({ project: 'project_830' }), build);
  const out = await tool('build_graph').handler(ctx, { run_id: 'pg_11111111-1111-4111-8111-111111111111' });
  assert.equal(out.status, 'already_building');
  assert.equal(out.run_id, 'pg_live');
  assert.deepEqual(ctx.calls.resumeRun, []);
});

test('a held resume: build_graph_status says Continue building, not Approve', async () => {
  const views = { run_h: { run_id: 'run_h', project_id: 'project_830', status: 'awaiting_approval', awaiting_resume: true } };
  const out = await tool('build_graph_status').handler(fakeCtx({ views }), { run_id: 'run_h' });
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.tell, 'Your story is ready to continue where it stopped. It picks up as soon as the person says yes (the card\'s Continue building button does the same).');
});

test('no tell the person can see says "graph" or carries a digit, whatever the status, the offer or the start', async () => {
  const statuses = ['running', 'done', 'graph_missing', 'graph_unverified', 'interrupted', 'stopped', 'blocked', 'needs_repair', 'stage1_done', 'failed', 'expired', 'declined', 'awaiting_approval'];
  const views = Object.fromEntries(statuses.map(status => [`r_${status}`, { run_id: `r_${status}`, project_id: 'project_x', name: 'Julie', status, counts: { scenes: 3, characters: 1, places: 2 }, awaiting_resume: status === 'awaiting_approval' }]));
  const ctx = fakeCtx({ views, overviews: { project_x: { time_points: 12, living_stage_complete: false } } });
  const tells = [];
  for (const status of statuses) tells.push((await tool('build_graph_status').handler(ctx, { run_id: `r_${status}` })).tell);
  tells.push((await tool('build_graph').handler(fakeCtx(), { name: 'Julie', text: TREATMENT })).tell);
  tells.push((await tool('build_graph').handler(fakeCtx({ project: 'project_830', overviews: { project_830: { time_points: 830, living_stage_complete: false } } }), {})).tell);
  tells.push((await tool('build_graph').handler(fakeCtx({ project: 'project_open', overviews: { project_open: { time_points: 14 } } }), { name: 'Julie', text: TREATMENT })).tell);
  tells.push((await tool('build_graph').handler(fakeCtx({ project: 'project_done', overviews: { project_done: { time_points: 830, living_stage_complete: true } } }), { name: 'Julie', text: TREATMENT })).tell);
  for (const tell of tells.filter(Boolean)) {
    assert.doesNotMatch(tell, /graph/i, tell);
    assert.doesNotMatch(tell, /\d/, tell);
  }
  assert.ok(tells.filter(Boolean).length >= 15);
});

test('a build stopped by an abort tells why and what to do, carries the reason, and never says the story is ready', async () => {
  const codes = ['auth_failed', 'quota_exhausted', 'budget_exhausted', 'model_not_allowed'];
  const views = Object.fromEntries(codes.map(abort => [`r_${abort}`, { run_id: `r_${abort}`, project_id: 'project_x', name: 'Julie', status: 'failed', result: { done: false, blocked: true, abort } }]));
  const ctx = fakeCtx({ views });
  for (const abort of codes) {
    const out = await tool('build_graph_status').handler(ctx, { run_id: `r_${abort}` });
    assert.equal(out.status, 'failed');
    assert.equal(out.reason, abort);
    assert.doesNotMatch(out.tell, /ready|graph|\d/i, out.tell);
    assert.notEqual(out.tell, 'The build stopped before it finished. Do you want me to try again?', abort);
  }
  assert.match((await tool('build_graph_status').handler(ctx, { run_id: 'r_auth_failed' })).tell, /on our side/);
});

test('from_message: the pasted script of this message builds exactly as text would, lead-in cut', async () => {
  const ctx = fakeCtx({ message: `Here's my script, build it: ${TREATMENT}` });
  const out = await tool('build_graph').handler(ctx, { name: 'Julie', from_message: true });
  assert.deepEqual(ctx.calls.start, [{ name: 'Julie', text: TREATMENT }]);
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.run_id, 'run_abc');
});

test('from_message: an open empty project takes the message script as its source, like text', async () => {
  const ctx = fakeCtx({ project: 'project_open', overviews: { project_open: { time_points: 0 } }, message: TREATMENT });
  const out = await tool('build_graph').handler(ctx, { name: 'Mara and Tom', from_message: true });
  assert.deepEqual(ctx.calls.start, [{ project_id: 'project_open', text: TREATMENT, name: 'Mara and Tom' }]);
  assert.equal(out.project_id, 'project_open');
});

test('from_message: a short pasted message is advisory (WP3): the card waits for Approve, with a short_text warning', async () => {
  const ctx = fakeCtx({ message: `Here's my script, build it: ${IDEA}` });
  const out = await tool('build_graph').handler(ctx, { name: 'Rain', from_message: true });
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.warnings[0].code, 'short_text');
  assert.deepEqual(ctx.calls.start, [{ name: 'Rain', text: IDEA }]);
});

test('from_message: a bare lead-in with no script has no text at all, so it is refused before any run starts', async () => {
  const ctx = fakeCtx({ message: "Here's my script, build it:" });
  await assert.rejects(tool('build_graph').handler(ctx, { name: 'Julie', from_message: true }), /name_and_text_required/);
  assert.deepEqual(ctx.calls.start, []);
});

test('from_message: a lead-in is cut only when it is clearly one; other opening words stay in the script', async () => {
  const words = Array.from({ length: 150 }, (_, i) => 'word' + i).join(' ');
  const ctx = fakeCtx({ message: `Scene one begins now: ${words}` });
  await tool('build_graph').handler(ctx, { name: 'Edge', from_message: true });
  assert.equal(ctx.calls.start[0].text, `Scene one begins now: ${words}`);
});

test('from_message: no message text in this turn is refused before any run starts', async () => {
  const ctx = fakeCtx();
  await assert.rejects(tool('build_graph').handler(ctx, { name: 'Julie', from_message: true }), /message_text_required/);
  assert.deepEqual(ctx.calls.start, []);
});

test('text still works when from_message is absent, even with a message in the turn', async () => {
  const ctx = fakeCtx({ message: 'something else entirely' });
  await tool('build_graph').handler(ctx, { name: 'Julie', text: TREATMENT });
  assert.deepEqual(ctx.calls.start, [{ name: 'Julie', text: TREATMENT }]);
});

test('the build_graph tool JSON stays under the 13500-char cap with from_message', async () => {
  const { modelTools } = await import('../tools.mjs');
  const json = JSON.stringify(modelTools());
  // 13500 since Phase 7 (2026-11-10): the set_mode tool joined the list; same raise as tools.test.mjs.
  assert.ok(json.length < 13500, 'tool JSON length ' + json.length);
  assert.match(json, /from_message: a pasted script/);
});

test('a held script is named by attached: true alone: the descriptions never send the model off to invent an att_ id or fill text', async () => {
  const { ATTACHED, ATTACHMENT } = await import('../tool-helpers.mjs');
  assert.match(ATTACHED.description, /alone/i);
  assert.match(ATTACHED.description, /no text/);
  assert.match(ATTACHMENT.description, /only an id shown in a note/i);
  assert.match(ATTACHMENT.description, /never make one up/i);
  const { SYSTEM } = await import('../chat.mjs');
  const system = SYSTEM('project_x');
  assert.match(system, /Attached files: attached: true alone, unless a note shows an att_ id/);
  assert.ok(!system.includes("pass the note's att_ id as attachment_id; never copy it"));
});

// chat-13 (Nik, D3): a yes in words always works. A build the Studio held on its own turn (awaiting_approval, launch in place) is
// launched by build_graph on the person's own turn, through the same approveRun the card's optional press uses.
test('a build held on a Studio-started turn launches when build_graph is called on the person\'s turn', async () => {
  const id = 'pg_22222222-2222-4222-8222-222222222222';
  const launched = [];
  const state = { id, user: 'person_1', project: 'project_julie', status: 'awaiting_approval', source_hash: null, requested: 'x' };
  state.launch = () => { launched.push(id); Object.assign(state, { status: 'running', started: 'now' }); };
  const pregraphs = new Map([[id, state]]);
  const activeBuild = () => activeBuildOf(pregraphs, 'person_1');
  // server.mjs approveHeldPregraph: approveRun on the person's run; a Studio notice turn gets null (launches nothing).
  const approveOnPersonTurn = async runId => {
    const run = pregraphs.get(runId);
    const decision = approveRun(run);
    if (decision.error) throw new Error(decision.error);
    return { id: run.id, project: run.project, status: run.status };
  };
  const base = fakeCtx({ project: 'project_julie' });
  // The Studio's own turn: still held, nothing launched.
  const notice = await tool('build_graph').handler({ ...base, activeBuild, approvePregraph: async () => null }, { run_id: id });
  assert.equal(notice.status, 'already_building');
  assert.deepEqual(launched, []);
  // The person's yes in words: the chat calls build_graph with the held run's id, and the build launches once.
  const out = await tool('build_graph').handler({ ...base, activeBuild, approvePregraph: approveOnPersonTurn }, { run_id: id });
  assert.deepEqual(launched, [id]);
  assert.equal(state.status, 'running');
  assert.equal(out.status, 'running');
  assert.equal(out.launched, true);
  assert.match(out.tell, /being built/);
  assert.doesNotMatch(out.tell, /Press|button|card/);
  assert.deepEqual(base.calls.start, [], 'no second run starts');
  assert.deepEqual(base.calls.resumeRun, [], 'no resume call: the held run itself launches');
});

test('a held build of the open project also launches when the person\'s yes comes as build_graph with the project or the script', async () => {
  for (const input of [{ project_id: 'project_julie' }, { name: 'Julie', text: TREATMENT }]) {
    const id = 'pg_33333333-3333-4333-8333-333333333333';
    const state = { id, user: 'person_1', project: 'project_julie', status: 'awaiting_approval', source_hash: null, requested: 'x' };
    let launches = 0;
    state.launch = () => { launches += 1; state.status = 'running'; };
    const pregraphs = new Map([[id, state]]);
    const ctx = { ...fakeCtx({ project: 'project_julie' }), activeBuild: () => activeBuildOf(pregraphs, 'person_1'),
      approvePregraph: async runId => { approveRun(pregraphs.get(runId)); return { id: runId, project: state.project, status: state.status }; } };
    const out = await tool('build_graph').handler(ctx, input);
    assert.equal(launches, 1);
    assert.equal(out.status, 'running');
    assert.deepEqual(ctx.calls.start, []);
  }
});
