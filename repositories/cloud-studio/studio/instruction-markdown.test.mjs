import test from 'node:test';
import assert from 'node:assert/strict';
import { instructionMarkdownBody } from './instruction-markdown.mjs';
import { SYSTEM, SHARED_CONTRACT } from './chat-instructions.mjs';
import { buildHubAndSpokePrompt } from './socratic-workspace-chat.mjs';

test('owned prompt Markdown strips only leading vault metadata, preserving exact guidance and internal separators', () => {
  assert.equal(instructionMarkdownBody('\uFEFF---\r\npermalink: private/note\r\ntitle: note\r\n---\r\n\r\nKeep this.\r\n---\r\nAnd this.'), 'Keep this.\n---\nAnd this.');
  assert.equal(instructionMarkdownBody('Text without metadata.\n---\nKeep it.'), 'Text without metadata.\n---\nKeep it.');
});

test('conversation and active-spoke prompts omit document metadata without trimming instructional content', () => {
  assert.ok(SHARED_CONTRACT.startsWith('OPERATOR FLOW'));
  assert.ok(SYSTEM('Harbour', ['story-atom']).includes(SHARED_CONTRACT));
  assert.doesNotMatch(SYSTEM('Harbour', ['story-atom']), /permalink:|type: note/);
  const prompt = buildHubAndSpokePrompt('WORKSPACE_INTAKE');
  assert.match(prompt, /ROLE & CORE MISSION/); assert.match(prompt, /SPOKE: WORKSPACE INTAKE/);
  assert.doesNotMatch(prompt, /permalink:|type: note|SPOKE: CHARACTER LOOKS/);
});
