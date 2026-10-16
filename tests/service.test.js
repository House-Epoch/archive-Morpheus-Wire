import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { service } from '../src/service.js';
import { chrWindow, keyOf, selectionPayload, storyOf } from '../src/ui/data.js';
import { axisX, layoutWindow, newMemo } from '../src/ui/layout.js';
import { stack } from './stack.js';

// An open_workspace payload: 25 CHR events (listed out of order), a few nodes that take part in them, an owner
// reached only through belongs_to, and a node that touches only a late event.
function sample() {
  const node = (cid, type, label = cid) => ({ cid, type, wave: null, category: null, label, media_id: null, links: 0, summary: null, order: null });
  const chr = Array.from({ length: 25 }, (_, i) => node('chr_' + String(i + 1).padStart(4, '0'), 'chr', 'Event ' + (i + 1)));
  const nodes = [chr[9], ...chr.slice(0, 9), ...chr.slice(10), node('cast_ren', 'cast', 'Ren'), node('cast_far', 'cast', 'Far'),
    node('subloc_row', 'subloc', 'Lantern row'), node('loc_market', 'loc', 'Night market'), node('dlgx_oath', 'dlgx', 'Oath')];
  const edge = (from, to, type = 'participates_in') => ({ from_cid: from, to_cid: to, type });
  const edges = [...[3, 9, 11, 15].map(n => edge('cast_ren', 'chr_' + String(n).padStart(4, '0'))), edge('cast_far', 'chr_0024'),
    edge('subloc_row', 'chr_0013'), edge('subloc_row', 'loc_market', 'belongs_to'), edge('dlgx_oath', 'chr_0011', 'belongs_to')];
  return { project: { id: 'p1', name: 'Night Market', revision: 7 }, graph: { nodes, edges, revision: 3 }, media: [] };
}
const cids = win => win.nodes.map(n => n.cid).sort();

test('this service is the sdk role with the built inline workspace', async () => {
  assert.deepEqual([service.role, service.redirectPolicy, service.uiFile], ['sdk', 'allowlist', 'dist/widget.html']);
  const html = await readFile(new URL('../' + service.uiFile, import.meta.url), 'utf8');
  assert.match(html, /^<!doctype html>/);
  assert.ok(html.includes('openai:set_globals'), 'ChatGPT bridge is bundled');
  assert.ok(html.includes('ui/update-model-context'), 'MCP Apps bridge is bundled');
  assert.ok(!html.includes('</script') || html.indexOf('</script') === html.lastIndexOf('</script'), 'no early script close');
});

test('the built workspace is served to ChatGPT and Claude', async () => {
  const html = await readFile(new URL('../' + service.uiFile, import.meta.url), 'utf8');
  const s = await stack({ service: { ...service, ui: html } });
  try {
    for (const [client, mime] of [['chatgpt', 'text/html;profile=mcp-app'], ['claude', 'text/html;profile=mcp-app']]) {
      const content = (await s.rpc('resources/read', { uri: 'ui://morpheus-wire/workspace.html' }, { client })).body.result.contents[0];
      assert.equal(content.mimeType, mime);
      assert.equal(content.text, html);
    }
  } finally { await s.close(); }
});

test('the Project window holds ten CHR events in story order and only the story that touches them', () => {
  const story = storyOf(sample());
  const first = chrWindow(story);
  assert.deepEqual(first.window.chr_cids, Array.from({ length: 10 }, (_, i) => 'chr_' + String(i + 1).padStart(4, '0')));
  assert.deepEqual([first.window.total_chr, first.window.has_prev, first.window.has_next], [25, false, true]);
  assert.deepEqual(cids(first), ['cast_ren']);
  const ren = first.nodes[0];
  assert.deepEqual([ren.in_window, ren.window_chr_cids, ren.chr_span], ['first_degree', ['chr_0003', 'chr_0009'], { first_index: 2, last_index: 14 }]);

  const second = chrWindow(story, { start: 10 });
  assert.deepEqual(cids(second), ['cast_ren', 'dlgx_oath', 'loc_market', 'subloc_row']);
  assert.equal(second.nodes.find(n => n.cid === 'loc_market').in_window, 'context', 'an owner comes in one hop from a participant');
  const shown = new Set([...second.chr_events, ...second.nodes].map(n => n.cid));
  assert.ok(second.edges.every(e => shown.has(e.from.cid) && shown.has(e.to.cid)), 'edges only between drawn nodes');
  assert.equal(second.strip.length, 25);

  const anchored = chrWindow(story, { anchor: keyOf('chr_0024') });
  assert.deepEqual([anchored.window.start_chr_index, anchored.window.chr_cids.at(-1)], [15, 'chr_0025'], 'the last window stays full');
  assert.deepEqual(cids(anchored), ['cast_far'], 'Ren is last in chr_0015, before this window');
});

test('the layout keeps a node in place while its window events stay the same', () => {
  const story = storyOf(sample());
  const memo = newMemo();
  const a = layoutWindow(chrWindow(story, { start: 10 }), memo);
  const b = layoutWindow(chrWindow(story, { start: 11 }), memo);
  assert.deepEqual(b.get(keyOf('subloc_row')), a.get(keyOf('subloc_row')), 'chr_0013 is in both windows');
  assert.deepEqual(b.get(keyOf('chr_0015')), a.get(keyOf('chr_0015')), 'events sit on one project-wide axis');
  assert.equal(a.get(keyOf('cast_ren')).x, (axisX(10) + axisX(14)) / 2);
  assert.equal(b.get(keyOf('cast_ren')).x, axisX(14), 'Ren moves only because chr_0011 left the window');
});

test('a selection names the node, its scope and the window, and clearing it says so', () => {
  const story = storyOf(sample());
  const win = chrWindow(story).window;
  const picked = selectionPayload(story, { type: 'node', key: keyOf('cast_ren') }, win);
  assert.equal(picked.kind, 'morpheus.selection/v1');
  assert.deepEqual(picked.selection, { type: 'node', selected_node_id: 'shared/cast_ren', cid: 'cast_ren', scope: null, node_type: 'cast', label: 'Ren', version: null, revision_id: null, asset_id: null, time_ms: null, offset_ms: null });
  assert.deepEqual(picked.active_chr_window, { start_chr_index: 0, limit: 10, total_chr: 25, first_cid: 'chr_0001', last_cid: 'chr_0010' });
  assert.equal(picked.pinned, true);
  assert.match(picked.summary, /cast_ren .*"Ren".*CHR 01–10 of 25/);
  // A moment pinned from the cut carries its time in the sequence and into the clip.
  const moment = selectionPayload(story, { type: 'chr_event', key: keyOf('chr_0003'), time_ms: 84000, offset_ms: 3000 }, win);
  assert.deepEqual([moment.selection.time_ms, moment.selection.offset_ms], [84000, 3000]);
  assert.match(moment.summary, /at 1:24 in the cut \(0:03 into the clip\)/);
  const cleared = selectionPayload(story, null, win);
  assert.deepEqual([cleared.selection.type, cleared.pinned], ['none', false]);
  assert.match(cleared.summary, /^Cleared the selection/);
});

test('v1 contract shapes: speakers come in, clips are sliced per moment, boards are frames and stale media is not current', () => {
  const payload = sample();
  payload.graph.nodes.push({ cid: 'dlgx_warning', type: 'dlgx', label: 'Warning' }, { cid: 'cast_voice', type: 'cast', label: 'Voice' });
  payload.graph.edges.push({ from_cid: 'dlgx_warning', to_cid: 'chr_0004', type: 'belongs_to' }, { from_cid: 'dlgx_warning', to_cid: 'cast_voice', type: 'spoken_by' });
  payload.media = [
    { asset_id: 'clip', mime_type: 'video/mp4', status: 'ready', duration_ms: 10000 },
    { asset_id: 'cell', mime_type: 'image/png', status: 'ready' },
    { asset_id: 'old', mime_type: 'video/mp4', status: 'ready', duration_ms: 5000 },
  ];
  const link = (cid, asset_id, role, extra = {}) => ({ association_id: cid + asset_id, cid, scope: null, asset_id, role, is_primary_thumbnail: false, sort_order: 0, ...extra });
  payload.associations = [
    link('chr_0003', 'clip', 'shot_render', { association_meta: { clip_start_ms: 0, clip_duration_ms: 5000 } }),
    link('chr_0004', 'clip', 'shot_render', { association_meta: { clip_start_ms: 5000, clip_duration_ms: 5000 } }),
    link('chr_0005', 'cell', 'board_cell', { association_meta: { board_id: 'board_01', cell_label: 'Cam B' } }),
    link('chr_0006', 'old', 'shot_render', { is_stale: true }),
  ];
  // The same cid in two mediums: an export edge names its scope, and only that scene is tied to chr_0002.
  payload.graph.nodes.push({ cid: 'scene_0001', type: 'scene', scope: 'comic', label: 'Comic opening' }, { cid: 'scene_0001', type: 'scene', scope: 'trailer', label: 'Trailer opening' });
  payload.graph.edges.push({ from_cid: 'scene_0001', from_scope: 'trailer', to_cid: 'chr_0002', type: 'cites' });
  const story = storyOf(payload);
  const win = chrWindow(story);
  assert.deepEqual(win.nodes.filter(n => n.cid === 'scene_0001').map(n => n.scope), ['trailer']);
  assert.equal(win.nodes.find(n => n.cid === 'cast_voice')?.in_window, 'speaker', 'a line of dialogue is enough to bring its speaker in');
  const state = cid => story.stateOf.get(keyOf(cid));
  assert.deepEqual([state('chr_0004').state, state('chr_0004').clip_start_ms, state('chr_0004').clip_duration_ms], ['clip', 5000, 5000]);
  assert.equal(state('chr_0005').state, 'frame');
  assert.equal(state('chr_0006').state, 'written', 'a stale clip is kept but is not the current clip');
  assert.deepEqual(win.chr_events.map(e => e.media_state).slice(2, 6), ['clip', 'clip', 'frame', 'written']);
});

test('a project with no CHR events yet shows its scenes and beats on the timeline', () => {
  const payload = sample();
  payload.graph.nodes = [
    { cid: 'scene_b', type: 'scene', label: 'Second', order: 2 }, { cid: 'beat_a', type: 'beat', label: 'First', order: 1 },
    { cid: 'cast_ren', type: 'cast', label: 'Ren' },
  ];
  payload.graph.edges = [{ from_cid: 'cast_ren', to_cid: 'scene_b', type: 'participates_in' }];
  const story = storyOf(payload);
  const win = chrWindow(story);
  assert.equal(win.stand_in, true);
  assert.deepEqual(win.window.chr_cids, ['beat_a', 'scene_b']);
  assert.deepEqual(cids(win), ['cast_ren']);
});
