// SA-2: the fix list of review_sa1.md, items 1-9, one test (or more) each.
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitForm, buildForm } from '../../service/sa/forms.mjs';
import { validateNode, loadGraph } from '../../service/sa/validator.mjs';
import { markLivingStageComplete } from '../../service/sa/projects.mjs';
import { openFlags, raiseFlag, noticeCounts } from '../../service/sa/flags.mjs';
import { nodeId, isId } from '../../service/sa/ids.mjs';
import { kindFromId } from '../../service/sa/level_dag.mjs';
import { startBackgroundRun, sweepInterruptedRuns, readRun, settled, runEvents } from '../../service/sa/runs.mjs';
import { addSource, segmentSource } from '../../service/sa/sources.mjs';
import { docxToText } from '../../service/docx.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { makeDocx } from '../helpers/documents.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const at = ['time_point_0001'];

test('fix 1: marking the living stage complete re-validates nodes written earlier and flags each problem once', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await submitForm(store, { project_id, kind: 'goals', entries: [{ name: 'Escape', time_points: at }] });                       // empty born_from
  await submitForm(store, { project_id, kind: 'era', entries: [{ name: 'Gilded', born_from: ['time_story'], time_points: at }] }); // pending parent
  const before = (await openFlags(store, project_id)).length;
  const { validation } = await markLivingStageComplete(store, project_id);
  assert.deepEqual(validation.problems.map(p => [p.node, p.kind]).sort(), [['era_gilded', 'missing_born_from'], ['goal_escape', 'missing_born_from']]);
  // WP4: goal_escape's empty born_from is a counted notice (stored nothing); era_gilded's missing parent is still a stored flag
  const after = await openFlags(store, project_id);
  assert.equal(after.length, before + 1);
  assert.ok(after.some(f => f.kind === 'missing_born_from' && f.node === 'era_gilded'));
  assert.ok(!after.some(f => f.node === 'goal_escape'));
  assert.equal((await noticeCounts(store, project_id)).pending_born_from.nodes, 1);
  // re-running (REHYDRATE / migration) does not raise the same open flag twice
  await markLivingStageComplete(store, project_id);
  assert.equal((await openFlags(store, project_id)).length, before + 1);
});

test('fix 1: a clean graph passes the living stage with zero rejects', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  await submitForm(store, { project_id, kind: 'time', entries: [{ name: 'Story', time_points: at }] });
  await submitForm(store, { project_id, kind: 'era', entries: [{ name: 'Gilded', born_from: ['time_story'], time_points: at }] });
  const { validation } = await markLivingStageComplete(store, project_id);
  assert.deepEqual(validation.problems, []);
  assert.equal(validation.checked, 2);
});

test('fix 2: node ids never read as another kind or as a time point', () => {
  assert.equal(nodeId('characters', 'Interior Bob'), 'character_named_interior_bob');
  assert.equal(kindFromId('character_named_interior_bob'), 'characters');
  assert.equal(nodeId('narratives', 'Voice of God'), 'narrative_named_voice_of_god');
  assert.equal(nodeId('time', 'Point 3'), 'time_named_point_3');
  assert.equal(nodeId('time', 'Of Day'), 'time_named_of_day');
  assert.equal(nodeId('time_of_day', 'Night'), 'time_of_day_night');
  assert.equal(nodeId('characters', 'Evan Mercer'), 'character_evan_mercer');
  assert.equal(kindFromId('time_point_0001'), null);
  for (const [k, n] of [['characters', 'Interior'], ['time', 'Point'], ['locations', 'x'], ['props', 'Interior Bob']]) {
    const id = nodeId(k, n); assert.ok(isId(id)); assert.equal(kindFromId(id), k, id);
  }
});

test('fix 2: a time point id in born_from is always rejected (time points go in time_points[])', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const graph = await loadGraph(store, project_id);
  const v = validateNode({ id: 'era_gilded', kind: 'era', born_from: ['time_point_0001'], time_points: at }, graph, { pendingAllowed: true });
  assert.deepEqual(v.problems.map(p => p.kind), ['disallowed_born_from']);
  assert.match(v.problems[0].message, /time points are roots/);
  const r = await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Interior Bob', time_points: at }] });
  assert.deepEqual(r.written.map(w => w.node), ['character_named_interior_bob']);
  // a pending parent named like a character_interior is read as that kind, so the edge is checked correctly
  const goal = await submitForm(store, { project_id, kind: 'goals', entries: [{ name: 'Win', born_from: ['character_named_interior_bob'], time_points: at }] });
  assert.equal(goal.written.length, 1);
});

test('fix 3: flags carry `node`, as in the FLAG FORM and the raise_flag handoff', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const f = await raiseFlag(store, { project_id, kind: 'provider_failure', node: 'character_evan_mercer', message: 'boom' });
  assert.equal(f.node, 'character_evan_mercer');
  assert.equal('target' in f, false);
});

test('fix 4: a store failure inside a background run never rejects unhandled; the startup sweep fails + flags it', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const unhandled = []; const onUnhandled = e => unhandled.push(e); process.on('unhandledRejection', onUnhandled);
  const events = []; const onEvent = e => events.push(e); runEvents.on('update', onEvent);
  let broken = false;
  const flaky = { ...store, update: (...a) => (broken ? Promise.reject(new Error('STORE_ERROR')) : store.update(...a)),
    insert: (...a) => (broken && a[0] === 'sa_flags' ? Promise.reject(new Error('STORE_ERROR')) : store.insert(...a)) };
  const r = await startBackgroundRun(flaky, { project_id, kind: 'ingest_source', work: async () => { broken = true; throw new Error('STORE_ERROR'); } });
  await settled(r.run);
  await new Promise(res => setImmediate(res));
  process.off('unhandledRejection', onUnhandled); runEvents.off('update', onEvent);
  assert.deepEqual(unhandled, []);
  assert.ok(events.some(e => e.type === 'run-store-error' && e.run === r.run));
  assert.equal((await readRun(store, r.run)).status, 'running');   // its final write could not land
  // the store is back: the sweep at startup marks it interrupted and raises a flag
  assert.deepEqual(await sweepInterruptedRuns(store), [r.run]);
  const read = await readRun(store, r.run);
  assert.deepEqual([read.status, read.error], ['failed', 'RUN_INTERRUPTED']);
  assert.deepEqual((await openFlags(store, project_id)).map(f => [f.kind, f.node]), [['run_interrupted', r.run]]);
  assert.deepEqual(await sweepInterruptedRuns(store), []);
});

test('fix 4: the sweep leaves runs this process is still running alone', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  let release; const gate = new Promise(res => { release = res; });
  const r = await startBackgroundRun(store, { project_id, kind: 'slow', work: () => gate });
  assert.deepEqual(await sweepInterruptedRuns(store), []);
  release(); await settled(r.run);
  assert.equal((await readRun(store, r.run)).status, 'done');
});

test('fix 5: segmenting the same source twice adds nothing; two sources at once get distinct numbers', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const fifty = Array.from({ length: 50 }, (_, i) => `w${i}`).join(' ');
  const a = await addSource(store, { project_id, text: fifty }), b = await addSource(store, { project_id, text: fifty + ' more' });
  const first = await segmentSource(store, project_id, a.id);
  assert.deepEqual(await segmentSource(store, project_id, a.id), first);
  const [x, y] = await Promise.all([segmentSource(store, project_id, b.id), segmentSource(store, project_id, a.id)]);
  assert.deepEqual(y, first);
  assert.deepEqual(x, ['time_point_0003', 'time_point_0004', 'time_point_0005']);
  assert.equal((await store.list('sa_time_points', { project_id })).length, 5);
});

test('fix 5: a failed segmentation leaves no half-cut source behind', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const src = await addSource(store, { project_id, text: Array.from({ length: 75 }, (_, i) => `w${i}`).join(' ') });
  let n = 0;
  const failing = { ...store, insert: (t, row) => (t === 'sa_time_points' && ++n === 3 ? Promise.reject(new Error('STORE_ERROR')) : store.insert(t, row)) };
  await assert.rejects(segmentSource(failing, project_id, src.id), /STORE_ERROR/);
  assert.equal((await store.list('sa_time_points', { project_id })).length, 0);
  assert.equal((await segmentSource(store, project_id, src.id)).length, 3);
});

test('fix 7: the location interior/exterior field is interior_exterior (not the L2 kind name setting)', () => {
  const f = buildForm('locations');
  assert.deepEqual(f.fields.interior_exterior.enum, ['interior', 'exterior']);
  assert.equal(f.fields.setting, undefined);
});

test('fix 9: a numeric entity outside Unicode is DOCX_PARSE_FAILED, not a bare RangeError', () => {
  assert.throws(() => docxToText(makeDocx(['bad &#99999999; entity'])), { message: 'DOCX_PARSE_FAILED' });
  assert.throws(() => docxToText(makeDocx(['bad &#x110000; entity'])), { message: 'DOCX_PARSE_FAILED' });
  assert.equal(docxToText(makeDocx(['ok &#233; &#x41;'])), 'ok é A');
});

test('a new source after the living stage re-opens it for the new time points', async () => {
  const { startIngest } = await import('../../service/sa/runs.mjs');
  const store = createMemoryStore();
  const { project_id } = await projectWithTimePoints(1, store);
  await markLivingStageComplete(store, project_id);
  const r = await startIngest(store, { project_id, text: 'new words arrive here' });
  await settled(r.run);
  assert.equal((await store.get('sa_projects', { id: project_id })).living_stage_completed_at, null);
});
