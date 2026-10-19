import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import * as forms from '../service/node_forms.mjs';
import { buildTimelineOrder, createTimelineStorage } from '../service/timeline_placement.mjs';
import { createPipelineRuntime } from '../service/pipeline.mjs';
import { createAuthenticationFixture } from './authentication_fixture.mjs';

const ids = Array.from({ length: 7 }, (_, index) => 'time_point_' + String(index + 1).padStart(4, '0'));
const snapshot = {
  revision: 1, nodes: [], time_points: ids.map((id, index) => ({
    id, timeline_order: index, source_ordinal: index < 4 ? index : index - 4,
    source_id: index < 4 ? 'source_original' : 'source_added', text: 'Verbatim source words ' + index,
    source_span: { start_character: index * 25, end_character: index * 25 + 24 }
  }))
};
const issue = () => forms.issueNodeForm({
  form_id: 'form_placement_test', stage: 'rehydrate', time_points: ids.slice(4),
  source_id: 'source_added', graph: snapshot, entries: []
});
const fillPlacement = (form, row, position, anchor) => {
  form.timeline_placement.rows[row].fields.position = position;
  form.timeline_placement.rows[row].fields.anchor = anchor === undefined ? ''
    : form.timeline_placement.anchor_choices.find(choice => choice.time_point_id === anchor).label;
};

test('rehydrate embeds only new-source targets and compiles text selections into canonical placements', () => {
  const issued = issue(), filled = forms.publicNodeForm(issued);
  assert.deepEqual(issued.public_form.timeline_placement.source_time_point_ids, ids.slice(4));
  assert.deepEqual(issued.public_form.timeline_placement.anchor_choices.map(choice => choice.time_point_id), ids.slice(0, 4));
  fillPlacement(filled, 0, 'before', ids[1]);
  fillPlacement(filled, 1, 'before', ids[1]);
  fillPlacement(filled, 2, 'end');
  filled.control.completion = 'continue';
  const result = forms.compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.deepEqual(result.placements, [
    { time_point_id: ids[4], before: ids[1] }, { time_point_id: ids[5], before: ids[1] }, { time_point_id: ids[6] }
  ]);
  assert.deepEqual(result.expected_time_point_order, ids);
  assert.deepEqual(buildTimelineOrder({ ...result, source_time_point_ids: ids.slice(4) }), [ids[0], ids[4], ids[5], ids[1], ids[2], ids[3], ids[6]]);
  assert.deepEqual(result.nodes, []);
  assert.equal(result.done, false);
  assert.deepEqual(issued, issue(), 'the server-retained form stays immutable');
});

test('placement fields remain text-only and reject target, source, anchor and shape tampering', () => {
  const issued = issue();
  for (const mutate of [
    form => form.timeline_placement.rows[0].time_point_id = ids[0],
    form => form.timeline_placement.rows[0].source_text = 'changed source',
    form => form.timeline_placement.source_time_point_ids[0] = ids[0],
    form => form.timeline_placement.expected_time_point_order.reverse(),
    form => form.timeline_placement.anchor_choices[0].time_point_id = ids[4],
    form => form.timeline_placement.rows.push(structuredClone(form.timeline_placement.rows[0])),
    form => form.timeline_placement.rows[0].fields.position = { before: ids[0] }
  ]) {
    const filled = forms.publicNodeForm(issued); mutate(filled);
    const result = forms.compileNodeForm(issued, filled, snapshot);
    assert.equal(result.accepted, false); assert.equal(result.flags[0].code, 'form_shape_mismatch');
  }
  const filled = forms.publicNodeForm(issued);
  filled.timeline_placement.rows[0].fields = { position: 'before', anchor: ids[0] };
  const result = forms.compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, false);
  assert.equal(result.flags[0].code, 'invalid_timeline_anchor');
  assert.deepEqual(result.nodes, []);
});

test('blank placements preserve order; other stages do not issue placement and unknown source fails closed', () => {
  const issued = issue(), result = forms.compileNodeForm(issued, forms.publicNodeForm(issued), snapshot);
  assert.equal(result.accepted, true); assert.deepEqual(result.placements, []); assert.deepEqual(result.flags, []);
  const living = forms.issueNodeForm({ form_id: 'form_living_test', stage: 'living', time_points: ids, graph: snapshot, entries: [] });
  assert.equal(Object.hasOwn(living.public_form, 'timeline_placement'), false);
  assert.throws(() => forms.issueNodeForm({ form_id: 'form_unknown_test', stage: 'rehydrate', time_points: ids, graph: snapshot, entries: [] }), /UNKNOWN_TIMELINE_SOURCE/);
});

test('Media Style stores confirmed preset words through its issued text field without raw media pointers', () => {
  const issued = forms.issueNodeForm({ form_id: 'form_style_test', stage: 'graph_change', time_points: [ids[0]], graph: snapshot, entries: [{ kind: 'media_style' }] });
  const filled = forms.publicNodeForm(issued), entry = filled.entries[0];
  entry.fields.name = 'Ink and wash';
  entry.fields.preset_words = 'ink and wash, soft edges, muted palette';
  entry.fields.description = 'The confirmed ink and wash look.';
  entry.fields.time_points = filled.moment_catalog[0].label;
  const result = forms.compileNodeForm(issued, filled, snapshot);
  assert.equal(result.accepted, true, JSON.stringify(result.flags));
  assert.equal(result.nodes[0].fields.preset_words, entry.fields.preset_words);
  assert.equal(Object.hasOwn(entry.fields, 'style_ref'), false);
});

test('pipeline placement forms commit against real PostgreSQL with atomic stale rejection and idempotent replay', { timeout: 180000 }, async t => {
  const fixture = await createAuthenticationFixture();
  const scope = { owner_user_id: fixture.owner_user_id, project_id: fixture.project_id };
  const storage = createTimelineStorage({ rpc: fixture.rpc });
  const runtime = createPipelineRuntime({ storage, forms });
  const sourceText = count => Array.from({ length: count }, (_, index) => 'word' + index).join('  ').replace('word13', 'word13\n');
  const ready = async (run_id, count, kind = 'additional_source') => {
    await storage.openRun({ ...scope, run_id, name: 'placement_run', pipeline_kind: kind });
    return storage.completeSource({ ...scope, run_id, source_id: 'source_' + run_id, text: sourceText(count),
      buildPipeline: ({ kind, time_points }) => ({ kind, jobs: [{ stage: 'rehydrate', time_points: time_points.map(point => point.id) }] }) });
  };
  const immutableSource = graph => graph.time_points.map(({ timeline_order, ...point }) => point).sort((a, b) => a.id.localeCompare(b.id));
  try {
    const folder = new URL('../supabase/migrations/', import.meta.url);
    const matches = (await readdir(folder)).filter(name => name.endsWith('_samo_timeline_placement.sql'));
    assert.equal(matches.length, 1);
    await fixture.query(await readFile(new URL(matches[0], folder), 'utf8'));
    await ready('run_placement_original', 100, 'initial_source');
    const run = await ready('run_placement_added', 75), runScope = { ...scope, run_id: run.id };
    await storage.createWorkspace({ ...scope, workspace_id: 'workspace_placement_order', name: 'placement_order', output: 'trailer', time_points: [ids[2], ids[0], ids[3]] });
    const workspaceBefore = await fixture.query('select jsonb_agg(to_jsonb(w) order by ordinal) from public.sa_workspace_time_points w;');
    const graphBefore = await storage.readGraph(scope);
    let submitted;

    await t.test('next uses authoritative run source and accepts only text placement selections', async () => {
      const response = await runtime.next(runScope);
      assert.deepEqual(response.form.timeline_placement.source_time_point_ids, ids.slice(4));
      assert.deepEqual((await runtime.next(runScope)).form, response.form);
      submitted = structuredClone(response.form);
      fillPlacement(submitted, 0, 'before', ids[1]);
      fillPlacement(submitted, 1, 'before', ids[1]);
      fillPlacement(submitted, 2, 'after', ids[3]);
      const genre = submitted.entries.find(entry => entry.kind === 'genre' && entry.operation === 'write' && !entry.target_id);
      genre.fields.name = 'mystery';
      genre.fields.description = 'The confirmed story genre.';
      submitted.control.completion = 'continue';
      const result = await runtime.submit(runScope, submitted);
      assert.equal(result.stage, 'rehydrate'); assert.equal(result.rejected, undefined, JSON.stringify(result.flags));
      const graph = await storage.readGraph(scope);
      assert.deepEqual(graph.time_points.map(point => point.id), [ids[0], ids[4], ids[5], ids[1], ids[2], ids[3], ids[6]]);
      assert.deepEqual(immutableSource(graph), immutableSource(graphBefore));
      assert.ok(graph.nodes.some(node => node.id === 'genre_mystery'));
      assert.equal(await fixture.query('select jsonb_agg(to_jsonb(w) order by ordinal) from public.sa_workspace_time_points w;'), workspaceBefore);
      const replay = await runtime.submit(runScope, submitted);
      assert.equal(replay.accepted, true); assert.equal(replay.replayed, true);
      assert.deepEqual((await storage.readGraph(scope)).time_points, graph.time_points);
    });

    await t.test('stale order flags and rejects every node, order, version and cursor change', async () => {
      const response = await runtime.next(runScope), filled = structuredClone(response.form);
      fillPlacement(filled, 0, 'after', ids[3]);
      const theme = filled.entries.find(entry => entry.kind === 'theme' && entry.operation === 'write' && !entry.target_id);
      theme.fields.name = 'trust';
      filled.control.completion = 'continue';
      await ready('run_placement_concurrent_source', 25);
      const before = await storage.readGraph(scope), beforeRun = await storage.readRun(runScope);
      const result = await runtime.submit(runScope, filled);
      assert.equal(result.rejected, 'TIMELINE_ORDER_CONFLICT');
      const after = await storage.readGraph(scope), afterRun = await storage.readRun(runScope);
      assert.deepEqual(after, before); assert.equal(afterRun.version, beforeRun.version); assert.equal(afterRun.cursor, beforeRun.cursor);
      assert.equal(await fixture.query("select count(*) from public.sa_flags where message='TIMELINE_ORDER_CONFLICT';"), '1');
      assert.ok(!after.nodes.some(node => node.id === 'theme_trust'));
      const replay = await runtime.submit(runScope, submitted);
      assert.equal(replay.replayed, true); assert.deepEqual((await storage.readGraph(scope)).time_points, before.time_points);
    });
  } finally { await fixture.close(); }
});