/**
 * New API Operations for Lucid Lines Master Spec
 * 
 * These endpoints support the redesigned operations:
 * - Thread management
 * - Scene operations (move, split)
 * - Beat operations
 * - Ask Actor
 * - Board operations
 * - Auto-tagger feedback
 */

import type {
  Beat,
  BeatType,
  ControlledVerb,
  Thread,
  NarrativeType,
  Scene,
  SceneTag,
  LocationConflict,
  InlineOpinionRequest,
  InlineOpinionResponse,
  BoardFrame,
  BoardDialogue,
  ContinuityReport,
  CharacterState,
  ArcEvent,
  StagedProse,
  TaggedProseIR,
  CreateThreadRequest,
  MoveSceneRequest,
  SplitSceneRequest,
  UpdateBeatRequest,
  AskActorMessage,
} from './types/new-operations'

const BASE = '/api'

// ═══════════════════════════════════════════════════════════════════════════════
// Core Request Helper (mirrors existing api.ts pattern)
// ═══════════════════════════════════════════════════════════════════════════════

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
    // refresh failed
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

  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, { ...options, headers })
  } catch {
    throw new Error('Network error — could not reach the server.')
  }

  if (res.status === 401 && token) {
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

  if (!res.ok) {
    const body = await res.json().catch(() => ({} as { error?: string }))
    if (res.status === 502 || res.status === 503 || res.status === 504) {
      throw new Error('Service temporarily unavailable. Please try again in a moment.')
    }
    throw new Error(body.error || `Request failed: ${res.status}`)
  }
  const body = await res.json()
  return (body.data !== undefined ? body.data : body) as T
}

// ═══════════════════════════════════════════════════════════════════════════════
// THREAD OPERATIONS (Section 12)
// ═══════════════════════════════════════════════════════════════════════════════

export function getThreads(sourceId: string) {
  return request<Thread[]>(`/sources/${sourceId}/threads`)
}

export function createThread(sourceId: string, data: CreateThreadRequest) {
  return request<Thread>(`/sources/${sourceId}/threads`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateThread(threadId: string, data: Partial<CreateThreadRequest>) {
  return request<Thread>(`/threads/${threadId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function deleteThread(threadId: string) {
  return request<{ deleted: string }>(`/threads/${threadId}`, {
    method: 'DELETE',
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// SCENE TAG OPERATIONS (Thread linking)
// ═══════════════════════════════════════════════════════════════════════════════

export function getSceneTags(sceneId: string) {
  return request<SceneTag[]>(`/scenes/${sceneId}/tags`)
}

export function tagScene(sceneId: string, threadId: string) {
  return request<SceneTag>(`/scenes/${sceneId}/tags`, {
    method: 'POST',
    body: JSON.stringify({ threadId }),
  })
}

export function untagScene(sceneId: string, threadId: string) {
  return request<{ deleted: string }>(`/scenes/${sceneId}/tags/${threadId}`, {
    method: 'DELETE',
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// SCENE OPERATIONS (Section 13)
// ═══════════════════════════════════════════════════════════════════════════════

export function getScenes(cp1Id: string) {
  return request<Scene[]>(`/cp1/${cp1Id}/scenes`)
}

export function getScene(sceneId: string) {
  return request<Scene>(`/scenes/${sceneId}`)
}

export function createScene(cp1Id: string, data: {
  title?: string
  summary?: string
  timeOfDay?: string
  locationId?: string
  ordinal?: number
}) {
  return request<Scene>(`/cp1/${cp1Id}/scenes`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateScene(sceneId: string, data: Partial<{
  title: string
  summary: string
  timeOfDay: string
  locationId: string
  ordinal: number
}>) {
  return request<Scene>(`/scenes/${sceneId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function moveScene(data: MoveSceneRequest) {
  return request<Scene>(`/scenes/${data.sceneId}/move`, {
    method: 'POST',
    body: JSON.stringify({
      targetCp1Id: data.targetCp1Id,
      targetOrdinal: data.targetOrdinal,
    }),
  })
}

export function splitScene(data: SplitSceneRequest) {
  return request<{ original: Scene; new: Scene }>(`/scenes/${data.sceneId}/split`, {
    method: 'POST',
    body: JSON.stringify({
      splitAfterBeatId: data.splitAfterBeatId,
      newSceneTitle: data.newSceneTitle,
    }),
  })
}

export function deleteScene(sceneId: string) {
  return request<{ deleted: string }>(`/scenes/${sceneId}`, {
    method: 'DELETE',
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// LOCATION CONFLICT DETECTION (Section 8)
// ═══════════════════════════════════════════════════════════════════════════════

export function checkLocationConflicts(sceneId: string) {
  return request<LocationConflict[]>(`/scenes/${sceneId}/location-conflicts`)
}

export function validateSceneMove(data: MoveSceneRequest) {
  return request<{
    valid: boolean
    conflicts: LocationConflict[]
    warnings: string[]
  }>(`/scenes/${data.sceneId}/validate-move`, {
    method: 'POST',
    body: JSON.stringify({
      targetCp1Id: data.targetCp1Id,
      targetOrdinal: data.targetOrdinal,
    }),
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// BEAT OPERATIONS (GP2)
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Get beats for a scene (point).
 * Route: GET /points/:id/beats
 * Note: sceneId is actually a pointId (scenes are stored as points in DB)
 */
export function getBeats(sceneId: string) {
  return request<Beat[]>(`/points/${sceneId}/beats`)
}

/**
 * @deprecated No GET /beats/:id route exists.
 * Beats are fetched via getBeats(sceneId) using /points/:id/beats.
 */
export function getBeat(beatId: string): Promise<Beat> {
  console.warn('getBeat is deprecated - no GET /beats/:id route exists')
  return request<Beat>(`/beats/${beatId}`)
}

export function createBeat(sceneId: string, data: {
  type: BeatType
  itemEntityId: string
  verb: ControlledVerb
  objectEntityId?: string
  attempted?: boolean
  rawProse: string
}) {
  return request<Beat>(`/scenes/${sceneId}/beats`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateBeat(beatId: string, data: UpdateBeatRequest['updates']) {
  return request<Beat>(`/beats/${beatId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function deleteBeat(beatId: string) {
  return request<{ deleted: string }>(`/beats/${beatId}`, {
    method: 'DELETE',
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// AUTO-TAGGER FEEDBACK (Section 4)
// ═══════════════════════════════════════════════════════════════════════════════

export function submitTaggerFeedback(beatId: string, feedback: {
  type: 'correct' | 'incorrect_type' | 'incorrect_entity' | 'incorrect_verb' | 'false_positive'
  correctType?: BeatType
  correctEntityId?: string
  correctVerb?: ControlledVerb
  notes?: string
}) {
  return request<{ recorded: boolean }>(`/beats/${beatId}/tagger-feedback`, {
    method: 'POST',
    body: JSON.stringify(feedback),
  })
}

export function confirmBeat(beatId: string) {
  return request<Beat>(`/beats/${beatId}/confirm`, {
    method: 'POST',
  })
}

export function getPendingReviewBeats(sourceId: string) {
  return request<TaggedProseIR[]>(`/sources/${sourceId}/pending-review`)
}

// ═══════════════════════════════════════════════════════════════════════════════
// ASK ACTOR - MORPHEUS SYSTEM (Section 21)
// ═══════════════════════════════════════════════════════════════════════════════

export function sendAskActorMessage(
  characterId: string,
  messages: AskActorMessage[],
  context: {
    currentSceneId?: string
    currentEpisodeId?: string
    currentSequence?: number
  }
) {
  return request<{
    message: AskActorMessage
    context: {
      graphNodes: Array<{
        type: 'current' | 'prior' | 'next'
        id: string
        title: string | null
        summary: string | null
      }>
    }
  }>(`/ask-actor/${characterId}/chat`, {
    method: 'POST',
    body: JSON.stringify({ messages, context }),
  })
}

export function getInlineOpinion(req: InlineOpinionRequest) {
  return request<InlineOpinionResponse>(`/ask-actor/${req.characterId}/opinion`, {
    method: 'POST',
    body: JSON.stringify({
      beatIds: req.beatIds,
      highlightedProse: req.highlightedProse,
      previousBeats: req.previousBeats,
    }),
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// PROSE GENERATION (Section 11)
// ═══════════════════════════════════════════════════════════════════════════════

export function generateProse(beatId: string, options?: {
  styleAnchorCount?: number  // 3-5 beats for tone matching
}) {
  return request<StagedProse>(`/beats/${beatId}/generate-prose`, {
    method: 'POST',
    body: JSON.stringify(options),
  })
}

export function acceptStagedProse(stagedProseId: string) {
  return request<{ beatId: string; prose: string }>(`/staged-prose/${stagedProseId}/accept`, {
    method: 'POST',
  })
}

export function rejectStagedProse(stagedProseId: string) {
  return request<{ rejected: string }>(`/staged-prose/${stagedProseId}/reject`, {
    method: 'POST',
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// BOARD OPERATIONS - FRAMES (Section 22)
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * @deprecated Use getBoardFrames(projectId, sourceId) instead
 * Board frames are scoped by projectId and sourceId, not cp1Id directly.
 */
export function getBoardFrames(cp1Id: string): Promise<unknown[]> {
  // cp1Id is a pointId. We need projectId+sourceId to call the actual route.
  // This function is deprecated - callers should use getBoardFrames(projectId, sourceId)
  console.warn('getBoardFrames(cp1Id) is deprecated. Use getBoardFrames(projectId, sourceId)')
  return request<unknown[]>(`/cp1/${cp1Id}/board/frames`)
}

/**
 * Get board frames for a project/source.
 * Route: GET /projects/:projectId/boards/frames?sourceId=xxx
 */
export function getProjectBoardFrames(projectId: string, sourceId: string) {
  return request<Array<{
    id: string
    title: string | null
    ordinal: number
    pointType: string | null
    grainLevel: number | null
    boardImageUrl: string | null
    draftImageUrl: string | null
  }>>(`/projects/${projectId}/boards/frames?sourceId=${sourceId}`)
}

/**
 * Generate a frame for a scene point.
 * Route: POST /points/:id/generate-frame
 * @param pointId - The scene/point id (beat.sceneId in client types)
 * @param data - Generation options
 */
export function generateFrame(pointId: string, data: {
  prompt?: string
  sceneIndex?: number
  useContinuity?: boolean
}) {
  return request<{
    imageUrl: string
    prompt: string
    glyphCount: number
  }>(`/points/${pointId}/generate-frame`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

/**
 * Regenerate a frame via board worker queue.
 * Route: POST /projects/:projectId/boards/points/:pointId/regenerate
 */
export function regenerateBoardFrame(projectId: string, pointId: string, data?: {
  model?: 'flux_2_pro' | 'nano_banana_2'
}) {
  return request<{ success: boolean }>(`/projects/${projectId}/boards/points/${pointId}/regenerate`, {
    method: 'POST',
    body: JSON.stringify(data || {}),
  })
}

/**
 * @deprecated No equivalent route exists for direct frame inpaint.
 * Use regenerateBoardFrame(projectId, pointId) instead.
 */
export function inpaintFrame(frameId: string, data: {
  maskDescription: string
  modification: string
}): Promise<unknown> {
  console.warn('inpaintFrame is deprecated - no equivalent route exists')
  return request<unknown>(`/frames/${frameId}/inpaint`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

/**
 * @deprecated No equivalent route exists for frame iteration selection.
 */
export function selectFrameIteration(frameId: string, iterationId: string): Promise<unknown> {
  console.warn('selectFrameIteration is deprecated - no equivalent route exists')
  return request<unknown>(`/frames/${frameId}/select-iteration`, {
    method: 'POST',
    body: JSON.stringify({ iterationId }),
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// BOARD OPERATIONS - DIALOGUE/ AUDIO
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * @deprecated Route /cp1/:cp1Id/board/dialogue does not exist.
 * Dialogue data is fetched via the board frames endpoint or frame components.
 */
export function getBoardDialogue(cp1Id: string): Promise<BoardDialogue[]> {
  console.warn('getBoardDialogue is deprecated - route does not exist')
  return request<BoardDialogue[]>(`/cp1/${cp1Id}/board/dialogue`)
}

export function updateDialogueSpeaker(dialogueId: string, speakerId: string) {
  return request<BoardDialogue>(`/dialogue/${dialogueId}/speaker`, {
    method: 'PUT',
    body: JSON.stringify({ speakerId }),
  })
}

export function generateDialogueAudio(dialogueId: string) {
  return request<BoardDialogue>(`/dialogue/${dialogueId}/generate-audio`, {
    method: 'POST',
  })
}

export function updateDialogueVisibility(dialogueId: string, visibility: {
  onScreen?: boolean
  voiceOver?: boolean
}) {
  return request<BoardDialogue>(`/dialogue/${dialogueId}/visibility`, {
    method: 'PUT',
    body: JSON.stringify(visibility),
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// CONTINUITY SYSTEM (Section 22)
// ═══════════════════════════════════════════════════════════════════════════════

export function checkContinuity(sceneId: string) {
  return request<ContinuityReport>(`/scenes/${sceneId}/continuity`, {
    method: 'POST',
  })
}

export function getContinuityReport(sceneId: string) {
  return request<ContinuityReport>(`/scenes/${sceneId}/continuity`)
}

// ═══════════════════════════════════════════════════════════════════════════════
// CHARACTER PROFILE - PAGE 3 STATE MANAGEMENT
// ═══════════════════════════════════════════════════════════════════════════════

export function getCharacterStates(characterId: string) {
  return request<CharacterState[]>(`/characters/${characterId}/states`)
}

export function createCharacterState(characterId: string, data: {
  type: 'outfit' | 'mood' | 'injury' | 'transformation' | 'custom'
  description: string
  triggerBeatId: string
  resolutionBeatId?: string
}) {
  return request<CharacterState>(`/characters/${characterId}/states`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateCharacterState(
  characterId: string,
  stateId: string,
  data: Partial<{
    description: string
    triggerBeatId: string
    resolutionBeatId: string | null
  }>
) {
  return request<CharacterState>(`/characters/${characterId}/states/${stateId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export function deleteCharacterState(characterId: string, stateId: string) {
  return request<{ deleted: string }>(`/characters/${characterId}/states/${stateId}`, {
    method: 'DELETE',
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// CHARACTER PROFILE - PAGE 2 ARC
// ═══════════════════════════════════════════════════════════════════════════════

export function getCharacterArc(characterId: string) {
  return request<ArcEvent[]>(`/characters/${characterId}/arc`)
}

export function addArcEvent(characterId: string, data: {
  beatId: string
  description: string
  type: 'development' | 'relationship' | 'conflict' | 'resolution'
}) {
  return request<ArcEvent>(`/characters/${characterId}/arc`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

// ═══════════════════════════════════════════════════════════════════════════════
// CHRONOGRAPH - Thread sidebar cards
// ═══════════════════════════════════════════════════════════════════════════════

export function getThreadCards(threadId: string, cp2Id?: string) {
  const params = cp2Id ? `?cp2Id=${cp2Id}` : ''
  return request<{
    cards: Array<{
      id: string
      position: number
      title: string
      summary?: string
      sceneId?: string
      isComplete: boolean
    }>
  }>(`/threads/${threadId}/cards${params}`)
}

export function createThreadCard(threadId: string, data: {
  position: number
  title: string
  summary?: string
}) {
  return request<{ card: { id: string } }>(`/threads/${threadId}/cards`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function convertCardToScene(cardId: string, data: {
  cp1Id: string
  title?: string
}) {
  return request<Scene>(`/thread-cards/${cardId}/convert-to-scene`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}
