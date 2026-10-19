import { create } from 'zustand';

interface SaveWarning {
  severity: 'low' | 'medium' | 'high';
  message: string;
  affectedEntity?: string;
  affectedField?: string;
}

interface SaveState {
  isDirty: boolean;
  pendingCount: number;
  showWarningModal: boolean;
  warnings: SaveWarning[];
  saveSource: string | null;

  setDirty: (dirty: boolean) => void;
  setPendingCount: (count: number) => void;
  openWarningModal: (source: string, warnings: SaveWarning[]) => void;
  closeWarningModal: () => void;
}

export const useSaveStore = create<SaveState>((set) => ({
  isDirty: false,
  pendingCount: 0,
  showWarningModal: false,
  warnings: [],
  saveSource: null,

  setDirty: (dirty) => set({ isDirty: dirty }),
  setPendingCount: (count) => set({ pendingCount: count, isDirty: count > 0 }),
  openWarningModal: (source, warnings) => set({
    showWarningModal: true,
    warnings,
    saveSource: source,
  }),
  closeWarningModal: () => set({
    showWarningModal: false,
    warnings: [],
    saveSource: null,
  }),
}));
