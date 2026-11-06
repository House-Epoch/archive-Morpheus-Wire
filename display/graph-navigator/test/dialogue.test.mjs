// Node unit tests for dialogue in story order (src/dialogue.ts). No browser.
// Run: node --test test/dialogue.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { dialogueOrder, dialogueChain, lineSeq, fitLines, flowCards, bubbleBox, bubbleLines, bubbleSizeForWidth, BUBBLE } from '../src/dialogue.ts';

// Lines as the Julie graph names them: dialogue_time_point_<tp>_<n>, n = the line's place in its time point.
const line = (tp, n) => ({ id: `dialogue_time_point_${String(tp).padStart(4, '0')}_${n}`, tp });
const shuffled = a => a.map((x, i) => [((i * 7919) % 31) / 31, x]).sort((p, q) => p[0] - q[0]).map(p => p[1]);

test('the chain runs in time point order, then each line\'s place in its time point', () => {
  const story = [line(13, 1), line(14, 1), line(15, 1), line(15, 2), line(15, 3), line(15, 10), line(16, 1), line(16, 2), line(20, 1), line(58, 4)];
  const { order, seq, prev } = dialogueChain(shuffled(story));
  assert.deepEqual(order.map(l => l.id), story.map(l => l.id), 'chain order equals story order');
  for (let i = 1; i < order.length; i++) assert.ok(order[i - 1].tp <= order[i].tp, 'time points never run backwards along the chain');
  assert.equal(seq.get(story[0].id), 1);
  assert.equal(seq.get(story[story.length - 1].id), story.length);
  assert.equal(prev.get(story[1].id), story[0].id, 'each line links back to the one spoken before it');
  assert.equal(prev.has(story[0].id), false, 'the first line has none');
  assert.ok(seq.get(line(15, 2).id) < seq.get(line(15, 10).id), 'line 10 of a time point comes after line 2, not before');
});

test('a line without a time point goes last; an unnumbered line after the numbered ones of its time point', () => {
  const order = dialogueOrder([{ id: 'loose', tp: -1 }, { id: 'x_note', tp: 3 }, line(3, 2), line(1, 1)]);
  assert.deepEqual(order.map(l => l.id), [line(1, 1).id, line(3, 2).id, 'x_note', 'loose']);
  assert.equal(lineSeq('dialogue_time_point_0015_12'), 12);
  assert.equal(lineSeq('no_number_here_x'), Infinity);
});

test('a long line is cut at a word with an ellipsis to fit its lines; a short one is left whole', () => {
  const perLine = 20, count = s => Math.ceil(s.length / perLine);
  const text = 'They can\'t taste the geometry, boss. You\'re doing the Monk thing again, and nobody here is counting.';
  const cut = fitLines(text, 2, count);
  assert.ok(count(cut) <= 2, cut);
  assert.ok(cut.endsWith('…'));
  assert.ok(text.startsWith(cut.slice(0, -1)), 'the cut is the start of the line');
  assert.equal(fitLines('Sixteen.', 2, count), 'Sixteen.');
});

test('a bubble card: 4:1, the area of its size; the text font is held at 12 px; narrow cards carry only their number', () => {
  const b = bubbleBox(50);
  assert.ok(Math.abs(b.w / b.h - BUBBLE.aspect) < 1e-9);
  assert.ok(Math.abs(b.w * b.h - Math.PI * 50 * 50) < 1e-6);
  assert.equal(BUBBLE.font, 12);
  assert.equal(bubbleLines(bubbleBox(10)), 0, 'too narrow to read: number only');
  assert.ok(bubbleLines(bubbleBox(50)) >= 2, 'at scene size a card holds two lines or more');
  assert.ok(Math.abs(bubbleBox(bubbleSizeForWidth(200)).w - 200) < 1e-9);
});

test('the transcript: each line stays over its time point; story order reads left to right; no card covers another or leaves the page', () => {
  for (const [width, perTp, w] of [[1388, 7, 180], [1388, 61, 64], [800, 2, 260]]) {
    const cards = [];
    for (let t = 0; t < perTp; t++) for (let n = 0; n < 1 + (t % 3); n++) cards.push({ id: `${t}_${n}`, tp: t, x: (t + 0.5) * width / perTp, w, h: 40 });
    const at = flowCards(cards, 100, width);
    for (const c of cards) {
      const p = at.get(c.id);
      assert.ok(p.x - c.w / 2 >= 0 && p.x + c.w / 2 <= width + 1e-9, `card ${c.id} on the page`);
      assert.equal(p.x, Math.max(8 + w / 2, Math.min(width - 8 - w / 2, c.x)), `card ${c.id} stays over its time point`);
    }
    for (let i = 0; i < cards.length; i++) for (let j = i + 1; j < cards.length; j++) {
      const a = at.get(cards[i].id), b = at.get(cards[j].id);
      assert.ok(Math.abs(a.x - b.x) >= w - 1e-9 || Math.abs(a.y - b.y) >= 40 - 1e-9, `${cards[i].id} and ${cards[j].id} do not overlap`);
    }
    for (let i = 1; i < cards.length; i++) {
      const a = at.get(cards[i - 1].id), b = at.get(cards[i].id), same = cards[i - 1].tp === cards[i].tp;
      if (same) assert.ok(b.x === a.x && b.y > a.y, 'the next line of the same time point sits under it');
      else assert.ok(b.x >= a.x, 'the next time point\'s line is never to the left of the one before it');
    }
  }
});
