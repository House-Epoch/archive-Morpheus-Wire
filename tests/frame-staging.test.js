// A frame carries Story Atom's staging line for its moment: how each person sits or stands, faces, looks, acts and is dressed
// (Nik 2026-11-05, "Yes, bring them back"; benched in web-verify/evidence/quick-wins/1-staging). The camera and every place stay
// as the render has them. The lip-sync words are for the clip, not the still. Blind: the line comes from the field, never from code.
import test from 'node:test';
import assert from 'node:assert/strict';
import { boardFramePrompt } from '../src/core/prompts/presets.js';
import { presetPrompt } from '../src/core/prompts/route-prompts.js';
import { boardCell, boardFrameJob, composePreStoryboardInputs } from '../src/core/tools/execution.js';
import { PROCESS_VERSIONS } from '../src/core/execution/process-versions.js';

const LEGEND = ['A001 = Table', 'A002 = Name One (person)'].join('\n');
const LINE = 'Wide shot. NAME ONE: subject, left, seated, facing right, looking Name Two, wearing a field coat, is lip-syncing. NAME TWO: object, right, standing, wearing a field shirt, is not lip-syncing. Background: field words.';

test('a frame with a staging line paints how each person is staged, keeping the camera and every place', () => {
  const p = boardFramePrompt({ legend: LEGEND, cast: true, location: true, action: 'Field action.', staging: LINE });
  assert.match(p, /The camera, the framing and every figure's place stay exactly as image 1 has them, and every grey figure is still painted as its actor\. From this staging take only how each person sits or stands, where they face and look, what they do and wear: Wide shot\. NAME ONE: subject, left, seated, facing right, looking Name Two, wearing a field coat\. NAME TWO: object, right, standing, wearing a field shirt\. Background: field words\. In this moment: Field action\./);
  assert.doesNotMatch(p, /lip-sync/);
});

test('without a staging line the frame prompt is unchanged', () => {
  const p = boardFramePrompt({ legend: LEGEND, cast: true, location: true });
  assert.doesNotMatch(p, /staging|framing/);
});

test('an empty frame keeps the camera and every place, and names no grey figure', () => {
  const p = boardFramePrompt({ legend: 'A001 = Table', location: true, staging: 'Wide shot. Background: field words.' });
  assert.match(p, /The camera, the framing and every place stay exactly as image 1 has them\. From this staging take only/);
  assert.doesNotMatch(p, /grey figure/);
});

test("a board's cell keeps Story Atom's own staging line apart from the composed shot", async () => {
  const bi = { node: 'board_0001', time_points: [{ time_point: 't1', source: 'One', staging: LINE }], cast: [{ node: 'c1', name: 'NAME ONE', outfits: [{ name: 'Coat', appearance: 'a field coat', time_points: ['t1'] }] }] };
  const composed = await composePreStoryboardInputs(bi, null);
  const cell = boardCell(composed.time_points[0]);
  assert.equal(cell.staging, LINE);
  assert.match(cell.shot, /NAME ONE wearing Coat: a field coat/);
});

test('a frame job sends its cell staging line to the prompt', () => {
  const plan = { kind: 'storyboard', board: { node: 'board_0001', time_points: [{ time_point: 't1', verbatim: 'One', staging: LINE, dialogue: [] }], cast: [] } };
  const job = boardFrameJob({ time_point: 't1', render: 'media_render', legend: LEGEND, sheets: { cast: 'media_cast', location: 'media_location' }, dissect: plan, workspace_id: 'workspace_one' });
  assert.equal(job.graph.staging, LINE);
  assert.match(presetPrompt('board_frame', job.graph), /From this staging take only .*: Wide shot\. NAME ONE: subject/);
});

test('frames made before the staging line are offered for a rebuild', () => {
  assert.equal(PROCESS_VERSIONS.board_frame, 6);
});
