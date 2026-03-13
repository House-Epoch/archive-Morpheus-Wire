/**
 * Lightweight modal stack manager.
 *
 * Tracks which modals are open and assigns z-index values so that later-opened
 * modals always sit on top of earlier ones.  All state is module-level so it
 * works across the entire app without a React context.
 *
 * Usage in a modal component:
 *   const { zIndex, isTop } = useModalLayer("my-modal-id", open);
 *   // pass zIndex to Dialog.Content via style={{ zIndex }}
 */

const BASE_Z_INDEX = 200; // well above Radix's default ~50

let stack: string[] = [];
const listeners = new Set<() => void>();

function notify() {
  listeners.forEach(fn => fn());
}

export const modalManager = {
  /** Register a modal as open. Idempotent — calling twice with the same id is safe. */
  open(id: string): void {
    if (!stack.includes(id)) {
      stack = [...stack, id];
      notify();
    }
  },

  /** Unregister a modal. */
  close(id: string): void {
    const next = stack.filter(m => m !== id);
    if (next.length !== stack.length) {
      stack = next;
      notify();
    }
  },

  /**
   * z-index for this modal.
   * Returns BASE_Z_INDEX + 10 * position-in-stack so the most recently opened
   * modal is always rendered on top.
   */
  getZIndex(id: string): number {
    const idx = stack.indexOf(id);
    return idx === -1 ? BASE_Z_INDEX : BASE_Z_INDEX + idx * 10;
  },

  /** True when this modal is the topmost one in the stack. */
  isTop(id: string): boolean {
    return stack.length > 0 && stack[stack.length - 1] === id;
  },

  /** Number of currently open modals. */
  getOpenCount(): number {
    return stack.length;
  },

  /** Subscribe to stack changes. Returns an unsubscribe function. */
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};
