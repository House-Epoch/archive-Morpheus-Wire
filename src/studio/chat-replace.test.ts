// N70 (page): a replace of a turn's streamed end (text, tool chip, text) swaps the text in place and keeps the chip where it was.
import test from 'node:test';
import assert from 'node:assert/strict';
import { addText, addTool, replaceText } from './chat-segments.ts';
import type { Message } from './ChatMessage.tsx';

const turn = (): Message => ({ role: 'assistant', content: '', tools: [], segments: [] });
const textOf = (m: Message) => (m.segments ?? []).map(s => (typeof s.text === 'string' ? s.text : `[tools ${s.tools?.join(',')}]`));

test('a replace across a tool chip swaps every streamed part, and the chip stays between the checked text and what follows', () => {
  let m = turn();
  m = addText(m, 'I will look first.');
  m = addTool(m, { id: 'call_0', name: 'graph_find', state: 'ok' });
  m = addText(m, '\n\nWhich place should we picture first?');
  const from = m.content;
  m = replaceText(m, from, 'Which place should we picture first?');
  assert.equal(m.content, 'Which place should we picture first?');
  assert.deepEqual(textOf(m), ['Which place should we picture first?', '[tools call_0]']);
  assert.deepEqual(m.tools.map(t => t.id), ['call_0'], 'the tool chip is kept');
});

test('a replace of the last part only keeps the text before it and the chip', () => {
  let m = turn();
  m = addText(m, 'One.');
  m = addTool(m, { id: 'call_0', name: 'graph_find', state: 'ok' });
  m = addText(m, ' Two?');
  m = replaceText(m, ' Two?', ' Three?');
  assert.equal(m.content, 'One. Three?');
  assert.deepEqual(textOf(m), ['One.', '[tools call_0]', ' Three?']);
});

test('a replace of a plain streamed reply is unchanged', () => {
  let m = addText(turn(), 'Hello there?');
  m = replaceText(m, 'Hello there?', 'Hi. Which look?');
  assert.equal(m.content, 'Hi. Which look?');
  assert.deepEqual(textOf(m), ['Hi. Which look?']);
});
