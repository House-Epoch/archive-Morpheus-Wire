import { apiClient } from './client'
import { CascadeNotification, CascadeSummary, CascadeAction, CascadeBulkAction } from '@/types/cascade'

export async function getPendingCascades(projectId: string): Promise<CascadeNotification[]> {
  return apiClient<CascadeNotification[]>(`/cascades/pending/${projectId}`)
}

export async function getCascadeSummary(projectId: string): Promise<CascadeSummary> {
  return apiClient<CascadeSummary>(`/cascades/summary/${projectId}`)
}

export async function applyCascadeAction(action: CascadeAction): Promise<void> {
  return apiClient<void>('/cascades/action', {
    method: 'POST',
    body: action
  })
}

export async function applyBulkCascadeAction(action: CascadeBulkAction): Promise<{ updated: number }> {
  return apiClient<{ updated: number }>('/cascades/bulk-action', {
    method: 'POST',
    body: action
  })
}

