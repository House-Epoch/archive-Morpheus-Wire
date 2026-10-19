import { create } from 'zustand'
import { CascadeNotification, CascadeSummary } from '@/types/cascade'

interface CascadeState {
  summary: CascadeSummary | null
  notifications: CascadeNotification[]
  loading: boolean
  
  setSummary: (summary: CascadeSummary | null) => void
  setNotifications: (notifications: CascadeNotification[]) => void
  dismissNotification: (id: string) => void
  setLoading: (loading: boolean) => void
}

export const useCascadeStore = create<CascadeState>((set) => ({
  summary: null,
  notifications: [],
  loading: false,
  
  setSummary: (summary) => set({ summary }),
  setNotifications: (notifications) => set({ notifications }),
  
  dismissNotification: (id) => set((state) => ({
    notifications: state.notifications.filter(n => n.id !== id),
    summary: state.summary ? {
      ...state.summary,
      total_pending: state.summary.total_pending - 1
    } : null
  })),
  
  setLoading: (loading) => set({ loading })
}))

