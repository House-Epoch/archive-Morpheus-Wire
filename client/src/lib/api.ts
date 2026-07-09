export { getScopeLabels } from './scope-labels'

const BASE = '/api'

/** Try to refresh the Supabase access token using the stored refresh token. */
async function tryRefreshToken(): Promise<string | null> {
  const refreshToken = localStorage.getItem('refreshToken')
  if (!refreshToken) return null

  try {
    const res = await fetch(`${BASE}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refreshToken }),
    })
    if (!res.ok) return null
    const body = await res.json()
    const data = body.data ?? body
    if (data.token) {
      localStorage.setItem('token', data.token)
      if (data.refreshToken) localStorage.setItem('refreshToken', data.refreshToken)
      return data.token as string
    }
  } catch {
    // refresh failed — force re-login
  }
  return null
}

function isAuthPath(path: string): boolean {
  return (
    path.startsWith('/auth/login') ||
    path.startsWith('/auth/register') ||
    path.startsWith('/auth/refresh')
  )
}

async function readErrorMessage(res: Response, fallback: string): Promise<string> {
  const body = await res.json().catch(() => ({} as { error?: string; message?: string }))
  if (typeof body.error === 'string' && body.error.trim()) return body.error
  if (typeof body.message === 'string' && body.message.trim()) return body.message
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    return 'Service temporarily unavailable. Please try again in a moment.'
  }
  if (res.status === 0 || res.type === 'error') {
    return 'Network error — could not reach the server.'
  }
  return fallback
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem('token')
  const headers: Record<string, string> = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers as Record<string, string> || {}),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, { ...options, headers })
  } catch {
    throw new Error('Network error — could not reach the server. Check your connection and try again.')
  }

  // If 401 on a protected route, try refreshing the token once
  if (res.status === 401 && token && !isAuthPath(path)) {
    const newToken = await tryRefreshToken()
    if (newToken) {
      headers['Authorization'] = `Bearer ${newToken}`
      try {
        res = await fetch(`${BASE}${path}`, { ...options, headers })
      } catch {
        throw new Error('Network error — could not reach the server.')
      }
    } else {
      localStorage.removeItem('token')
      localStorage.removeItem('refreshToken')
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
      throw new Error('Session expired — please sign in again.')
    }
  }

  // Auth endpoints (login/register): surface API error, do NOT rewrite as "Session expired"
  if (res.status === 401 && isAuthPath(path)) {
    throw new Error(await readErrorMessage(res, 'Invalid credentials'))
  }

  if (res.status === 401) {
    localStorage.removeItem('token')
    localStorage.removeItem('refreshToken')
    if (window.location.pathname !== '/login') {
      window.location.href = '/login'
    }
    throw new Error(await readErrorMessage(res, 'Session expired — please sign in again.'))
  }

  if (!res.ok) {
    throw new Error(await readErrorMessage(res, `Request failed: ${res.status}`))
  }
  const body = await res.json()
  // Backend wraps responses as { success: true, data: ... }
  return (body.data !== undefined ? body.data : body) as T
}

// Auth
export function register(name: string, email: string, password: string) {
  return request<{ token: string; refreshToken: string; user: { id: string; name: string; email: string } }>(
    '/auth/register',
    { method: 'POST', body: JSON.stringify({ name, email, password }) },
  )
}

export function login(email: string, password: string) {
  return request<{ token: string; refreshToken: string; user: { id: string; name: string; email: string } }>(
    '/auth/login',
    { method: 'POST', body: JSON.stringify({ email, password }) },
  )
}

export function logout() {
  localStorage.removeItem('token')
  localStorage.removeItem('refreshToken')
  window.location.href = '/login'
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

export interface RegeneratePortraitsResult {
  mediaStyle: string
  total: number
  regenerated: number
  failed: number
  errors?: string[]
}

export function regenerateProjectPortraits(projectId: string) {
  return request<RegeneratePortraitsResult>(`/projects/${projectId}/regenerate-portraits`, {
    method: 'POST',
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
export type RerunStage = 'extract' | 'enrich' | 'points' | 'world' | 'threads' | 'glyphs' | 'images' | 'summarize' | 'all'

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
  return request<WorldContext | null>(`/sources/${sourceId}/world`)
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

// Point context — entities and threads present at this point (◈WH-1)
export function getPointContext(pointId: string) {
  return request<{ entities: Entity[]; threads: ChronoThread[] }>(`/points/${pointId}/context`)
}

// Point references — entity images for build mode reference panel
export interface PointReference {
  entityId: string
  name: string
  tag: string | null
  entityType: string | null
  imageUrl: string | null
  source: 'key_reference' | 'entity_image' | 'none'
}

export function getPointReferences(pointId: string) {
  return request<PointReference[]>(`/points/${pointId}/references`)
}

// Entity context — entity detail and its threads (◈WH-1)
export function getEntityContext(entityId: string) {
  return request<{ entity: Entity; threads: ChronoThread[] }>(`/entities/${entityId}/context`)
}

// Chronograph — backend route: GET /sources/:id/chronograph
// Maps backend ThreadTrack shape to frontend ChronoThread + scoped columns
export async function getChronograph(
  sourceId: string,
  options?: {
    narrativeType?: string
    scopeLevel?: 'cp2' | 'cp1'
    parentPointId?: string
  },
): Promise<{ threads: ChronoThread[]; columns: ChronographColumn[]; cp2Containers: CP2Container[] }> {
  const params = new URLSearchParams()
  if (options?.narrativeType) params.set('narrativeType', options.narrativeType)
  if (options?.scopeLevel) params.set('scopeLevel', options.scopeLevel)
  if (options?.parentPointId) params.set('parentPointId', options.parentPointId)
  const query = params.toString()
  const data = await request<{
    threadTracks: Array<{
      threadId: string
      threadName: string
      color: string
      threadType?: string
      description?: string
      dataPoints: Array<{
        pointId: string
        position: number
        intensity: number
        title: string
        summary?: string
        entityNames?: string[]
        pointClass?: 'coarse' | 'grain'
        coarseLevel?: number | null
        grainLevel?: number | null
      }>
      narrativeType?: string
      isMainPlot?: boolean
    }>
    columns?: Array<{
      id: string
      label: string
      ordinal: number
      scopeLevel: 'cp2' | 'cp1' | 'gp1'
      parentPointId?: string | null
      startPosition?: number
      endPosition?: number
    }>
    cp2Containers?: Array<{
      id: string
      label: string
      ordinal: number
      startPosition?: number
      endPosition?: number
      mediumLabel?: string
    }>
    pointCount: number
  }>(`/sources/${sourceId}/chronograph${query ? `?${query}` : ''}`)
  const threads: ChronoThread[] = (data.threadTracks ?? []).map((track) => ({
    threadId: track.threadId,
    name: track.threadName,
    color: track.color,
    threadType: track.threadType,
    description: track.description,
    narrativeType: track.narrativeType,
    isMainPlot: track.isMainPlot,
    data: (track.dataPoints ?? []).map((dp) => ({
      pointId: dp.pointId,
      position: dp.position,
      intensity: dp.intensity,
      label: dp.title,
      summary: dp.summary,
      entityNames: dp.entityNames,
      pointClass: dp.pointClass,
      coarseLevel: dp.coarseLevel ?? undefined,
      grainLevel: dp.grainLevel ?? undefined,
    })),
  }))
  const columns: ChronographColumn[] = (data.columns ?? data.cp2Containers ?? []).map((column) => ({
    id: column.id,
    label: column.label,
    ordinal: column.ordinal,
    scopeLevel: 'scopeLevel' in column && column.scopeLevel ? column.scopeLevel : 'cp2',
    parentPointId: 'parentPointId' in column ? (column.parentPointId ?? null) : null,
    startPosition: 'startPosition' in column ? column.startPosition : undefined,
    endPosition: 'endPosition' in column ? column.endPosition : undefined,
  }))
  // TensionGraph episodes use cp2Containers; derive from explicit list or CP2 columns
  const cp2Containers: CP2Container[] = (data.cp2Containers && data.cp2Containers.length > 0
    ? data.cp2Containers
    : columns
        .filter((c) => c.scopeLevel === 'cp2')
        .map((c) => ({
          id: c.id,
          label: c.label,
          ordinal: c.ordinal,
          startPosition: c.startPosition ?? c.ordinal,
          endPosition: c.endPosition ?? c.ordinal,
        }))
  ).map((c) => ({
    id: c.id,
    label: c.label,
    ordinal: c.ordinal,
    startPosition: c.startPosition ?? 0,
    endPosition: c.endPosition ?? c.startPosition ?? 0,
  }))
  return { threads, columns, cp2Containers }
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
  projectedProse?: string | null
  ordinal: number | null
  coarseLevel: number | null
  grainLevel: number | null
  parentId: string | null
  pointClass: 'coarse' | 'grain'
  pointType: string | null
  breadcrumb: string | null
  locationId?: string | null
  locationText?: string | null
  timeOfDay?: string | null
  explicitTime?: string | null
  entityPresence?: Array<{ entityId: string; name: string; entityType: string; role: string | null }>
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
  currentText?: string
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
  tag?: string
  profileImageUrl?: string
}

export interface ChronoPoint {
  position: number
  intensity: number
  label?: string
  pointId?: string
  entityNames?: string[]
  summary?: string
  pointClass?: 'coarse' | 'grain'
  coarseLevel?: number | null
  grainLevel?: number | null
}

export interface ChronoThread {
  threadId: string
  name: string
  color: string
  threadType?: string
  description?: string
  narrativeType?: string
  isMainPlot?: boolean
  data: ChronoPoint[]
}

export interface CP2Container {
  id: string
  label: string        // medium-polymorphic: "Season 1", "Act II", "Issue 3"
  ordinal: number
  startPosition: number
  endPosition: number
}

export interface ChronographColumn {
  id: string
  label: string
  ordinal: number
  scopeLevel: 'cp2' | 'cp1' | 'gp1'
  parentPointId?: string | null
  startPosition?: number
  endPosition?: number
}

// Entity Confirmation
export interface ExtractedEntity {
  id: string
  name: string
  entityType: 'character' | 'location' | 'faction' | 'prop' | 'world' | 'world_detail'
  mentionCount: number | null
  confidence: number | null
  images?: EntityImage[]
}

export interface EntityEdit {
  id?: string
  name: string
  entityType: 'character' | 'location' | 'faction' | 'prop' | 'world' | 'world_detail'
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

// Entity Enrichment
export interface EnrichEntityResult {
  entityId: string
  fieldCount: number
  fields: Record<string, string>
}

export function enrichEntity(entityId: string) {
  return request<EnrichEntityResult>(`/entities/${entityId}/enrich`, {
    method: 'POST',
  })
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

// Beat Shots — user-triggered image generation per GP2 beat (◈SBD-BS)
export interface BeatShot {
  id: string
  pointId: string
  sourceId: string
  imageUrl: string | null
  prompt: string
  modelId: string
  status: 'pending' | 'generating' | 'complete' | 'error'
  replicateId?: string | null
  createdAt?: string
}

export function getBeatShots(pointId: string): Promise<BeatShot[]> {
  return request<BeatShot[]>(`/beat-shots/${pointId}`)
}

export function analyzeBeatShot(beatShotId: string) {
  return request<{ passed: boolean; score: number; flags: string[]; notes: string; checkedAt: string }>(
    `/beat-shots/${beatShotId}/analyze`,
    { method: 'POST' },
  )
}

export function generateBeatShot(sourceId: string, beatId: string, prompt: string): Promise<BeatShot> {
  return request<BeatShot>(`/sources/${sourceId}/beats/${beatId}/generate-shot`, {
    method: 'POST',
    body: JSON.stringify({ prompt }),
  })
}

// Fetch scenes (grainLevel=1) and their child beats (grainLevel=2) for document view
export async function getSceneBeats(sourceId: string): Promise<{ scene: ScopePoint; beats: ScopePoint[] }[]> {
  return request<{ scene: ScopePoint; beats: ScopePoint[] }[]>(`/sources/${sourceId}/points/scene-beats`)
}

// Table Read — all frame components across source with speaker attribution (◈OUI-13)
export interface TableReadLine {
  id: string
  componentType: 'dialogue' | 'action' | 'signals'
  content: string
  speaker: string | null
  speakerEntityId: string | null
  speakerEntity: { id: string; name: string } | null
  ordinal: number
  framePointId: string
  framePointOrdinal: number | null
  beatTitle: string | null
  sceneId: string | null
  sceneTitle: string | null
  sceneOrdinal: number | null
  beats: Array<{ id: string; title: string | null; ordinal: number | null }>
}

export function getTableRead(sourceId: string): Promise<TableReadLine[]> {
  return request<TableReadLine[]>(`/sources/${sourceId}/table-read`)
}

// Update a single point's title/summary/prose (◈OUI-34 block editor)
export function updatePoint(pointId: string, patch: { title?: string; summary?: string; prose?: string }) {
  return request<ScopePoint>(`/points/${pointId}`, {
    method: 'PUT',
    body: JSON.stringify(patch),
  })
}

// Create a new point under a parent (◈OUI-34 block editor)
export function createPoint(sourceId: string, opts: {
  pointClass: 'coarse' | 'grain'
  coarseLevel?: number
  grainLevel?: number
  pointType: string
  parentId?: string
  title?: string
  summary?: string
  ordinal?: number
}) {
  return request<ScopePoint>(`/sources/${sourceId}/points`, {
    method: 'POST',
    body: JSON.stringify(opts),
  })
}

// Delete a point (◈OUI-34 block editor)
export function deletePoint(pointId: string) {
  return request<{ deleted: string }>(`/points/${pointId}`, { method: 'DELETE' })
}

// Script View — GP2/GP3 grain points ordered by ordinal for flat prose editor
export interface ScriptBeat {
  id: string
  parentId: string | null
  pointClass: 'coarse' | 'grain'
  pointType: string | null
  grainLevel: number | null
  title: string | null
  summary: string | null
  prose: string | null
  ordinal: number | null
  breadcrumb: string | null
  entityPresence?: Array<{ entityId: string; name: string; entityType: string }>
}

export function getScriptView(sourceId: string) {
  return request<ScriptBeat[]>(`/sources/${sourceId}/script-view`)
}

// Summarize scope — parallel Grok summarization for visible points
export function summarizeScope(sourceId: string, pointIds: string[]) {
  return request<{ summarized: number; summaries: Array<{ id: string; summary: string }> }>(
    `/sources/${sourceId}/summarize-scope`,
    { method: 'POST', body: JSON.stringify({ pointIds }) },
  )
}

// Generate frames — draft (PImage fast NL) or build (nano banana + entity refs)
export function generateFrames(sourceId: string, pointIds: string[], mode: 'draft' | 'build' = 'draft') {
  return request<{
    generated: number
    total: number
    results: Array<{ pointId: string; beatShotId?: string; imageUrl: string; prompt: string; status: string }>
    errors?: string[]
  }>(
    `/sources/${sourceId}/generate-frames`,
    { method: 'POST', body: JSON.stringify({ pointIds, mode }) },
  )
}

// ═══════════════════════════════════════════════════════════════════════════════
// Dialogue Audio — ElevenLabs Voice Synthesis (◈SBD-2)
// ═══════════════════════════════════════════════════════════════════════════════

export interface DialogueAudio {
  id: string
  frameComponentId: string
  entityId: string
  audioUrl: string | null
  status: 'pending' | 'generating' | 'complete' | 'error'
  elevenLabsRequestId?: string | null
  createdAt: string
  componentContent?: string
  speaker?: string | null
  ordinal?: number
}

export interface EntityVoiceStatus {
  entityId: string
  name: string
  voiceDescription: string | null
  voiceId: string | null
  hasVoice: boolean
}

export function getDialogueAudio(pointId: string): Promise<DialogueAudio[]> {
  return request<DialogueAudio[]>(`/dialogue/${pointId}`)
}

export function generateDialogueAudio(
  frameComponentId: string,
  entityId: string,
  text: string,
): Promise<{ audioUrl: string }> {
  return request<{ audioUrl: string }>('/dialogue/generate', {
    method: 'POST',
    body: JSON.stringify({ frameComponentId, entityId, text }),
  })
}

export function generateBeatDialogue(pointId: string): Promise<{ results: Record<string, string> }> {
  return request<{ results: Record<string, string> }>('/dialogue/generate-beat', {
    method: 'POST',
    body: JSON.stringify({ pointId }),
  })
}

export function deleteDialogueAudio(id: string): Promise<{ deleted: string }> {
  return request<{ deleted: string }>(`/dialogue/${id}`, { method: 'DELETE' })
}

// Entity Voice Management
export function getEntityVoiceStatus(entityId: string): Promise<EntityVoiceStatus> {
  return request<EntityVoiceStatus>(`/entities/${entityId}/voice`)
}

export function generateEntityVoice(entityId: string): Promise<{ voiceId: string }> {
  return request<{ voiceId: string }>(`/entities/${entityId}/generate-voice`, {
    method: 'POST',
  })
}

export function updateEntity(
  entityId: string,
  data: { entityType?: string; name?: string; isNoise?: boolean },
) {
  return request<Entity>(`/entities/${entityId}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  })
}

export function updateEntityFields(
  entityId: string,
  fields: Record<string, string | null>,
) {
  return request<Record<string, string>>(`/entities/${entityId}/fields`, {
    method: 'PATCH',
    body: JSON.stringify(fields),
  })
}

export function updateEntityVoiceDescription(
  entityId: string,
  voiceDescription: string,
): Promise<{ updated: string }> {
  return request<{ updated: string }>(`/entities/${entityId}/voice-description`, {
    method: 'PATCH',
    body: JSON.stringify({ voiceDescription }),
  })
}

export function getEntitySampleDialogue(
  entityId: string,
): Promise<{ id: string; content: string } | null> {
  return request<{ id: string; content: string } | null>(`/entities/${entityId}/sample-dialogue`)
}

export interface SceneBatchResult {
  groupId: string
  groupAudioUrl: string
  segments: Array<{
    frameComponentId: string
    entityId: string
    speaker: string | null
    content: string
    audioUrl: string
    offsetMs: number
    durationMs: number
  }>
  errors: Array<{ frameComponentId: string; error: string }>
}

export function generateSceneBatchAudio(
  scenePointId: string,
): Promise<SceneBatchResult> {
  return request<SceneBatchResult>('/dialogue/generate-scene-batch', {
    method: 'POST',
    body: JSON.stringify({ scenePointId }),
  })
}

// Audio segments for timeline — fetches existing dialogue_audio records by point IDs
export interface TimelineAudioSegment {
  frameComponentId: string
  entityId: string
  speaker: string | null
  content: string
  audioUrl: string
  offsetMs: number
  durationMs: number
  pointId: string
}

export function getAudioSegmentsForPoints(
  pointIds: string[],
): Promise<TimelineAudioSegment[]> {
  return request<TimelineAudioSegment[]>('/dialogue/audio-segments', {
    method: 'POST',
    body: JSON.stringify({ pointIds }),
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// Context-Aware Chat — Grok LLM with Graph Context
// ═══════════════════════════════════════════════════════════════════════════════

export interface ChatMessage {
  role: 'system' | 'user' | 'assistant'
  content: string
}

export interface ChatContext {
  sourceId: string
  currentPointId?: string
  projectType?: string
}

export interface ChatResponse {
  message: {
    role: 'assistant'
    content: string
  }
  context: {
    graphNodes: Array<{
      type: 'current' | 'prior' | 'next'
      id: string
      title: string | null
      summary: string | null
    }>
    entityCount: number
    narrativeCount: number
  }
  meta: {
    model: string
    usage: {
      promptTokens: number
      completionTokens: number
      totalTokens: number
    }
    duration: number
  }
}

export function sendChatMessage(
  messages: ChatMessage[],
  context: ChatContext,
  options?: { temperature?: number; maxTokens?: number },
): Promise<ChatResponse> {
  return request<ChatResponse>('/chat', {
    method: 'POST',
    body: JSON.stringify({ messages, context, options }),
  })
}

export function sendQuickPrompt(
  prompt: string,
  context: ChatContext,
): Promise<{ response: string; meta: ChatResponse['meta'] }> {
  return request<{ response: string; meta: ChatResponse['meta'] }>('/chat/quick', {
    method: 'POST',
    body: JSON.stringify({ prompt, context }),
  })
}

export function getChatContext(pointId: string, sourceId: string) {
  return request<{
    currentPoint?: {
      id: string
      title: string | null
      summary: string | null
      prose: string | null
    }
    priorPoint?: { id: string; title: string | null; summary: string | null }
    nextPoint?: { id: string; title: string | null; summary: string | null }
    entities: Array<{ id: string; name: string; entityType: string }>
    narratives: Array<{ id: string; name: string; description: string | null }>
  }>(`/chat/context/${pointId}?sourceId=${encodeURIComponent(sourceId)}`)
}

// ═══════════════════════════════════════════════════════════════════════════════
// Morpheus LLM Writer — 4 generation strategies + context preview
// ═══════════════════════════════════════════════════════════════════════════════

export interface MorpheusOutlineItem {
  summary: string
  order: number
}

export interface MorpheusGP2Result {
  prose: string
  summary: string
}

export interface MorpheusAncestor {
  id: string
  title: string | null
  summary: string | null
  prose: string | null
  pointClass: 'coarse' | 'grain'
  coarseLevel: number | null
  grainLevel: number | null
  parentId: string | null
  sourceId: string
  ordinal: number | null
}

export interface MorpheusContext {
  point: MorpheusAncestor | null
  ancestors: MorpheusAncestor[]
  worldXml: string
}

/** POST /morpheus/generate/cp2-outline — generates arc outlines from CP3 + world context */
export function morpheusGenerateCP2Outline(sourceId: string) {
  return request<{ outlines: MorpheusOutlineItem[] }>('/morpheus/generate/cp2-outline', {
    method: 'POST',
    body: JSON.stringify({ sourceId }),
  })
}

/** POST /morpheus/generate/cp1-sequential — sequential episode outlines under a CP2 point */
export function morpheusGenerateCP1Sequential(cp2PointId: string) {
  return request<{ outlines: MorpheusOutlineItem[] }>('/morpheus/generate/cp1-sequential', {
    method: 'POST',
    body: JSON.stringify({ cp2PointId }),
  })
}

/** POST /morpheus/generate/gp1-parallel — parallel scene headings under a CP1 point */
export function morpheusGenerateGP1Parallel(cp1PointId: string) {
  return request<{ outlines: MorpheusOutlineItem[] }>('/morpheus/generate/gp1-parallel', {
    method: 'POST',
    body: JSON.stringify({ cp1PointId }),
  })
}

/** POST /morpheus/generate/gp2-edit — write/edit a GP2 beat with full breadcrumb context */
export function morpheusGenerateGP2Edit(gp2PointId: string, instruction: string) {
  return request<MorpheusGP2Result>('/morpheus/generate/gp2-edit', {
    method: 'POST',
    body: JSON.stringify({ gp2PointId, instruction }),
  })
}

/** GET /morpheus/context/:pointId — preview the full context chain Morpheus will use */
export function getMorpheusContext(pointId: string) {
  return request<MorpheusContext>(`/morpheus/context/${pointId}`)
}

// ═══════════════════════════════════════════
// V2 API — Sub-Entries, Threads, Beats, Scenes
// ═══════════════════════════════════════════

/** Entity sub-entry (container model) */
export interface EntitySubEntry {
  id: string
  entityId: string
  category: string
  fieldName: string
  fieldValue: string | null
  origin: string
  confidence: number | null
  ordinal: number
  createdAt: string
  updatedAt: string
}

/** GET /api/entities/:id/full — entity with grouped sub-entries */
export function getEntityFull(entityId: string) {
  return request<{ entity: Entity; subEntries: Record<string, EntitySubEntry[]> }>(`/entities/${entityId}/full`)
}

/** POST /api/entities/:id/sub-entries — add a sub-entry */
export function addEntitySubEntry(entityId: string, data: { category: string; fieldName: string; fieldValue: string }) {
  return request<EntitySubEntry>(`/entities/${entityId}/sub-entries`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

/** PUT /api/entities/sub-entries/:subId — edit a sub-entry */
export function updateEntitySubEntry(subId: string, data: { fieldValue: string }) {
  return request<EntitySubEntry>(`/entities/sub-entries/${subId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

/** DELETE /api/entities/sub-entries/:subId — delete a sub-entry */
export function deleteEntitySubEntry(subId: string) {
  return request<void>(`/entities/sub-entries/${subId}`, { method: 'DELETE' })
}

/** Thread (narrative arc) */
export interface NarrativeThread {
  id: string
  sourceId: string
  name: string
  description?: string
  color: string
  threadType?: string
  narrativeType?: string
  isMainPlot?: boolean
  createdAt: string
  updatedAt: string
}

/** GET /api/sources/:id/threads — list threads for source */
export function getThreads(sourceId: string) {
  return request<NarrativeThread[]>(`/sources/${sourceId}/threads`)
}

/** POST /api/threads — create thread */
export function createThread(data: { sourceId: string; name: string; color: string; description?: string; threadType?: string; narrativeType?: string }) {
  return request<NarrativeThread>('/threads', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

/** PUT /api/threads/:id — update thread */
export function updateThread(threadId: string, data: Partial<{ name: string; color: string; description: string }>) {
  return request<NarrativeThread>(`/threads/${threadId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

/** DELETE /api/threads/:id — delete thread */
export function deleteThread(threadId: string) {
  return request<void>(`/threads/${threadId}`, { method: 'DELETE' })
}

/** POST /api/scenes/:id/tags — add scene tag (link scene to thread) */
export function addSceneTag(sceneId: string, threadId: string) {
  return request<void>(`/scenes/${sceneId}/tags`, {
    method: 'POST',
    body: JSON.stringify({ threadId }),
  })
}

/** DELETE /api/scenes/:id/tags/:threadId — remove scene tag */
export function removeSceneTag(sceneId: string, threadId: string) {
  return request<void>(`/scenes/${sceneId}/tags/${threadId}`, { method: 'DELETE' })
}

/** Beat (GP2 atomic narrative unit) */
export interface Beat {
  id: string
  pointId: string
  ordinal: number
  beatType: 'action' | 'dialogue' | 'setting' | 'relation' | 'state'
  itemEntityId?: string
  itemText: string
  verbCanonical?: string
  verbOriginal?: string
  objectEntityId?: string
  objectText?: string
  proseSpan?: string
  confidence?: number
  confidenceTier?: 'high' | 'low' | 'unknown'
  shorthandLine?: string
  isConfirmed: boolean
  beatOrigin: string
  isAttempted: boolean
}

/** GET /api/points/:id/beats — beats in a scene */
export function getBeats(pointId: string) {
  return request<Beat[]>(`/points/${pointId}/beats`)
}

/** POST /api/beats — create beat */
export function createBeat(data: Partial<Beat> & { pointId: string; beatType: string; itemText: string }) {
  return request<Beat>('/beats', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

/** PUT /api/beats/:id — update beat */
export function updateBeat(beatId: string, data: Partial<Beat>) {
  return request<Beat>(`/beats/${beatId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

/** DELETE /api/beats/:id — delete beat */
export function deleteBeat(beatId: string) {
  return request<void>(`/beats/${beatId}`, { method: 'DELETE' })
}

/** POST /api/scenes/move — move scene between episodes */
export function moveScene(sceneId: string, targetEpisodeId: string, targetOrdinal?: number) {
  return request<void>('/scenes/move', {
    method: 'POST',
    body: JSON.stringify({ sceneId, targetEpisodeId, targetOrdinal }),
  })
}

/** POST /api/scenes/split — split scene at a beat ordinal */
export function splitScene(sceneId: string, splitAtOrdinal: number) {
  return request<{ newSceneId: string }>('/scenes/split', {
    method: 'POST',
    body: JSON.stringify({ sceneId, splitAtOrdinal }),
  })
}

// ============================================================
// TAGGER
// ============================================================

export interface TaggerIrRecord {
  beat_id?: string
  scene_id?: string
  type?: string
  raw_text?: string
  verb_hint?: string
  verb_original?: string
  prose_span?: { start?: number; end?: number }
  item?: { name?: string; confidence?: number; entity_id?: string }
  object?: { text?: string; entity_id?: string }
}

export interface TaggerAnalyzeResult {
  ir_records: TaggerIrRecord[]
  scene_boundaries: Array<{ position: number; reason: string }>
  processing_time_ms: number
  compiler?: {
    committed_count: number
    pending_count: number
    queued_count: number
    lexer_errors?: string[]
    parser_rejections?: string[]
    persistence?: {
      skipped: boolean
      reason?: string
      committed_count: number
      pending_count: number
      queued_count: number
    }
  }
}

export interface PendingTaggerRecord {
  id: string
  pointId: string
  irPayload: Record<string, unknown>
  confidence: number
  confidenceTier: 'high' | 'low' | 'unknown'
  proseHash: string
  isStale: boolean
  isReviewed: boolean
  createdAt: string
}

export function analyzeTaggerScene(
  data: {
    projectId?: string
    sceneId: string
    text: string
    offset?: number
    currentLocationId?: string | null
    dirtyRegion?: { start: number; end: number }
  },
  signal?: AbortSignal,
) {
  return request<TaggerAnalyzeResult>('/tagger/analyze', {
    method: 'POST',
    body: JSON.stringify(data),
    signal,
  })
}

export function getPendingTaggerRecords(sourceId: string) {
  return request<PendingTaggerRecord[]>(`/tagger/pending/${sourceId}`)
}

export function confirmPendingTaggerRecord(
  pendingId: string,
  action: 'confirm' | 'reject' | 'reassign',
  entityId?: string,
) {
  return request<{ action: string; entityId?: string }>('/tagger/confirm', {
    method: 'POST',
    body: JSON.stringify({ pendingId, action, entityId }),
  })
}

export function dismissPendingTaggerRecord(id: string) {
  return request<void>(`/tagger/pending/${id}`, { method: 'DELETE' })
}

// ============================================================
// TAGGER IGNORE LIST
// ============================================================

export function getTaggerIgnoreList(pointId: string) {
  return request<{ id: string; pointId: string; ignoredText: string }[]>(`/tagger/ignore/${pointId}`)
}

export function addToTaggerIgnoreList(pointId: string, ignoredText: string) {
  return request<{ id: string }>('/tagger/ignore', {
    method: 'POST',
    body: JSON.stringify({ pointId, ignoredText }),
  })
}

export function removeFromTaggerIgnoreList(id: string) {
  return request<void>(`/tagger/ignore/${id}`, { method: 'DELETE' })
}

// ============================================================
// ENTITY MERGE
// ============================================================

export interface MergeResult {
  primaryEntityId: string
  mergedEntityId: string
  mergedEntityName: string
  subEntriesTransferred: number
  aliasCreated: string
}

export function mergeEntities(
  projectId: string,
  primaryEntityId: string,
  secondaryEntityId: string,
  excludeSubEntryIds?: string[],
) {
  return request<MergeResult>(`/projects/${projectId}/entities/merge`, {
    method: 'POST',
    body: JSON.stringify({ primaryEntityId, secondaryEntityId, excludeSubEntryIds }),
  })
}

// ============================================================
// OUTLINE BLOCKS
// ============================================================

export interface OutlineBlock {
  id: string
  blockText: string
  threadId: string
  targetPointId: string
  sortOrder: number
  status: 'outline' | 'committed' | 'stale' | 'suggested'
  tensionTarget: number
  committedSceneId?: string | null
  projectionResultId?: string | null
  createdAt: string
  updatedAt: string
}

export function getOutlineBlocks(projectId: string, threadId?: string, targetPointId?: string) {
  const params = new URLSearchParams()
  if (threadId) params.set('threadId', threadId)
  if (targetPointId) params.set('targetPointId', targetPointId)
  const qs = params.toString()
  return request<OutlineBlock[]>(`/projects/${projectId}/outline-blocks${qs ? `?${qs}` : ''}`)
}

export function createOutlineBlock(projectId: string, data: {
  blockText: string
  threadId: string
  targetPointId: string
  sortOrder?: number
  tensionTarget?: number
}) {
  return request<OutlineBlock>(`/projects/${projectId}/outline-blocks`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateOutlineBlock(blockId: string, data: Partial<{
  blockText: string
  targetPointId: string
  sortOrder: number
  status: 'outline' | 'committed' | 'stale' | 'suggested'
  tensionTarget: number
}>) {
  return request<OutlineBlock>(`/outline-blocks/${blockId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function deleteOutlineBlock(blockId: string) {
  return request<void>(`/outline-blocks/${blockId}`, { method: 'DELETE' })
}

export function moveOutlineBlock(blockId: string, data: {
  targetPointId: string
  sortOrder?: number
  tensionTarget?: number
}) {
  return request<OutlineBlock>(`/outline-blocks/${blockId}/move`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function executeOutlineBlock(blockId: string, forceHeavy?: boolean) {
  return request<{ prose: string; model: string }>(`/outline-blocks/${blockId}/execute`, {
    method: 'POST',
    body: JSON.stringify({ forceHeavy }),
  })
}

// Context Chain
export interface ContextChainData {
  gp1Summary: string | null
  cp1Summary: string | null
  cp2Summary: string | null
  cp3Summary: string | null
}

export interface ContextChainStatusData {
  gp1: { fresh: boolean; staleSince: string | null }
  cp1: { fresh: boolean; staleSince: string | null }
  cp2: { fresh: boolean; staleSince: string | null }
  cp3: { fresh: boolean; staleSince: string | null }
}

export function getContextChain(pointId: string, regenIfStale = true) {
  return request<ContextChainData>(`/context-chain/${pointId}?regenIfStale=${regenIfStale}`)
}

export function invalidateContextChain(pointId: string, level?: 'gp1' | 'cp1' | 'cp2' | 'cp3') {
  return request<{ pointId: string; level: string; invalidatedAt: string }>(`/context-chain/${pointId}/invalidate`, {
    method: 'POST',
    body: JSON.stringify({ level: level || 'gp1' }),
  })
}

export function getContextChainStatus(pointId: string) {
  return request<ContextChainStatusData>(`/context-chain/${pointId}/status`)
}

// Projection (Section 26 — World Projection Loop)

export interface ProjectionRunData {
  projection: {
    sourceId: string
    newResults: number
    byType: Record<string, number>
  }
  seeding: {
    sourceId: string
    seededCount: number
    blocks: Array<{
      projectionResultId: string
      outlineBlockId: string
      threadId: string
      targetPointId: string
      blockText: string
    }>
  }
  world: {
    sourceId: string
    changedFields: string[]
    totalFields: number
    skipped: boolean
  }
  arcs: {
    sourceId: string
    processed: number
    skipped: number
    results: Array<{
      entityId: string
      entityName: string
      arcLabel: string
      phases: Array<{ episodeRange: string; description: string; dominantEmotion: string }>
      currentTrajectory: string
      tensionPeak: string | null
      episodeCount: number
    }>
  }
}

export interface ProjectionResultData {
  id: string
  sourceId: string
  analysisType: string
  payload: Record<string, unknown>
  isDismissed: boolean
  seededBlockId: string | null
  createdAt: string
}

export function runProjection(sourceId: string) {
  return request<ProjectionRunData>('/projection/run', {
    method: 'POST',
    body: JSON.stringify({ sourceId }),
  })
}

export function getProjectionResults(sourceId: string) {
  return request<ProjectionResultData[]>(`/projection/results/${sourceId}`)
}

export function dismissProjection(id: string) {
  return request<{ success: boolean }>(`/projection/dismiss/${id}`, {
    method: 'PATCH',
  })
}

export function acceptProjection(id: string) {
  return request<{ success: boolean }>(`/projection/accept/${id}`, {
    method: 'PATCH',
  })
}
