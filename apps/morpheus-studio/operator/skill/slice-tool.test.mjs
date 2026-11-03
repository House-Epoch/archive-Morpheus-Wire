import { test } from 'node:test';
import assert from 'node:assert/strict';
import { indexGraph } from './binding.mjs';
import { SLICE_TOOL, sliceText, fullListBlock, toolLoop } from './slice-tool.mjs';

const TEXTS = [
  'Tony Stark walks into Central Perk and orders coffee.',
  'He sits down by the window.',
  'Captain Jack Sparrow shouts from the bar.',
  'Wayne Manor is quiet tonight.',
  'Tony Stark pays and leaves.',
  'A stormtrooper raises a blaster.',
  'Beat seven is here.',
  'Beat eight is here.',
  'Beat nine is here.',
  'Beat ten is here.',
];

function fakeGraph() {
  const time_points = TEXTS.map((text, i) => ({
    id: `time_point_${String(i + 1).padStart(4, '0')}`, text, order: i + 1,
  }));
  const nodes = [
    { id: 'char_tony', name: 'Tony Stark', kind: 'characters', time_points: ['time_point_0001', 'time_point_0002', 'time_point_0005'] },
    { id: 'char_jack', name: 'Captain Jack Sparrow', kind: 'characters', time_points: ['time_point_0003'] },
    { id: 'char_storm', name: 'A STORMTROOPER', kind: 'characters', time_points: ['time_point_0006', 'time_point_0009'] },
    { id: 'loc_wayne', name: 'Wayne Manor', kind: 'locations', time_points: ['time_point_0004'] },
  ];
  return indexGraph({ time_points, nodes, parents: {}, semantic: [] });
}

test('sliceText: node ids with radius 1 give the right lines and gaps print ...', () => {
  const g = fakeGraph();
  const out = sliceText(g, { node_ids: ['char_tony'], radius: 0 });
  assert.equal(out, [
    '[time_point_0001] Tony Stark walks into Central Perk and orders coffee.',
    '[time_point_0002] He sits down by the window.',
    '...',
    '[time_point_0005] Tony Stark pays and leaves.',
  ].join('\n'));
  const wide = sliceText(g, { node_ids: ['char_tony'] });
  assert.equal(wide.split('\n').length, 6);
  assert.ok(wide.startsWith('[time_point_0001]'));
  assert.ok(wide.includes('[time_point_0003] Captain Jack Sparrow shouts from the bar.'));
  assert.ok(!wide.includes('...'));
});

test('sliceText: time point ids and radius are honoured', () => {
  const g = fakeGraph();
  const out = sliceText(g, { time_points: ['time_point_0010'], radius: 2 });
  assert.equal(out.split('\n').length, 3);
  assert.ok(out.startsWith('[time_point_0008]'));
  assert.ok(out.endsWith('[time_point_0010] Beat ten is here.'));
});

test('sliceText: radius has no upper cap (only a floor of 0)', () => {
  const g = fakeGraph();
  const high = sliceText(g, { time_points: ['time_point_0001'], radius: 99 });
  assert.equal(high.split('\n').length, g.tps.length);   // the whole story is in reach; the tool description says read narrowly
  assert.ok(high.split('\n').at(-1).startsWith('[' + g.tps.at(-1).id + ']'));
  const neg = sliceText(g, { time_points: ['time_point_0005'], radius: -4 });
  assert.equal(neg, '[time_point_0005] Tony Stark pays and leaves.');
});

test('sliceText: unknown ids are listed in a final line', () => {
  const g = fakeGraph();
  const out = sliceText(g, { node_ids: ['char_tony', 'char_nope'], radius: 0 }).split('\n');
  assert.equal(out.at(-1), 'unknown: char_nope');
  const none = sliceText(g, { node_ids: ['char_nope'], time_points: ['time_point_9999'] });
  assert.equal(none, 'no matching time points\nunknown: char_nope, time_point_9999');
  assert.equal(sliceText(g, {}), 'no matching time points');
});

test('sliceText: maxWords truncation ends with (truncated)', () => {
  const g = fakeGraph();
  const out = sliceText(g, { time_points: ['time_point_0007', 'time_point_0008', 'time_point_0009', 'time_point_0010'], radius: 0 }, { maxWords: 8 });
  const lines = out.split('\n');
  assert.equal(lines.at(-1), '(truncated)');
  assert.equal(lines.filter(l => l.startsWith('[time_point_')).length, 2);
});

test('fullListBlock: header plus one line per node, each id once, in order', () => {
  const g = fakeGraph();
  const chars = g.byKind('characters');
  const block = fullListBlock(g, chars).split('\n');
  assert.equal(block[0], 'FULL LIST (3 nodes, every node of this type, never split):');
  assert.equal(block.length, 4);
  assert.deepEqual(block.slice(1).map(l => l.split(' | ')[0]), chars.map(n => n.id));
  assert.equal(block[1], 'char_tony | Tony Stark | 3 tp: time_point_0001..time_point_0005 | "Tony Stark walks into Central Perk and orders coffee."');
  assert.equal(block[3], 'char_storm | A STORMTROOPER | 2 tp: time_point_0006..time_point_0009 | "A stormtrooper raises a blaster."');
});

test('toolLoop: a read_slices call on round 1 and the answer on round 2', async () => {
  const g = fakeGraph();
  const seen = [];
  const ask = async args => {
    seen.push(args);
    if (seen.length === 1) {
      return {
        text: '', input: 10, output: 2, reasoning: 0, cached: 0,
        calls: [{ id: 'call_1', type: 'function', function: { name: 'read_slices', arguments: JSON.stringify({ time_points: ['time_point_0003'], radius: 0 }) } }],
      };
    }
    return { text: '{"groups":[]}', calls: [], input: 5, output: 3 };
  };
  const res = await toolLoop(ask, { callType: 'binding_characters', tier1: 'SYSTEM', tier3: 'USER', model: 'm', g });
  assert.equal(res.rounds, 2);
  assert.equal(res.text, '{"groups":[]}');
  assert.equal(res.toolCalls.length, 1);
  assert.deepEqual(res.toolCalls[0], { name: 'read_slices', args: { time_points: ['time_point_0003'], radius: 0 } });
  assert.equal(res.input, 15);
  assert.equal(res.output, 5);
  const toolMsg = seen[1].messages.find(m => m.role === 'tool');
  assert.equal(toolMsg.tool_call_id, 'call_1');
  assert.ok(toolMsg.content.includes('[time_point_'));
  assert.equal(seen[0].tools[0], SLICE_TOOL);
  assert.equal(seen[1].tools[0], SLICE_TOOL);
});

test('toolLoop: bad JSON arguments become {} and an unknown tool gets a plain answer', async () => {
  const g = fakeGraph();
  let n = 0;
  const ask = async () => {
    n++;
    if (n === 1) {
      return { text: '', calls: [
        { id: 'a', type: 'function', function: { name: 'read_slices', arguments: '{not json' } },
        { id: 'b', type: 'function', function: { name: 'other_tool', arguments: '{}' } },
      ] };
    }
    return { text: 'done', calls: [] };
  };
  const seenTools = [];
  const res = await toolLoop(ask, { callType: 'c', tier1: 'S', tier3: 'U', g, onTool: t => seenTools.push(t) });
  assert.deepEqual(res.toolCalls, [{ name: 'read_slices', args: {} }, { name: 'other_tool', args: {} }]);
  assert.equal(seenTools.length, 2);
  assert.equal(res.text, 'done');
});

test('toolLoop: maxRounds 1 makes a single call without tools', async () => {
  const g = fakeGraph();
  const calls = [];
  const ask = async args => {
    calls.push(args);
    return { text: '{"groups":[]}', calls: [] };
  };
  const res = await toolLoop(ask, { callType: 'c', tier1: 'S', tier3: 'U', g, maxRounds: 1 });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].tools, undefined);
  assert.equal(res.rounds, 1);
  assert.equal(res.toolCalls.length, 0);
  assert.equal(res.text, '{"groups":[]}');
});

test('toolLoop: no round cap, but a stalled read loop (the same read again) gets one ask without tools and ends', async () => {
  const g = fakeGraph();
  const asks = [];
  const ask = async a => { asks.push(a); return a.tools ? { text: '', calls: [{ id: 'c' + asks.length, function: { name: 'read_slices', arguments: '{"time_points":["time_point_0001"]}' } }] } : { text: '{"ok":true}', calls: [] }; };
  const res = await toolLoop(ask, { callType: 'c', tier1: 'S', tier3: 'U', g });
  assert.equal(res.rounds, 3, 'read, repeat (stall), answer');
  assert.equal(asks.at(-1).tools, undefined);
  assert.equal(res.text, '{"ok":true}');
});
test('toolLoop: new reads keep going past the old 8-round cap', async () => {
  const g = fakeGraph();
  let n = 0;
  const ask = async a => (++n <= 12 ? { text: '', calls: [{ id: 'c' + n, function: { name: 'read_slices', arguments: JSON.stringify({ time_points: ['time_point_000' + (1 + (n % 9))], radius: n }) } }] } : { text: '{}', calls: [] });
  const res = await toolLoop(ask, { callType: 'c', tier1: 'S', tier3: 'U', g });
  assert.equal(res.rounds, 13);
});
