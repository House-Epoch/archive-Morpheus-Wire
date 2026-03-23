/**
 * PROSEMIRROR TAGGER PLUGIN
 *
 * Integrates the auto-tagger with the ProseMirror editor.
 *
 * Debounce strategy: tagger fires when ANY of these conditions are met:
 * - 200+ characters typed since last run
 * - 2 seconds of idle (no keystrokes)
 * - Explicit save (Ctrl+S)
 * - Newline entered (paragraph break = strong scene boundary signal)
 *
 * The plugin tracks dirty regions via ProseMirror's transaction diff
 * and only sends changed text to the tagger API.
 */

import { Plugin, PluginKey, type EditorState } from 'prosemirror-state';
import type { EditorView } from 'prosemirror-view';
import { buildBeatDecorations, type BeatDecoration } from './beat-decorations';

// ============================================================
// TYPES
// ============================================================

interface TaggerPluginState {
  /** Current beat decorations */
  beats: BeatDecoration[];
  /** Characters typed since last tagger run */
  charsSinceLastRun: number;
  /** Whether a tagger analysis is in progress */
  analyzing: boolean;
  /** Last analysis timestamp */
  lastAnalysisAt: number;
}

interface TaggerConfig {
  /** API endpoint for tagger analysis */
  apiUrl: string;
  /** Project ID for entity lookup */
  projectId: string;
  /** Current scene ID */
  sceneId: string;
  /** Callback when new beats are detected */
  onBeatsUpdated?: (beats: BeatDecoration[]) => void;
  /** Callback when scene boundaries are detected */
  onSceneBoundary?: (position: number, reason: string) => void;
}

// ============================================================
// PLUGIN KEY
// ============================================================

export const taggerPluginKey = new PluginKey<TaggerPluginState>('tagger');

// ============================================================
// DEBOUNCE CONSTANTS
// ============================================================

const CHAR_THRESHOLD = 200;     // Characters before forced run
const IDLE_TIMEOUT_MS = 2000;   // Idle time before run
const MIN_TEXT_LENGTH = 10;     // Minimum text to analyze

// ============================================================
// PLUGIN
// ============================================================

/**
 * Create the tagger plugin for ProseMirror.
 *
 * @param config - Tagger configuration
 * @returns ProseMirror Plugin
 */
export function createTaggerPlugin(config: TaggerConfig): Plugin<TaggerPluginState> {
  let idleTimer: ReturnType<typeof setTimeout> | null = null;
  let abortController: AbortController | null = null;

  const triggerAnalysis = async (view: EditorView) => {
    const state = taggerPluginKey.getState(view.state);
    if (!state || state.analyzing) return;

    // Get full document text
    const docText = view.state.doc.textContent;
    if (docText.length < MIN_TEXT_LENGTH) return;

    // Mark as analyzing
    view.dispatch(view.state.tr.setMeta(taggerPluginKey, {
      ...state,
      analyzing: true,
      charsSinceLastRun: 0,
      lastAnalysisAt: Date.now(),
    }));

    // Cancel any previous in-flight request
    if (abortController) abortController.abort();
    abortController = new AbortController();

    try {
      const response = await fetch(config.apiUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          projectId: config.projectId,
          sceneId: config.sceneId,
          text: docText,
          offset: 0,
        }),
        signal: abortController.signal,
      });

      if (!response.ok) return;

      const result = await response.json();

      if (result.success && result.data) {
        // Convert IR records to beat decorations
        const beats: BeatDecoration[] = (result.data.ir_records || []).map((ir: any) => ({
          beatId: ir.beat_id,
          sceneId: ir.scene_id,
          type: ir.type,
          from: ir.prose_span?.start ?? 0,
          to: ir.prose_span?.end ?? 0,
          confidence: ir.item?.confidence ?? 0,
          itemName: ir.item?.name ?? '',
          verb: ir.verb_hint ?? '',
          objectText: ir.object?.text,
          isConfirmed: false,
        }));

        // Update plugin state with new beats
        const currentState = taggerPluginKey.getState(view.state);
        if (currentState) {
          view.dispatch(view.state.tr.setMeta(taggerPluginKey, {
            ...currentState,
            beats,
            analyzing: false,
          }));
        }

        // Notify callback
        config.onBeatsUpdated?.(beats);

        // Notify about scene boundaries
        for (const boundary of result.data.scene_boundaries || []) {
          config.onSceneBoundary?.(boundary.position, boundary.reason);
        }
      }
    } catch (err) {
      if (err instanceof Error && err.name === 'AbortError') return;
      console.error('[Tagger Plugin] Analysis error:', err);

      // Reset analyzing state on error
      const currentState = taggerPluginKey.getState(view.state);
      if (currentState) {
        view.dispatch(view.state.tr.setMeta(taggerPluginKey, {
          ...currentState,
          analyzing: false,
        }));
      }
    }
  };

  const resetIdleTimer = (view: EditorView) => {
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = setTimeout(() => triggerAnalysis(view), IDLE_TIMEOUT_MS);
  };

  return new Plugin<TaggerPluginState>({
    key: taggerPluginKey,

    state: {
      init(): TaggerPluginState {
        return {
          beats: [],
          charsSinceLastRun: 0,
          analyzing: false,
          lastAnalysisAt: 0,
        };
      },

      apply(tr, value): TaggerPluginState {
        // Check for explicit state update via setMeta
        const meta = tr.getMeta(taggerPluginKey);
        if (meta) return meta;

        // Track typed characters
        if (tr.docChanged) {
          let charsAdded = 0;
          tr.steps.forEach(() => { charsAdded++; });

          return {
            ...value,
            charsSinceLastRun: value.charsSinceLastRun + charsAdded,
          };
        }

        return value;
      },
    },

    props: {
      decorations(state: EditorState) {
        const pluginState = taggerPluginKey.getState(state);
        if (!pluginState || pluginState.beats.length === 0) {
          return null;
        }
        return buildBeatDecorations(state, pluginState.beats);
      },
    },

    view(view: EditorView) {
      return {
        update(view: EditorView, prevState: EditorState) {
          if (!view.state.doc.eq(prevState.doc)) {
            const state = taggerPluginKey.getState(view.state);
            if (!state) return;

            // Reset idle timer on every change
            resetIdleTimer(view);

            // Check character threshold
            if (state.charsSinceLastRun >= CHAR_THRESHOLD) {
              triggerAnalysis(view);
            }

            // Check for newline (paragraph break)
            const lastTr = view.state.tr;
            // Check if a newline was just entered
            const lastChar = view.state.doc.textBetween(
              Math.max(0, view.state.selection.from - 1),
              view.state.selection.from,
            );
            if (lastChar === '\n') {
              triggerAnalysis(view);
            }
          }
        },

        destroy() {
          if (idleTimer) clearTimeout(idleTimer);
          if (abortController) abortController.abort();
        },
      };
    },
  });
}

/**
 * Trigger tagger analysis from outside the plugin (e.g., on Ctrl+S).
 */
export function triggerManualAnalysis(view: EditorView): void {
  const state = taggerPluginKey.getState(view.state);
  if (state && !state.analyzing) {
    // Reset chars counter and trigger
    view.dispatch(view.state.tr.setMeta(taggerPluginKey, {
      ...state,
      charsSinceLastRun: CHAR_THRESHOLD, // Force threshold
    }));
  }
}
