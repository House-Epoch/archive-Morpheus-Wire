import test from 'node:test';
import assert from 'node:assert/strict';
import { compactJobOptions } from '../../service/sa/job-options.mjs';
import { issueJob, STAGE_FORMS } from '../../service/sa/pass.mjs';
import { buildForm } from '../../service/sa/forms.mjs';
import { buildTimePointForm } from '../../service/sa/time_points.mjs';
import {buildSemanticForm} from '../../service/sa/semantics.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

function expand(value, lists) {
  if (Array.isArray(value)) return value.map(v => expand(v, lists));
  if (!value || typeof value !== 'object') return value;
  return Object.fromEntries(Object.entries(value).map(([key, v]) =>
    ['options_ref', 'time_points_ref'].includes(key)
      ? [key.slice(0, -4), lists[v]]
      : [key, expand(v, lists)]));
}

test('large issued loop jobs list only the window time points; every other option is unchanged', async () => {
  const {store, project_id} = await projectWithTimePoints(1001);
  const graph = await loadGraph(store, project_id);
  const full = Object.fromEntries(STAGE_FORMS.extract.map(kind =>
    [kind, kind === 'time_point' ? buildTimePointForm(graph) : kind === 'semantic_relation' ? buildSemanticForm(graph) : buildForm(kind, graph)]));
  const job = await issueJob(store, project_id);
  assert.equal(job.job, 'extract_time_point_0001');
  assert.match(job.source, /^\[time_point_0001\]/);
  const forms = job.option_lists ? expand(job.forms, job.option_lists) : job.forms;
  const window = job.source.match(/time_point_\d+/g);
  for (const [kind, form] of Object.entries(forms)) {
    if (form.time_points) assert.deepEqual(form.time_points, window, kind);
    if (form.fields?.time_points?.options) assert.deepEqual(form.fields.time_points.options, window, kind);
    // apart from the window scoping, the form is the full form
    const scoped = structuredClone(full[kind]);
    if (scoped.time_points) scoped.time_points = window;
    if (scoped.fields?.time_points?.options) scoped.fields.time_points.options = window;
    assert.deepEqual(form, scoped, kind);
  }
  // windows lists the open extract jobs by their first time point (the 1001st point is a window of its own); nothing else names one
  assert.equal(job.windows.open.at(-1), 'extract_time_point_1001');
  assert.ok(!JSON.stringify({ ...job, windows: undefined }).includes('time_point_1001'));
  assert.ok(JSON.stringify(job.forms).length < JSON.stringify(full).length / 10);   // ~11 KB vs ~155 KB at 1001 time points
  assert.match(job.instructions, /TIME POINT OPTIONS/);
});

test('small jobs, unique lists, and non-reference arrays are unchanged', () => {
  const small = {instructions:'Fill forms', forms:{a:{options:['one']}, b:{options:['one']}}};
  assert.equal(compactJobOptions(small), small);
  const big = Array.from({length:50}, (_,i) => 'item_' + i);
  const unique = {instructions:'Fill forms', forms:{a:{options:big}, b:{known_nodes:big}}};
  assert.equal(compactJobOptions(unique), unique);
});

test('packing is lossless and does not mutate forms or combine distinct options', () => {
  const a = Array.from({length:40}, (_,i) => 'a_' + i);
  const b = Array.from({length:40}, (_,i) => 'b_' + i);
  const forms = {one:{options:a}, two:{time_points:a}, three:{options:b}, four:{options:b}};
  const before = structuredClone(forms);
  const packed = compactJobOptions({forms,instructions:'Original instructions'});
  assert.deepEqual(forms, before);
  assert.equal(Object.keys(packed.option_lists).length, 2);
  assert.deepEqual(expand(packed.forms, packed.option_lists), forms);
});
