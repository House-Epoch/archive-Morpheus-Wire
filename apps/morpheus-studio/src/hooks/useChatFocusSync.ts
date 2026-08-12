import { useEffect, useRef } from 'react';

import API from '../services/api';
import type { AgentFocusItem } from '../types';

function focusIdentity(item: AgentFocusItem | null): string {
  if (!item) {
    return '';
  }
  return `${String(item.type || '')}:${String(item.id || '')}`;
}

/** Sync chat focus once per project/focus change, not once per workspace poll. */
export function useChatFocusSync(
  projectId: string | null,
  focusedItem: AgentFocusItem | null,
  logLabel = 'chat focus',
): void {
  const latestFocus = useRef(focusedItem);
  const identity = focusIdentity(focusedItem);

  useEffect(() => {
    latestFocus.current = focusedItem;
  }, [focusedItem]);

  useEffect(() => {
    if (!projectId) {
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void API.chat.setFocus(projectId, latestFocus.current, controller.signal).catch((error) => {
        if (!controller.signal.aborted) {
          console.error(`Failed to sync ${logLabel}:`, error);
        }
      });
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [identity, logLabel, projectId]);
}
