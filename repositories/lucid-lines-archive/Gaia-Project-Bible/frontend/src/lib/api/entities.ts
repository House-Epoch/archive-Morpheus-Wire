import { apiClient } from './client'
import { Entity, EntityCreate, EntitySummary } from '@/types/entity'

export async function getEntities(projectId: string, category?: string): Promise<EntitySummary[]> {
  const params = category ? `?category=${category}` : ''
  return apiClient<EntitySummary[]>(`/entities/project/${projectId}${params}`)
}

export async function getEntity(entityId: string): Promise<Entity> {
  return apiClient<Entity>(`/entities/${entityId}`)
}

export async function getEntityWithFields(entityId: string): Promise<Entity> {
  return apiClient<Entity>(`/entities/${entityId}?include_fields=true`)
}

export async function createEntity(projectId: string, data: EntityCreate): Promise<Entity> {
  return apiClient<Entity>(`/entities/project/${projectId}`, { method: 'POST', body: data })
}

export async function updateEntity(entityId: string, data: Partial<Entity>): Promise<Entity> {
  return apiClient<Entity>(`/entities/${entityId}`, { method: 'PATCH', body: data })
}

export async function deleteEntity(entityId: string): Promise<void> {
  return apiClient<void>(`/entities/${entityId}`, { method: 'DELETE' })
}

