import { create } from 'zustand';
import type { Project, SelectedItem, StudioView, WorkspaceSnapshot } from '../types';

type View = 'home' | 'project';

interface StudioState {
  currentView: View;
  /** The open project, or null on the shelf. */
  currentProject: Project | null;
  /** What the open project's showcase shows. */
  studio: StudioView | null;
  /** Media shift-clicked to point the director at. */
  selectedItems: SelectedItem[];

  setCurrentView: (view: View) => void;
  selectProject: (project: Project | null) => void;
  hydrateWorkspace: (snapshot: WorkspaceSnapshot & { project: { localPath?: string } }) => void;
  toggleItemSelection: (item: SelectedItem, additive: boolean) => void;
  clearSelection: () => void;
}

export function projectFromSnapshot(project: WorkspaceSnapshot['project'] & { localPath?: string }): Project {
  return {
    ...project,
    createdAt: new Date(project.createdAt),
    updatedAt: new Date(project.updatedAt),
    lastOpenedAt: project.lastOpenedAt ? new Date(project.lastOpenedAt) : null,
  };
}

export const useMorpheusStore = create<StudioState>((set) => ({
  currentView: 'home',
  currentProject: null,
  studio: null,
  selectedItems: [],

  setCurrentView: (currentView) => set({ currentView }),
  selectProject: (project) => set((state) => ({
    currentProject: project,
    studio: project && state.currentProject?.id === project.id ? state.studio : null,
    selectedItems: [],
  })),
  hydrateWorkspace: (snapshot) => set((state) => ({
    currentProject: { ...projectFromSnapshot(snapshot.project), localPath: snapshot.project.localPath ?? state.currentProject?.localPath },
    studio: snapshot.studio,
  })),
  toggleItemSelection: (item, additive) => set((state) => {
    const has = state.selectedItems.some((i) => i.id === item.id);
    if (!additive) return { selectedItems: has && state.selectedItems.length === 1 ? [] : [item] };
    return { selectedItems: has ? state.selectedItems.filter((i) => i.id !== item.id) : [...state.selectedItems, item] };
  }),
  clearSelection: () => set({ selectedItems: [] }),
}));
