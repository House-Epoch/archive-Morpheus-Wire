"use client";

import { useEffect, useReducer } from "react";
import { modalManager } from "@/lib/modal-manager";

interface ModalLayerResult {
  /** CSS z-index value — pass to Dialog.Content via style={{ zIndex }} */
  zIndex: number;
  /** True when this modal is the topmost in the stack */
  isTop: boolean;
  /** How many modals are currently open (including this one) */
  openCount: number;
}

/**
 * Registers a modal with the global modal stack while it is open.
 *
 * @param id    Stable unique identifier for this modal (e.g. "ingestion-modal")
 * @param open  Whether the modal is currently open
 *
 * @example
 * function MyModal({ open, onOpenChange }) {
 *   const { zIndex } = useModalLayer("my-modal", open);
 *   return (
 *     <Dialog.Root open={open} onOpenChange={onOpenChange}>
 *       <Dialog.Portal>
 *         <Dialog.Overlay style={{ zIndex }} />
 *         <Dialog.Content style={{ zIndex: zIndex + 1 }}>
 *           ...
 *         </Dialog.Content>
 *       </Dialog.Portal>
 *     </Dialog.Root>
 *   );
 * }
 */
export function useModalLayer(id: string, open: boolean): ModalLayerResult {
  // Re-render this component whenever the stack changes
  const [, forceUpdate] = useReducer((x: number) => x + 1, 0);

  useEffect(() => {
    return modalManager.subscribe(forceUpdate);
  }, []);

  // Register/unregister with the manager as open state changes
  useEffect(() => {
    if (open) {
      modalManager.open(id);
    } else {
      modalManager.close(id);
    }
    return () => {
      // Ensure cleanup even if parent unmounts while modal is open
      modalManager.close(id);
    };
  }, [id, open]);

  return {
    zIndex: modalManager.getZIndex(id),
    isTop: modalManager.isTop(id),
    openCount: modalManager.getOpenCount(),
  };
}
