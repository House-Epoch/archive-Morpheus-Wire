import { apiClient } from './client'
import { Project, ProjectCreate, ProjectWithEntities, WorldConfig } from '@/types/project'
import { EntitySummary } from '@/types/entity'

export async function getProjects(): Promise<Project[]> {
  return apiClient<Project[]>('/projects')
}

export async function getProject(id: string): Promise<ProjectWithEntities> {
  return apiClient<ProjectWithEntities>(`/projects/${id}`)
}

export async function createProject(data: ProjectCreate): Promise<Project> {
  return apiClient<Project>('/projects', { method: 'POST', body: data })
}

export async function updateProject(id: string, data: Partial<Project>): Promise<Project> {
  return apiClient<Project>(`/projects/${id}`, { method: 'PATCH', body: data })
}

export async function updateWorldConfig(id: string, config: WorldConfig): Promise<Project> {
  return apiClient<Project>(`/projects/${id}/world-config`, { method: 'PUT', body: config })
}

export async function deleteProject(id: string): Promise<void> {
  return apiClient<void>(`/projects/${id}`, { method: 'DELETE' })
}

export async function getProjectEntities(projectId: string): Promise<EntitySummary[]> {
  return apiClient<EntitySummary[]>(`/entities/project/${projectId}`)
}

