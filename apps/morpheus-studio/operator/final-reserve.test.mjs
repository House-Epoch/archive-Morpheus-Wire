// The final reply's reserve (run NK-20261026, RUBRIC "after"): a sketch still running is not awaited past DEADLINE_MS - FINAL_RESERVE_MS,
// so the no-tools final call has its time and the reply is the model's own words, never a cut-off first word.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { DEADLINE_MS, FINAL_RESERVE_MS, STILL_RUNNING, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const flush = () => new Promise(resolve => setImmediate(resolve));
const later = (ms, value) => new Promise(resolve => setTimeout(() => resolve(value), ms));

test('a sketch that would run past the reserve is left running; the final reply comes from the model, inside the deadline', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  try {
    const store = createMemoryStore();
    const ctx = {
      person, project: P, store,
      sa: async name => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie' }], time_points: 3 }) : ok({ nodes: [] })),
      activeBuild: async () => null, morpheus: async () => ok({}), idempotencyKey: () => 'k',
      // The sketch takes 25 s: started at 20 s it would end at 45 s, past the 40 s deadline.
      explore: () => later(25000, [{ id: 'ex_aaaaaaaaaaaa', label: 'Portrait' }]),
    };
    let round = 0;
    const callModel = async ({ tools }) => {
      // The final call takes 6 s, as a real one does.
      if (!tools.length) return later(6000, { text: 'Here is where Ada stands. Which look should we try first?', calls: [], usage: {} });
      if (round++) return { text: '', calls: [], usage: {} };
      await later(20000);
      return { text: '', calls: [{ id: 's', name: 'fill_fields', args: JSON.stringify({ action: 'explore', node: 'character_ada' }) }], usage: {} };
    };
    let done = false;
    const run = runChatTurn({ person, project: P, text: 'show me Ada', store, ctx, callModel, model: 'm' }).then(() => { done = true; });
    for (let t = 0; t < DEADLINE_MS && !done; t += 1000) { await flush(); mock.timers.tick(1000); await flush(); }
    await run;
    const entries = await store.readChat('u1', P);
    const sketch = entries.find(e => e.role === 'tool' && e.tool_call_id === 's');
    assert.match(String(sketch?.content), new RegExp(STILL_RUNNING.slice(0, 20)), 'the sketch is not awaited past the reserve');
    const reply = entries.filter(e => e.role === 'assistant' && String(e.content ?? '').trim()).at(-1);
    assert.equal(reply.content, 'Here is where Ada stands. Which look should we try first?');
    assert.ok(FINAL_RESERVE_MS >= 10000);
  } finally { mock.timers.reset(); }
});
