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
