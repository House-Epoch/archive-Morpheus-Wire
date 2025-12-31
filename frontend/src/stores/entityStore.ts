import { create } from 'zustand'
import { Entity, EntitySummary } from '@/types/entity'

interface EntityState {
  currentEntity: Entity | null
  entities: EntitySummary[]
  entitiesByCategory: Record<string, EntitySummary[]>
  loading: boolean
  error: string | null
  
  setCurrentEntity: (entity: Entity | null) => void
  setEntities: (entities: EntitySummary[]) => void
  updateEntity: (id: string, updates: Partial<Entity>) => void
  setLoading: (loading: boolean) => void
  setError: (error: string | null) => void
}

export const useEntityStore = create<EntityState>((set) => ({
  currentEntity: null,
  entities: [],
  entitiesByCategory: {},
  loading: false,
  error: null,
  
  setCurrentEntity: (entity) => set({ currentEntity: entity }),
  
  setEntities: (entities) => {
    const byCategory = entities.reduce((acc, entity) => {
      const cat = entity.category_prefix
      if (!acc[cat]) acc[cat] = []
      acc[cat].push(entity)
      return acc
    }, {} as Record<string, EntitySummary[]>)
    
    set({ entities, entitiesByCategory: byCategory })
  },
  
  updateEntity: (id, updates) => set((state) => ({
    entities: state.entities.map(e => 
      e.id === id ? { ...e, ...updates } : e
    ),
    currentEntity: state.currentEntity?.id === id
      ? { ...state.currentEntity, ...updates }
      : state.currentEntity
  })),
  
  setLoading: (loading) => set({ loading }),
  setError: (error) => set({ error })
}))

