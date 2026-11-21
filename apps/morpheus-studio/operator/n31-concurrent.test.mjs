// N31: two turns for one person and project never run at the same time. The route's entry awaits (personFor, attachments,
// putSource) are modelled as same-tick microtasks; the admission (admitTurn) runs right after them, before any further await.
import test from 'node:test';
import assert from 'node:assert/strict';
import { admitTurn, turnGate } from './chat.mjs';

const KEY = 'u1:project_julie_opening';
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
// The entry await of a request (personFor and the rest): a microtask, so two requests in one tick interleave between their awaits.
const tick = () => Promise.resolve();
const NOTICE = { key: 'run_1:learning', step: 'learning' };

function harness({ waitMs = 1000 } = {}) {
  const gate = turnGate();
  const busy = new Map();
  const events = [];
  let active = 0;
  let maxActive = 0;
  // The route after N31: admission straight after the entry await, then the turn (the wait for a notice is the only await in between).
  async function request(name, notice) {
    await tick();
    let admission = admitTurn({ gate, busy, key: KEY, notice });
    if (admission.state === 'wait') {
      await gate.waitForNotice(KEY, waitMs);
      admission = admitTurn({ gate, busy, key: KEY, notice, waited: true });
    }
    if (admission.state === 'fold') return { name, outcome: 'folded' };
    if (admission.state === 'busy') return { name, outcome: 'chat_busy' };
    active++;
    maxActive = Math.max(maxActive, active);
    events.push('start ' + name);
    try {
      await sleep(15);
      events.push('end ' + name);
      return { name, outcome: 'ran' };
    } finally {
      active--;
      busy.delete(KEY);
      gate.finish(KEY);
    }
  }
  // The pre-N31 route: the person's wait and the claim came after the entry awaits and the attachment/source awaits, so a claim
  // made in between (by a notice in the same tick) was seen only after the wait, as chat_busy.
  async function requestBeforeN31(name, notice) {
    await tick();
    if (notice && gate.running(KEY)) { gate.fold(KEY, notice.step); return { name, outcome: 'folded' }; }
    if (!notice) await gate.waitForNotice(KEY, waitMs);
    if (busy.has(KEY)) return { name, outcome: 'chat_busy' };
    const stop = new AbortController();
    busy.set(KEY, stop);
    gate.start(KEY, Boolean(notice));
    active++;
    maxActive = Math.max(maxActive, active);
    events.push('start ' + name);
    try {
      await tick();
      await sleep(15);
      events.push('end ' + name);
      return { name, outcome: 'ran' };
    } finally {
      active--;
      busy.delete(KEY);
      gate.finish(KEY);
    }
  }
  return { request, requestBeforeN31, events, get maxActive() { return maxActive; } };
}

const byName = results => Object.fromEntries(results.map(r => [r.name, r.outcome]));

test('N31 path 1: a notice and a person message in the same tick run one at a time; the person waits for the notice turn', async () => {
  const h = harness();
  const results = await Promise.all([h.request('notice', NOTICE), h.request('person', null)]);
  assert.deepEqual(byName(results), { notice: 'ran', person: 'ran' });
  assert.equal(h.maxActive, 1, 'never two turns at once');
  assert.deepEqual(h.events, ['start notice', 'end notice', 'start person', 'end person'], 'the replies are sequential, the notice first');
});

test('N31 path 1 (other order): a person message first in the same tick; the notice folds into it, no second turn', async () => {
  const h = harness();
  const results = await Promise.all([h.request('person', null), h.request('notice', NOTICE)]);
  assert.deepEqual(byName(results), { person: 'ran', notice: 'folded' });
  assert.equal(h.maxActive, 1);
  assert.deepEqual(h.events, ['start person', 'end person']);
});

test('N31 path 1 (defect pinned): the pre-N31 order gave the person chat_busy when a notice claimed in the same tick', async () => {
  // The person's wait-check ran first, then the notice claimed between that await and the person's busy check.
  const h = harness();
  const results = await Promise.all([h.requestBeforeN31('person', null), h.requestBeforeN31('notice', NOTICE)]);
  assert.deepEqual(byName(results), { person: 'chat_busy', notice: 'ran' }, 'the person was refused instead of waiting');
});

test('N31 path 2: two identical notices (a second tab or a reload) in the same tick make one turn; the second folds', async () => {
  const h = harness();
  const results = await Promise.all([h.request('tabA', NOTICE), h.request('tabB', NOTICE)]);
  assert.deepEqual(byName(results), { tabA: 'ran', tabB: 'folded' });
  assert.equal(h.maxActive, 1);
  assert.deepEqual(h.events, ['start tabA', 'end tabA']);
});

test('N31 path 3: two person messages in the same tick: one turn runs, the other is chat_busy (never parallel)', async () => {
  const h = harness();
  const results = await Promise.all([h.request('personA', null), h.request('personB', null)]);
  assert.deepEqual(byName(results), { personA: 'ran', personB: 'chat_busy' });
  assert.equal(h.maxActive, 1);
});

test('N19 kept: a person message waits at most the wait, then is chat_busy while the notice turn still runs', async () => {
  const h = harness({ waitMs: 30 });
  const gate = turnGate();
  const busy = new Map();
  // A notice turn that runs longer than the wait.
  const notice = admitTurn({ gate, busy, key: KEY, notice: NOTICE });
  assert.equal(notice.state, 'run');
  const person = await (async () => {
    let a = admitTurn({ gate, busy, key: KEY, notice: null });
    assert.equal(a.state, 'wait');
    await gate.waitForNotice(KEY, 30);
    a = admitTurn({ gate, busy, key: KEY, notice: null, waited: true });
    return a.state;
  })();
  assert.equal(person, 'busy');
  busy.delete(KEY);
  gate.finish(KEY);
  // Released: the next admission runs.
  assert.equal(admitTurn({ gate, busy, key: KEY, notice: null }).state, 'run');
});

test('N31: a notice that comes while a person turn runs is folded (N19), and the claim is released after the turn', () => {
  const gate = turnGate();
  const busy = new Map();
  assert.equal(admitTurn({ gate, busy, key: KEY, notice: null }).state, 'run');
  assert.equal(admitTurn({ gate, busy, key: KEY, notice: NOTICE }).state, 'fold');
  assert.deepEqual(gate.takeFolded(KEY), ['learning']);
  busy.delete(KEY);
  gate.finish(KEY);
  assert.equal(admitTurn({ gate, busy, key: KEY, notice: NOTICE }).state, 'run');
});
