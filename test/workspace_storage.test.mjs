// Workspace transactions use disposable PostgreSQL. Core-image integration is tested with the media owner module when available.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { createAuthenticationFixture } from './authentication_fixture.mjs';
import { createStorage } from '../service/storage.mjs';
import { createWorkspaceStorage, createWorkspaceService } from '../service/workspace_storage.mjs';
import { createStoryToolService } from '../service/story_tools.mjs';
import { createPipelineRuntime, buildPipeline } from '../service/pipeline.mjs';
import * as forms from '../service/node_forms.mjs';

const copy = response => structuredClone(response.form);
const fill = (response, name, order, output = 'trailer') => {
  const answer = copy(response); answer.fields.name = name; answer.fields.output = output;
  answer.fields.time_points = order.map(id => answer.choices.time_points.find(choice => choice.time_point_id === id).label).join('\n');
  return answer;
};

test('workspace lifecycle and source append are isolated atomic PostgreSQL operations', { timeout: 180000 }, async context => {
  const fixture = await createAuthenticationFixture();
  const { rpc, query } = fixture;
  const scope = { owner_user_id: fixture.owner_user_id, project_id: fixture.project_id };
  const identity = { owner_user_id: fixture.owner_user_id };
  const storage = createWorkspaceStorage({ rpc, storage: createStorage({ rpc }) });
  const workspaceService = createWorkspaceService({ storage });
  const scheduled = [];
  const runtime = createPipelineRuntime({ storage, forms, schedule: task => scheduled.push(task) });
  const service = createStoryToolService({ storage, workspaceService, runtime });
  const next = workspace_id => service.call('story_atom_change', { project_id: scope.project_id, target: 'workspace', ...(workspace_id ? { workspace_id } : {}) }, identity);
  const submit = answer => service.call('story_atom_change', { project_id: scope.project_id, target: 'workspace', answer }, identity);
  const ready = async run_id => {
    for (let attempt = 0; attempt < 100; attempt++) {
      const run = await storage.readRun({ ...scope, run_id });
      if (run.source_status !== 'preparing') { assert.equal(run.source_status, 'ready', JSON.stringify(run.source_error)); return run; }
      await delay(10);
    }
    assert.fail('background source did not finish');
  };
  try {
    const directory = new URL('../supabase/migrations/', import.meta.url);
    const name = (await readdir(directory)).find(name => name.endsWith('_samo_workspaces.sql'));
    const migration = await readFile(new URL(name, directory), 'utf8');
    await query(migration); await query(migration);
    const sourceScope = { ...scope, run_id: 'run_workspace_source' };
    await storage.openRun({ ...sourceScope, name: 'workspace_source' });
    await storage.completeSource({ ...sourceScope, source_id: 'source_workspace', text: Array.from({ length: 60 }, (_, index) => 'word' + index).join(' '), buildPipeline });
    const order = ['time_point_0002', 'time_point_0001', 'time_point_0002'];
    let first, second;
    await context.test('forms create independent running orders without changing any core row', async () => {
      const before = await storage.readGraph(scope);
      const issued = await next();
      assert.match(issued.instructions, /^OPENING A WORKSPACE/);
      assert.equal(workspaceService.capabilities.style_images_ready, false);
      assert.equal(Object.hasOwn(issued, 'style_images_ready'), false);
      const answer = fill(issued, 'Julie Trailer', order);
      first = (await submit(answer)).workspace;
      assert.equal(first.id, 'workspace_julie_trailer'); assert.equal(first.output, 'trailer');
      assert.deepEqual(first.time_points, order);
      const replay = await submit(answer); assert.equal(replay.replayed, true);
      second = (await submit(fill(await next(), 'Julie Comic', ['time_point_0003'], 'comic'))).workspace;
      assert.deepEqual(await storage.readGraph(scope), before);
      assert.equal((await service.call('story_atom_find', { project_id: scope.project_id, scope: 'workspace' }, identity)).workspaces.length, 2);
    });
    await context.test('owner isolation and immutable template metadata are enforced', async () => {
      await assert.rejects(storage.readWorkspace({ ...scope, owner_user_id: fixture.other_owner_user_id, workspace_id: first.id }), /PROJECT_NOT_FOUND/);
      const issued = await next(first.id), answer = copy(issued);
      answer.choices.time_points[0].time_point_id = 'time_point_9999';
      assert.equal((await submit(answer)).rejected, 'WORKSPACE_FORM_REJECTED');
      await assert.rejects(storage.readWorkspaceForm({ ...scope, owner_user_id: fixture.other_owner_user_id, form_id: issued.form.form_id }), /PROJECT_NOT_FOUND/);
      assert.ok((await storage.readFlags(scope)).some(flag => flag.kind === 'workspace_form'));
    });
    await context.test('concurrent edits use the issued version and exact accepted replay remains stable', async () => {
      const left = copy(await next(first.id)), right = copy(await next(first.id));
      left.fields.output = 'film'; right.fields.output = 'social';
      const results = await Promise.all([submit(left), submit(right)]);
      assert.equal(results.filter(result => result.accepted).length, 1);
      assert.equal(results.filter(result => result.rejected === 'WORKSPACE_VERSION_CONFLICT').length, 1);
      const winner = results[0].accepted ? left : right;
      assert.equal((await submit(winner)).replayed, true);
      const changed = structuredClone(winner); changed.fields.name = 'Changed replay';
      assert.equal((await submit(changed)).rejected, 'SUBMISSION_CONFLICT');
      assert.equal((await storage.readWorkspace({ ...scope, workspace_id: first.id })).version, 2);
    });
    await context.test('new source captures one workspace before background work and appends only there', async () => {
      const result = await service.call('story_atom_add_source', { project_id: scope.project_id, workspace_id: first.id, text: 'Additional source words.' }, identity);
      const reserved = await storage.readRun({ ...scope, run_id: result.run });
      assert.equal(reserved.workspace_id, first.id); assert.equal(reserved.source_status, 'preparing');
      assert.deepEqual((await storage.readWorkspace({ ...scope, workspace_id: first.id })).time_points, order);
      scheduled.shift()(); await ready(result.run);
      assert.deepEqual((await storage.readWorkspace({ ...scope, workspace_id: first.id })).time_points, [...order, 'time_point_0004']);
      assert.deepEqual((await storage.readWorkspace({ ...scope, workspace_id: second.id })).time_points, ['time_point_0003']);
      await storage.completeSource({ ...scope, run_id: result.run, source_id: 'source_' + result.run, text: 'Additional source words.', buildPipeline });
      assert.deepEqual((await storage.readWorkspace({ ...scope, workspace_id: first.id })).time_points, [...order, 'time_point_0004'], 'source-ready replay cannot append twice');
    });
    await context.test('deleting during upload preserves core source and never resurrects its workspace', async () => {
      const result = await runtime.start(scope, { name: 'later_source', workspace_id: second.id, text: 'Core survives deleted workspace.' });
      const before = await storage.readGraph(scope);
      const answer = copy(await next(second.id)); answer.control.operation = 'delete';
      const deleted = await submit(answer); assert.equal(deleted.deleted, true);
      assert.deepEqual(await storage.readGraph(scope), before);
      scheduled.shift()(); await ready(result.run);
      await assert.rejects(storage.readWorkspace({ ...scope, workspace_id: second.id }), /WORKSPACE_NOT_FOUND/);
      assert.equal((await storage.readGraph(scope)).time_points.at(-1).text, 'Core survives deleted workspace.');
      assert.ok((await storage.readFlags(scope)).some(flag => flag.kind === 'workspace_deleted' && flag.target === second.id));
      assert.deepEqual((await storage.readWorkspace({ ...scope, workspace_id: first.id })).time_points, [...order, 'time_point_0004']);
    });
    await context.test('generation context requires a live owned workspace and stays in its running order', async () => {
      const formScope = { ...scope, run_id: 'run_workspace_context' };
      await storage.openFormRun({ ...formScope, name: 'context', pipeline: { kind: 'graph_change', jobs: [{ stage: 'graph_change', time_points: [] }] } });
      await storage.commitForm({ ...formScope, job_index: 0, expected_run_version: 1, nodes: [
        { id: 'genre_drama', kind: 'genre', expected_version: 0, fields: { name: 'drama', description: 'A story about Julie.' }, born_from: [], born_from_pending: false, time_points: [] },
        { id: 'location_unselected', kind: 'location', expected_version: 0, fields: { name: 'unselected' }, born_from: [], born_from_pending: true, time_points: ['time_point_0003'] }
      ] });
      const generation = await storage.readWorkspaceMediaContext({ ...scope, workspace_id: first.id });
      assert.deepEqual(generation.time_points.map(point => point.id), [...order, 'time_point_0004']);
      assert.equal(generation.workspace.id, first.id);
      assert.equal(generation.nodes.some(node => node.id === 'location_unselected'), false);
      await assert.rejects(storage.readWorkspaceMediaContext({ ...scope, workspace_id: second.id }), /WORKSPACE_NOT_FOUND/);
      await assert.rejects(storage.readWorkspaceMediaContext({ ...scope, owner_user_id: fixture.other_owner_user_id, workspace_id: first.id }), /PROJECT_NOT_FOUND/);
    });
    await context.test('source without an active workspace hydrates only the core', async () => {
      const before = await storage.readWorkspace({ ...scope, workspace_id: first.id });
      const result = await service.call('story_atom_add_source', { project_id: scope.project_id, text: 'Core only source.' }, identity);
      scheduled.shift()(); await ready(result.run);
      assert.deepEqual(await storage.readWorkspace({ ...scope, workspace_id: first.id }), before);
      assert.equal((await storage.readGraph(scope)).time_points.at(-1).text, 'Core only source.');
    });
    await context.test('workspace tables and RPCs remain private to server identity', async () => {
      for (const role of ['anon', 'authenticated']) {
        await assert.rejects(query('select * from public.sa_workspace_forms;', role), /permission denied/);
        await assert.rejects(query("select public.sa_list_workspaces('" + scope.owner_user_id + "','" + scope.project_id + "');", role), /permission denied/);
      }
    });
  } finally { await fixture.close(); }
});
