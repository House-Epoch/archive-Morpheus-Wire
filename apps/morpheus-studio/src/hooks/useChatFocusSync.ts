import { useEffect } from 'react';

import API from '../services/api';
import type { AgentFocusItem } from '../types';

/** Sync chat focus once per project/focus change, not once per workspace poll. */
export function useChatFocusSync(
  projectId: string | null,
  focusedItem: AgentFocusItem | null,
  logLabel = 'chat focus',
): void {
  useEffect(() => {
    if (!projectId) {
      return;
    }
    const controller = new AbortController();
    void API.chat.setFocus(projectId, focusedItem, controller.signal).catch((error) => {
      if (!controller.signal.aborted) {
        console.error(`Failed to sync ${logLabel}:`, error);
      }
    });
    return () => controller.abort();
  }, [focusedItem, logLabel, projectId]);
}
