import test from 'node:test';
import assert from 'node:assert/strict';
import { startBackgroundRun, startIngest, readRun, listRuns, settled, runEvents } from '../../service/sa/runs.mjs';
import { issueJob, submitJob } from '../../service/sa/pass.mjs';
import { openFlags } from '../../service/sa/flags.mjs';
import { isId } from '../../service/sa/ids.mjs';
import { makeDocx } from '../helpers/documents.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';
// WP4: these tests check ingest / loop mechanics on counts written for the legacy 25-token cut; they pin it (SA_SLICER=legacy).
// The boundary cut that new builds use is tested in wp4_reads.test.mjs.
process.env.SA_SLICER = 'legacy';

test('a long tool returns a run id at once; the work finishes in the background; polling sees progress then done', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  let release; const gate = new Promise(r => { release = r; });
  const events = []; const on = e => events.push(e.type); runEvents.on('update', on);
  const started = await startBackgroundRun(store, { project_id, kind: 'slow_job', jobs: 3, work: async ({ progress }) => {
    await progress(1); await gate; await progress(2); return { answer: 42 };
  } });
  assert.equal(started.status, 'running'); assert.equal(started.done, false);
  assert.ok(isId(started.run) && started.run.startsWith('run_'));
  assert.equal((await readRun(store, started.run)).done, false);   // returned before the work ran
  await new Promise(r => setImmediate(r)); await new Promise(r => setImmediate(r));
  assert.equal((await readRun(store, started.run)).job, 1);
  release(); await settled(started.run);
  const done = await readRun(store, started.run);
  assert.deepEqual([done.status, done.done, done.job, done.jobs, done.result], ['done', true, 3, 3, { answer: 42 }]);
  runEvents.off('update', on);
  assert.deepEqual([events[0], events.at(-1)], ['run-start', 'run-finished']);
  assert.deepEqual((await listRuns(store, project_id)).map(r => r.run), [started.run]);
});

test('a failed run is marked failed with a code (never raw text) and raises a flag', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const r = await startBackgroundRun(store, { project_id, kind: 'boom', work: async () => { throw new Error('secret source text leaked?'); } });
  await settled(r.run);
  const read = await readRun(store, r.run);
  assert.deepEqual([read.status, read.error], ['failed', 'INTERNAL_ERROR']);
  const flags = await openFlags(store, project_id);
  assert.deepEqual(flags.map(f => [f.kind, f.node]), [['run_failed', r.run]]);
  assert.doesNotMatch(flags[0].message, /secret/);
  await assert.rejects(readRun(store, 'run_missing'), /NO_SUCH_RUN/);
});

test('ingest upload: run id back at once, then DOCX text in sa_sources and 25-word time points', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const words = Array.from({ length: 30 }, (_, i) => `word${i}`).join(' ');
  const r = await startIngest(store, { project_id, bytes: makeDocx([words]), file_name: 'julie.docx',
    mime_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
  assert.equal((await store.list('sa_sources', { project_id })).length, 0);
  await settled(r.run);
  const done = await readRun(store, r.run);
  assert.deepEqual(done.result, { source_id: 'source_0001', format: 'docx', word_count: 30, time_points: 2, first: 'time_point_0001', last: 'time_point_0002' });
  assert.equal((await store.get('sa_sources', { project_id, id: 'source_0001' })).text, words);
});

test('ingest of an unreadable upload fails the run and raises a source_rejected flag', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const r = await startIngest(store, { project_id, bytes: Buffer.from([0, 159, 146, 150]), file_name: 'x.bin' });
  await settled(r.run);
  assert.equal((await readRun(store, r.run)).error, 'UNSUPPORTED_FILE_TYPE');
  assert.deepEqual((await openFlags(store, project_id)).map(f => f.kind), ['source_rejected']);
});

test('ingest of inline text works the same way', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const r = await startIngest(store, { project_id, text: 'one two three' });
  await settled(r.run);
  assert.equal((await readRun(store, r.run)).result.format, 'text');
});

test('reading a finished ingest never contradicts later canonical graph completion',async()=>{
 const {store,project_id}=await projectWithTimePoints(0);
 const started=await startIngest(store,{project_id,text:'A beginning.'});
 await settled(started.run);
 const before=await readRun(store,started.run);
 assert.equal(before.done,true);
 assert.equal(before.completion_scope,'ingestion');
 assert.equal(before.graph_status,'not_checked');
 assert.equal(Object.hasOwn(before,'graph_done'),false);
 let graph=await issueJob(store,project_id);
 assert.equal(graph.done,false);
 while(!graph.done)graph=(await submitJob(store,{project_id,job:graph.job,forms:{}})).next;
 assert.equal(graph.done,true);
 assert.equal(graph.graph_done,true);
 assert.equal(graph.completion_scope,'graph_workflow');
 const after=await readRun(store,started.run);
 assert.equal(after.done,true);
 assert.equal(after.completion_scope,'ingestion');
 assert.equal(after.graph_status,'not_checked');
 assert.equal(Object.hasOwn(after,'graph_done'),false);
 assert.deepEqual(after,before);
});
