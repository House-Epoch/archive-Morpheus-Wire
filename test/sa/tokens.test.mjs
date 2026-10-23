import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { getEncoding } from 'js-tiktoken';
import { TIME_POINT_TOKENS, cutTokens, countTokens } from '../../service/sa/tokens.mjs';

const enc = getEncoding('o200k_base');
const encode = t => enc.encode(t, [], []);
const SAMPLE = fileURLToPath(new URL('../fixtures/Julie_opening_1500w.txt', import.meta.url));

// a window ends early/late only when a 25-token boundary would split a multi-byte character; then it grows forward
function checkWindows(text) {
  const ws = cutTokens(text), all = encode(text);
  assert.equal(ws.map(w => w.text).join(''), text);                                   // byte-for-byte
  assert.equal(Buffer.compare(Buffer.from(ws.map(w => w.text).join('')), Buffer.from(text)), 0);
  assert.equal(ws.reduce((n, w) => n + w.tokens, 0), all.length);                     // every token used exactly once
  ws.forEach((w, i) => {
    assert.ok(!w.text.includes('\uFFFD') || text.includes('\uFFFD'));
    assert.equal(w.token_end - w.token_start, w.tokens);
    if (i < ws.length - 1) { assert.ok(w.tokens >= TIME_POINT_TOKENS && w.tokens <= TIME_POINT_TOKENS + 3); }
    else assert.ok(w.tokens >= 1 && w.tokens <= TIME_POINT_TOKENS + 3);
  });
  return { ws, all };
}

test('TIME_POINT_TOKENS is 25 and countTokens uses o200k_base', () => {
  assert.equal(TIME_POINT_TOKENS, 25);
  assert.equal(countTokens('hello world'), encode('hello world').length);
  assert.equal(countTokens(''), 0);
});

test('Julie sample: every window but the last is exactly 25 tokens, windows concatenate to the source', () => {
  const text = readFileSync(SAMPLE, 'utf8').replace(/\r\n?/g, '\n').trim();
  const { ws, all } = checkWindows(text);
  assert.equal(ws.length, Math.ceil(all.length / 25));
  for (const w of ws.slice(0, -1)) assert.equal(w.tokens, 25);
  assert.equal(ws.at(-1).tokens, all.length - 25 * (ws.length - 1));
  // each window is the decode of exactly its own 25 tokens of the whole-text encoding
  ws.forEach(w => assert.equal(enc.decode(all.slice(w.token_start, w.token_end)), w.text));
});

test('emoji, accents, CJK and newlines: lossless, boundaries never split a character', () => {
  const text = ('Zoë réunit les amis à Montréal 😀👩‍👩‍👧‍👦🎬 — “naïve café” 你好，世界！\nLine two\n\n  indented ✓ <|endoftext|> end. ').repeat(40).trim();
  const { ws, all } = checkWindows(text);
  assert.ok(ws.length > 10);
  assert.equal(ws.length * 25 >= all.length, true);
  // multi-byte text forces at least one forward-shifted window in this sample; all others are exact
  const exact = ws.slice(0, -1).filter(w => w.tokens === 25).length;
  assert.ok(exact > 0);
});

test('short and empty text', () => {
  assert.deepEqual(cutTokens(''), []);
  const one = cutTokens('Just a few words.');
  assert.equal(one.length, 1); assert.equal(one[0].text, 'Just a few words.');
});
