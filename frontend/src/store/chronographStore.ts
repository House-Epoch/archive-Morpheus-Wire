import { create } from "zustand";
import type { OutlineCard } from "@/lib/supabase";

interface EntityLane {
  entity: {
    id: string;
    entity_id: string;
    name: string;
    symbol: string;
    symbol_color: string;
  };
  points: Array<{
    id: string;
    story_position: number;
    emotional_point_id: string;
    valence: number;
    arousal: number;
    display_color: string;
  }>;
}

interface RelationshipLane {
  relationship: {
    id: string;
    entity_a_id: string;
    entity_b_id: string;
    relationship_symbol: string;
    relationship_color: string;
  };
  points: Array<{
    id: string;
    story_position: number;
    valence: number;
    intensity: number;
    display_color: string;
  }>;
}

interface ChronographState {
  // View mode
  viewMode: "timeline" | "entity_focus" | "graph" | "card_editor";
  
  // Data
  entityLanes: EntityLane[];
  relationshipLanes: RelationshipLane[];
  outlineCards: OutlineCard[];
  
  // Selection
  selectedCardId: string | null;
  selectedEntityId: string | null;
  
  // Editing
  isEditing: boolean;
  pendingModifications: Record<string, unknown>;
  
  // Loading
  isLoading: boolean;
  error: string | null;
  
  // Actions
  setViewMode: (mode: ChronographState["viewMode"]) => void;
  setEntityLanes: (lanes: EntityLane[]) => void;
  setRelationshipLanes: (lanes: RelationshipLane[]) => void;
  setOutlineCards: (cards: OutlineCard[]) => void;
  setSelectedCardId: (id: string | null) => void;
  setSelectedEntityId: (id: string | null) => void;
  setIsEditing: (editing: boolean) => void;
  setPendingModifications: (mods: Record<string, unknown>) => void;
  updateOutlineCard: (id: string, updates: Partial<OutlineCard>) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  reset: () => void;
}

export const useChronographStore = create<ChronographState>((set) => ({
  viewMode: "timeline",
  entityLanes: [],
  relationshipLanes: [],
  outlineCards: [],
  selectedCardId: null,
  selectedEntityId: null,
  isEditing: false,
  pendingModifications: {},
  isLoading: false,
  error: null,
  
  setViewMode: (viewMode) => set({ viewMode }),
  
  setEntityLanes: (entityLanes) => set({ entityLanes }),
  
  setRelationshipLanes: (relationshipLanes) => set({ relationshipLanes }),
  
  setOutlineCards: (outlineCards) => set({ outlineCards }),
  
  setSelectedCardId: (selectedCardId) => set({ selectedCardId }),
  
  setSelectedEntityId: (selectedEntityId) => set({ selectedEntityId }),
  
  setIsEditing: (isEditing) => set({ isEditing }),
  
  setPendingModifications: (pendingModifications) => set({ pendingModifications }),
  
  updateOutlineCard: (id, updates) =>
    set((state) => ({
      outlineCards: state.outlineCards.map((card) =>
        card.id === id ? { ...card, ...updates } : card
      ),
    })),
  
  setLoading: (isLoading) => set({ isLoading }),
  
  setError: (error) => set({ error }),
  
  reset: () =>
    set({
      viewMode: "timeline",
      entityLanes: [],
      relationshipLanes: [],
      outlineCards: [],
      selectedCardId: null,
      selectedEntityId: null,
      isEditing: false,
      pendingModifications: {},
      isLoading: false,
      error: null,
    }),
}));

