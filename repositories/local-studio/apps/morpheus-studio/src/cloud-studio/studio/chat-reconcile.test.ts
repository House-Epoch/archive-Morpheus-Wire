import test from 'node:test';
import assert from 'node:assert/strict';
import { reconcileReplies, replyKey } from './chat-reconcile.ts';
import type { Message } from './ChatMessage.tsx';

const user = (content: string): Message => ({ role: 'user', content, tools: [] });
const reply = (content: string, extra: Partial<Message> = {}): Message => ({ role: 'assistant', content, tools: [], segments: [{ text: content }], ...extra });
const stored = (role: 'user' | 'assistant', content: string) => ({ role, content, tools: [] });
const texts = (list: Message[]) => list.map(m => m.content);

test('a stored reply the page does not show is appended, in stored order', () => {
  const page = [user('build it'), reply('Got it.')];
  const server = [stored('user', 'build it'), stored('assistant', 'Got it.'), stored('user', 'more'), stored('assistant', 'Your story is being made now.'), stored('assistant', 'Which look?')];
  assert.deepEqual(texts(reconcileReplies(page, server)), ['build it', 'Got it.', 'Your story is being made now.', 'Which look?']);
});

test('a reply the page already shows is never duplicated, however the markdown or spacing differs', () => {
  const page = [user('hi'), reply('**Hello**  there. Ready?')];
  const server = [stored('user', 'hi'), stored('assistant', 'Hello there. Ready?')];
  assert.equal(reconcileReplies(page, server), page);
});

test('a page reply that is the cut-off start of the stored one takes the stored text, with no duplicate', () => {
  const page = [user('build'), reply('Your story is being made, and the first step')];
  const server = [stored('user', 'build'), stored('assistant', 'Your story is being made, and the first step is done. Which look?')];
  const out = reconcileReplies(page, server);
  assert.equal(out.length, 2);
  assert.equal(out[1].content, 'Your story is being made, and the first step is done. Which look?');
});

test('a stored reply with tool cards keeps them when it is appended', () => {
  const card = { id: 't1', name: 'build_graph', state: 'ok' as const, structured: { status: 'awaiting_approval' } };
  const server = [stored('user', 'build'), { role: 'assistant' as const, content: 'Your story is ready.', tools: [card] }];
  const out = reconcileReplies([user('build')], server);
  assert.equal(out[1].tools[0].id, 't1');
  assert.equal(out[1].content, 'Your story is ready.');
});

test('a stored reply that is empty (tools only) is not appended as a blank bubble', () => {
  const page = [user('go')];
  assert.equal(reconcileReplies(page, [stored('user', 'go'), stored('assistant', '')]).length, 1);
});

test('the page is returned as it was when nothing is missing', () => {
  const page = [user('a'), reply('b')];
  assert.equal(reconcileReplies(page, [stored('user', 'a'), stored('assistant', 'b')]), page);
});

test('replyKey keeps letters and digits only', () => {
  assert.equal(replyKey(' **Hi**, there! 3 ?'), 'hithere3');
});

test('a tool result that landed after its turn reaches the message on the page, so its card shows without a reload', () => {
  const tool = { id: 'c1', name: 'fill_fields', state: 'skipped', text: 'Still running', structured: null };
  const page = [{ role: 'assistant', content: 'Is this the look?', tools: [tool], segments: [] }] as any;
  const late = { ...tool, state: 'ok', text: 'done', structured: { explore: [{ id: 'ex_1', label: 'Look' }] } };
  const out = reconcileReplies(page, [{ role: 'assistant', content: 'Is this the look?', tools: [late] }] as any);
  assert.deepEqual(out[0].tools[0], late);
  const same = reconcileReplies(out, [{ role: 'assistant', content: 'Is this the look?', tools: [late] }] as any);
  assert.equal(same, out, 'nothing new: the same page back');
});
