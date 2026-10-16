import { existsSync, readFileSync } from 'node:fs';

const skillUrl = new URL('../../skills/morpheus-workflow-orchestrator/SKILL.md', import.meta.url);
const rawSkill = existsSync(skillUrl) ? readFileSync(skillUrl, 'utf8') : '';
export const ORCHESTRATION_SKILL_TEXT = rawSkill.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '').trim();

export const ORCHESTRATION_PROMPT = {
  name: 'morpheus_workflow_orchestrator',
  description: 'Load the Morpheus Wire workflow skill for revision-safe Story Atom graphing, references, boards, video and provider execution gates.',
  text: ORCHESTRATION_SKILL_TEXT,
};
