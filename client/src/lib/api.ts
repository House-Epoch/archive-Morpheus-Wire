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

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem('token')
  const headers: Record<string, string> = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers as Record<string, string> || {}),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  let res = await fetch(`${BASE}${path}`, { ...options, headers })

  // If 401, try refreshing the token once
  if (res.status === 401 && token) {
    const newToken = await tryRefreshToken()
    if (newToken) {
      headers['Authorization'] = `Bearer ${newToken}`
      res = await fetch(`${BASE}${path}`, { ...options, headers })
    } else {
      // Refresh failed — clear tokens and redirect to login
      localStorage.removeItem('token')
      localStorage.removeItem('refreshToken')
      window.location.href = '/login'
      throw new Error('Session expired')
    }
  }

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
// Maps backend ThreadTrack shape to frontend ChronoThread + CP2Container sections
// Optional narrativeType param filters threads server-side (character_arc | story_narrative | main_plot)
export async function getChronograph(
  sourceId: string,
  narrativeType?: string,
): Promise<{ threads: ChronoThread[]; cp2Containers: CP2Container[] }> {
  const params = narrativeType ? `?narrativeType=${encodeURIComponent(narrativeType)}` : ''
  const data = await request<{
    threadTracks: Array<{
      threadId: string
      threadName: string
      color: string
      dataPoints: Array<{ pointId: string; position: number; intensity: number; title: string }>
      narrativeType?: string
      isMainPlot?: boolean
    }>
    cp2Containers?: Array<{
      id: string
      label: string
      ordinal: number
      startPosition: number
      endPosition: number
    }>
    pointCount: number
  }>(`/sources/${sourceId}/chronograph${params}`)
  const threads: ChronoThread[] = data.threadTracks.map((track) => ({
    threadId: track.threadId,
    name: track.threadName,
    color: track.color,
    narrativeType: track.narrativeType,
    isMainPlot: track.isMainPlot,
    data: track.dataPoints.map((dp) => ({
      pointId: dp.pointId,
      position: dp.position,
      intensity: dp.intensity,
      label: dp.title,
    })),
  }))
  const cp2Containers: CP2Container[] = (data.cp2Containers ?? []).map((c) => ({
    id: c.id,
    label: c.label,
    ordinal: c.ordinal,
    startPosition: c.startPosition,
    endPosition: c.endPosition,
  }))
  return { threads, cp2Containers }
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
}

export interface ChronoThread {
  threadId?: string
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
