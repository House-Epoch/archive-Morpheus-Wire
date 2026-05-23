import type { DialogueBlock, StoryboardFrame, TimelineFrame } from '../types';

interface DialogueFrame {
  id: string;
  sequence: number;
  dialogueId?: string;
  dialogueIds?: string[];
}

export interface DialogueCaptionEntry {
  dialogue: DialogueBlock;
  character: string;
  text: string;
}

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

function frameForOutlineItem(
  item: Record<string, unknown>,
  storyboardFrames: StoryboardFrame[] = [],
  timelineFrames: TimelineFrame[] = [],
): DialogueFrame | null {
  const frameId = frameIdForOutlineItem(item, storyboardFrames, timelineFrames);
  if (!frameId) return null;

  const timelineMatch = timelineFrames.find((frame) => frame.id === frameId || frame.sourceFrameId === frameId);
  if (timelineMatch) return timelineMatch;

  const storyboardMatch = storyboardFrames.find((frame) => frame.id === frameId);
  if (storyboardMatch) return { id: storyboardMatch.id, sequence: storyboardMatch.sequence };

  return {
    id: frameId,
    sequence:
      safeNumber(item.sequence) ??
      safeNumber(item.sequenceIndex) ??
      safeNumber(item.localFrame) ??
      0,
  };
}

export function dialoguesForFrame(
  frame: DialogueFrame,
  dialogueBlocks: DialogueBlock[] = [],
): DialogueBlock[] {
  const frameDialogueIds = new Set<string>();
  for (const dialogueId of frame.dialogueIds ?? []) {
    if (dialogueId) frameDialogueIds.add(dialogueId);
  }
  if (frame.dialogueId) frameDialogueIds.add(frame.dialogueId);

  return dialogueBlocks.filter((dialogue) => {
    const hasAuthoritativeLinkage =
      (dialogue.linkedFrameIds?.length ?? 0) > 0 ||
      frameDialogueIds.size > 0;

    if (hasAuthoritativeLinkage) {
      return (
        dialogue.linkedFrameIds?.includes(frame.id) === true ||
        frameDialogueIds.has(dialogue.id)
      );
    }

    return frame.sequence >= dialogue.startFrame && frame.sequence <= dialogue.endFrame;
  });
}

export function dialogueCaptionForFrame(
  frame: DialogueFrame,
  dialogue: DialogueBlock,
): string | null {
  const segments = dialogue.frameSegments;
  if (segments && segments.length) {
    const match = segments.find((segment) => segment.frameId === frame.id);
    return match ? textValue(match.text) : null;
  }

  if (dialogue.primaryVisualFrameId) {
    return dialogue.primaryVisualFrameId === frame.id ? textValue(dialogue.text) : null;
  }

  return frame.sequence === dialogue.startFrame ? textValue(dialogue.text) : null;
}

export function dialogueCaptionEntriesForFrame(
  frame: DialogueFrame,
  dialogueBlocks: DialogueBlock[] = [],
): DialogueCaptionEntry[] {
  return dialoguesForFrame(frame, dialogueBlocks)
    .map((dialogue) => ({
      dialogue,
      character: textValue(dialogue.character),
      text: dialogueCaptionForFrame(frame, dialogue) ?? '',
    }))
    .filter((entry): entry is DialogueCaptionEntry => Boolean(entry.text));
}

export function hasDialogueLinkForOutlineItem(
  item: Record<string, unknown>,
  dialogueBlocks: DialogueBlock[] = [],
  storyboardFrames: StoryboardFrame[] = [],
  timelineFrames: TimelineFrame[] = [],
): boolean {
  const frame = frameForOutlineItem(item, storyboardFrames, timelineFrames);
  return Boolean(frame && dialoguesForFrame(frame, dialogueBlocks).length > 0);
}

export function dialogueCaptionEntriesForOutlineItem(
  item: Record<string, unknown>,
  dialogueBlocks: DialogueBlock[] = [],
  storyboardFrames: StoryboardFrame[] = [],
  timelineFrames: TimelineFrame[] = [],
): DialogueCaptionEntry[] {
  const frame = frameForOutlineItem(item, storyboardFrames, timelineFrames);
  if (!frame) return [];
  return dialogueCaptionEntriesForFrame(frame, dialogueBlocks);
}

export function fullDialogueForOutlineItem(
  item: Record<string, unknown>,
  dialogueBlocks: DialogueBlock[] = [],
  storyboardFrames: StoryboardFrame[] = [],
  timelineFrames: TimelineFrame[] = [],
): string {
  return dialogueCaptionEntriesForOutlineItem(item, dialogueBlocks, storyboardFrames, timelineFrames)
    .map((entry) => [entry.character, entry.text].filter(Boolean).join(': '))
    .filter(Boolean)
    .join(' ');
}
