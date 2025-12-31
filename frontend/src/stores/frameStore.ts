import { create } from 'zustand';
import { Frame } from '@/types';
import { framesAPI } from '@/lib/api';

interface FrameState {
  frames: Frame[];
  selectedFrame: Frame | null;
  isLoading: boolean;
  error: string | null;
  
  // Actions
  fetchFrames: (productionId: string) => Promise<void>;
  selectFrame: (frame: Frame | null) => void;
  uploadFrames: (productionId: string, files: File[]) => Promise<Frame[]>;
  clearFrames: () => void;
  clearError: () => void;
}

export const useFrameStore = create<FrameState>((set) => ({
  frames: [],
  selectedFrame: null,
  isLoading: false,
  error: null,

  fetchFrames: async (productionId: string) => {
    set({ isLoading: true, error: null });
    try {
      const frames = await framesAPI.list(productionId);
      set({ frames, isLoading: false });
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
    }
  },

  selectFrame: (frame: Frame | null) => {
    set({ selectedFrame: frame });
  },

  uploadFrames: async (productionId: string, files: File[]) => {
    set({ isLoading: true, error: null });
    try {
      const newFrames = await framesAPI.uploadBatch(productionId, files);
      set(state => ({
        frames: [...state.frames, ...newFrames].sort((a, b) => a.frame_number - b.frame_number),
        isLoading: false,
      }));
      return newFrames;
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
      throw error;
    }
  },

  clearFrames: () => set({ frames: [], selectedFrame: null }),
  
  clearError: () => set({ error: null }),
}));

