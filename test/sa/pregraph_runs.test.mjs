import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool, TOOLS } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

test('Story Atom exposes an owner-scoped durable pregraph run and truthful canonical status', async () => {
  const { store, user, project_id } = await projectWithTimePoints(1);
  const config = {
    provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0,
    callModel: async () => ({ text: '{"action":"A person waits."}', input: 1, output: 1 }),
  };
  const ctx = { store, deps: { pregraphConfig: config } };
  assert.ok(TOOLS.some(tool => tool.name === 'story_atom_pregraph_start'));

  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_pregraph_start', { project_id }), /NO_SUCH_PROJECT/);
  assert.equal((await store.list('sa_runs')).length, 0, 'unauthorized start creates no run row');

  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  assert.equal(started.status, 'running');
  assert.equal(started.project_id, project_id);
  const initial = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.equal(initial.kind, 'pregraph_build');
  assert.equal(initial.completion_scope, 'graph_workflow');
  await settled(started.run);

  const final = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.equal(final.done, true);
  assert.equal(final.status, 'done');
  assert.equal(final.result.completion_scope, 'graph_workflow');
  assert.equal(final.graph_status, 'satisfied', 'graph success comes from Story Atom canonical readback');
  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_run', { run: started.run }), /NO_SUCH_RUN/);
});
