import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { SKILLS, skillByName } from '../src/core/orchestration-skills.js';

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
const expected = [
  'morpheus_workflow_orchestrator', 'morpheus_output_routing', 'morpheus_story_atom',
  'morpheus_moodboard', 'morpheus_reference_plates', 'morpheus_base_reference_plates',
  'morpheus_state_reference_plates', 'morpheus_reference_identity_tagging',
  'morpheus_visual_review_and_refinement', 'morpheus_director_boards',
  'morpheus_video', 'morpheus_audio_and_assembly', 'morpheus_provider_execution',
];
test('every expected agent skill is exposed exactly once and has text', () => {
  const names = SKILLS.map(s => s.name);
  assert.equal(new Set(names).size, names.length);
  for (const name of expected) {
    assert.ok(names.includes(name), 'missing callable skill ' + name);
    assert.ok(skillByName(name)?.text.length > 100, 'missing instructions for ' + name);
  }
});
test('agent source instructions describe entry, media gates and specializations', () => {
  const agent = read('AGENTS.md');
  for (const phrase of ['open_workspace', 'morpheus_output_routing', 'morpheus_story_atom',
    'morpheus_base_reference_plates', 'morpheus_state_reference_plates',
    'morpheus_reference_identity_tagging', 'morpheus_visual_review_and_refinement',
    'morpheus_director_boards', 'morpheus_video', 'morpheus_audio_and_assembly',
    'morpheus_provider_execution']) {
    assert.ok(agent.includes(phrase), 'AGENTS missing ' + phrase);
  }
});
test('native video speech timeline and independent audio are documented', () => {
  assert.match(skillByName('morpheus_video').text, /native-dialogue timeline/i);
  assert.match(skillByName('morpheus_video').text, /00:00:03\.000/);
  assert.match(skillByName('morpheus_audio_and_assembly').text, /Separation of dialogue from external audio/i);
});
