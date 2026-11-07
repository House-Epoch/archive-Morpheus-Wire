import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { SKILLS, skillByName } from '../src/core/orchestration-skills.js';

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
// Ported to the 5de1f1d skill names (story_atom is owned by Story Atom now; moodboard and reference plates were renamed).
const expected = [
  'morpheus_workflow_orchestrator', 'morpheus_output_routing', 'morpheus_media_style',
  'morpheus_generate_references', 'morpheus_base_references', 'morpheus_state_references',
  'morpheus_reference_identity_tagging', 'morpheus_visual_review_and_refinement',
  'morpheus_director_boards', 'morpheus_video', 'morpheus_audio_and_assembly', 'morpheus_provider_execution',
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
  for (const phrase of ['morpheus_output_routing', 'morpheus_media_style', 'morpheus_generate_references',
    'morpheus_base_references', 'morpheus_state_references',
    'morpheus_reference_identity_tagging', 'morpheus_visual_review_and_refinement',
    'morpheus_director_boards', 'morpheus_video', 'morpheus_audio_and_assembly',
    'morpheus_provider_execution']) {
    assert.ok(agent.includes(phrase), 'AGENTS missing ' + phrase);
  }
});
test('native video speech timeline and independent audio are documented', () => {
  assert.match(skillByName('morpheus_video').text, /native audio/i);
  assert.match(skillByName('morpheus_video').text, /Dialogue rides inside the source text/);
  assert.match(skillByName('morpheus_video').text, /7\.5 seconds per time point/);
  assert.match(skillByName('morpheus_audio_and_assembly').text, /three sound layers/i);
  assert.match(skillByName('morpheus_audio_and_assembly').text, /Which clips keep their own sound/);
});
