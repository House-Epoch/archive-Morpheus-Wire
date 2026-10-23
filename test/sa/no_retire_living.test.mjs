import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createProject } from '../../service/sa/projects.mjs';
import { currentJob, submitJob, STAGE_FORMS } from '../../service/sa/pass.mjs';
import { INSTR_B } from '../../service/schema_mode.mjs';

const read = n => readFileSync(new URL(`../../skill/prompts/${n}.md`, import.meta.url), 'utf8');

test('prompts: source nodes are never retired or removed; attach under identity (directive 13j)', () => {
  for (const [name, text] of [['cleanup', read('cleanup')], ['living_stage', read('living_stage')], ['rehydrate', read('rehydrate')], ['INSTR_B', INSTR_B]]) {
    assert.match(text, /NEVER RETIRE OR REMOVE SOURCE NODES/, name);
    assert.match(text, /attach it under its identity/, name);
    assert.match(text, /node_retire is only for a node YOU wrote in error that has no source evidence/, name);
  }
  assert.doesNotMatch(read('living_stage'), /replace or delete it/);
  assert.doesNotMatch(read('living_stage'), /merge duplicates/);
});

test('node_retire stays on the cleanup, living_stage and change allow-lists (prompt-only change)', () => {
  for (const s of ['cleanup', 'living_stage', 'change']) assert.ok(STAGE_FORMS[s].includes('node_retire'), s);
});

test('living stage runs once after the L5 windows and satisfied comes only after it completes', async () => {
  const store = createMemoryStore(), project = await createProject(store, { owner_id: 'user_writer', name: 'Living' });
  await store.insert('sa_time_points', { project_id: project.id, id: 'time_point_0001', order: 1, text: 'A beginning.' });
  await store.update('sa_projects', { id: project.id }, { graph_pass: { extract_through: 1, cleanup_through: 1, l5_through: 1 } });
  const before = await currentJob(store, project.id);
  assert.equal(before.done, false);
  assert.equal(before.stage, 'living_stage');
  const r = await submitJob(store, { project_id: project.id, job: before.job, forms: {} });
  assert.equal(r.accepted, true);
  const after = await currentJob(store, project.id);
  assert.equal(after.done, true);
  assert.equal(after.stage, 'satisfied');
});
