import { create } from 'zustand';
import { Production, Scene } from '@/types';
import { productionsAPI } from '@/lib/api';

interface ProductionState {
  productions: Production[];
  currentProduction: Production | null;
  scenes: Scene[];
  isLoading: boolean;
  error: string | null;

  // Actions
  fetchProductions: () => Promise<void>;
  selectProduction: (id: string) => Promise<void>;
  createProduction: (name: string, description?: string, script?: File, folderPath?: string, scriptContent?: string) => Promise<Production>;
  parseScript: () => Promise<void>;
  scanProjectFolder: (projectId: string) => Promise<void>;
  clearError: () => void;
}

export const useProductionStore = create<ProductionState>((set, get) => ({
  productions: [],
  currentProduction: null,
  scenes: [],
  isLoading: false,
  error: null,

  fetchProductions: async () => {
    set({ isLoading: true, error: null });
    try {
      const productions = await productionsAPI.list();
      set({ productions, isLoading: false });
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
    }
  },

  selectProduction: async (id: string) => {
    set({ isLoading: true, error: null });
    try {
      const production = await productionsAPI.get(id);
      set({ currentProduction: production, isLoading: false });
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
    }
  },

  createProduction: async (name: string, description?: string, script?: File, folderPath?: string, scriptContent?: string) => {
    set({ isLoading: true, error: null });
    try {
      const production = await productionsAPI.create(name, description, script, folderPath, scriptContent);
      set(state => ({
        productions: [...state.productions, production],
        currentProduction: production,
        isLoading: false,
      }));
      return production;
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
      throw error;
    }
  },

  parseScript: async () => {
    const { currentProduction } = get();
    if (!currentProduction) return;

    set({ isLoading: true, error: null });
    try {
      const result = await productionsAPI.parseScript(currentProduction.id);
      set({ scenes: result.scenes || [], isLoading: false });
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
    }
  },

  scanProjectFolder: async (projectId: string) => {
    set({ isLoading: true, error: null });
    try {
      const result = await productionsAPI.scanFolder(projectId);
      // Refresh the current production to get updated counts
      const production = await productionsAPI.get(projectId);
      set({ currentProduction: production, isLoading: false });
    } catch (error) {
      set({ error: (error as Error).message, isLoading: false });
    }
  },

  clearError: () => set({ error: null }),
}));

