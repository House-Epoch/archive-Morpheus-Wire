import { create } from 'zustand';

/**
 * The CLI, model and effort that drive everything: the director chat, Story Atom and the
 * directors. One app-wide choice made in the top bar; each change is saved as the model
 * every run uses, and the chat sends it with every turn.
 */
export type ChatEffort = 'low' | 'medium' | 'high' | 'max';

export interface ChatModelSelection {
  provider: string;
  model: string;
  effort: ChatEffort;
}

const STORAGE_KEY = 'morpheus.chatModel.v1';
const DEFAULT_SELECTION: ChatModelSelection = { provider: 'claude', model: 'claude-opus-5-5', effort: 'high' };

function readStored(): ChatModelSelection {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
    if (raw && typeof raw.provider === 'string' && typeof raw.model === 'string' &&
        ['low', 'medium', 'high', 'max'].includes(raw.effort)) return raw;
  } catch {
    // Storage may be unavailable; the default still drives the chat.
  }
  return DEFAULT_SELECTION;
}

interface ChatModelState {
  selection: ChatModelSelection;
  providers: DirectorChatProvider[];
  loaded: boolean;
  /** Sign-in per CLI as the CLI itself reports it; missing until the first check returns. */
  signedIn: Record<string, boolean | null>;
  setSelection: (next: Partial<ChatModelSelection>) => void;
  loadProviders: () => Promise<void>;
  loadAuth: () => Promise<void>;
}

export const useChatModel = create<ChatModelState>((set, get) => ({
  selection: readStored(),
  providers: [],
  loaded: false,
  signedIn: {},
  loadAuth: async () => {
    try {
      const auth = await window.electronAPI?.getCliAuth?.();
      if (auth) set({ signedIn: Object.fromEntries(Object.entries(auth.clis).map(([id, c]) => [id, c.signed_in ?? null])) });
    } catch { /* sign-in stays unknown; nothing is greyed out for it */ }
  },
  setSelection: (next) => {
    const selection = { ...get().selection, ...next };
    set({ selection });
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(selection)); } catch { /* best effort */ }
    void window.electronAPI?.useModel?.(selection)?.catch(() => undefined);
  },
  loadProviders: async () => {
    const api = window.electronAPI;
    if (!api?.chatModels) return;
    try {
      const { providers = [] } = await api.chatModels();
      set({ providers, loaded: true });
      // A stored choice whose CLI is gone falls back to the first installed one.
      const installed = providers.filter((p) => p.installed && !COMING_SOON.has(p.providerId));
      const current = get().selection;
      const match = installed.find((p) => p.providerId === current.provider);
      if (!match && installed[0]) {
        get().setSelection({ provider: installed[0].providerId, model: installed[0].models[0]?.modelId ?? '' });
      } else if (match && !match.models.some((m) => m.modelId === current.model)) {
        get().setSelection({ model: match.models[0]?.modelId ?? '' });
      } else {
        // Keep the saved model in step with the top bar from the first moment.
        void api.useModel?.(current)?.catch(() => undefined);
      }
    } catch {
      set({ loaded: true });
    }
  },
}));

/** Connectors shown but not offered yet: no setup buttons, never selectable as the model. */
export const COMING_SOON: ReadonlySet<string> = new Set(['grok', 'kimi']);

export interface RankedProvider {
  provider: DirectorChatProvider;
  connected: boolean;
  /** Why it cannot be chosen yet; empty when connected. */
  reason: string;
}

/**
 * Every provider, connected ones first. Connected means installed and not reported signed out;
 * an unknown sign-in still counts, so a slow check never locks the user out of their model.
 */
export function rankProviders(providers: DirectorChatProvider[], signedIn: Record<string, boolean | null>): RankedProvider[] {
  const ranked = providers.map((provider) => {
    const reason = COMING_SOON.has(provider.providerId) ? 'Coming soon'
      : !provider.installed ? 'Not installed' : signedIn[provider.providerId] === false ? 'Signed out' : '';
    return { provider, connected: !reason, reason };
  });
  return [...ranked.filter((r) => r.connected), ...ranked.filter((r) => !r.connected)];
}

export function selectionLabel(providers: DirectorChatProvider[], selection: ChatModelSelection) {
  const provider = providers.find((p) => p.providerId === selection.provider);
  const model = provider?.models.find((m) => m.modelId === selection.model);
  return {
    cli: provider?.label ?? selection.provider,
    model: model?.label ?? '',
    effort: provider && provider.efforts.length === 0 ? '' : ({ low: 'Low', medium: 'Med', high: 'High', max: 'Max' } as const)[selection.effort],
  };
}
