import { existsSync, readFileSync } from 'node:fs';

// The callable skills. Each lives in skills/<dir>/SKILL.md; the frontmatter is stripped. Hosts reach them two ways:
// prompts/list and prompts/get (picked by the person in hosts that show prompts) and the get_skill tool (the model loads
// one itself; ChatGPT and most chat hosts have no prompt picker). Both serve the same text.
const SKILL_FILES = [
  ['morpheus_story_atom', 'morpheus-story-atom', 'Graph the story as the six-level Story Atom vault while the conversation happens, before any media.'],
  ['morpheus_moodboard', 'morpheus-moodboard', 'Make the STYLE REFERENCE moodboard every later image borrows its palette, light and texture from.'],
  ['morpheus_reference_plates', 'morpheus-reference-plates', 'Make the base and state reference plates of every person, prop and place, and swap in the creator\'s photos.'],
  ['morpheus_director_boards', 'morpheus-director-boards', 'Pick the cut, then direct, inspect and accept one six-cell 4K Director Board per block.'],
  ['morpheus_video', 'morpheus-video', 'Render one 480p Seedance clip per accepted board, inspect it, carry its ending, and fix single moments with clip edits.'],
  ['morpheus_audio_and_assembly', 'morpheus-audio-and-assembly', 'Set the A1 master song, plan the VO narration, choose clip sound and assemble the final film.'],
  ['morpheus_provider_execution', 'morpheus-provider-execution', 'The exact plan-to-paid-job procedure and route table (models, sizes, fallbacks, the 480p video default).'],
  ['morpheus_base_reference_plates', 'morpheus_base_reference_plates', 'Establish approved canonical identities from verified graph and existing sources.'],
  ['morpheus_state_reference_plates', 'morpheus_state_reference_plates', 'Edit approved base identities into scoped wardrobe, condition and location states.'],
  ['morpheus_reference_identity_tagging', 'morpheus_reference_identity_tagging', 'Deterministically label approved people, places and props before board/video handoff.'],
  ['morpheus_visual_review_and_refinement', 'morpheus_visual_review_and_refinement', 'Inspect image results, explain defects and target only necessary edits.'],
  ['morpheus_output_routing', 'morpheus_output_routing', 'Route creator intent to video, comic, still image or other output format.'],
  ['morpheus_workflow_orchestrator', 'morpheus-workflow-orchestrator', 'Start or resume a project and route each stage to its skill, with gates, recovery and truthful reporting.'],
];

const read = path => {
  const url = new URL(path, import.meta.url);
  if (!existsSync(url)) throw new Error('Missing Morpheus skill file: ' + path);
  return readFileSync(url, 'utf8').replace(/\r\n/g, '\n');
};
const body = text => text.replace(/^---\n[\s\S]*?\n---\n/, '').trim();

// The six level prompts are the canonical Story Atom definitions; the Story Atom skill is its procedure followed by them.
const levelPrompts = Array.from({ length: 6 }, (_, i) => read(`../../prompts/levels/${i + 1}.md`).trim());
const withLevels = text => [text, ...levelPrompts.map((prompt, i) => `\n## Canonical level prompt ${i + 1}\n\n${prompt}`)].join('\n\n').trim();

export const SKILLS = SKILL_FILES.map(([name, dir, description]) => {
  const text = body(read(`../../skills/${dir}/SKILL.md`));
  return { name, description, path: `skills/${dir}/SKILL.md`, text: name === 'morpheus_story_atom' ? withLevels(text) : text };
});
export const SKILL_NAMES = SKILLS.map(s => s.name);
export const skillByName = name => SKILLS.find(s => s.name === name) || null;

export const ORCHESTRATION_PROMPTS = SKILLS.map(({ name, description, text }) => ({ name, description, text }));
export const STORY_ATOM_SKILL_TEXT = skillByName('morpheus_story_atom').text;
export const ORCHESTRATION_SKILL_TEXT = skillByName('morpheus_workflow_orchestrator').text;
