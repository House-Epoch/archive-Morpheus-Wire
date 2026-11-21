import test from 'node:test';
import assert from 'node:assert/strict';
import { stagedSourceBuild } from './pregraph-resume.mjs';

// Staging-first routing (audit #5): only a build that ingests source material stages. Continuations of a graph
// that already exists (project only, retries) keep building where that graph already lives.
test('stagedSourceBuild: new projects and source text stage; continuations and retries do not', () => {
  assert.equal(stagedSourceBuild({ name: 'Julie', text: 'A script.' }), true, 'a new project from text stages');
  assert.equal(stagedSourceBuild({ name: 'Julie', sample: 'julie' }), true, 'a new project from a sample stages');
  assert.equal(stagedSourceBuild({ project_id: 'project_open', text: 'A script into an empty project.' }), true, 'text into an empty canonical stages');
  assert.equal(stagedSourceBuild({ project_id: 'project_open' }), false, 'a project-only continuation builds where the graph lives');
  assert.equal(stagedSourceBuild({ project_id: 'project_open', retry_task_key: 'a'.repeat(64) }), false, 'a task retry targets the project it names');
  assert.equal(stagedSourceBuild({}), false, 'nothing to ingest, nothing to stage');
});
