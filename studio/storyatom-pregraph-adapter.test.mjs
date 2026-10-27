import test from 'node:test';
import assert from 'node:assert/strict';
import { readStoryAtomBuild, startStoryAtomBuild } from './storyatom-pregraph-adapter.mjs';

test('Studio adapter uses only Story Atom start and durable status tools', async () => {
  const calls = [];
  const client = { call: async (name, args) => {
    calls.push([name, args]);
    if (name === 'story_atom_pregraph_start') return { structuredContent: { project_id: 'project_fixture', run: 'run_fixture', status: 'running' } };
    return { structuredContent: { project_id: 'project_fixture', run: 'run_fixture', status: 'done', done: true, graph_status: 'satisfied' } };
  } };
  const started = await startStoryAtomBuild(client, 'project_fixture');
  const status = await readStoryAtomBuild(client, started.run);
  assert.equal(status.graph_status, 'satisfied');
  assert.deepEqual(calls, [
    ['story_atom_pregraph_start', { project_id: 'project_fixture' }],
    ['story_atom_run', { run: 'run_fixture' }],
  ]);
});

test('Studio adapter rejects an ambiguous or failed Story Atom response', async () => {
  await assert.rejects(startStoryAtomBuild({ call: async () => ({ isError: true }) }, 'project_fixture'), /start_failed/);
  await assert.rejects(startStoryAtomBuild({ call: async () => ({ structuredContent: { run: 'run_fixture' } }) }, 'project_fixture'), /invalid_reply/);
  await assert.rejects(readStoryAtomBuild({ call: async () => ({ structuredContent: { run: 'other_run', project_id: 'project_fixture' } }) }, 'run_fixture'), /invalid_reply/);
});
