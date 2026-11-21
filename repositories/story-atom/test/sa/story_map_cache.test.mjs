import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { getCachedStoryMap, invalidateStoryMapCache, readWindow } from '../../service/sa/reads.mjs';

const sourceText = 'EVAN (V.O.)\nAlpha line.\nJULIE\nBravo line.\nAction follows.';
const split = sourceText.indexOf('JULIE');
const tail = sourceText.indexOf('Action follows.');
function source(projectId, id = 'source_a', order = 1, text = sourceText) {
  return { project_id: projectId, id, order, format: 'script', text };
}
function points(projectId, { sourceId = 'source_a', firstOrder = 1, secondOrder = 2, firstEnd = split, secondStart = split } = {}) {
  return [
    {
      project_id: projectId, id: 'time_point_0001', order: firstOrder,
      text: sourceText.slice(0, split).trim(),
      source_span: { source_id: sourceId, char_start: 0, char_end: firstEnd },
      cast: [], props: [], dialogue: [],
    },
    {
      project_id: projectId, id: 'time_point_0002', order: secondOrder,
      text: sourceText.slice(split).trim(),
      source_span: { source_id: sourceId, char_start: secondStart, char_end: sourceText.length },
      cast: [], props: [], dialogue: [],
    },
  ];
}
function mapFor(projectId, src, tps) {
  return getCachedStoryMap({ project_id: projectId, nodes: [], edges: [], sources: [src], timePoints: tps });
}
function dialogueLines(map) {
  return Object.values(map.indexes.dialogue_index).flatMap(entry => entry.lines || []);
}
function freshBase(projectId, src, tps) {
  invalidateStoryMapCache(projectId);
  const base = mapFor(projectId, src, tps);
  assert.equal(mapFor(projectId, src, tps), base, 'unchanged input hits warmed cache');
  return base;
}

test('story-map cache tracks each source/time-point structural input independently', async () => {
  const textProject = 'project_cache_text';
  const textSource = source(textProject);
  const textPoints = points(textProject);
  const textBase = freshBase(textProject, textSource, textPoints);
  const changedTextSource = source(textProject, 'source_a', 1, sourceText.replace('Alpha', 'Omega'));
  const textMap = mapFor(textProject, changedTextSource, textPoints);
  assert.notEqual(textMap, textBase, 'source content alone invalidates cache');
  assert.ok(dialogueLines(textMap).some(d => d.line === 'Omega line.'));
  assert.ok(!dialogueLines(textMap).some(d => d.line === 'Alpha line.'));
  const store = createMemoryStore();
  await store.insert('sa_projects', { id: textProject, owner_id: 'user_cache_test', name: 'Cache test' });
  await store.insert('sa_sources', changedTextSource);
  for (const tp of textPoints) await store.insert('sa_time_points', tp);
  const textWindow = await readWindow(store, textProject, 'time_point_0001', 'time_point_0002');
  assert.ok(textWindow.time_points.some(tp => tp.dialogue?.some(line => line.line.includes('Omega line.'))));
  assert.ok(!textWindow.time_points.some(tp => tp.dialogue?.some(line => line.line.includes('Alpha line.'))));

  const identityProject = 'project_cache_identity';
  const identityPoints = points(identityProject);
  const identityBase = freshBase(identityProject, source(identityProject), identityPoints);
  const identityMap = mapFor(identityProject, source(identityProject, 'source_b'), identityPoints);
  assert.notEqual(identityMap, identityBase, 'source identity alone invalidates cache');
  assert.deepEqual(
    dialogueLines(identityMap).map(({ time_point, line, delivery }) => ({ time_point, line, delivery })),
    [
      { time_point: 'time_point_0001', line: 'Alpha line.', delivery: 'voiceover' },
      { time_point: 'time_point_0002', line: 'Bravo line. Action follows.', delivery: 'on_camera' },
    ],
    'incompatible identity metadata recomputes using the established stream fallback',
  );

  const sourceOrderProject = 'project_cache_source_order';
  const sourceOrderPoints = points(sourceOrderProject);
  const sourceOrderBase = freshBase(sourceOrderProject, source(sourceOrderProject, 'source_a', 1), sourceOrderPoints);
  const sourceOrderMap = mapFor(sourceOrderProject, source(sourceOrderProject, 'source_a', 2), sourceOrderPoints);
  assert.notEqual(sourceOrderMap, sourceOrderBase, 'source order alone invalidates cache');
  assert.deepEqual(
    dialogueLines(sourceOrderMap).map(({ time_point, line, delivery }) => ({ time_point, line, delivery })),
    dialogueLines(sourceOrderBase).map(({ time_point, line, delivery }) => ({ time_point, line, delivery })),
    'source-order metadata-only update preserves derived dialogue mapping',
  );

  const spanProject = 'project_cache_span';
  const spanPoints = points(spanProject);
  const spanBase = freshBase(spanProject, source(spanProject), spanPoints);
  const shiftedSpanPoints = points(spanProject, { firstEnd: tail, secondStart: tail });
  const spanMap = mapFor(spanProject, source(spanProject), shiftedSpanPoints);
  assert.notEqual(spanMap, spanBase, 'source span alone invalidates cache');
  assert.equal(dialogueLines(spanMap).find(d => d.line.includes('Bravo line.'))?.time_point, 'time_point_0001', 'updated span moves line attribution to the first time point');

  const tpOrderProject = 'project_cache_tp_order';
  const orderedPoints = points(tpOrderProject);
  const orderBase = freshBase(tpOrderProject, source(tpOrderProject), orderedPoints);
  const shiftedOrderPoints = points(tpOrderProject, { firstOrder: 2, secondOrder: 1 });
  const orderMap = mapFor(tpOrderProject, source(tpOrderProject), shiftedOrderPoints);
  assert.notEqual(orderMap, orderBase, 'time-point order alone invalidates cache');
  assert.deepEqual(orderMap.time_points.map(tp => tp.id), ['time_point_0002', 'time_point_0001'], 'derived time points follow the updated order');
});
