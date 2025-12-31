import { create } from "zustand";
import type { EntityProfile, RelationshipLine } from "@/lib/supabase";

interface EntityState {
  // Entity profiles for current story
  entityProfiles: EntityProfile[];
  relationshipLines: RelationshipLine[];
  
  // Selected entity for focus view
  selectedEntityId: string | null;
  
  // Loading states
  isLoading: boolean;
  error: string | null;
  
  // Actions
  setEntityProfiles: (profiles: EntityProfile[]) => void;
  addEntityProfile: (profile: EntityProfile) => void;
  updateEntityProfile: (id: string, updates: Partial<EntityProfile>) => void;
  removeEntityProfile: (id: string) => void;
  
  setRelationshipLines: (lines: RelationshipLine[]) => void;
  addRelationshipLine: (line: RelationshipLine) => void;
  updateRelationshipLine: (id: string, updates: Partial<RelationshipLine>) => void;
  
  setSelectedEntityId: (id: string | null) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  reset: () => void;
}

export const useEntityStore = create<EntityState>((set) => ({
  entityProfiles: [],
  relationshipLines: [],
  selectedEntityId: null,
  isLoading: false,
  error: null,
  
  setEntityProfiles: (profiles) => set({ entityProfiles: profiles }),
  
  addEntityProfile: (profile) =>
    set((state) => ({
      entityProfiles: [...state.entityProfiles, profile],
    })),
  
  updateEntityProfile: (id, updates) =>
    set((state) => ({
      entityProfiles: state.entityProfiles.map((p) =>
        p.id === id ? { ...p, ...updates } : p
      ),
    })),
  
  removeEntityProfile: (id) =>
    set((state) => ({
      entityProfiles: state.entityProfiles.filter((p) => p.id !== id),
    })),
  
  setRelationshipLines: (lines) => set({ relationshipLines: lines }),
  
  addRelationshipLine: (line) =>
    set((state) => ({
      relationshipLines: [...state.relationshipLines, line],
    })),
  
  updateRelationshipLine: (id, updates) =>
    set((state) => ({
      relationshipLines: state.relationshipLines.map((l) =>
        l.id === id ? { ...l, ...updates } : l
      ),
    })),
  
  setSelectedEntityId: (id) => set({ selectedEntityId: id }),
  
  setLoading: (isLoading) => set({ isLoading }),
  
  setError: (error) => set({ error }),
  
  reset: () =>
    set({
      entityProfiles: [],
      relationshipLines: [],
      selectedEntityId: null,
      isLoading: false,
      error: null,
    }),
}));

