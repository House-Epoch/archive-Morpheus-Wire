import test from 'node:test';
import assert from 'node:assert/strict';
import { parseScriptStructure } from '../../service/sa/script-structure.mjs';
import { splitSourceInto25TokenSlices } from '../../service/sa/token-slicer.mjs';

function timePointsFor(source, startOrder, targetTokens = 25) {
  const { slices } = splitSourceInto25TokenSlices(source.text, {
    targetTokens, minTokens: Math.min(20, targetTokens), maxTokens: Math.max(30, targetTokens),
    snapToPunctuation: false, source_id: source.id,
  });
  return slices.map((slice, i) => ({
    id: `time_point_${String(startOrder + i).padStart(4, '0')}`,
    order: startOrder + i, text: slice.text, source_span: slice.source_span,
  }));
}

test('source spans map full-source words to their source time point across token-split words and multiple sources', () => {
  const first = { id: 'source_1', order: 1, text: "The hero's coat." };
  const second = { id: 'source_2', order: 2, text: ['EVAN (V.O.)', '“Hello there.”'].join('\n') };
  const firstTps = timePointsFor(first, 1, 2);
  const secondTps = timePointsFor(second, firstTps.length + 1);
  const blocks = parseScriptStructure({ sources: [first, second], timePoints: [...firstTps, ...secondTps] }).dialogue_blocks;
  const voice = blocks.find(b => b.line === '“Hello there.”');
  assert.ok(voice);
  assert.equal(voice.delivery, 'voiceover');
  assert.equal(voice.start_time_point, secondTps[0].id);
});

test('incomplete source spans preserve the established time-point stream fallback', () => {
  const first = { id: 'source_1', order: 1, text: "The hero's coat." };
  const second = { id: 'source_2', order: 2, text: ['EVAN (V.O.)', '“Hello there.”'].join('\n') };
  const firstTps = timePointsFor(first, 1, 2);
  const secondTps = timePointsFor(second, firstTps.length + 1);
  const all = [...firstTps, ...secondTps];
  const mixed = all.map((tp, i) => i === all.length - 1 ? (({ source_span, ...rest }) => rest)(tp) : tp);
  const noSpans = all.map(({ source_span, ...tp }) => tp);
  assert.deepEqual(
    parseScriptStructure({ sources: [first, second], timePoints: mixed }),
    parseScriptStructure({ sources: [first, second], timePoints: noSpans }),
  );
});

test('a double-spaced continuation stays in the utterance while explicit cues and scene headings remain boundaries', () => {
  const source = { id: 'source_1', order: 1, text: [
    'EVAN (V.O.)',
    'I started leaving tools out of',
    'alignment.   Which, for me, was',
    'basically a common-law marriage.',
    '',
    'JULIE',
    'You look nice.',
    '',
    'INT. BAR - NIGHT',
    'Ben enters.',
  ].join('\n') };
  const tps = timePointsFor(source, 1, 100);
  const blocks = parseScriptStructure({ sources: [source], timePoints: tps }).dialogue_blocks;
  assert.equal(blocks.filter(b => b.speaker === 'EVAN' && b.delivery === 'voiceover').length, 1);
  assert.equal(blocks.find(b => b.speaker === 'EVAN')?.line, 'I started leaving tools out of alignment. Which, for me, was basically a common-law marriage.');
  assert.equal(blocks.filter(b => b.speaker === 'JULIE').length, 1);
  assert.equal(blocks.find(b => b.speaker === 'JULIE')?.line, 'You look nice.');
  assert.ok(!blocks.some(b => b.line.includes('Ben enters.')));
});