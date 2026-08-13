import type { ComicPage, DialogueBlock, StoryboardFrame, TimelineFrame } from '../types';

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

// The single frame a line should caption when it isn't split into
// per-frame segments. Prefer the parser's primaryVisualFrameId, but only
// trust it when it actually points at a frame the line is linked to;
// otherwise fall back to the first linked frame. linkedFrameIds is the
// same authoritative linkage dialoguesForFrame matches on, so anchoring
// here keeps the "what text" stage consistent with the "which frames"
// stage: a line that makes it onto a frame can no longer anchor to a
// frame that isn't shown and silently drop. The brittle
// `sequence === startFrame` match only remains as a last resort for
// blocks that carry neither linkage nor a primary frame.
function anchorFrameId(dialogue: DialogueBlock): string | null {
  const linked = dialogue.linkedFrameIds ?? [];
  const primary = textValue(dialogue.primaryVisualFrameId);
  if (primary && (linked.length === 0 || linked.includes(primary))) {
    return primary;
  }
  if (linked.length > 0) return linked[0];
  return primary || null;
}

export function dialogueCaptionForFrame(
  frame: DialogueFrame,
  dialogue: DialogueBlock,
): string | null {
  const segments = dialogue.frameSegments;
  if (segments && segments.length) {
    const match = segments.find((segment) => segment.frameId === frame.id);
    if (match) return textValue(match.text);
    // A linked frame with no segment of its own is a reaction/listener
    // frame and stays visually silent. We only caption the full line on
    // the anchor here when NONE of the authored segments land on a linked
    // frame (all stale ids) — otherwise the line would vanish entirely.
    // When some segments do render, those chunks already cover the line,
    // so the anchor must stay silent or we'd show a full duplicate
    // alongside the chunks.
    const linked = dialogue.linkedFrameIds ?? [];
    const segmentsRenderOnLinkedFrame = segments.some((segment) => linked.includes(segment.frameId));
    const anchor = anchorFrameId(dialogue);
    if (anchor !== null && frame.id === anchor && !segmentsRenderOnLinkedFrame) {
      return textValue(dialogue.text);
    }
    return null;
  }

  const anchor = anchorFrameId(dialogue);
  if (anchor !== null) {
    return frame.id === anchor ? textValue(dialogue.text) : null;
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

export interface ComicPageDialogueLine {
  panelId: string;
  panelIndex: number;
  dialogueId: string;
  character: string;
  text: string;
}

function idsFromDialogueField(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  const ids: string[] = [];
  for (const item of value) {
    if (typeof item === 'string' && item.trim()) {
      ids.push(item.trim());
      continue;
    }
    if (!item || typeof item !== 'object') continue;
    const record = item as Record<string, unknown>;
    const id = String(record.cid || record.id || record.dialogue_id || '').trim();
    if (id) ids.push(id);
  }
  return ids;
}

function idsFromEdges(value: unknown, panelId: string): string[] {
  if (!Array.isArray(value)) return [];
  const ids: string[] = [];
  for (const item of value) {
    if (!item || typeof item !== 'object') continue;
    const record = item as Record<string, unknown>;
    const to = String(record.to || record.to_cid || record.cid || '').trim();
    const from = String(record.from || record.from_cid || '').trim();
    if (to.startsWith('dlg_') || to.startsWith('dlgx_')) ids.push(to);
    if ((from.startsWith('dlg_') || from.startsWith('dlgx_')) && (to === panelId || !to)) {
      ids.push(from);
    }
  }
  return ids;
}

function panelDialogueIds(
  panelId: string,
  storyboardFrames: StoryboardFrame[],
  timelineFrames: TimelineFrame[],
): string[] {
  const board = storyboardFrames.find((frame) => frame.id === panelId);
  const timeline = timelineFrames.find(
    (frame) => frame.id === panelId || frame.sourceFrameId === panelId,
  );
  const atom = (board?.storyAtom || (timeline as { storyAtom?: Record<string, unknown> } | undefined)?.storyAtom) as
    | Record<string, unknown>
    | undefined;
  return [
    ...(board?.dialogueIds || []),
    ...(timeline?.dialogueIds || []),
    ...(timeline?.dialogueId ? [timeline.dialogueId] : []),
    ...idsFromDialogueField(atom?.dialogue),
    ...idsFromEdges(atom?.edges, panelId),
  ].filter(Boolean);
}

/**
 * Every spoken line edged to the panels on this page, in reading order.
 *
 * A comic page is a drawing of several panels. Lettering lives on those
 * `panel_` nodes (`dlg_` edges / dialogue ids), not on the `page_` container.
 * The Pages tab lists this so a page can be checked against its balloons.
 */
export function dialogueEntriesForComicPage(
  page: Pick<ComicPage, 'frameIds'> | { frameIds?: string[] },
  dialogueBlocks: DialogueBlock[] = [],
  storyboardFrames: StoryboardFrame[] = [],
  timelineFrames: TimelineFrame[] = [],
): ComicPageDialogueLine[] {
  const lines: ComicPageDialogueLine[] = [];
  const seen = new Set<string>();
  const blocksById = new Map(dialogueBlocks.map((block) => [block.id, block]));

  (page.frameIds || []).forEach((panelId, index) => {
    if (!panelId) return;
    const extraIds = panelDialogueIds(panelId, storyboardFrames, timelineFrames);
    const board = storyboardFrames.find((frame) => frame.id === panelId);
    const timeline = timelineFrames.find(
      (frame) => frame.id === panelId || frame.sourceFrameId === panelId,
    );
    const frame: DialogueFrame = {
      id: panelId,
      sequence: board?.sequence ?? timeline?.sequence ?? index + 1,
      dialogueIds: extraIds,
    };
    const matched = dialoguesForFrame(frame, dialogueBlocks);
    for (const id of extraIds) {
      const block = blocksById.get(id);
      if (block && !matched.some((entry) => entry.id === block.id)) {
        matched.push(block);
      }
    }
    for (const block of matched) {
      const text = String(block.text || '').trim();
      if (!text) continue;
      const key = `${panelId}:${block.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      lines.push({
        panelId,
        panelIndex: index + 1,
        dialogueId: block.id,
        character: String(block.character || '').trim(),
        text,
      });
    }
  });

  return lines;
}
