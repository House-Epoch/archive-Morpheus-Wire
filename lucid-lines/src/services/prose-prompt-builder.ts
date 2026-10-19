import type { NarrativeContextPacket } from './context-packets.js';
import { renderNarrativeContextPacketSections } from './context-packet-renderer.js';

export interface ExecutionPromptContext {
  anchor: {
    id: string;
    blockText: string;
    threadId: string;
    targetPointId: string;
  };
  adjacentBlocks: Array<{
    blockText: string;
    position: 'before' | 'after';
    episodeTitle?: string;
  }>;
  parallelBlocks: Array<{
    blockText: string;
    threadName: string;
    threadColor: string;
  }>;
  contextPacket: NarrativeContextPacket;
}

export function buildExecutionPrompt(context: ExecutionPromptContext): string {
  const sections = renderNarrativeContextPacketSections(context.contextPacket);

  const beforeBlocks = context.adjacentBlocks.filter((block) => block.position === 'before');
  const afterBlocks = context.adjacentBlocks.filter((block) => block.position === 'after');

  if (beforeBlocks.length > 0) {
    sections.push(`PREVIOUS THREAD PROGRESS:\n${beforeBlocks.map((block) =>
      `[${block.episodeTitle || 'Previous'}] ${block.blockText}`,
    ).join('\n')}`);
  }

  if (afterBlocks.length > 0) {
    sections.push(`UPCOMING THREAD DIRECTION:\n${afterBlocks.map((block) =>
      `[${block.episodeTitle || 'Next'}] ${block.blockText}`,
    ).join('\n')}`);
  }

  if (context.parallelBlocks.length > 0) {
    sections.push(`PARALLEL STORYLINES IN THIS EPISODE:\n${context.parallelBlocks.map((block) =>
      `[${block.threadName || 'Thread'}] ${block.blockText}`,
    ).join('\n')}`);
  }

  sections.push(`OUTLINE TO EXPAND:\n${context.anchor.blockText}`);

  return `You are expanding an outline block into narrative prose for a story.

${sections.join('\n\n---\n\n')}

---

Write the full prose scene based on the outline above. Match the writing style of the reference samples.
Use the canon and active thread context, but stay focused on the current outline block.
Include character actions, dialogue, and sensory details.
The prose should be vivid, specific, and advance the narrative naturally.
Do not include meta-commentary or notes - output only the prose scene.`;
}
