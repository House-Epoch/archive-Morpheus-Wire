/**
 * PROSEMIRROR BEAT DECORATIONS
 *
 * Maps beat IDs to text ranges as ProseMirror Decorations.
 * Updated on every tagger cycle.
 *
 * Decorations are additive overlays — they never modify the
 * underlying document structure. Beat spans are EPHEMERAL.
 *
 * Visual treatment:
 * - ACTION = blue background tint
 * - DIALOGUE = green background tint, italic, +2pt font
 * - SETTING = amber background tint
 * - RELATION = purple background tint
 * - STATE = red background tint
 *
 * Only beats above 0.7 confidence get visual highlights.
 * Below threshold, no visual feedback (goes to pending queue).
 *
 * Background-color only (8-12% opacity). No border-bottom.
 */

import { DecorationSet, Decoration } from 'prosemirror-view';
import type { EditorState } from 'prosemirror-state';

// ============================================================
// TYPES
// ============================================================

export interface BeatDecoration {
  beatId: string;
  sceneId: string;
  type: string; // 'action' | 'dialogue' | 'setting' | 'relation' | 'state'
  from: number; // ProseMirror doc position (start)
  to: number;   // ProseMirror doc position (end)
  confidence: number;
  itemName: string;
  verb: string;
  objectText?: string;
  isConfirmed: boolean;
}

// ============================================================
// BEAT TYPE COLORS
// ============================================================

export const BEAT_TYPE_COLORS: Record<string, { bg: string; text: string; border: string }> = {
  action: {
    bg: 'rgba(59, 130, 246, 0.10)',   // blue-500/10%
    text: '#3b82f6',
    border: 'rgba(59, 130, 246, 0.30)',
  },
  dialogue: {
    bg: 'rgba(34, 197, 94, 0.10)',    // green-500/10%
    text: '#22c55e',
    border: 'rgba(34, 197, 94, 0.30)',
  },
  setting: {
    bg: 'rgba(245, 158, 11, 0.10)',   // amber-500/10%
    text: '#f59e0b',
    border: 'rgba(245, 158, 11, 0.30)',
  },
  relation: {
    bg: 'rgba(168, 85, 247, 0.10)',   // purple-500/10%
    text: '#a855f7',
    border: 'rgba(168, 85, 247, 0.30)',
  },
  state: {
    bg: 'rgba(239, 68, 68, 0.10)',    // red-500/10%
    text: '#ef4444',
    border: 'rgba(239, 68, 68, 0.30)',
  },
};

// ============================================================
// DECORATION BUILDER
// ============================================================

/**
 * Build a DecorationSet from an array of beat decorations.
 * Only beats above 0.7 confidence get visual highlights.
 *
 * Visual: translucent background-color tint only (no border-bottom).
 * Dialogue beats additionally get font-style:italic and +2pt font-size.
 *
 * @param state - Current ProseMirror editor state
 * @param beats - Array of beat decoration data
 * @returns DecorationSet with inline decorations
 */
export function buildBeatDecorations(
  state: EditorState,
  beats: BeatDecoration[],
): DecorationSet {
  const decorations: Decoration[] = [];

  for (const beat of beats) {
    // Only show visual highlights for high-confidence beats
    if (beat.confidence < 0.7) continue;

    // Ensure positions are within document bounds
    if (beat.from < 0 || beat.to > state.doc.content.size) continue;
    if (beat.from >= beat.to) continue;

    const colors = BEAT_TYPE_COLORS[beat.type] || BEAT_TYPE_COLORS.action;

    // Dialogue beats get italic + larger font
    const isDialogue = beat.type === 'dialogue';
    const extraStyles = isDialogue
      ? 'font-style: italic; font-size: calc(1em + 2pt);'
      : '';

    decorations.push(
      Decoration.inline(beat.from, beat.to, {
        class: `beat-highlight beat-${beat.type}`,
        'data-beat-id': beat.beatId,
        'data-beat-type': beat.type,
        'data-scene-id': beat.sceneId,
        style: `
          background-color: ${colors.bg};
          border-radius: 2px;
          transition: background-color 0.2s ease;
          ${extraStyles}
        `,
      })
    );
  }

  return DecorationSet.create(state.doc, decorations);
}

/**
 * Get beat IDs overlapping a selection range.
 * Used by Ask Actor Inline Opinion to collect shorthand for highlighted text.
 */
export function getBeatsInRange(
  beats: BeatDecoration[],
  from: number,
  to: number,
): BeatDecoration[] {
  return beats.filter(
    beat => beat.from < to && beat.to > from
  );
}

/**
 * Find a specific beat by ID.
 */
export function getBeatById(
  beats: BeatDecoration[],
  beatId: string,
): BeatDecoration | undefined {
  return beats.find(b => b.beatId === beatId);
}
