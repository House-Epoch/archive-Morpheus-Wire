import { create } from 'zustand';

interface UIState {
  leftSidebarCollapsed: boolean;
  rightSidebarVisible: boolean;
  rightSidebarContent: 'entities' | 'narratives';

  toggleLeftSidebar: () => void;
  setRightSidebarVisible: (visible: boolean) => void;
  setRightSidebarContent: (content: 'entities' | 'narratives') => void;
}

export const useUIStore = create<UIState>((set) => ({
  leftSidebarCollapsed: false,
  rightSidebarVisible: true,
  rightSidebarContent: 'entities',

  toggleLeftSidebar: () => set((s) => ({ leftSidebarCollapsed: !s.leftSidebarCollapsed })),
  setRightSidebarVisible: (visible) => set({ rightSidebarVisible: visible }),
  setRightSidebarContent: (content) => set({ rightSidebarContent: content }),
}));
