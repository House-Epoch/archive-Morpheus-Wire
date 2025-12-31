import { create } from 'zustand';
import { FrameAnalysis, AnalysisProgress, EditPrompt } from '@/types';
import { analysisAPI, executionAPI } from '@/lib/api';

interface AnalysisState {
  analyses: FrameAnalysis[];
  progress: AnalysisProgress | null;
  prompts: EditPrompt[];
  isAnalyzing: boolean;
  isExecuting: boolean;
  error: string | null;
  
  // Actions
  startAnalysis: (productionId: string, frameIds?: string[]) => Promise<void>;
  pollProgress: (productionId: string) => Promise<void>;
  fetchAnalyses: (productionId: string) => Promise<void>;
  generatePrompts: (productionId: string) => Promise<void>;
  fetchPrompts: (productionId: string) => Promise<void>;
  executePrompt: (promptId: string) => Promise<void>;
  executeBatch: (productionId: string) => Promise<void>;
  getAnalysisForFrame: (frameId: string) => FrameAnalysis | undefined;
  clearError: () => void;
}

export const useAnalysisStore = create<AnalysisState>((set, get) => ({
  analyses: [],
  progress: null,
  prompts: [],
  isAnalyzing: false,
  isExecuting: false,
  error: null,

  startAnalysis: async (productionId: string, frameIds?: string[]) => {
    set({ isAnalyzing: true, error: null });
    try {
      await analysisAPI.start(productionId, frameIds);
      // Start polling for progress
      get().pollProgress(productionId);
    } catch (error) {
      set({ error: (error as Error).message, isAnalyzing: false });
    }
  },

  pollProgress: async (productionId: string) => {
    try {
      const progress = await analysisAPI.getProgress(productionId);
      set({ progress });
      
      if (progress.status === 'in_progress' || progress.status === 'queued') {
        // Continue polling
        setTimeout(() => get().pollProgress(productionId), 2000);
      } else {
        set({ isAnalyzing: false });
        // Fetch final results
        get().fetchAnalyses(productionId);
      }
    } catch (error) {
      set({ error: (error as Error).message, isAnalyzing: false });
    }
  },

  fetchAnalyses: async (productionId: string) => {
    try {
      const analyses = await analysisAPI.listResults(productionId);
      set({ analyses });
    } catch (error) {
      set({ error: (error as Error).message });
    }
  },

  generatePrompts: async (productionId: string) => {
    set({ isExecuting: true, error: null });
    try {
      await executionAPI.generatePrompts(productionId);
      await get().fetchPrompts(productionId);
      set({ isExecuting: false });
    } catch (error) {
      set({ error: (error as Error).message, isExecuting: false });
    }
  },

  fetchPrompts: async (productionId: string) => {
    try {
      const prompts = await executionAPI.listPrompts(productionId);
      set({ prompts });
    } catch (error) {
      set({ error: (error as Error).message });
    }
  },

  executePrompt: async (promptId: string) => {
    set({ isExecuting: true, error: null });
    try {
      await executionAPI.executePrompt(promptId);
      set({ isExecuting: false });
    } catch (error) {
      set({ error: (error as Error).message, isExecuting: false });
    }
  },

  executeBatch: async (productionId: string) => {
    set({ isExecuting: true, error: null });
    try {
      await executionAPI.executeBatch(productionId);
      set({ isExecuting: false });
    } catch (error) {
      set({ error: (error as Error).message, isExecuting: false });
    }
  },

  getAnalysisForFrame: (frameId: string) => {
    return get().analyses.find(a => a.frame_id === frameId);
  },

  clearError: () => set({ error: null }),
}));

