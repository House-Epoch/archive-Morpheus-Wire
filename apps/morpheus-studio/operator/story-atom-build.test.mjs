import test from 'node:test';
import assert from 'node:assert/strict';
import { offersBuild, runStoryAtomBuild } from './story-atom-build.mjs';

const P = 'project_julie_opening';

test('offersBuild: only a Story Atom that lists story_atom_pregraph_start runs the build itself', () => {
  assert.equal(offersBuild([{ name: 'story_atom_run' }, { name: 'story_atom_pregraph_start' }]), true);
  assert.equal(offersBuild([{ name: 'story_atom_run' }]), false);
  assert.equal(offersBuild(undefined), false);
});

test('runStoryAtomBuild: starts the build by project, polls story_atom_run, reports each new job, and returns Story Atom\'s result', async () => {
  const calls = [], events = [];
  const polls = [
    { run: 'run_1', status: 'running', job: 'stage1', done: false },
    { run: 'run_1', status: 'running', job: 'stage1', done: false },
    { run: 'run_1', status: 'running', job: 'binding', done: false },
    { run: 'run_1', status: 'done', job: 'binding', done: true, graph_status: 'satisfied', graph_readback: { status: 'saved', counts: { nodes: 12, edges: 20, time_points: 168 } }, result: { done: true, time_points: 168, flagged: 0 } },
  ];
  const call = async (name, args) => {
    calls.push([name, args]);
    return name === 'story_atom_pregraph_start' ? { project_id: P, run: 'run_1', status: 'running', done: false } : polls.shift();
  };
  const { result } = await runStoryAtomBuild({ call, project: P, report: e => events.push(e), sleep: async () => undefined });
  assert.deepEqual(calls[0], ['story_atom_pregraph_start', { project_id: P }]);
  assert.ok(calls.slice(1).every(([n, a]) => n === 'story_atom_run' && a.run === 'run_1'));
  assert.deepEqual(events.map(e => e.type + (e.job ? ':' + e.job : '')), ['build_started', 'build_job:stage1', 'build_job:binding', 'mvg']);
  assert.deepEqual(result, { done: true, time_points: 168, flagged: 0, workflow_done: true, graph_status: 'satisfied', graph_readback: { status: 'saved', counts: { nodes: 12, edges: 20, time_points: 168 } }, run: 'run_1' });
});

test('runStoryAtomBuild: task retry uses the exact retry tool and polls its run', async () => {
  const key = 'c'.repeat(64), calls = [];
  const call = async (name, args) => {
    calls.push([name, args]);
    return name === 'story_atom_pregraph_retry' ? { run: 'run_retry', status: 'running' }
      : { run: 'run_retry', status: 'done', done: true, workflow_graph_status: 'blocked', graph_status: 'blocked',
        result: { blocked: true, provider_task_failures: [{ task_key: key, state: 'failed', attempts: 2, total_attempts: 3 }] } };
  };
  const { result } = await runStoryAtomBuild({ call, project: P, retryTaskKey: key, sleep: async () => undefined });
  assert.deepEqual(calls[0], ['story_atom_pregraph_retry', { project_id: P, task_key: key }]);
  assert.deepEqual(calls[1], ['story_atom_run', { run: 'run_retry' }]);
  assert.equal(result.blocked, true);
});

test('a completed cursor with no canonical rows is reported as missing, not MVG', async () => {
  const events = [];
  const call = async name => name === 'story_atom_pregraph_start' ? { run: 'run_empty' } : {
    run: 'run_empty', status: 'done', done: true, graph_status: 'empty',
    graph_readback: { status: 'empty', counts: { nodes: 0, edges: 0, time_points: 1 } },
    result: { done: true, time_points: 1 },
  };
  const { result } = await runStoryAtomBuild({ call, project: P, report: e => events.push(e), sleep: async () => undefined });
  assert.equal(result.workflow_done, true);
  assert.equal(result.graph_status, 'empty');
  assert.equal(events.some(e => e.type === 'mvg'), false);
});

test('runStoryAtomBuild: a failed run throws Story Atom\'s error; a stop ends the polling', async () => {
  const failing = async name => (name === 'story_atom_pregraph_start' ? { run: 'run_2' } : { run: 'run_2', status: 'failed', error: { message: 'NO_SOURCE' } });
  await assert.rejects(() => runStoryAtomBuild({ call: failing, project: P, sleep: async () => undefined }), /NO_SOURCE/);
  const stop = new AbortController();
  const running = async name => (name === 'story_atom_pregraph_start' ? { run: 'run_3' } : (stop.abort(), { run: 'run_3', status: 'running' }));
  const { result } = await runStoryAtomBuild({ call: running, project: P, signal: stop.signal, sleep: async () => undefined });
  assert.deepEqual(result, { done: false, stopped: true, run: 'run_3' });
});

const doneRun = (readback, extra = {}) => ({ run: 'run_r', status: 'done', done: true, graph_readback: readback, result: { done: true, time_points: 636 }, ...extra });
const EMPTY = { status: 'empty', counts: { nodes: 0, edges: 0, time_points: 636 } };
const SAVED = { status: 'saved', counts: { nodes: 178, edges: 300, time_points: 636 } };

test('readback empty then saved on the 2nd poll -> satisfied, with backoff sleeps and mvg', async () => {
  const polls = [doneRun(EMPTY, { workflow_graph_status: 'satisfied' }), doneRun(EMPTY, { workflow_graph_status: 'satisfied' }), doneRun(SAVED, { workflow_graph_status: 'satisfied' })];
  const sleeps = [], events = [];
  const call = async name => name === 'story_atom_pregraph_start' ? { run: 'run_r' } : polls.shift();
  const { result } = await runStoryAtomBuild({ call, project: P, report: e => events.push(e), sleep: async ms => { sleeps.push(ms); } });
  assert.equal(result.graph_status, 'satisfied');
  assert.equal(result.graph_readback.status, 'saved');
  assert.equal(result.workflow_graph_status, 'satisfied');
  assert.deepEqual(sleeps, [3000, 6000]);
  assert.equal(events.filter(e => e.type === 'mvg').length, 1);
});

test('always empty but Story Atom workflow satisfied -> persistence_pending after 5 re-polls', async () => {
  let n = 0;
  const call = async name => { if (name === 'story_atom_pregraph_start') return { run: 'run_r' }; n++; return doneRun(EMPTY, { workflow_graph_status: 'satisfied' }); };
  const sleeps = [];
  const { result } = await runStoryAtomBuild({ call, project: P, sleep: async ms => { sleeps.push(ms); } });
  assert.equal(result.graph_status, 'persistence_pending');
  assert.equal(result.workflow_graph_status, 'satisfied');
  assert.equal(n, 6);
  assert.deepEqual(sleeps, [3000, 6000, 12000, 24000, 30000]);
});

test('empty readback and workflow not satisfied -> empty', async () => {
  const call = async name => name === 'story_atom_pregraph_start' ? { run: 'run_r' } : doneRun(EMPTY, { workflow_graph_status: 'failed' });
  const { result } = await runStoryAtomBuild({ call, project: P, sleep: async () => undefined });
  assert.equal(result.graph_status, 'empty');
  assert.equal(result.workflow_graph_status, 'failed');
});

test('abort during the readback re-poll stops without a graph verdict', async () => {
  const stop = new AbortController();
  let n = 0;
  const call = async name => { if (name === 'story_atom_pregraph_start') return { run: 'run_r' }; n++; return doneRun(EMPTY, { workflow_graph_status: 'satisfied' }); };
  const { result } = await runStoryAtomBuild({ call, project: P, signal: stop.signal, sleep: async () => { stop.abort(); } });
  assert.deepEqual(result, { done: false, stopped: true, run: 'run_r' });
  assert.equal(n, 1);
});

test('a build Story Atom stopped on a refused sign-in is not done: blocked with its abort and reason, no mvg', async () => {
  const events = [];
  let polls = 0, slept = 0;
  const call = async name => name === 'story_atom_pregraph_start' ? { run: 'run_401' } : (polls++, {
    run: 'run_401', status: 'done', done: true, workflow_graph_status: 'blocked', graph_status: 'blocked',
    graph_readback: { status: 'empty', counts: { nodes: 0 } },
    result: { done: false, blocked: true, abort: 'auth_failed', reason: 'provider answered 401; build stopped (sign in to Connect and start again)', time_points: 0 },
  });
  const { result } = await runStoryAtomBuild({ call, project: P, report: e => events.push(e), sleep: async () => { slept++; } });
  assert.equal(result.done, false);
  assert.equal(result.blocked, true);
  assert.equal(result.abort, 'auth_failed');
  assert.match(result.reason, /401/);
  assert.equal(result.graph_status, 'blocked');
  assert.equal(result.run, 'run_401');
  assert.deepEqual({ polls, slept }, { polls: 1, slept: 0 });
  assert.equal(events.some(e => e.type === 'mvg'), false);
});

test('a poll that fails on the way (a Story Atom restart answering 502) is retried, and the build goes on', async () => {
  const events = [];
  let polls = 0, clock = 0;
  const call = async name => {
    if (name === 'story_atom_pregraph_start') return { run: 'run_502' };
    polls++;
    if (polls <= 3) throw Object.assign(new Error('sa: {"status":"error","message":"Application failed to respond"}'), { status: 502 });
    return { run: 'run_502', status: 'done', done: true, graph_readback: { status: 'saved', counts: { nodes: 4 } } };
  };
  const { result } = await runStoryAtomBuild({ call, project: P, report: e => events.push(e), sleep: async ms => { clock += ms; }, now: () => clock });
  assert.equal(result.graph_status, 'satisfied');
  assert.equal(polls, 4);
  assert.deepEqual(events.filter(e => e.type.startsWith('story_atom_')).map(e => e.type), ['story_atom_unreachable', 'story_atom_back']);
});

test('an outage longer than outageMs fails the build; a Story Atom tool error is never retried', async () => {
  let clock = 0;
  const down = async name => {
    if (name === 'story_atom_pregraph_start') return { run: 'run_down' };
    throw new TypeError('fetch failed');
  };
  await assert.rejects(() => runStoryAtomBuild({ call: down, project: P, sleep: async ms => { clock += ms; }, now: () => clock, outageMs: 60000 }), /story_atom_unreachable/);
  assert.ok(clock >= 60000);
  let polls = 0;
  const refused = async name => {
    if (name === 'story_atom_pregraph_start') return { run: 'run_gone' };
    polls++;
    throw Object.assign(new Error('sa: NO_SUCH_RUN'), { status: 502, rpcError: true });
  };
  await assert.rejects(() => runStoryAtomBuild({ call: refused, project: P, sleep: async () => undefined }), /NO_SUCH_RUN/);
  assert.equal(polls, 1);
});

test('a run Story Atom marks RUN_INTERRUPTED (a deploy) is started again after the grace and followed to its end', async () => {
  const events = [], calls = [], slept = [];
  const call = async (name, args) => {
    calls.push([name, args.run ?? args.project_id]);
    if (name === 'story_atom_pregraph_start') return { run: calls.filter(c => c[0] === name).length === 1 ? 'run_a' : 'run_b' };
    if (args.run === 'run_a') return { run: 'run_a', status: 'failed', error: 'RUN_INTERRUPTED', done: true, stage: 'stage1' };
    return { run: 'run_b', status: 'done', done: true, stage: 'complete', graph_readback: { status: 'saved', counts: { nodes: 9 } } };
  };
  const { result } = await runStoryAtomBuild({ call, project: P, report: e => events.push(e), sleep: async ms => { slept.push(ms); }, graceMs: 30000 });
  assert.equal(result.graph_status, 'satisfied');
  assert.equal(result.run, 'run_b');
  assert.deepEqual(calls.filter(c => c[0] === 'story_atom_pregraph_start').map(c => c[1]), [P, P]);
  assert.ok(slept.includes(30000), 'waits the grace before starting again');
  assert.deepEqual(events.filter(e => e.type.startsWith('build_')).map(e => e.type), ['build_started', 'build_job', 'build_interrupted', 'build_resumed', 'build_job']);
});

test('an interruption past maxResumes fails the build with RUN_INTERRUPTED', async () => {
  let starts = 0;
  const call = async name => name === 'story_atom_pregraph_start' ? { run: 'run_' + ++starts } : { status: 'failed', error: 'RUN_INTERRUPTED' };
  await assert.rejects(() => runStoryAtomBuild({ call, project: P, sleep: async () => undefined, maxResumes: 2 }), /RUN_INTERRUPTED/);
  assert.equal(starts, 3);
});
