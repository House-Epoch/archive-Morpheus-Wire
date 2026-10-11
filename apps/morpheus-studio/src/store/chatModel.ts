import { create } from 'zustand';

/**
 * The CLI, model and effort that drive the director chat. One app-wide choice
 * shared by the top-bar switcher and the chat; every turn sends it, so a switch
 * applies from the next message on and the transcript keeps the conversation.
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
  setSelection: (next: Partial<ChatModelSelection>) => void;
  loadProviders: () => Promise<void>;
}

export const useChatModel = create<ChatModelState>((set, get) => ({
  selection: readStored(),
  providers: [],
  loaded: false,
  setSelection: (next) => {
    const selection = { ...get().selection, ...next };
    set({ selection });
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(selection)); } catch { /* best effort */ }
  },
  loadProviders: async () => {
    const api = window.electronAPI;
    if (!api?.chatModels) return;
    try {
      const { providers = [] } = await api.chatModels();
      set({ providers, loaded: true });
      // A stored choice whose CLI is gone falls back to the first installed one.
      const installed = providers.filter((p) => p.installed);
      const current = get().selection;
      const match = installed.find((p) => p.providerId === current.provider);
      if (!match && installed[0]) {
        get().setSelection({ provider: installed[0].providerId, model: installed[0].models[0]?.modelId ?? '' });
      } else if (match && !match.models.some((m) => m.modelId === current.model)) {
        get().setSelection({ model: match.models[0]?.modelId ?? '' });
      }
    } catch {
      set({ loaded: true });
    }
  },
}));

export function selectionLabel(providers: DirectorChatProvider[], selection: ChatModelSelection) {
  const provider = providers.find((p) => p.providerId === selection.provider);
  const model = provider?.models.find((m) => m.modelId === selection.model);
  return {
    cli: provider?.label ?? selection.provider,
    model: model?.label ?? '',
    effort: provider && provider.efforts.length === 0 ? '' : ({ low: 'Low', medium: 'Med', high: 'High', max: 'Max' } as const)[selection.effort],
  };
}
