import { existsSync, readFileSync } from 'node:fs';

const skillUrl = new URL('../../skills/morpheus-workflow-orchestrator/SKILL.md', import.meta.url);
const rawSkill = existsSync(skillUrl) ? readFileSync(skillUrl, 'utf8') : '';
export const ORCHESTRATION_SKILL_TEXT = rawSkill.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '').trim();

export const ORCHESTRATION_PROMPT = {
  name: 'morpheus_workflow_orchestrator',
  description: 'Load the Morpheus Wire workflow skill for revision-safe Story Atom graphing, references, boards, video and provider execution gates.',
  text: ORCHESTRATION_SKILL_TEXT,
};

const MEDIA_SKILL_FILES = [
  ['morpheus_moodboard', 'Morpheus style moodboard', '../../skills/morpheus-moodboard/SKILL.md'],
  ['morpheus_reference_plates', 'Morpheus base and state reference plates', '../../skills/morpheus-reference-plates/SKILL.md'],
  ['morpheus_director_boards', 'Morpheus six-cell Director Boards', '../../skills/morpheus-director-boards/SKILL.md'],
  ['morpheus_video', 'Morpheus board-led video', '../../skills/morpheus-video/SKILL.md'],
  ['morpheus_audio_and_assembly', 'Morpheus audio and final assembly', '../../skills/morpheus-audio-and-assembly/SKILL.md'],
];

export const MEDIA_SKILL_PROMPTS = MEDIA_SKILL_FILES.map(([name, description, path]) => {
  const url = new URL(path, import.meta.url);
  if (!existsSync(url)) throw new Error(`Missing Morpheus media skill: ${path}`);
  const raw = readFileSync(url, 'utf8');
  const text = raw.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '').trim();
  return { name, description, text };
});

const levelPrompts = Array.from({ length: 6 }, (_, index) => {
  const level = index + 1;
  const url = new URL(`../../prompts/levels/${level}.md`, import.meta.url);
  if (!existsSync(url)) throw new Error(`Missing canonical Story Atom prompt: prompts/levels/${level}.md`);
  return readFileSync(url, 'utf8').trim();
});

export const STORY_ATOM_SKILL_TEXT = [
  '# Story Atom graphing skill',
  'Use the six cloud level prompts below as the complete Story Atom process. They are the canonical level definitions; do not replace them with local-app prompts or older agent instructions.',
  'Evaluate each new piece of story information against all six level definitions as it arrives, preserving extracted, inferred and unresolved information. Graph it at the valid current level; do not skip server dependencies. For a new vault, complete levels 1 through 6 in order. At each level, read the current vault pack, write the supported notes with the available graph tools, show the graph as the note-taking surface and resolve any correction the person gives. Verify the level and call complete_level without asking for a separate level approval.',
  'After level 6, present the complete graph and obtain one user approval to complete the story stage before media generation. Provider spending approval remains separate and cannot be inferred from story approval. The server workflow contract, current project state, tools and stage gates remain authoritative. On older projects, follow the server-declared legacy contract.',
  ...levelPrompts.map((prompt, index) => `\n## Canonical cloud prompt: level ${index + 1}\n\n${prompt}`),
].join('\n\n').trim();

export const STORY_ATOM_PROMPT = {
  name: 'morpheus_story_atom',
  description: 'Execute the complete Story Atom graphing process using the canonical six cloud prompts in levels 1 through 6, before media work.',
  text: STORY_ATOM_SKILL_TEXT,
};

export const ORCHESTRATION_PROMPTS = [STORY_ATOM_PROMPT, ...MEDIA_SKILL_PROMPTS, ORCHESTRATION_PROMPT];
