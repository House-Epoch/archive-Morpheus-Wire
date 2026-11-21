import { create } from 'zustand';
import { ReferenceSheet } from '@/types';
import { referencesAPI } from '@/lib/api';

interface ReferenceState {
  references: ReferenceSheet[];
  selectedReference: ReferenceSheet | null;
  currentProjectId: string | null;
  isLoading: boolean;
  error: string | null;

  // Actions
  fetchReferences: (projectId: string, entityType?: string) => Promise<void>;
  selectReference: (reference: ReferenceSheet | null) => void;
  uploadReference: (projectId: string, file: File, extractAttributes?: boolean) => Promise<ReferenceSheet>;
  getByEntityId: (entityId: string) => ReferenceSheet | undefined;
  clearError: () => void;
}

export const useReferenceStore = create<ReferenceState>((set, get) => ({
  references: [],
  selectedReference: null,
  currentProjectId: null,
  isLoading: false,
  error: null,

  fetchReferences: async (projectId: string, entityType?: string) => {
    set({ isLoading: true, error: null, currentProjectId: projectId });
    try {
      const references = await referencesAPI.list(projectId, entityType);
      set({ references, isLoading: false });
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
    }
  },

  selectReference: (reference: ReferenceSheet | null) => {
    set({ selectedReference: reference });
  },

  uploadReference: async (projectId: string, file: File, extractAttributes = true) => {
    set({ isLoading: true, error: null });
    try {
      const reference = await referencesAPI.upload(projectId, file, extractAttributes);
      set(state => ({
        references: [...state.references, reference],
        isLoading: false,
      }));
      return reference;
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
      throw error;
    }
  },

  getByEntityId: (entityId: string) => {
    return get().references.find(r => r.entity_id === entityId);
  },

  clearError: () => set({ error: null }),
}));

