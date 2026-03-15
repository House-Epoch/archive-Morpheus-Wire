const BASE = '/api'

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem('token')
  const headers: Record<string, string> = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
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
  const body = await res.json()
  // Backend wraps responses as { success: true, data: ... }
  return (body.data !== undefined ? body.data : body) as T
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
  return request<Project[]>('/projects')
}

export function getProject(projectId: string) {
  return request<Project>(`/projects/${projectId}`)
}

export interface CreateProjectResult {
  project: Project
  source?: { id: string }
  job?: Job
}

export function createProject(opts: {
  name: string
  description?: string
  projectType?: ProjectType
  pitchText?: string
  fileContent?: string
  fileName?: string
}) {
  return request<CreateProjectResult>('/projects', {
    method: 'POST',
    body: JSON.stringify(opts),
  })
}

export function getScopeLabels(projectType: ProjectType): { cp3: string; cp2: string; cp1: string } {
  const map: Record<ProjectType, { cp3: string; cp2: string; cp1: string }> = {
    series: { cp3: 'Series', cp2: 'Season', cp1: 'Episode' },
    feature: { cp3: 'Feature', cp2: 'Act', cp1: 'Sequence' },
    short_film: { cp3: 'Short Film', cp2: 'Act', cp1: 'Sequence' },
    comic_book: { cp3: 'Comic Book', cp2: 'Issue', cp1: 'Page' },
    novel: { cp3: 'Novel', cp2: 'Chapter', cp1: 'Section' },
    book: { cp3: 'Book', cp2: 'Chapter', cp1: 'Panel' },
  }
  return map[projectType] ?? map.series
}

export function deleteProject(projectId: string) {
  return request<{ deletedId: string }>(`/projects/${projectId}`, { method: 'DELETE' })
}

export function updateProjectType(projectId: string, projectType: ProjectType) {
  return request<Project>(`/projects/${projectId}`, {
    method: 'PATCH',
    body: JSON.stringify({ projectType }),
  })
}

export function updateProjectMediaStyle(projectId: string, mediaStyle: string) {
  return request<Project>(`/projects/${projectId}`, {
    method: 'PATCH',
    body: JSON.stringify({ mediaStyle }),
  })
}

// Sources — backend routes: GET/POST /projects/:id/sources
export function getSources(projectId: string) {
  return request<Source[]>(`/projects/${projectId}/sources`)
}

export function createSource(projectId: string, title: string, content: string) {
  return request<Source>(`/projects/${projectId}/sources`, {
    method: 'POST',
    body: JSON.stringify({ name: title, format: 'document', rawText: content }),
  })
}

// Bootstrap — backend route: POST /sources/:id/bootstrap
export function bootstrapSource(sourceId: string) {
  return request<Job>(`/sources/${sourceId}/bootstrap`, { method: 'POST' })
}

// Selective re-run — backend route: POST /sources/:id/rerun
export type RerunStage = 'extract' | 'enrich' | 'points' | 'world' | 'threads' | 'glyphs' | 'images' | 'all'

export function rerunStages(sourceId: string, stages: RerunStage[], force?: boolean) {
  return request<Job>(`/sources/${sourceId}/rerun`, {
    method: 'POST',
    body: JSON.stringify({ stages, force }),
  })
}

// Jobs — backend route: GET /jobs/:id
export function getJobStatus(jobId: string) {
  return request<Job>(`/jobs/${jobId}`)
}

// Entities — backend route: GET /sources/:id/entities
export function getEntities(sourceId: string) {
  return request<Entity[]>(`/sources/${sourceId}/entities`)
}

// Single entity with full fields
export function getEntity(entityId: string) {
  return request<Entity>(`/entities/${entityId}`)
}

// World Context
export function getWorldContext(sourceId: string) {
  return request<WorldContext>(`/sources/${sourceId}/world`)
}

// Points — backend route: GET /sources/:id/points
export function getPoints(sourceId: string) {
  return request<ScopePoint[]>(`/sources/${sourceId}/points`)
}

export function getPointsByScope(
  sourceId: string,
  pointClass: 'coarse' | 'grain',
  levelOrGrain?: number,
  parentId?: string,
) {
  const params = new URLSearchParams({ pointClass })
  if (levelOrGrain !== undefined) {
    if (pointClass === 'coarse') {
      params.set('coarseLevel', String(levelOrGrain))
    } else {
      params.set('grainLevel', String(levelOrGrain))
    }
  }
  if (parentId) params.set('parentId', parentId)
  return request<ScopePoint[]>(`/sources/${sourceId}/points?${params}`)
}

// Point hierarchy + detail
export interface PointDetail extends ScopePoint {
  characters: Array<{ id: string; name: string; entityType: string }>
  glyphs: Array<{ id: string; label: string; glyphType: string }>
  frameComponents: Array<{ id: string; componentType: string; content: string; ordinal: number }>
}

export function getPointHierarchy(sourceId: string) {
  return request<ScopePoint[]>(`/sources/${sourceId}/points/hierarchy`)
}

export function getPointDetail(pointId: string) {
  return request<PointDetail>(`/points/${pointId}`)
}

// Chronograph — backend route: GET /sources/:id/chronograph
// Maps backend ThreadTrack shape to frontend ChronoThread
export async function getChronograph(sourceId: string): Promise<ChronoThread[]> {
  const data = await request<{
    threadTracks: Array<{
      threadId: string
      threadName: string
      color: string
      dataPoints: Array<{ pointId: string; position: number; intensity: number; title: string }>
    }>
    pointCount: number
  }>(`/sources/${sourceId}/chronograph`)
  return data.threadTracks.map((track) => ({
    threadId: track.threadId,
    name: track.threadName,
    color: track.color,
    data: track.dataPoints.map((dp) => ({
      pointId: dp.pointId,
      position: dp.position,
      intensity: dp.intensity,
      label: dp.title,
    })),
  }))
}

// Source auto-save and versions
export function updateSource(sourceId: string, rawText: string) {
  return request<{
    source: Source
    parseResult: {
      sceneCount: number
      entities: string[]
      beats: Array<{ index: number; sceneNumber: number; heading: string; characters: string[] }>
    }
  }>(`/sources/${sourceId}`, {
    method: 'PUT',
    body: JSON.stringify({ rawText }),
  })
}

export function getSourceVersions(sourceId: string) {
  return request<SourceVersion[]>(`/sources/${sourceId}/versions`)
}

export function revertSource(sourceId: string, versionId: string) {
  return request<{ source: Source; revertedTo: number }>(
    `/sources/${sourceId}/revert/${versionId}`,
    { method: 'POST' },
  )
}

// Image Analysis
export interface ImageAnalysis {
  characters: Array<{
    description: string
    appearance: { hair?: string; clothing?: string; build?: string; expression?: string; pose?: string }
    position: string
  }>
  location: {
    setting: string
    architecture?: string
    environment?: string
    lighting?: string
    timeOfDay?: string
  }
  text: string[]
  props: string[]
  mood: { tone: string; colorPalette?: string; atmosphere?: string }
  action: string
  rawDescription: string
}

export interface ImageAnalysisResult {
  analysis: ImageAnalysis
  entities: Array<{ id: string; name: string; entityType: string }>
  fileName: string
}

export async function analyzeImage(sourceId: string, file: File): Promise<ImageAnalysisResult> {
  const token = localStorage.getItem('token')
  const formData = new FormData()
  formData.append('file', file)

  const res = await fetch(`${BASE}/sources/${sourceId}/analyze-image`, {
    method: 'POST',
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: formData,
  })

  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.error || `Image analysis failed: ${res.status}`)
  }

  const body = await res.json()
  return (body.data !== undefined ? body.data : body) as ImageAnalysisResult
}

// Entity Images
export interface EntityImage {
  id: string
  entityId: string
  imageUrl: string
  imageType: 'profile' | 'reference'
  createdAt: string
}

export async function uploadEntityImage(entityId: string, file: File, imageType: 'profile' | 'reference' = 'reference'): Promise<EntityImage> {
  const token = localStorage.getItem('token')
  const formData = new FormData()
  formData.append('file', file)
  formData.append('imageType', imageType)

  const res = await fetch(`${BASE}/entities/${entityId}/images`, {
    method: 'POST',
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: formData,
  })

  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.error || `Image upload failed: ${res.status}`)
  }

  const body = await res.json()
  return (body.data !== undefined ? body.data : body) as EntityImage
}

export function getEntityImages(entityId: string) {
  return request<EntityImage[]>(`/entities/${entityId}/images`)
}

export function deleteEntityImage(imageId: string) {
  return request<{ deletedId: string }>(`/images/${imageId}`, { method: 'DELETE' })
}

// Stub — will be wired to a backend endpoint that extracts appearance info from an uploaded image
export async function extractAppearanceFromImage(
  entityId: string,
  imageId: string,
): Promise<Record<string, string>> {
  // TODO: wire to POST /entities/:entityId/images/:imageId/extract
  return request<Record<string, string>>(`/entities/${entityId}/images/${imageId}/extract`, {
    method: 'POST',
  })
}

// News / Developer Changelog
export interface NewsPost {
  id: string
  title: string
  version: string | null
  category: string
  body: string
  tags: string | null
  pinned: boolean
  createdAt: string
  read: boolean
}

export function getNewsPosts() {
  return request<NewsPost[]>('/news')
}

export function getUnreadNewsCount() {
  return request<{ count: number }>('/news/unread-count')
}

export function markNewsRead(postId: string) {
  return request<void>(`/news/${postId}/read`, { method: 'POST' })
}

export function markAllNewsRead() {
  return request<void>('/news/mark-all-read', { method: 'POST' })
}

// Types
export type ProjectType = 'series' | 'feature' | 'short_film' | 'comic_book' | 'novel' | 'book'

export interface Project {
  id: string
  name: string
  description: string
  status: 'bootstrap' | 'active' | 'archived'
  projectType: ProjectType
  mediaStyle?: string | null
  coverImageUrl?: string | null
  createdAt: string
}

export interface ScopePoint {
  id: string
  title: string | null
  summary: string | null
  prose: string | null
  ordinal: number | null
  coarseLevel: number | null
  grainLevel: number | null
  parentId: string | null
  pointClass: 'coarse' | 'grain'
  pointType: string | null
  breadcrumb: string | null
}

export interface WorldContext {
  id: string
  sourceId: string
  era?: string | null
  culture?: string | null
  clothingNorms?: string | null
  architectureStyle?: string | null
  colorPalette?: string | null
  lightingStyle?: string | null
  mood?: string | null
  technologyLevel?: string | null
  technologyItems?: string | null
  infrastructure?: string | null
  biome?: string | null
  climate?: string | null
  floraDesc?: string | null
  naturalMood?: string | null
  timeDistribution?: Record<string, number> | null
  rawJson?: unknown
}

export interface Source {
  id: string
  name: string
  rawText?: string
  format: string
  createdAt: string
  updatedAt?: string
}

export interface SourceVersion {
  id: string
  versionNumber: number
  contentPreview: string
  createdAt: string
}

export interface Job {
  id: string
  status: 'pending' | 'running' | 'completed' | 'failed' | 'awaiting_confirmation'
  progress: number
  stage?: string
  error?: string
  result?: Record<string, unknown>
}

export interface Entity {
  id: string
  name: string
  entityType: 'character' | 'location' | 'faction' | 'prop' | 'world'
  mentionCount: number
  fields: Record<string, string>
  // Populated by GET /entities/:id — keyed record of all entity_fields rows
  fieldsRecord?: Record<string, string>
  // Profile/reference images from entity_images table
  images?: EntityImage[]
}

export interface ChronoPoint {
  position: number
  intensity: number
  label?: string
  pointId?: string
}

export interface ChronoThread {
  threadId?: string
  name: string
  color: string
  threadType?: string
  description?: string
  data: ChronoPoint[]
}

// Entity Confirmation
export interface ExtractedEntity {
  id: string
  name: string
  entityType: 'character' | 'location' | 'faction' | 'prop' | 'world'
  mentionCount: number | null
  confidence: number | null
}

export interface EntityEdit {
  id?: string
  name: string
  entityType: 'character' | 'location' | 'faction' | 'prop' | 'world'
  action: 'keep' | 'remove' | 'add' | 'merge'
  mergeIntoId?: string  // target entity when action='merge'
}

export function getJobEntities(jobId: string) {
  return request<ExtractedEntity[]>(`/jobs/${jobId}/entities`)
}

export function confirmEntities(jobId: string, confirmed: EntityEdit[]) {
  return request<{ confirmed: number; jobId: string }>(`/jobs/${jobId}/confirm-entities`, {
    method: 'POST',
    body: JSON.stringify({ confirmed }),
  })
}

// Pipeline Debug Logs
export interface PipelineLogEntry {
  timestamp: string
  jobId: string
  stage: string
  level: 'info' | 'warn' | 'error' | 'debug'
  message: string
  durationMs?: number
  data?: Record<string, unknown>
}

export function getJobLogs(jobId: string) {
  return request<PipelineLogEntry[]>(`/jobs/${jobId}/logs`)
}

export async function getDebugPipelineLogs(): Promise<PipelineLogEntry[]> {
  const res = await fetch('/api/debug/pipeline')
  if (!res.ok) return []
  const body = await res.json()
  return (body.data ?? []) as PipelineLogEntry[]
}

// Image Generation
export interface GenerateImageResult {
  imageUrl: string
  prompt: string
  glyphCount: number
}

export function generateEntityPortrait(entityId: string) {
  return request<GenerateImageResult>(`/entities/${entityId}/generate-portrait`, {
    method: 'POST',
  })
}

export function generateSceneFrame(pointId: string, sceneIndex?: number) {
  return request<GenerateImageResult>(`/points/${pointId}/generate-frame`, {
    method: 'POST',
    body: JSON.stringify({ sceneIndex: sceneIndex ?? 0 }),
  })
}

export function generateProjectCover(projectId: string) {
  return request<GenerateImageResult>(`/projects/${projectId}/generate-cover`, {
    method: 'POST',
  })
}

// Fetch scenes (grainLevel=1) and their child beats (grainLevel=2) for document view
export async function getSceneBeats(sourceId: string): Promise<{ scene: ScopePoint; beats: ScopePoint[] }[]> {
  const scenes = await getPointsByScope(sourceId, 'grain', 1)
  const sorted = scenes.sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
  const results = await Promise.all(
    sorted.map(async (scene) => {
      const beats = await getPointsByScope(sourceId, 'grain', undefined, scene.id)
      return {
        scene,
        beats: beats
          .filter((b) => b.grainLevel === 2)
          .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0)),
      }
    }),
  )
  return results
}
