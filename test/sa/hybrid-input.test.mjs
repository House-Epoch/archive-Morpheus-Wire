import test from 'node:test';
import assert from 'node:assert/strict';
import { loadHybridInput } from '../../service/sa/hybrid/input.mjs';
import { addSource } from '../../service/sa/sources.mjs';
import { segmentSourceIntoTokenSlices } from '../../service/sa/token-slicer.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const SCRIPT = Array.from({ length: 40 }, (_, i) => `Ren walks to door ${i + 1}, and the rain keeps falling on the roof.`).join('\r\n\r\n');

async function sliced(text = SCRIPT) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const project = await createProject(store, { owner_id: user.id, name: 'Input' });
  const source = await addSource(store, { project_id: project.id, text, created_by: user.id });
  await segmentSourceIntoTokenSlices(store, project.id, source.id);
  return { store, project_id: project.id, source };
}

test('points keep the production time point ids and order', async () => {
  const { store, project_id, source } = await sliced();
  const stored = (await store.list('sa_time_points', { project_id })).sort((a, b) => a.order - b.order);
  const input = await loadHybridInput(store, project_id);
  assert.ok(stored.length > 3);
  assert.equal(input.source_id, source.id);
  assert.equal(input.points.length, stored.length);
  input.points.forEach((p, i) => {
    assert.equal(p.n, i + 1);
    assert.equal(p.id, String(i + 1).padStart(4, '0'));
    assert.equal(p.tp_id, stored[i].id, 'production id unchanged');
    assert.equal(p.text, stored[i].text.trim());
    assert.equal(input.text.slice(p.start, p.end).trim(), p.text);
  });
});

test('text is the stored source (LF, trimmed) and marked carries [tpNNNN]  before every time point', async () => {
  const { store, project_id } = await sliced();
  const input = await loadHybridInput(store, project_id);
  assert.ok(!input.text.includes('\r'));
  assert.equal(input.text, input.text.trim());
  for (const p of input.points) assert.ok(input.marked.includes(`[tp${p.id}] ${p.text.slice(0, 12)}`), p.id);
  assert.equal((input.marked.match(/\[tp\d{4}\] /g) ?? []).length, input.points.length);
  assert.ok(input.marked.startsWith('[tp0001] '));
  assert.equal(input.marked.replace(/\[tp\d{4}\] /g, ''), input.points.map(p => input.text.slice(p.start, p.end)).join(''));
});

test('two sources (an added source) read as one story in time-point order', async () => {
  const { store, project_id, source } = await sliced('Ren waits by the door. The rain stops.');
  const second = await addSource(store, { project_id, text: 'Mara arrives with a lantern. She smiles.', created_by: 'u' });
  await segmentSourceIntoTokenSlices(store, project_id, second.id);
  const input = await loadHybridInput(store, project_id);
  assert.equal(input.points.length, 2);
  assert.deepEqual(input.points.map(p => p.tp_id), (await store.list('sa_time_points', { project_id })).sort((a, b) => a.order - b.order).map(t => t.id));
  assert.match(input.marked, /^\[tp0001\] Ren waits[\s\S]*\[tp0002\] Mara arrives/);
  assert.equal(input.source_id, source.id);
});

test('no source or no time points throws HYBRID_SOURCE_MISSING', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  await assert.rejects(loadHybridInput(store, project_id), /HYBRID_SOURCE_MISSING/);
  const withTps = await projectWithTimePoints(2);   // time points but no stored source row
  await assert.rejects(loadHybridInput(withTps.store, withTps.project_id), /HYBRID_SOURCE_MISSING/);
  const withSource = await sliced();
  for (const t of await withSource.store.list('sa_time_points', { project_id: withSource.project_id })) await withSource.store.remove('sa_time_points', { project_id: withSource.project_id, id: t.id });
  await assert.rejects(loadHybridInput(withSource.store, withSource.project_id), /HYBRID_SOURCE_MISSING/);
});
