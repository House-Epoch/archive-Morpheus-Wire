import { create } from 'zustand'
import { Project, WorldConfig } from '@/types/project'

interface ProjectState {
  currentProject: Project | null
  projects: Project[]
  loading: boolean
  error: string | null
  
  setCurrentProject: (project: Project | null) => void
  setProjects: (projects: Project[]) => void
  updateWorldConfig: (config: Partial<WorldConfig>) => void
  setLoading: (loading: boolean) => void
  setError: (error: string | null) => void
}

export const useProjectStore = create<ProjectState>((set) => ({
  currentProject: null,
  projects: [],
  loading: false,
  error: null,
  
  setCurrentProject: (project) => set({ currentProject: project }),
  setProjects: (projects) => set({ projects }),
  updateWorldConfig: (config) => set((state) => ({
    currentProject: state.currentProject ? {
      ...state.currentProject,
      world_config: { ...state.currentProject.world_config, ...config }
    } : null
  })),
  setLoading: (loading) => set({ loading }),
  setError: (error) => set({ error })
}))

