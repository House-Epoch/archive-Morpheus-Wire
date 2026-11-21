import { create } from "zustand";
import type { Story, Act, Scene } from "@/lib/supabase";

interface StoryState {
  // Current story
  currentStory: Story | null;
  acts: Act[];
  scenes: Record<string, Scene[]>; // actId -> scenes
  
  // Loading states
  isLoading: boolean;
  error: string | null;
  
  // Actions
  setCurrentStory: (story: Story | null) => void;
  setActs: (acts: Act[]) => void;
  setScenes: (actId: string, scenes: Scene[]) => void;
  updateScene: (sceneId: string, updates: Partial<Scene>) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  reset: () => void;
}

export const useStoryStore = create<StoryState>((set) => ({
  currentStory: null,
  acts: [],
  scenes: {},
  isLoading: false,
  error: null,
  
  setCurrentStory: (story) => set({ currentStory: story }),
  
  setActs: (acts) => set({ acts }),
  
  setScenes: (actId, scenes) =>
    set((state) => ({
      scenes: { ...state.scenes, [actId]: scenes },
    })),
  
  updateScene: (sceneId, updates) =>
    set((state) => {
      const newScenes = { ...state.scenes };
      for (const actId in newScenes) {
        newScenes[actId] = newScenes[actId].map((scene) =>
          scene.id === sceneId ? { ...scene, ...updates } : scene
        );
      }
      return { scenes: newScenes };
    }),
  
  setLoading: (isLoading) => set({ isLoading }),
  
  setError: (error) => set({ error }),
  
  reset: () =>
    set({
      currentStory: null,
      acts: [],
      scenes: {},
      isLoading: false,
      error: null,
    }),
}));

