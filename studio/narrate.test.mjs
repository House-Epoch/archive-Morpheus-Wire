import test from 'node:test';
import assert from 'node:assert/strict';
import { LINES, appliedLine, createNarrator, graphNoteKey, pregraphKey } from './narrate.mjs';
import { createMemoryStore } from './store.mjs';
import { transcript, buildModelHistory } from './chat.mjs';

test('pipeline events map to plain stage lines; nothing else speaks', () => {
  assert.equal(pregraphKey({ type: 'windows_done', done: 1, of: 4 }), null);
  assert.equal(pregraphKey({ type: 'windows_done', done: 2, of: 4 }), 'time');
  assert.equal(pregraphKey({ type: 'progress', stage: 'stage1' }), 'time');
  assert.equal(pregraphKey({ type: 'stage2_mode', mode: 'binding' }), 'binding');
  assert.equal(pregraphKey({ type: 'binding_write' }), 'binding');
  assert.equal(pregraphKey({ type: 'mvg' }), null);
  assert.equal(graphNoteKey({ type: 'graph_note', event: 'level_done', level: 3 }), 'halfway');
  assert.equal(graphNoteKey({ type: 'graph_note', event: 'level_done', level: 6 }, { queue: [] }), 'complete');
  assert.equal(graphNoteKey({ type: 'graph_note', event: 'level_done', level: 6 }, { queue: [{ level: 4 }] }), null);
  assert.equal(graphNoteKey({ type: 'graph_note', event: 'level_start', level: 1 }), null);
  // No line carries internals.
  for (const line of [...Object.values(LINES), appliedLine({ kind: 'note', text: 'x', levels: [3] }), appliedLine({ kind: 'note', text: 'x', levels: [] }), appliedLine({ kind: 'source' })])
    assert.doesNotMatch(line, /level|node|\d|inbox|pipeline|binding|time graph|mvg/i, line);
});

test('each line is said once; a line during a chat turn waits until the turn ends', async () => {
  const store = createMemoryStore();
  let busy = false;
  const n = createNarrator({ store, busy: () => busy, now: () => 't' });
  assert.equal(await n.say('u', 'project_p', 'run1:time', LINES.time), true);
  assert.equal(await n.say('u', 'project_p', 'run1:time', LINES.time), false);
  busy = true;
  await n.say('u', 'project_p', 'run1:binding', LINES.binding);
  assert.equal((await store.readChat('u', 'project_p')).length, 1);
  busy = false;
  await n.flush('u', 'project_p');
  const chat = await store.readChat('u', 'project_p');
  assert.deepEqual(chat.map(e => [e.role, e.kind, e.content]), [['assistant', 'update', LINES.time], ['assistant', 'update', LINES.binding]]);
});

test('an update is its own chat message and stays in the model history as plain assistant text', () => {
  const entries = [
    { role: 'user', content: 'build it' },
    { role: 'assistant', content: 'Ready.' },
    { role: 'assistant', kind: 'update', content: LINES.time, at: 't' },
    { role: 'user', content: 'Ivy is left handed' },
  ];
  const ui = transcript(entries);
  assert.deepEqual(ui.map(m => [m.role, m.kind ?? null, m.content]), [['user', null, 'build it'], ['assistant', null, 'Ready.'], ['assistant', 'update', LINES.time], ['user', null, 'Ivy is left handed']]);
  assert.deepEqual(buildModelHistory(entries).map(m => m.content), ['build it', 'Ready.', LINES.time, 'Ivy is left handed']);
});
