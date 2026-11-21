/**
 * Morpheus Store — manages state for the AI assistant (CLR-012).
 * Two modes:
 *   1. Inline modal (Script view) — selection-based, returns suggestion text
 *   2. Chatbox (Chronograph view) — freeform Q&A with conversation history
 */
import { create } from 'zustand';

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  timestamp: number;
}

interface MorpheusState {
  // Inline modal
  showInlineModal: boolean;
  inlineSelection: string | null;
  inlinePointId: string | null;
  inlineSuggestion: string | null;
  inlineLoading: boolean;

  // Chatbox
  chatMessages: ChatMessage[];
  chatLoading: boolean;
  chatPointId: string | null;

  // Inline actions
  openInlineModal: (selection: string, pointId: string) => void;
  closeInlineModal: () => void;
  setInlineSuggestion: (text: string | null) => void;
  setInlineLoading: (loading: boolean) => void;

  // Chat actions
  addChatMessage: (msg: ChatMessage) => void;
  setChatLoading: (loading: boolean) => void;
  setChatPointId: (pointId: string | null) => void;
  clearChat: () => void;
}

export const useMorpheusStore = create<MorpheusState>((set) => ({
  showInlineModal: false,
  inlineSelection: null,
  inlinePointId: null,
  inlineSuggestion: null,
  inlineLoading: false,

  chatMessages: [],
  chatLoading: false,
  chatPointId: null,

  openInlineModal: (selection, pointId) => set({
    showInlineModal: true,
    inlineSelection: selection,
    inlinePointId: pointId,
    inlineSuggestion: null,
    inlineLoading: false,
  }),
  closeInlineModal: () => set({
    showInlineModal: false,
    inlineSelection: null,
    inlinePointId: null,
    inlineSuggestion: null,
    inlineLoading: false,
  }),
  setInlineSuggestion: (text) => set({ inlineSuggestion: text }),
  setInlineLoading: (loading) => set({ inlineLoading: loading }),

  addChatMessage: (msg) => set((s) => ({
    chatMessages: [...s.chatMessages, msg],
  })),
  setChatLoading: (loading) => set({ chatLoading: loading }),
  setChatPointId: (pointId) => set({ chatPointId: pointId }),
  clearChat: () => set({ chatMessages: [], chatLoading: false }),
}));
