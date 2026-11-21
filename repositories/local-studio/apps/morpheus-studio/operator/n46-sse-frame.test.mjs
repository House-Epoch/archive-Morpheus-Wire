// N46: every SSE frame ends with a blank line ('\n\n'); a literal backslash-n tail (N44 regression) left the page with no live chat events.
import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { streamWriter } from './chat.mjs';

// A response as the server sees it: a stream that records every write.
const fakeRes = () => {
  const res = new EventEmitter();
  res.writes = [];
  res.write = data => { res.writes.push(data); return true; };
  res.end = () => { res.ended = true; };
  return res;
};

test('two sends write two frames, each ending in a real blank line, byte for byte', () => {
  const res = fakeRes();
  const { send } = streamWriter(res, new AbortController().signal);
  send('a', { x: 1 });
  send('b', { y: 2 });
  assert.equal(res.writes.join(''), 'event: a\ndata: {"x":1}\n\nevent: b\ndata: {"y":2}\n\n');
});

test('splitting the stream on a blank line yields the two frames', () => {
  const res = fakeRes();
  const { send } = streamWriter(res, new AbortController().signal);
  send('a', { x: 1 });
  send('b', { y: 2 });
  const frames = res.writes.join('').split('\n\n').filter(Boolean);
  assert.deepEqual(frames, ['event: a\ndata: {"x":1}', 'event: b\ndata: {"y":2}']);
  assert.deepEqual(frames.map(f => f.split('\n')[0]), ['event: a', 'event: b']);
});

test('no frame is written after the response closed', () => {
  const res = fakeRes();
  const { send } = streamWriter(res, new AbortController().signal);
  send('a', { x: 1 });
  res.emit('close');
  send('b', { y: 2 });
  assert.equal(res.writes.join(''), 'event: a\ndata: {"x":1}\n\n');
});
