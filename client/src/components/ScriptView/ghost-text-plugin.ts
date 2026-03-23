/**
 * GHOST TEXT PLUGIN — Path C Manual Writing
 *
 * When the writer clicks "Write Manually" from the Details Panel,
 * Script View opens with the outline block text as a faded
 * watermark/ghost text that the writer types over.
 *
 * The ghost text is NOT part of the document — it's a ProseMirror
 * Decoration that disappears as the writer types into the region.
 */

import { Plugin, PluginKey } from 'prosemirror-state';
import { Decoration, DecorationSet } from 'prosemirror-view';

// ============================================================
// TYPES
// ============================================================

interface GhostTextState {
  /** The outline block text to show as ghost */
  ghostText: string | null;
  /** Whether the ghost is still visible (cleared on first keystroke) */
  isVisible: boolean;
}

// ============================================================
// PLUGIN KEY
// ============================================================

export const ghostTextPluginKey = new PluginKey<GhostTextState>('ghostText');

// ============================================================
// PLUGIN
// ============================================================

/**
 * Create the ghost text plugin.
 *
 * @param initialGhostText - The outline block text to display as watermark
 * @returns ProseMirror Plugin
 */
export function createGhostTextPlugin(initialGhostText: string | null): Plugin<GhostTextState> {
  return new Plugin<GhostTextState>({
    key: ghostTextPluginKey,

    state: {
      init(): GhostTextState {
        return {
          ghostText: initialGhostText,
          isVisible: !!initialGhostText,
        };
      },

      apply(tr, value): GhostTextState {
        // Check for explicit state update via setMeta
        const meta = tr.getMeta(ghostTextPluginKey);
        if (meta) return meta;

        // If the document changes and ghost is visible, hide it
        if (tr.docChanged && value.isVisible) {
          return {
            ...value,
            isVisible: false,
          };
        }

        return value;
      },
    },

    props: {
      decorations(state) {
        const pluginState = ghostTextPluginKey.getState(state);
        if (!pluginState?.isVisible || !pluginState.ghostText) {
          return DecorationSet.empty;
        }

        // Show ghost text as a widget at the start of the document
        const ghostWidget = Decoration.widget(0, () => {
          const wrapper = document.createElement('div');
          wrapper.className = 'ghost-text-overlay';
          wrapper.style.cssText = `
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            pointer-events: none;
            z-index: 0;
            padding: inherit;
            font-size: 18px;
            line-height: 1.75;
            color: rgba(255, 255, 255, 0.12);
            white-space: pre-wrap;
            font-style: italic;
          `;
          wrapper.textContent = pluginState.ghostText;
          return wrapper;
        }, { side: -1 });

        return DecorationSet.create(state.doc, [ghostWidget]);
      },
    },
  });
}

/**
 * Set or clear the ghost text from outside the plugin.
 */
export function setGhostText(view: any, text: string | null): void {
  const state = ghostTextPluginKey.getState(view.state);
  if (state) {
    view.dispatch(view.state.tr.setMeta(ghostTextPluginKey, {
      ghostText: text,
      isVisible: !!text,
    }));
  }
}
