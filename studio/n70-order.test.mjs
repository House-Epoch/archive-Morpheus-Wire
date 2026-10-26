// N70 (order): a canonical part is shown at the position of the first part it supersedes, not where it was appended. A notice reply stored
// between the turn's parts and its canonical part is a bubble of its own, after the person's reply, as it is on the page.
import test from 'node:test';
import assert from 'node:assert/strict';
import { transcript } from './chat.mjs';

const at = () => new Date().toISOString();

test('the canonical part of a turn is shown where the turn starts, before a notice reply stored in between', () => {
  const entries = [
    { role: 'user', content: 'Yes, go ahead.', at: at() },
    { role: 'assistant', id: 'p1', content: "I'll start on the main places now.", tool_calls: [{ id: 'call_0', function: { name: 'graph_find', arguments: '{}' } }], at: at() },
    { role: 'user', notice: true, notice_key: 'run_1:learning', content: 'A build step finished.', at: at() },
    { role: 'assistant', id: 'n1', content: 'Your story is being made now. Shall I sketch a few looks from the world of the story, so you can pick one?', at: at() },
    { role: 'assistant', id: 'c1', content: 'Shall I sketch the main place of the story first?', supersedes: ['p1'], at: at() },
  ];
  const shown = transcript(entries).filter(m => m.role === 'assistant');
  assert.equal(shown.length, 2, 'the person reply and the notice reply are two bubbles');
  assert.equal(shown[0].content, 'Shall I sketch the main place of the story first?', 'the person reply is the first bubble');
  assert.ok(shown[0].tools.some(t => t.name === 'graph_find'), 'the tool chip stays on the person reply');
  assert.equal(shown[1].content, 'Your story is being made now. Shall I sketch a few looks from the world of the story, so you can pick one?', 'the notice reply stays its own bubble');
});

test('a canonical part whose superseded parts are not in the chat keeps its append position', () => {
  const entries = [
    { role: 'user', content: 'Hi', at: at() },
    { role: 'assistant', id: 'x1', content: 'One.', at: at() },
    { role: 'assistant', id: 'c2', content: 'Two?', supersedes: ['gone'], at: at() },
  ];
  const [m] = transcript(entries).filter(x => x.role === 'assistant');
  assert.equal(m.content, 'One.\n\nTwo?');
});
