import test from 'node:test';
import assert from 'node:assert/strict';
import { issueWorkspaceForm, compileWorkspaceForm } from '../service/workspace_forms.mjs';

const graph = { nodes: [{ id: 'media_style_painterly', kind: 'media_style', fields: { name: 'painterly' } },
  { id: 'media_style_line_art', kind: 'media_style', fields: { name: 'line_art' } }],
  time_points: [{ id: 'time_point_0001', text: 'Julie waits.' }, { id: 'time_point_0002', text: 'Julie leaves.' }] };
const media = [{ id: 'media_painterly_trial' }, { id: 'media_line_art_trial' }];
const first = { media_style: 'media_style_painterly', style_ref: ['media_painterly_trial'] };
const second = { media_style: 'media_style_line_art', style_ref: ['media_line_art_trial'] };
const issue = () => issueWorkspaceForm({ form_id: 'form_workspace_trial', graph, media, default_style: first, library: [first, second] });
const answer = issued => {
  const filled = structuredClone(issued); filled.fields.name = 'Julie Trailer'; filled.fields.output = 'trailer';
  filled.fields.time_points = [issued.choices.time_points[1].label, issued.choices.time_points[0].label, issued.choices.time_points[1].label].join('\n');
  return filled;
};

test('workspace form compiles code-owned IDs and preserves requested order and repeats', () => {
  const issued = issue(), filled = answer(issued), result = compileWorkspaceForm(issued, filled);
  assert.equal(result.accepted, true); assert.equal(result.workspace_id, 'workspace_julie_trailer');
  assert.deepEqual(result.time_points, ['time_point_0002', 'time_point_0001', 'time_point_0002']);
  assert.equal(result.media_style, first.media_style); assert.deepEqual(result.style_ref, first.style_ref);
});
test('a library style pick brings its stored image references without rewriting IDs', () => {
  const issued = issue(), filled = answer(issued);
  filled.fields.media_style = issued.choices.media_style.find(choice => choice.media_style === second.media_style).label;
  assert.deepEqual(compileWorkspaceForm(issued, filled).style_ref, second.style_ref);
});
test('extra fields, changed routing, custom IDs and image URLs cannot cross the form boundary', () => {
  for (const mutate of [filled => { filled.fields.extra = 'injected'; }, filled => { filled.workspace_id = 'workspace_other'; },
    filled => { filled.fields.time_points = 'time_point_0001'; }, filled => { filled.fields.style_ref = 'https://untrusted.invalid/image.png'; },
    filled => { filled.choices.media_style[0].media_style = 'media_style_other'; }]) {
    const issued = issue(), filled = answer(issued); mutate(filled);
    assert.equal(compileWorkspaceForm(issued, filled).accepted, false);
  }
});
test('unselected optional style fields raise flags without preventing a saved workspace', () => {
  const issued = issueWorkspaceForm({ form_id: 'form_workspace_no_style', graph, media: [] });
  const filled = answer(issued), result = compileWorkspaceForm(issued, filled);
  assert.equal(result.accepted, true); assert.equal(result.flags.length, 2);
});
