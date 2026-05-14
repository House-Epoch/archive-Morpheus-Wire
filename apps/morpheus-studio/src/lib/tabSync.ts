// Cross-tab coordination via BroadcastChannel.
//
// The app runs fully independent copies in each browser tab today — each
// holds its own Zustand store, its own Supabase session, and its own
// WebSocket. Zustand persist already shares state through localStorage,
// but without a push channel the second tab only notices changes on its
// next poll / focus-refetch.
//
// This module provides a minimal push pipe. Today it carries auth events
// (sign-in / sign-out) so routing stays coherent across tabs; future
// events (workspace changes, project selection, writer-lease) are
// intentional — see docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md (OBJ-016).

export type TabEvent =
  | { type: 'auth:signed_out'; sourceTabId: string }
  | { type: 'auth:signed_in'; sourceTabId: string; userId: string }
  | { type: 'project:selected'; sourceTabId: string; projectId: string | null };

const CHANNEL_NAME = 'morpheus:app';

// Unique per tab — attached to every outgoing message so the emitting
// tab can filter its own broadcast back out on the receive side. Using
// crypto.randomUUID (present in all browsers we support) keeps this
// stable across HMR reloads within the same tab as long as the module
// isn't re-executed.
const TAB_ID = (() => {
  try {
    return crypto.randomUUID();
  } catch {
    // Extreme fallback for environments without Web Crypto (shouldn't
    // happen in Vite-built production bundles).
    return `tab-${Math.random().toString(36).slice(2)}-${Date.now().toString(36)}`;
  }
})();

let channel: BroadcastChannel | null = null;
let channelInitFailed = false;

function getChannel(): BroadcastChannel | null {
  if (channelInitFailed) return null;
  if (typeof window === 'undefined' || typeof BroadcastChannel === 'undefined') {
    channelInitFailed = true;
    return null;
  }
  if (!channel) {
    try {
      channel = new BroadcastChannel(CHANNEL_NAME);
    } catch (error) {
      console.warn('[tabSync] BroadcastChannel init failed; cross-tab sync disabled.', error);
      channelInitFailed = true;
      return null;
    }
  }
  return channel;
}

export function emitTabEvent(event: Omit<TabEvent, 'sourceTabId'>): void {
  const ch = getChannel();
  if (!ch) return;
  try {
    ch.postMessage({ ...event, sourceTabId: TAB_ID });
  } catch (error) {
    console.warn('[tabSync] postMessage failed.', error);
  }
}

export function onTabEvent(handler: (event: TabEvent) => void): () => void {
  const ch = getChannel();
  if (!ch) return () => undefined;
  const listener = (ev: MessageEvent<TabEvent>) => {
    const payload = ev.data;
    if (!payload || typeof payload !== 'object' || !('type' in payload)) return;
    // Suppress echo of our own broadcasts.
    if (payload.sourceTabId === TAB_ID) return;
    try {
      handler(payload);
    } catch (error) {
      console.error('[tabSync] handler threw:', error);
    }
  };
  ch.addEventListener('message', listener);
  return () => {
    ch.removeEventListener('message', listener);
  };
}

export function getTabId(): string {
  return TAB_ID;
}
