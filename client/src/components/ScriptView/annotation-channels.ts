/**
 * 4 VISUAL ANNOTATION CHANNELS
 *
 * The Script View conveys rich structural information through distinct
 * visual channels, each using a different UI element so they never collide.
 *
 * CHANNEL 1 — BEAT BACKGROUND TINTS (inline)
 *   Handled entirely by beat-decorations.ts. Translucent background-color
 *   on the prose span (8-12% opacity). No separate channel needed here.
 *
 * CHANNEL 2 — ENTITY PILL TAGS (inline widget)
 *   Recognized entities get a small pill-shaped badge after the entity name.
 *   Fully rounded border-radius, entity color at 20% opacity, 12-13px text.
 *   Unknown entities (confidence < 0.5) render as gray pills with dotted
 *   border and a "?" icon.
 *
 * CHANNEL 3 — THREAD GUTTER LINES (left margin)
 *   Thin vertical color bars showing which narrative threads are active
 *   in this scene. Scene-level (GP1), not beat-level.
 *
 * CHANNEL 4 — SCENE BOUNDARY HEADERS (inline, between scenes)
 *   Horizontal dividers showing location + time + scene title.
 *   Editable inline. Yellow flag for entity location conflicts.
 *   14-16px small-caps styling.
 *
 * Beat background tints (Channel 1) are produced by beat-decorations.ts
 * and merged externally. This module produces Channels 2-4.
 *
 * Zen Mode (Cmd+Shift+Z) disables all channels at once.
 */

import { DecorationSet, Decoration } from 'prosemirror-view';
import type { EditorState } from 'prosemirror-state';

// ============================================================
// TYPES
// ============================================================

/**
 * Unified entity annotation. Entities with confidence >= 0.5 render as
 * colored pills; those below 0.5 render as gray "unknown" pills.
 */
export interface EntityAnnotation {
  entityId: string;
  name: string;
  type: string;
  color: string; // hex color for this entity
  from: number;  // doc position start
  to: number;    // doc position end
  confidence: number;
  fuzzyMatches?: Array<{
    entityId: string;
    name: string;
    matchScore: number;
  }>;
}

/**
 * @deprecated Use EntityAnnotation with confidence < 0.5 instead.
 * Kept for backward compatibility — callers can convert UnknownNoun
 * into EntityAnnotation before passing to buildEntityPillDecorations.
 */
export interface UnknownNoun {
  word: string;
  from: number;
  to: number;
  confidence: number;
  fuzzyMatches?: Array<{
    entityId: string;
    name: string;
    matchScore: number;
  }>;
}

export interface ThreadAnnotation {
  threadId: string;
  name: string;
  color: string;
  sceneFrom: number; // doc position of scene start
  sceneTo: number;   // doc position of scene end
}

export interface SceneBoundary {
  position: number; // doc position of boundary
  location: string;
  timeOfDay: string;
  title?: string;
  hasConflict: boolean;
  isStale: boolean;
}

// ============================================================
// CHANNEL 2: ENTITY PILL TAGS
// ============================================================

/**
 * Build pill-shaped badge widgets after each recognized entity.
 *
 * - confidence >= 0.5: colored pill (entity color at 20% opacity, 12px text)
 * - confidence < 0.5:  gray pill with dotted border and "?" icon
 *
 * Pills are widget decorations inserted after the entity span (side: 1).
 */
export function buildEntityPillDecorations(
  state: EditorState,
  entities: EntityAnnotation[],
): DecorationSet {
  const decorations: Decoration[] = [];

  for (const entity of entities) {
    if (entity.from < 0 || entity.to > state.doc.content.size) continue;
    if (entity.from >= entity.to) continue;

    const isUnknown = entity.confidence < 0.5;

    // Widget decoration placed after the entity text
    decorations.push(
      Decoration.widget(entity.to, () => {
        const pill = document.createElement('span');
        pill.className = isUnknown ? 'entity-pill entity-pill--unknown' : 'entity-pill';
        pill.dataset.entityId = entity.entityId || '';
        pill.dataset.entityType = entity.type;

        if (isUnknown) {
          // Gray pill with dotted border and "?" icon
          pill.style.cssText = `
            display: inline-flex;
            align-items: center;
            gap: 2px;
            margin-left: 4px;
            padding: 1px 6px;
            border-radius: 9999px;
            border: 1px dotted rgba(160, 160, 160, 0.5);
            background-color: rgba(160, 160, 160, 0.12);
            font-size: 12px;
            line-height: 1.4;
            color: rgba(160, 160, 160, 0.7);
            cursor: pointer;
            vertical-align: baseline;
          `;
          const questionMark = document.createElement('span');
          questionMark.textContent = '?';
          questionMark.style.cssText = `
            font-weight: 600;
            font-size: 11px;
            opacity: 0.8;
          `;
          pill.appendChild(questionMark);

          const label = document.createElement('span');
          label.textContent = entity.name || entity.type;
          pill.appendChild(label);
        } else {
          // Colored pill: entity color at 20% opacity
          const bgColor = hexToRgba(entity.color, 0.20);
          const textColor = entity.color;

          pill.style.cssText = `
            display: inline-flex;
            align-items: center;
            margin-left: 4px;
            padding: 1px 6px;
            border-radius: 9999px;
            background-color: ${bgColor};
            font-size: 12px;
            line-height: 1.4;
            color: ${textColor};
            cursor: pointer;
            vertical-align: baseline;
          `;
          pill.textContent = entity.name || entity.type;
        }

        // Tooltip with type + confidence
        pill.title = isUnknown
          ? `Unknown: "${entity.name}" (${Math.round(entity.confidence * 100)}% confidence)`
          : `${entity.type}: ${entity.name} (${Math.round(entity.confidence * 100)}%)`;

        return pill;
      }, { side: 1 })
    );
  }

  return DecorationSet.create(state.doc, decorations);
}

// ============================================================
// CHANNEL 3: THREAD GUTTER LINES
// ============================================================

export function buildThreadGutterDecorations(
  state: EditorState,
  threads: ThreadAnnotation[],
): DecorationSet {
  const decorations: Decoration[] = [];

  for (const thread of threads) {
    if (thread.sceneFrom < 0 || thread.sceneFrom > state.doc.content.size) continue;

    // Widget at the start of each scene showing thread bars
    decorations.push(
      Decoration.widget(thread.sceneFrom, () => {
        const bar = document.createElement('span');
        bar.className = 'thread-gutter-bar';
        bar.style.cssText = `
          position: absolute;
          left: -30px;
          top: 0;
          bottom: 0;
          width: 3px;
          background-color: ${thread.color};
          border-radius: 1.5px;
          opacity: 0.5;
        `;
        bar.title = `Thread: ${thread.name}`;
        return bar;
      }, { side: -1 })
    );
  }

  return DecorationSet.create(state.doc, decorations);
}

// ============================================================
// CHANNEL 4: SCENE BOUNDARY HEADERS
// ============================================================

export function buildSceneBoundaryDecorations(
  state: EditorState,
  boundaries: SceneBoundary[],
): DecorationSet {
  const decorations: Decoration[] = [];

  for (const boundary of boundaries) {
    if (boundary.position < 0 || boundary.position > state.doc.content.size) continue;

    decorations.push(
      Decoration.widget(boundary.position, () => {
        const header = document.createElement('div');
        header.className = 'scene-boundary-header';
        header.style.cssText = `
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 4px 12px;
          margin: 16px 0 8px;
          background: rgba(255, 255, 255, 0.03);
          border-top: 1px solid rgba(255, 255, 255, 0.08);
          font-size: 15px;
          font-variant: small-caps;
          color: rgba(255, 255, 255, 0.35);
          letter-spacing: 0.05em;
          user-select: none;
        `;

        // Location
        const loc = document.createElement('span');
        loc.textContent = boundary.location || 'Unknown Location';
        loc.style.color = 'rgba(34, 197, 94, 0.6)';
        header.appendChild(loc);

        // Separator
        const sep = document.createElement('span');
        sep.textContent = '\u00b7';
        sep.style.opacity = '0.3';
        header.appendChild(sep);

        // Time
        const time = document.createElement('span');
        time.textContent = boundary.timeOfDay || '';
        time.style.color = 'rgba(245, 158, 11, 0.5)';
        header.appendChild(time);

        // Title (if any)
        if (boundary.title) {
          const titleSep = document.createElement('span');
          titleSep.textContent = '\u2014';
          titleSep.style.opacity = '0.3';
          header.appendChild(titleSep);

          const title = document.createElement('span');
          title.textContent = boundary.title;
          title.style.color = 'rgba(255, 255, 255, 0.5)';
          header.appendChild(title);
        }

        // Conflict flag
        if (boundary.hasConflict) {
          const flag = document.createElement('span');
          flag.textContent = '\u26a0';
          flag.style.cssText = 'color: #f59e0b; margin-left: auto; cursor: pointer;';
          flag.title = 'Entity location conflict detected';
          header.appendChild(flag);
        }

        // Stale badge
        if (boundary.isStale) {
          const badge = document.createElement('span');
          badge.textContent = 'stale';
          badge.style.cssText = `
            margin-left: auto;
            padding: 1px 6px;
            border-radius: 4px;
            font-size: 9px;
            font-variant: normal;
            background: rgba(245, 158, 11, 0.15);
            color: rgba(245, 158, 11, 0.7);
            border: 1px solid rgba(245, 158, 11, 0.2);
          `;
          header.appendChild(badge);
        }

        return header;
      }, { side: -1 })
    );
  }

  return DecorationSet.create(state.doc, decorations);
}

// ============================================================
// COMBINED CHANNEL BUILDER
// ============================================================

/**
 * Build annotation channels and merge them into one DecorationSet.
 *
 * Beat background tints (Channel 1) are handled by beat-decorations.ts
 * and should be merged externally by the caller.
 *
 * This builds:
 *   Channel 2 — Entity pill tags (known + unknown entities combined)
 *   Channel 3 — Thread gutter lines
 *   Channel 4 — Scene boundary headers
 *
 * When zenMode is true, returns an empty DecorationSet.
 */
export function buildAllAnnotationChannels(
  state: EditorState,
  options: {
    entities: EntityAnnotation[];
    threads: ThreadAnnotation[];
    boundaries: SceneBoundary[];
    zenMode: boolean;
  },
): DecorationSet {
  if (options.zenMode) {
    return DecorationSet.empty;
  }

  const allDecorations: Decoration[] = [];

  // Channel 2: Entity pill tags (handles both known and unknown via confidence)
  const ch2 = buildEntityPillDecorations(state, options.entities);
  ch2.find().forEach(d => allDecorations.push(d));

  // Channel 3: Thread gutter lines
  const ch3 = buildThreadGutterDecorations(state, options.threads);
  ch3.find().forEach(d => allDecorations.push(d));

  // Channel 4: Scene boundary headers
  const ch4 = buildSceneBoundaryDecorations(state, options.boundaries);
  ch4.find().forEach(d => allDecorations.push(d));

  return DecorationSet.create(state.doc, allDecorations);
}

// ============================================================
// HELPERS
// ============================================================

/**
 * Convert a hex color (#rrggbb or #rgb) to an rgba() string.
 */
function hexToRgba(hex: string, alpha: number): string {
  let r = 0, g = 0, b = 0;
  const cleaned = hex.replace('#', '');

  if (cleaned.length === 3) {
    r = parseInt(cleaned[0] + cleaned[0], 16);
    g = parseInt(cleaned[1] + cleaned[1], 16);
    b = parseInt(cleaned[2] + cleaned[2], 16);
  } else if (cleaned.length === 6) {
    r = parseInt(cleaned.substring(0, 2), 16);
    g = parseInt(cleaned.substring(2, 4), 16);
    b = parseInt(cleaned.substring(4, 6), 16);
  } else {
    // Fallback for invalid hex
    return `rgba(128, 128, 128, ${alpha})`;
  }

  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}
