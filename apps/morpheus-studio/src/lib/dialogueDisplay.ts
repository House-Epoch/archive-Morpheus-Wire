import type { DialogueBlock, StoryboardFrame, TimelineFrame } from '../types';

function textValue(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (Array.isArray(value)) return value.map(textValue).filter(Boolean).join(', ');
  if (typeof value === 'object') return '';
  return String(value).trim();
}

function safeNumber(value: unknown): number | null {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function frameIdForOutlineItem(
  item: Record<string, unknown>,
  storyboardFrames: StoryboardFrame[] = [],
  timelineFrames: TimelineFrame[] = [],
): string {
  const direct =
    textValue(item.frameId) ||
    textValue(item.frame_id) ||
    textValue(item.primaryVisualFrameId) ||
    textValue(item.primary_visual_frame);
  if (direct) return direct;

  const sceneId = textValue(item.sceneId) || textValue(item.scene_id);
  const localFrame = safeNumber(item.localFrame);
  if (!sceneId || !localFrame) return '';

  const storyboardMatch = storyboardFrames
    .filter((frame) => frame.sceneId === sceneId)
    .sort((a, b) => a.sequence - b.sequence)[localFrame - 1];
  if (storyboardMatch?.id) return storyboardMatch.id;

  const timelineMatch = timelineFrames
    .filter((frame) => textValue((frame as unknown as Record<string, unknown>).sceneId) === sceneId)
    .sort((a, b) => a.sequence - b.sequence)[localFrame - 1];
  return timelineMatch?.id || '';
}

export function fullDialogueForOutlineItem(
  item: Record<string, unknown>,
  dialogueBlocks: DialogueBlock[] = [],
  storyboardFrames: StoryboardFrame[] = [],
  timelineFrames: TimelineFrame[] = [],
): string {
  const frameId = frameIdForOutlineItem(item, storyboardFrames, timelineFrames);
  if (!frameId) return '';
  return dialogueBlocks
    .filter((block) =>
      block.linkedFrameIds?.includes(frameId) ||
      block.primaryVisualFrameId === frameId ||
      block.reactionFrameIds?.includes(frameId),
    )
    .map((block) => {
      const character = textValue(block.character);
      const text = textValue(block.text);
      return [character, text].filter(Boolean).join(': ');
    })
    .filter(Boolean)
    .join(' ');
}
