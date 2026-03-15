const BASE = '/api'

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem('token')
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> || {}),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  const res = await fetch(`${BASE}${path}`, { ...options, headers })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.error || `Request failed: ${res.status}`)
  }
  return res.json()
}

// Auth
export function register(name: string, email: string, password: string) {
  return request<{ token: string; user: { id: string; name: string; email: string } }>(
    '/auth/register',
    { method: 'POST', body: JSON.stringify({ name, email, password }) },
  )
}

export function login(email: string, password: string) {
  return request<{ token: string; user: { id: string; name: string; email: string } }>(
    '/auth/login',
    { method: 'POST', body: JSON.stringify({ email, password }) },
  )
}

// Projects
export function getProjects() {
  return request<{ projects: Project[] }>('/projects')
}

export function createProject(name: string, description: string) {
  return request<{ project: Project }>('/projects', {
    method: 'POST',
    body: JSON.stringify({ name, description }),
  })
}

// Sources
export function getSources(projectId: string) {
  return request<{ sources: Source[] }>(`/projects/${projectId}/sources`)
}

export function createSource(projectId: string, title: string, content: string) {
  return request<{ source: Source }>(`/projects/${projectId}/sources`, {
    method: 'POST',
    body: JSON.stringify({ title, content }),
  })
}

export function bootstrapSource(projectId: string, sourceId: string) {
  return request<{ jobId: string }>(`/projects/${projectId}/sources/${sourceId}/bootstrap`, {
    method: 'POST',
  })
}

// Jobs
export function getJobStatus(projectId: string, jobId: string) {
  return request<Job>(`/projects/${projectId}/jobs/${jobId}`)
}

// Entities
export function getEntities(projectId: string) {
  return request<{ entities: Entity[] }>(`/projects/${projectId}/entities`)
}

// Chronograph
export function getPoints(projectId: string) {
  return request<{ points: ChronoPoint[] }>(`/projects/${projectId}/chronograph/points`)
}

export function getChronograph(projectId: string) {
  return request<{ threads: ChronoThread[] }>(`/projects/${projectId}/chronograph`)
}

// Types
export interface Project {
  id: string
  name: string
  description: string
  status: 'bootstrap' | 'active' | 'archived'
  createdAt: string
}

export interface Source {
  id: string
  title: string
  content: string
  createdAt: string
}

export interface Job {
  id: string
  status: 'queued' | 'running' | 'complete' | 'failed'
  progress: number
  stage?: string
  error?: string
}

export interface Entity {
  id: string
  name: string
  type: 'character' | 'location' | 'faction' | 'prop'
  mentions: number
  fields: Record<string, string>
}

export interface ChronoPoint {
  position: number
  intensity: number
  label?: string
}

export interface ChronoThread {
  name: string
  color: string
  data: ChronoPoint[]
}
