import { create } from 'zustand';

interface ModalConfig {
  id: string;
  component: string;
  props?: Record<string, unknown>;
}

interface AppState {
  activeProjectId: string | null;
  activeProjectName: string | null;
  isProjectLoading: boolean;
  modalStack: ModalConfig[];

  setActiveProject: (id: string | null, name?: string | null) => void;
  setProjectLoading: (loading: boolean) => void;
  pushModal: (modal: ModalConfig) => void;
  popModal: () => void;
  clearModals: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  activeProjectId: null,
  activeProjectName: null,
  isProjectLoading: false,
  modalStack: [],

  setActiveProject: (id, name = null) => set({ activeProjectId: id, activeProjectName: name }),
  setProjectLoading: (loading) => set({ isProjectLoading: loading }),
  pushModal: (modal) => set((s) => ({ modalStack: [...s.modalStack, modal] })),
  popModal: () => set((s) => ({ modalStack: s.modalStack.slice(0, -1) })),
  clearModals: () => set({ modalStack: [] }),
}));
