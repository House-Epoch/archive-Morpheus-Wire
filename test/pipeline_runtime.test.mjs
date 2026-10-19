// Real storage/runtime integration. Disposable local PostgreSQL only; no hosted credentials.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFile, readdir } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { createStorage } from '../service/storage.mjs';
import { createPipelineRuntime } from '../service/pipeline.mjs';
import { createStoryToolService } from '../service/story_tools.mjs';
import * as forms from '../service/node_forms.mjs';
import { buildNodeId } from '../service/level_contract.mjs';

const execute = (command, args, input = '') => new Promise((resolve, reject) => {
  const child = spawn(command, args, { stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
  let output = '', errors = '';
  child.stdout.on('data', chunk => output += chunk); child.stderr.on('data', chunk => errors += chunk);
  child.on('error', reject); child.on('close', code => {
    if (code === 0) return resolve(output.trim());
    const message = errors.trim() || output.trim() || 'process failed';
    const stable = /ERROR:\s+([A-Z][A-Z_]+)(?:\r?\n|$)/.exec(message)?.[1];
    reject(Object.assign(new Error(stable || message), stable ? { code: stable } : {}));
  });
  child.stdin.on('error', () => {}); child.stdin.end(input);
});
const literal = value => value === null ? 'null' : typeof value === 'number' || typeof value === 'boolean' ? String(value)
  : "'" + (typeof value === 'object' ? JSON.stringify(value) : String(value)).replaceAll("'", "''") + "'" + (typeof value === 'object' ? '::jsonb' : '');
const scope = { owner_user_id: 'user_pipeline_owner', project_id: 'project_pipeline_trial' };
const deferred = () => { let resolve; const promise = new Promise(done => resolve = done); return { promise, resolve }; };
const filled = result => structuredClone(result.form);
const nodeChoice = (form, id) => form.node_catalog.find(choice => buildNodeId(choice.kind, choice.label.split(': ').slice(1).join(': ')) === id)?.label;
const entryChoice = (form, entry) => form.entry_catalog.find(choice => choice.entry_id === entry.entry_id)?.label;
const momentChoice = (form, id) => form.moment_catalog[form.time_points.indexOf(id)]?.label;

test('host pipeline operates on durable PostgreSQL forms and source state', { timeout: 180000 }, async context => {
  const container = 'samo_pipeline_runtime_' + Date.now();
  let started = false;
  const sql = statement => execute('docker', ['exec', '-i', container, 'psql', '-X', '-q', '-A', '-t', '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'postgres'], statement);
  const rpc = async (name, args) => {
    assert.match(name, /^sa_[a-z_]+$/);
    const result = await sql('set role service_role; select public.' + name + '(' + Object.entries(args).map(([key, value]) => {
      assert.match(key, /^p_[a-z_]+$/); return key + '=>' + literal(value);
    }).join(',') + ');');
    return result ? JSON.parse(result) : null;
  };
  const storage = createStorage({ rpc });
  const work = [];
  const runtime = createPipelineRuntime({ storage, forms, schedule: task => work.push(task) });
  const untilReady = async runScope => {
    for (let attempt = 0; attempt < 100; attempt++) {
      const current = await storage.readRun(runScope);
      if (current.source_status !== 'preparing') return current;
      await delay(10);
    }
    assert.fail('source preparation did not finish');
  };
  try {
    await execute('docker', ['run', '--detach', '--rm', '--name', container, '-e', 'POSTGRES_HOST_AUTH_METHOD=trust', 'postgres:17-alpine']);
    started = true;
    for (let attempt = 0; ; attempt++) {
      try { await execute('docker', ['exec', container, 'pg_isready', '-h', '127.0.0.1', '-U', 'postgres']); break; }
      catch (error) { if (attempt === 99) throw error; await delay(100); }
    }
    await sql("create role anon; create role authenticated; create role service_role bypassrls; create schema auth; create table auth.users(id uuid primary key); insert into auth.users values ('33333333-3333-4333-8333-333333333333');");
    const folder = new URL('../supabase/migrations/', import.meta.url);
    const migration = (await readdir(folder)).filter(name => name.endsWith('_samo_authority.sql'));
    assert.equal(migration.length, 1);
    await sql(await readFile(new URL(migration[0], folder), 'utf8'));
    await storage.createUser({ user_id: scope.owner_user_id, auth_subject: '33333333-3333-4333-8333-333333333333' });
    await storage.createProject({ ...scope, title: 'julie' });
    let runScope;
    await context.test('source work starts after durable run response and cannot be bypassed', async () => {
      const waiting = deferred();
      let loads = 0;
      const source = 'Julie  waits\ninside the station.';
      const response = await runtime.start(scope, { name: 'julie' }, { loadSource: () => { loads++; return waiting.promise; } });
      runScope = { ...scope, run_id: response.run };
      assert.equal(loads, 0); assert.equal(response.source_status, 'preparing');
      assert.equal((await storage.readRun(runScope)).source_status, 'preparing');
      assert.equal((await runtime.submit(runScope, {})).source_status, 'preparing');
      work.shift()();
      await Promise.resolve(); assert.equal(loads, 1);
      waiting.resolve({ text: source });
      const run = await untilReady(runScope);
      assert.equal(run.source.text, source);
      assert.equal(run.time_points[0].text, source);
      assert.deepEqual(run.pipeline.jobs.map(job => job.stage), ['extract', 'cleanup', 'development', 'validation', 'living', 'completion_validation']);
      const restarted = createPipelineRuntime({ storage: createStorage({ rpc }), forms });
      const first = await restarted.next(runScope);
      assert.equal(first.stage, 'extract'); assert.ok(first.form);
      assert.deepEqual((await runtime.next(runScope)).form, first.form);
      assert.equal(first.source[0].text, source);
    });
    await context.test('immutable form routing rejects tampering and persists its flag', async () => {
      const issued = await runtime.next(runScope), answer = filled(issued);
      answer.stage = 'living';
      const before = await storage.readRun(runScope);
      const result = await runtime.submit(runScope, answer);
      assert.equal(result.rejected, 'FORM_REJECTED');
      assert.equal((await storage.readRun(runScope)).cursor, before.cursor);
      assert.ok(Number(await sql('select count(*) from public.sa_flags;')) > 0);
    });
    await context.test('continue retains the job; exact replay is idempotent; altered replay is rejected', async () => {
      const issued = await runtime.next(runScope), answer = filled(issued);
      answer.control.completion = 'continue';
      const before = await storage.readRun(runScope);
      const next = await runtime.submit(runScope, answer);
      assert.equal(next.stage, 'extract'); assert.notEqual(next.form.form_id, answer.form_id);
      const after = await storage.readRun(runScope);
      assert.equal(after.cursor, before.cursor); assert.equal(after.version, before.version + 1);
      const replay = await runtime.submit(runScope, answer);
      assert.equal(replay.replayed, true);
      assert.equal((await storage.readRun(runScope)).version, after.version);
      const changed = structuredClone(answer); changed.control.completion = 'done';
      assert.equal((await runtime.submit(runScope, changed)).rejected, 'SUBMISSION_CONFLICT');
      assert.equal((await storage.readRun(runScope)).version, after.version);
    });
    await context.test('extract cannot complete before its required location and action exist', async () => {
      const issued = await runtime.next(runScope), answer = filled(issued);
      answer.control.completion = 'done';
      const result = await runtime.submit(runScope, answer);
      assert.equal(result.rejected, 'FORM_REJECTED');
      assert.equal((await runtime.status(runScope)).stage, 'extract');
      assert.equal((await runtime.status(runScope)).satisfaction, 'UNSATISFIED');
    });
    await context.test('real host forms pass extract, cleanup, development, living and both validators', async () => {
      const row = (form, kind, target = null) => form.entries.find(entry => entry.kind === kind && entry.operation === 'write' && entry.target_id === target);
      const nameNode = (entry, name) => {
        assert.ok(entry); entry.fields.name = name; entry.fields.description = name;
        entry.fields.time_points = answer.moment_catalog.map(choice => choice.label).join('\n');
      };
      const parents = (entry, targets) => {
        entry.fields.born_from = targets.map(target => typeof target === 'string'
          ? target.startsWith('time_point_') ? momentChoice(answer, target) : nodeChoice(answer, target)
          : entryChoice(answer, target)).join('\n');
      };
      let response = await runtime.next(runScope), answer = filled(response);
      const character = row(answer, 'character'), location = row(answer, 'location'), action = row(answer, 'action');
      nameNode(character, 'Julie'); nameNode(location, 'Station'); nameNode(action, 'Julie waits');
      character.fields.cast_kind = 'cast';
      action.fields.done_by = entryChoice(answer, character);
      answer.control.completion = 'done';
      response = await runtime.submit(runScope, answer);
      assert.equal(response.stage, 'cleanup', JSON.stringify(response.flags));
      answer = filled(response);
      const time = row(answer, 'time'), space = row(answer, 'space'), setting = row(answer, 'setting'), world = row(answer, 'world'), culture = row(answer, 'culture');
      for (const [entry, name] of [[time, 'Story time'], [space, 'Station space'], [setting, 'Station setting'], [world, 'Railway world'], [culture, 'Railway culture']]) nameNode(entry, name);
      parents(time, ['time_point_0001']); parents(space, ['time_point_0001']);
      parents(setting, [time, space]); parents(world, [setting]); parents(culture, [world]);
      parents(row(answer, 'character', 'character_julie'), [culture]);
      parents(row(answer, 'location', 'location_station'), [setting]);
      parents(row(answer, 'action', 'action_julie_waits'), ['character_julie', 'location_station']);
      answer.control.completion = 'done';
      response = await runtime.submit(runScope, answer);
      assert.equal(response.stage, 'development', JSON.stringify(response.flags));
      answer = filled(response); answer.control.completion = 'done';
      response = await runtime.submit(runScope, answer);
      assert.equal(response.stage, 'living', JSON.stringify(response.flags));
      assert.equal(response.satisfaction, 'UNSATISFIED');
      const beforeLiving = await storage.readRun(runScope);
      assert.equal(beforeLiving.cursor, 4, 'pre-living code validation completed');
      answer = filled(response); answer.control.completion = 'done';
      response = await runtime.submit(runScope, answer);
      assert.equal(response.done, true, JSON.stringify(response.flags));
      assert.equal(response.satisfaction, 'SATISFIED');
      assert.equal((await storage.readRun(runScope)).cursor, 6, 'post-living code validation completed');
      assert.ok(Number(await sql("select count(*) from public.sa_flags where kind='optional_field_empty';")) > 0, 'optional informational flags do not block satisfied');
      const graph = await storage.readGraph(scope);
      assert.ok(graph.nodes.every(node => node.born_from.length && !node.born_from_pending));
      assert.equal(graph.nodes.find(node => node.id === 'action_julie_waits').relations[0].target_id, 'character_julie');
    });
    await context.test('source failure remains durable, flagged and pollable from a fresh runtime', async () => {
      const response = await runtime.start(scope, { name: 'broken_document' }, { loadSource: () => { throw new Error('DOCX_PARSE_FAILED'); } });
      const failedScope = { ...scope, run_id: response.run };
      work.shift()();
      const failed = await untilReady(failedScope);
      assert.equal(failed.source_status, 'failed');
      const fresh = createPipelineRuntime({ storage: createStorage({ rpc }), forms });
      assert.equal((await fresh.next(failedScope)).source_error.code, 'DOCX_PARSE_FAILED');
      assert.equal((await fresh.submit(failedScope, {})).source_status, 'failed');
      assert.equal(await sql("select count(*) from public.sa_flags where kind='source_failure';"), '1');
    });
    await context.test('owner-scoped tools read exact source, enforce scope, and use source-free change forms', async () => {
      const service = createStoryToolService({ storage, runtime });
      const identity = { owner_user_id: scope.owner_user_id };
      const read = await service.call('story_atom_node', { project_id: scope.project_id, id: 'character_julie' }, identity);
      assert.equal(read.node.id, 'character_julie');
      assert.equal(read.source[0].text, 'Julie  waits\ninside the station.');
      assert.ok(read.open_flags.length > 0); assert.match(read.reinforcement, /check the flag bucket every turn/);
      await assert.rejects(service.call('story_atom_node', { project_id: scope.project_id, id: 'character_julie', owner_user_id: 'user_other' }, identity), /OWNERSHIP_FROM_AUTHENTICATION_ONLY/);
      await assert.rejects(service.call('story_atom_node', { project_id: scope.project_id, id: 'character_julie' }, { owner_user_id: 'user_other' }), /PROJECT_NOT_FOUND/);
      await assert.rejects(service.call('story_atom_change', { project_id: scope.project_id, add_nodes: [] }, identity), /INVALID_TOOL_ARGUMENTS/);
      const before = await storage.readGraph(scope);
      const change = await service.call('story_atom_change', { project_id: scope.project_id }, identity);
      assert.equal(change.stage, 'graph_change');
      const changeScope = { ...scope, run_id: change.run };
      const issued = await service.call('story_atom_change', { project_id: scope.project_id, run: change.run }, identity);
      assert.equal(issued.form.kind_enum.length, 40);
      assert.equal(issued.form.kind_enum.includes('state'), false);
      const answer = filled(issued);
      const character = answer.entries.find(entry => entry.kind === 'character' && entry.operation === 'write' && entry.target_id === 'character_julie');
      character.fields.description = 'Julie waits patiently at the station.';
      answer.control.completion = 'done';
      const result = await service.call('story_atom_change', { project_id: scope.project_id, run: change.run, answer }, identity);
      assert.equal(result.satisfaction, 'SATISFIED', JSON.stringify(result.flags));
      const after = await storage.readGraph(scope);
      assert.equal(after.nodes.find(node => node.id === 'character_julie').fields.description, character.fields.description);
      assert.deepEqual(after.time_points, before.time_points);
      assert.equal((await storage.readRun(changeScope)).source_id, null);
      assert.equal(await sql('select count(*) from public.sa_sources;'), '1');
      const created = await service.call('create_project', { title: 'Second Story' }, identity);
      assert.match(created.project.id, /^project_[0-9]+_[0-9]{4,}$/);
      assert.equal(created.project.title, 'second_story');
      assert.equal((await service.call('open_project', {}, identity)).projects.length, 2);
      assert.equal((await service.call('close_project', { project_id: created.project.id }, identity)).closed, true);
      assert.ok((await storage.assertProjectOwner({ ...scope, project_id: created.project.id })).id);
    });
    await context.test('additional source follows the same passes then rehydrates without replacing source history', async () => {
      const service = createStoryToolService({ storage, runtime });
      const identity = { owner_user_id: scope.owner_user_id };
      await assert.rejects(service.call('create_project', { title: 'Another story' }, { ...identity, project_id: scope.project_id }), /PROJECT_SCOPE_CONFLICT/);
      await assert.rejects(service.call('story_atom_add_source', { project_id: scope.project_id, source_path: 'C:\\private.txt' }, identity), /SOURCE_PATH_DISABLED/);
      const source = 'Julie  leaves\nthe station.';
      const started = await service.call('story_atom_add_source', { project_id: scope.project_id, text: source }, identity);
      assert.equal(started.source_status, 'preparing');
      const additionalScope = { ...scope, run_id: started.run };
      work.shift()();
      const ready = await untilReady(additionalScope);
      assert.equal(ready.pipeline_kind, 'additional_source');
      assert.deepEqual(ready.pipeline.jobs.map(job => job.stage), ['extract', 'cleanup', 'development', 'validation', 'rehydrate', 'completion_validation']);
      let response = await runtime.next(additionalScope), answer = filled(response);
      assert.deepEqual(response.source, [{ id: 'time_point_0002', text: source }]);
      const newRow = kind => answer.entries.find(entry => entry.kind === kind && entry.operation === 'write' && !entry.target_id);
      for (const [kind, id] of [['character', 'character_julie'], ['location', 'location_station']]) {
        const entry = newRow(kind);
        entry.fields.existing = nodeChoice(answer, id);
        entry.fields.time_points = answer.moment_catalog.map(choice => choice.label).join('\n');
      }
      const action = newRow('action');
      action.fields.name = 'Julie leaves'; action.fields.description = source;
      action.fields.time_points = answer.moment_catalog.map(choice => choice.label).join('\n');
      action.fields.done_by = nodeChoice(answer, 'character_julie');
      answer.control.completion = 'done';
      response = await runtime.submit(additionalScope, answer);
      assert.equal(response.stage, 'cleanup', JSON.stringify(response.flags));
      answer = filled(response);
      const actionEdit = answer.entries.find(entry => entry.target_id === 'action_julie_leaves');
      actionEdit.fields.born_from = ['character_julie', 'location_station'].map(id => nodeChoice(answer, id)).join('\n');
      answer.control.completion = 'done';
      response = await runtime.submit(additionalScope, answer);
      assert.equal(response.stage, 'development', JSON.stringify(response.flags));
      answer = filled(response); answer.control.completion = 'done';
      response = await runtime.submit(additionalScope, answer);
      assert.equal(response.stage, 'rehydrate', JSON.stringify(response.flags));
      answer = filled(response); answer.control.completion = 'done';
      response = await runtime.submit(additionalScope, answer);
      assert.equal(response.satisfaction, 'SATISFIED', JSON.stringify(response.flags));
      const graph = await storage.readGraph(scope);
      assert.deepEqual(graph.time_points.map(point => point.id), ['time_point_0001', 'time_point_0002']);
      assert.equal(graph.time_points[0].text, 'Julie  waits\ninside the station.');
      assert.equal(graph.time_points[1].text, source);
      assert.deepEqual(graph.nodes.find(node => node.id === 'character_julie').time_points, ['time_point_0001', 'time_point_0002']);
      assert.equal(await sql('select count(*) from public.sa_sources;'), '2');
    });
    await context.test('concurrent starts reserve separate rows even with identical timestamp and title', async subtest => {
      subtest.mock.method(Date, 'now', () => 1700000000000);
      const responses = await Promise.all([runtime.start(scope, { text: 'first', name: 'collision' }), runtime.start(scope, { text: 'second', name: 'collision' })]);
      subtest.mock.restoreAll();
      assert.notEqual(responses[0].run, responses[1].run);
      assert.equal(await sql("select count(*) from public.sa_runs where name='collision';"), '2');
    });
  } finally {
    if (started) await execute('docker', ['rm', '--force', container]);
  }
});