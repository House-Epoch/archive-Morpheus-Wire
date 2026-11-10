import test from 'node:test';
import assert from 'node:assert/strict';
import { normName } from './windows.mjs';
import { CONFIG, providerReady, usageFromMetrics, idsIn, answerOf, notesForMisfits, stage1Forms, refused, countOf, receiptOf, runPregraph } from './pregraph.mjs';

test('normName matches Story Atom normalisation; config and helpers', () => {
  assert.equal(normName('  Evan   MERCER '), 'evan mercer');
  assert.equal(normName('Ｅvan'), 'evan');
  assert.equal(CONFIG.stage1Effort, process.env.PREGRAPH_STAGE1_EFFORT || 'low');
  assert.equal(CONFIG.stage1MaxTokens, 0);   // no output cap by default (Nik 2026-11-02)
  assert.equal(CONFIG.repairMaxTokens, 0);
  assert.ok(!('stage2Parallel' in CONFIG) && !('windowTokens' in CONFIG));
  assert.equal(providerReady({ provider: 'openai', openaiKey: '' }).missing_key_name, 'OPENAI_API_KEY');
  assert.equal(providerReady({ provider: 'replicate', replicateToken: 'x' }).ok, true);
  assert.deepEqual(usageFromMetrics({ input_token_count: 5, output_token_count: 2 }), { input: 5, output: 2 });
  assert.deepEqual(usageFromMetrics({ token_input_count: 7, token_output_count: 1 }), { input: 7, output: 1 });
  assert.deepEqual(idsIn({ time_points: 'time_point_0002..time_point_0003' }), ['time_point_0002', 'time_point_0003']);
});

test('answerOf reads the first JSON object, ignoring fences and reasoning', () => {
  assert.deepEqual(answerOf('<think>x {</think>```json\n{"a":[1,{"b":"}"}]}\n``` trailing {"c":1}'), { a: [1, { b: '}' }] });
  assert.throws(() => answerOf('nothing'), /no JSON/);
  assert.throws(() => answerOf('{"a":'), /not closed/);
});

test('notesForMisfits: stage 1 entries keep name/time_points; unknown keys and enum misses go to notes', () => {
  const fields = { name: {}, time_points: {}, appearance: { type: 'text' }, interior_exterior: { type: 'enum', enum: ['interior', 'exterior'] } };
  const e = notesForMisfits({ name: 'Bar', time_points: ['t1'], appearance: 'dim', mood: 'tense', interior_exterior: 'both' }, fields);
  assert.deepEqual(e, { name: 'Bar', time_points: ['t1'], appearance: 'dim', notes: 'mood: tense\ninterior_exterior: both' });
  assert.deepEqual(notesForMisfits({ name: 'X', mood: 'y' }, null), { name: 'X', mood: 'y' });
  const f = stage1Forms({ characters: [{ name: 'Ann', appearance: 'tall', aura: 'blue' }] }, 'time_point_0001', {}, null, { characters: fields });
  assert.deepEqual(f.characters, [{ name: 'Ann', appearance: 'tall', time_points: ['time_point_0001'], notes: 'aura: blue' }]);
});

test('refused / countOf / receiptOf: rejected entries are counted, never success', () => {
  assert.equal(refused({ isError: true }), true);
  assert.equal(refused({ structuredContent: { accepted: false } }), true);
  assert.equal(refused({ structuredContent: { accepted: true } }), false);
  assert.equal(countOf({ structuredContent: { last_submit: { rejected_total: 3 } } }), 3);
  assert.equal(countOf({ structuredContent: { rejected: [1, 2] } }), 2);
  assert.equal(countOf({ structuredContent: {} }), 0);
  assert.deepEqual(receiptOf({ structuredContent: { last_submit: { written: 4 } } }), { written: 4 });
});

const sc = x => ({ structuredContent: x });
const isStage1 = a => /^Go through|STORY ATOM SCHEMA - TIME GRAPH/.test(a.system);

test('runPregraph (fake Story Atom, fake model): fan-out Stage 1 written in job order, then Binding, then empty close-out submits', async () => {
  const tps = [1, 2, 3].map(i => ({ time_point: 'time_point_000' + i, order: i, text: `text of point ${i}` }));
  const extractJob = i => ({ stage: 'extract', job: 'extract_' + i, time_points: `time_point_000${i}..time_point_000${i}`, instructions: 'extract it', forms: { characters: { fields: { name: {} }, known_nodes: i > 1 ? [{ node: 'character_ann', name: 'Ann', version: 1 }] : [] }, time_point: { fields: {} } } });
  const later = [
    { stage: 'cleanup', job: 'cleanup_1', time_points: 'time_point_0001..time_point_0003', instructions: 'CLEANUP-INSTRUCTIONS-XYZ', source: 'src', forms: { characters: { fields: { name: {} } } }, option_lists: {} },
    { stage: 'l5_pass', job: 'l5_1', instructions: 'L5-INSTRUCTIONS', forms: { characters: { fields: { name: {} } } } },
    { stage: 'living_stage', job: 'living_1', instructions: 'LIVING-INSTRUCTIONS', forms: { characters: { fields: { name: {} } } } },
  ];
  const queue = [extractJob(1), extractJob(2), extractJob(3), ...later];
  let cursor = 0;
  const submits = [], names = [];
  const client = { call: async (name, a) => {
    names.push(name);
    if (name === 'story_atom_next') return cursor < queue.length ? sc(queue[cursor]) : sc({ stage: 'repair', forms: {}, validation: { problems: [{ kind: 'missing_born_from' }, { kind: 'missing_born_from' }, { kind: 'missing_born_from', no_candidates: true }, { kind: 'invalid_form' }] } });
    if (name === 'story_atom_projects') return sc({ time_points: 3 });
    if (name === 'story_atom_source') return sc({ source: [...tps].reverse() });
    if (name === 'story_atom_submit') {
      submits.push(a); cursor++;
      return sc({ accepted: true, last_submit: { written: 1 } });
    }
    if (name === 'story_atom_graph') return sc({ nodes: [], edges: [] });
    if (name === 'story_atom_change') return sc({ written: 0 });
    throw new Error('unexpected ' + name);
  } };
  const calls = [];
  const config = { ...CONFIG, replicateToken: 'k', provider: 'replicate', parallel: 8, stage1Batch: 1, callModel: async a => {
    calls.push(a);
    if (isStage1(a)) {
      const n = Number(a.prompt.match(/time_point_000(\d)/)[1]);
      await new Promise(r => setTimeout(r, (4 - n) * 25));   // later points answer first
      return { text: JSON.stringify({ characters: ['Ann'], action: 'act ' + n }), input: 100, output: 12 };
    }
    return { text: JSON.stringify({ forms: { characters: [{ name: 'Z' }] } }), input: 500, output: 40, reasoning: 20 };
  } };
  const rows = [];
  const r = await runPregraph({ client, project: 'p', record: e => rows.push(e), config });
  assert.equal(r.done, true);
  assert.equal(r.story_atom_stage, 'repair');
  assert.deepEqual(r.validator, { missing_born_from: 2, missing_born_from_no_parent_nodes: 1, invalid_form: 1 });
  assert.deepEqual(submits.map(s => s.job), ['extract_1', 'extract_2', 'extract_3', 'cleanup_1', 'l5_1', 'living_1']);
  // Ann is created once (first job), referenced by name afterwards; actions written per point
  assert.equal(submits[0].forms.characters.length, 1);
  assert.ok(!submits[1].forms.characters && !submits[2].forms.characters);
  assert.deepEqual(submits.slice(0, 3).map(s => s.forms.time_point[0].action), ['act 1', 'act 2', 'act 3']);
  assert.ok(!('action' in submits[0].forms), 'action form not offered by the job');
  // After Stage 1: Binding (an empty graph here, so no model call), then the cursor walked to the end with empty submits
  assert.equal(calls.filter(c => !isStage1(c)).length, 0, 'no model call after Stage 1 on an empty graph');
  assert.ok(submits.slice(3).every(s => Object.keys(s.forms).length === 0), 'close-out submits carry no forms');
  assert.equal(calls.filter(c => isStage1(c)).length, 3);
  assert.ok(names.includes('story_atom_graph') && !names.includes('story_atom_window'));
  assert.equal(rows.filter(x => x.stage === 'stage1').length, 3);
  assert.equal(rows.filter(x => x.kind === 'stage1_submit').length, 3);
  assert.ok(rows.some(x => x.kind === 'stage1_summary'));
  assert.ok(rows.some(x => x.kind === 'stage2_mode_done' && x.mode === 'binding'));
  assert.deepEqual(rows.filter(x => x.kind === 'stage2_closeout').map(x => x.job), ['cleanup_1', 'l5_1', 'living_1']);
  const sub = rows.find(x => x.kind === 'stage1_submit');
  assert.deepEqual(sub.offered, Object.keys(extractJob(1).forms));
  assert.ok(sub.forms.time_point && sub.receipt.written === 1);
});

test('runPregraph: repeated dialogue = one node each; same character in two time points of a job merges time_points; done:true satisfied ends the run; receipt keeps rejected reasons', async () => {
  const tps = [1, 2].map(n => ({ time_point: 'time_point_000' + n, order: n, text: 't' + n }));
  const job = { stage: 'extract', job: 'extract_1', time_points: 'time_point_0001..time_point_0002',
    forms: { characters: { known_nodes: [] }, dialogue: { known_nodes: [{ name: 'Go.' }] }, time_point: {} } };
  const submits = [];
  const client = { call: async (name, a) => {
    if (name === 'story_atom_next') return sc(submits.length ? { done: true, stage: 'satisfied', validation: { problems: [{ kind: 'x' }] } } : job);
    if (name === 'story_atom_projects') return sc({ time_points: 2 });
    if (name === 'story_atom_source') return sc({ source: tps });
    if (name === 'story_atom_submit') { submits.push(a); return sc({ accepted: true, last_submit: { written: 3, rejected: [{ kind: 'dialogue', reason: 'BAD' }] } }); }
    throw new Error('unexpected ' + name);
  } };
  const config = { ...CONFIG, replicateToken: 'k',  provider: 'replicate', stage1Batch: 1, callModel: async () => ({ text: '{"characters":["Ann"],"dialogue":["Go.","Go."]}', input: 1, output: 1 }) };
  const rows = [];
  const r = await runPregraph({ client, project: 'p', record: e => rows.push(e), config });
  assert.equal(r.done, true);
  assert.equal(r.story_atom_stage, 'satisfied');
  assert.deepEqual(r.validator, { x: 1 });
  assert.deepEqual(submits[0].forms.characters, [{ name: 'Ann', time_points: ['time_point_0001', 'time_point_0002'] }]);
  assert.equal(submits[0].forms.dialogue.length, 4);
  const sub = rows.find(x => x.kind === 'stage1_submit');
  assert.equal(sub.receipt.rejected[0].reason, 'BAD');
  assert.deepEqual(sub.offered, ['characters', 'dialogue', 'time_point']);
});

test('runPregraph: stage1Only stops after the extract jobs; a refused extract submit blocks', async () => {
  const tps = [{ time_point: 'time_point_0001', order: 1, text: 'hello' }];
  const job = { stage: 'extract', job: 'extract_1', time_points: 'time_point_0001..time_point_0001', forms: { characters: { known_nodes: [] }, time_point: {} } };
  let refuse = false, at = 0;
  const client = { call: async name => {
    if (name === 'story_atom_next') return sc(at ? { stage: 'cleanup', job: 'c', forms: {} } : job);
    if (name === 'story_atom_projects') return sc({ time_points: 1 });
    if (name === 'story_atom_source') return sc({ source: tps });
    if (name === 'story_atom_submit') { at++; return refuse ? { isError: true, content: [{ text: 'bad' }] } : sc({ accepted: true }); }
    throw new Error('unexpected ' + name);
  } };
  const config = { ...CONFIG, replicateToken: 'k',  provider: 'replicate', callModel: async () => ({ text: '{"characters":["Ann"]}', input: 1, output: 1 }) };
  const ok = await runPregraph({ client, project: 'p', stage1Only: true, config });
  assert.equal(ok.stage1_done, true);
  assert.equal(ok.stage1.calls, 1);
  at = 0; refuse = true;
  const bad = await runPregraph({ client, project: 'p', config });
  assert.equal(bad.blocked, true);
});

test('runPregraph: a refused close-out submit is recorded as given, never re-submitted, and blocks the run (13d)', async () => {
  const job = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: { characters: { fields: { name: {} } } } };
  const submits = [];
  const client = { call: async (name, a) => {
    if (name === 'story_atom_next') return sc(job);
    if (name === 'story_atom_submit') { submits.push(a); return { isError: true, content: [{ text: 'FORMS_MUST_BE_AN_OBJECT' }] }; }
    if (name === 'story_atom_graph') return sc({ nodes: [], edges: [] });
    if (name === 'story_atom_change') return sc({ written: 0 });
    throw new Error('unexpected ' + name);
  } };
  const config = { ...CONFIG, replicateToken: 'k',  provider: 'replicate', callModel: async () => ({ text: '{}', input: 5, output: 5 }) };
  const rows = [];
  const r = await runPregraph({ client, project: 'p', record: e => rows.push(e), config });
  assert.equal(r.blocked, true);
  assert.equal(submits.length, 1, 'exactly one submit, no retry');
  assert.deepEqual(submits[0].forms, {});
  const row = rows.find(x => x.kind === 'stage2_closeout' && x.job === 'cleanup_1');
  assert.equal(row.refused, true);
  assert.match(row.refusal, /FORMS_MUST_BE_AN_OBJECT/);
});

test('runPregraph: a failed Binding task blocks before cursor close-out', async () => {
  const job = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: {} };
  const submits = [];
  const client = { call: async (name, a) => {
    if (name === 'story_atom_next') return sc(job);
    if (name === 'story_atom_graph') return sc({ nodes: [], edges: [] });
    if (name === 'story_atom_change') return sc({ written: 0 });
    if (name === 'story_atom_submit') { submits.push(a); return sc({ accepted: true }); }
    throw new Error('unexpected ' + name);
  } };
  const failure = { task_key: 'a'.repeat(64), generation: 0, attempts: 2, total_attempts: 2, state: 'failed', error: 'provider unavailable' };
  const config = { ...CONFIG, replicateToken: 'k', provider: 'replicate', callModel: async () => ({ text: '{}', input: 1, output: 1 }),
    providerTaskLedger: { failures: async () => [failure] } };
  const r = await runPregraph({ client, project: 'p', config });
  assert.equal(r.blocked, true);
  assert.equal(r.stage, 'binding_retry_required');
  assert.deepEqual(r.provider_task_failures, [failure]);
  assert.equal(submits.length, 0, 'no close-out work after a failed binding task');
});

// INTERNAL_ERROR on submit = transport recovery: cursor moved -> write landed; unmoved -> same forms once; twice -> blocked.
const internalError = () => ({ isError: true, structuredContent: { accepted: false, code: 'INTERNAL_ERROR' }, content: [{ text: 'The document could not be processed...' }] });
const recoveryRun = async (nexts, submitReplies) => {
  const j1 = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: { characters: { fields: { name: {} } } } };
  const submits = [], events = [], rows = [];
  let n = 0, s = 0;
  const client = { call: async (name, a) => {
    if (name === 'story_atom_next') return sc(typeof nexts === 'function' ? nexts(submits) : nexts[Math.min(n++, nexts.length - 1)] ?? j1);
    if (name === 'story_atom_submit') { submits.push(a); const x = submitReplies[Math.min(s++, submitReplies.length - 1)]; if (x instanceof Error) throw x; return x; }
    if (name === 'story_atom_graph') return sc({ nodes: [], edges: [] });
    if (name === 'story_atom_change') return sc({ written: 0 });
    throw new Error('unexpected ' + name);
  } };
  const config = { ...CONFIG, replicateToken: 'k',  provider: 'replicate', recoverWaitMs: 30, recoverLostWaitMs: 30, recoverPollMs: 10, callModel: async () => ({ text: '{"characters":[{"name":"Z"}]}', input: 5, output: 5 }) };
  const r = await runPregraph({ client, project: 'p', report: e => events.push(e), record: e => rows.push(e), config });
  return { r, submits, events, rows };
};

test('runPregraph: INTERNAL_ERROR then next moved on -> write landed, run continues and ends done', async () => {
  const j1 = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: { characters: { fields: { name: {} } } } };
  const j2 = { stage: 'cleanup', job: 'cleanup_2', instructions: 'C', forms: { characters: { fields: { name: {} } } } };
  const { r, submits, events, rows } = await recoveryRun([j1, j2, { done: true, stage: 'satisfied' }], [internalError(), sc({ accepted: true, next: { done: true } })]);
  assert.equal(r.done, true);
  assert.deepEqual(submits.map(x => x.job), ['cleanup_1', 'cleanup_2'], 'no resubmit of the landed job');
  assert.ok(events.some(e => e.type === 'internal_error_recovered' && e.job === 'cleanup_1'));
  assert.equal(rows.find(x => x.kind === 'stage2_closeout' && x.job === 'cleanup_1').recovered, true);
});

test('runPregraph: INTERNAL_ERROR, cursor unchanged -> same forms resubmitted once and the run continues', async () => {
  const j1 = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: { characters: { fields: { name: {} } } } };
  const { r, submits } = await recoveryRun(sub => (sub.length >= 2 ? { done: true, stage: 'satisfied' } : j1), [internalError(), sc({ accepted: true })]);
  assert.equal(r.done, true);
  assert.equal(submits.length, 2);
  assert.deepEqual(submits[1], submits[0], 'identical forms');
});

test('runPregraph: INTERNAL_ERROR, the late write lands while waiting -> no resubmit', async () => {
  const j1 = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: { characters: { fields: { name: {} } } } };
  const { r, submits, events } = await recoveryRun([j1, j1, j1, { done: true, stage: 'satisfied' }], [internalError()]);
  assert.equal(r.done, true);
  assert.equal(submits.length, 1, 'the landed job is not submitted again');
  assert.ok(events.some(e => e.type === 'internal_error_recovered'));
});

test('runPregraph: INTERNAL_ERROR twice -> blocked, no third submit', async () => {
  const j1 = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: { characters: { fields: { name: {} } } } };
  const { r, submits } = await recoveryRun([j1], [internalError()]);
  assert.equal(r.blocked, true);
  assert.equal(submits.length, 2);
});

test('runPregraph: submit answer lost to a timeout, the write landed -> no resubmit, run continues', async () => {
  const j1 = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: { characters: { fields: { name: {} } } } };
  const { r, submits, events } = await recoveryRun([j1, j1, { done: true, stage: 'satisfied' }], [new Error('The operation was aborted due to timeout')]);
  assert.equal(r.done, true);
  assert.equal(submits.length, 1, 'never written twice');
  assert.ok(events.some(e => e.type === 'submit_answer_lost') && events.some(e => e.type === 'internal_error_recovered'));
});

test('runPregraph: a submit error that is not a lost answer still fails the run', async () => {
  await assert.rejects(recoveryRun([{ stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: {} }], [new Error('boom')]), /boom/);
});

const batchHarness = async ({ failOnce = [], loseFirst = false, loseCount = loseFirst ? 1 : 0, saveMs = 30, extra = {} } = {}) => {
  const tps = [1, 2, 3, 4, 5, 6].map(i => ({ time_point: 'time_point_000' + i, order: i, text: `text of point ${i}` }));
  const job = { stage: 'extract', job: 'extract_time_point_0001', time_points: 'time_point_0001..time_point_0004', windows: { size: 4, total: 2, staged: 0, open: ['extract_time_point_0001', 'extract_time_point_0005'] },
    instructions: 'extract it', forms: { characters: { fields: { name: {} }, known_nodes: [] }, time_point: { fields: {} } } };
  const log = [], submits = [], saved = new Set(), names = [];
  let lost = loseCount;
  const client = { call: async (name, a) => {
    names.push(name);
    if (name === 'story_atom_next') return sc(saved.size === tps.length ? { done: true, stage: 'satisfied', validation: { problems: [] } } : job);
    if (name === 'story_atom_projects') return sc({ time_points: tps.length });
    if (name === 'story_atom_source') return sc({ source: [...tps].reverse() });
    if (name === 'story_atom_submit') {
      submits.push(a); log.push('submit:' + a.batch_time_points.join(','));
      await new Promise(r => setTimeout(r, saveMs));
      const fresh = a.batch_time_points.filter(id => !saved.has(id));
      fresh.forEach(id => saved.add(id));
      if (lost > 0) { lost--; throw new Error('The operation was aborted due to timeout'); }
      const all = saved.size === tps.length;
      return sc({ accepted: true, batch: true, saved: fresh.length, ...(fresh.length ? {} : { already_applied: true }), last_submit: { written: fresh.length },
        next: all ? { done: true, stage: 'satisfied' } : job });
    }
    if (name === 'story_atom_change' || name === 'story_atom_graph') return sc({ written: 0, nodes: [], edges: [] });
    throw new Error('unexpected ' + name);
  } };
  const tries = {};
  const config = { ...CONFIG, replicateToken: 'k', provider: 'replicate', parallel: 0, stage1Batch: 1, stage1Retries: 2, resubmitBaseMs: 1, ...extra, callModel: async a => {
    const n = Number(a.prompt.match(/time_point_000(\d)/)[1]);
    tries[n] = (tries[n] || 0) + 1;
    await new Promise(r => setTimeout(r, n * 15));
    log.push('model' + n);
    if (failOnce.includes(n) && tries[n] === 1) throw new Error('model down');   // not a transport error: stage1Call does not retry it itself
    return { text: JSON.stringify({ characters: ['Ann'], action: 'act ' + n }), input: 100, output: 12 };
  } };
  const events = [], rows = [];
  const r = await runPregraph({ client, project: 'p', record: e => rows.push(e), report: e => events.push(e), config });
  return { r, submits, saved, tries, events, rows, log, names, tps };
};

test('Time Graph batch save: successful points persist while a failed point blocks downstream work', async () => {
  const h = await batchHarness({ failOnce: [2] });
  const sent = h.submits.flatMap(x => x.batch_time_points);
  assert.equal(sent.length, 5, 'failed point is never submitted with empty forms');
  assert.equal(new Set(sent).size, 5, 'successful points are each saved once');
  assert.ok(!sent.includes('time_point_0002'));
  assert.equal(h.r.blocked, true);
  assert.ok(h.events.some(e => e.type === 'stage1_blocked'));
  assert.ok(!h.events.some(e => e.type === 'stage2_mode'), 'binding waits for the incomplete Stage 1 task');
  assert.ok(h.submits.length < 6, 'answers that arrive during a save ride in the next batch: ' + h.submits.length + ' submits');
  assert.ok(h.submits.some(x => x.batch_time_points.length > 1));
  assert.ok(h.log.indexOf('submit:time_point_0001') >= 0 && h.log.indexOf('submit:time_point_0001') < h.log.indexOf('model6'), 'the first batch is saved before the last call is back');
  assert.ok(h.submits.every(x => !x.all_windows && x.job === 'extract_time_point_0001'));
  assert.deepEqual(h.tries, { 1: 1, 2: 1, 3: 1, 4: 1, 5: 1, 6: 1 }, 'a non-transient failure does not retry');
  for (const x of h.submits) assert.deepEqual(x.forms.time_point.map(t => t.time_point), x.batch_time_points, 'each batch in story order, its own points only');
  const patches = h.events.filter(e => e.type === 'stage1_batch_saved');
  assert.equal(patches.length, h.submits.length, 'one patch event per saved batch');
  assert.equal(patches.reduce((n, event) => n + event.time_points.length, 0), 5);
  assert.deepEqual(patches.flatMap(e => e.time_points).sort(), h.tps.filter(t => t.time_point !== 'time_point_0002').map(t => t.time_point), 'each patch names only successful points');
  assert.ok(!h.events.some(e => e.type === 'stage1_retry'));
  assert.ok(h.rows.filter(x => x.kind === 'stage1_submit').every(x => x.batch >= 1));
});

test('Time Graph batch save: a lost batch answer is resubmitted at once (no cursor watch), and the replay writes nothing', async () => {
  const h = await batchHarness({ loseFirst: true });
  assert.equal(h.r.blocked, undefined);
  assert.deepEqual(h.submits[1].batch_time_points, h.submits[0].batch_time_points, 'the same batch again');
  assert.ok(h.events.some(e => e.type === 'submit_answer_lost'));
  const sent = new Set(h.submits.flatMap(x => x.batch_time_points));
  assert.equal(sent.size, 6);
  assert.equal(h.saved.size, 6);
});

test('Time Graph batch save falls back to the per-job loop when Story Atom offers no windows (older Story Atom)', async () => {
  const tps = [1, 2].map(i => ({ time_point: 'time_point_000' + i, order: i, text: `text ${i}` }));
  const jobs = [1, 2].map(i => ({ stage: 'extract', job: 'extract_' + i, time_points: `time_point_000${i}..time_point_000${i}`, instructions: 'x', forms: { time_point: { fields: {} } } }));
  let cursor = 0; const submits = [];
  const client = { call: async (name, a) => {
    if (name === 'story_atom_next') return sc(cursor < 2 ? jobs[cursor] : { done: true, stage: 'satisfied', validation: { problems: [] } });
    if (name === 'story_atom_projects') return sc({ time_points: 2 });
    if (name === 'story_atom_source') return sc({ source: tps });
    if (name === 'story_atom_submit') { submits.push(a); cursor++; return sc({ accepted: true, last_submit: { written: 1 } }); }
    if (name === 'story_atom_change' || name === 'story_atom_graph') return sc({ written: 0, nodes: [], edges: [] });
    throw new Error('unexpected ' + name);
  } };
  const config = { ...CONFIG, replicateToken: 'k', provider: 'replicate', stage1Batch: 1, callModel: async () => ({ text: '{"action":"a"}', input: 1, output: 1 }) };
  await runPregraph({ client, project: 'p', config });
  assert.deepEqual(submits.map(s => [s.job, s.all_windows]), [['extract_1', undefined], ['extract_2', undefined]]);
});

test('Time Graph batch save: a write carries at most stage1SaveMax time points, in story order', async () => {
  const h = await batchHarness({ saveMs: 80, extra: { stage1SaveMax: 2 } });
  assert.ok(h.submits.every(x => x.batch_time_points.length <= 2), JSON.stringify(h.submits.map(x => x.batch_time_points.length)));
  assert.equal(new Set(h.submits.flatMap(x => x.batch_time_points)).size, 6);
  const flat = h.submits.flatMap(x => x.batch_time_points);
  assert.deepEqual(flat.slice(1), [...flat.slice(1)].sort(), 'after the first save, batches go in story order');
});

test('Time Graph batch save: one lost-receipt replay is allowed; repeated ambiguity blocks the run', async () => {
  const h = await batchHarness({ loseCount: 2 });
  assert.equal(h.r.blocked, true);
  assert.ok(h.events.some(e => e.type === 'submit_outcome_ambiguous'));
  assert.ok(h.events.filter(e => e.type === 'submit_answer_lost').length <= 2);
});

test('Time Graph prompt: a character name is a proper name or short role, never a description or a generic person (live: "an adult business owner")', async () => {
  const { loadPrompt } = await import('./skill/schema.mjs');
  const p = loadPrompt('time_graph');
  assert.match(p, /proper name or a short role/);
  assert.match(p, /never a clause or a description/);
  assert.match(p, /descriptions of a character go in appearance, not in the name/);
  assert.match(p, /hypothetical or generic person in narration or explanation .* is not a character/);
});
