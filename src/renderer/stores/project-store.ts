import { create } from 'zustand';
import type {
  BibleSummary,
  ProjectMeta,
  CharacterRow,
  LocationRow,
  FactionRow,
  PropRow,
  NarrativeRow,
  StructureRow,
  WorldParamsRow,
} from '../types/electron';
import { api } from '../ipc/renderer-api';

interface EntityCache {
  characters: CharacterRow[] | null;
  locations: LocationRow[] | null;
  factions: FactionRow[] | null;
  props: PropRow[] | null;
  narratives: NarrativeRow[] | null;
  structure: StructureRow[] | null;
  worldParams: WorldParamsRow | null;
}

type EntityCacheKey = keyof EntityCache;

interface ProjectState {
  metadata: ProjectMeta | null;
  bibleSummary: BibleSummary | null;
  entityCache: EntityCache;

  setMetadata: (meta: ProjectMeta | null) => void;
  setBibleSummary: (summary: BibleSummary | null) => void;
  setEntityCache: <K extends EntityCacheKey>(type: K, data: EntityCache[K]) => void;
  invalidateCache: () => void;

  loadProject: (projectId: string) => Promise<void>;
  refreshBibleSummary: () => Promise<void>;
}

const emptyCache: EntityCache = {
  characters: null,
  locations: null,
  factions: null,
  props: null,
  narratives: null,
  structure: null,
  worldParams: null,
};

export const useProjectStore = create<ProjectState>((set, get) => ({
  metadata: null,
  bibleSummary: null,
  entityCache: { ...emptyCache },

  setMetadata: (meta) => set({ metadata: meta }),
  setBibleSummary: (summary) => set({ bibleSummary: summary }),
  setEntityCache: (type, data) =>
    set((s) => ({ entityCache: { ...s.entityCache, [type]: data } })),
  invalidateCache: () => set({ entityCache: { ...emptyCache } }),

  loadProject: async (projectId: string) => {
    const meta = await api.project.open(projectId);
    set({ metadata: meta });
    await get().refreshBibleSummary();
  },

  refreshBibleSummary: async () => {
    const summary = await api.entities.getBibleSummary();
    set({ bibleSummary: summary });
  },
}));
