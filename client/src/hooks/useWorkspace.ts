/**
 * Workspace State Hook
 * 
 * Manages the top-level navigation and selection state for the Writer Stage.
 * Persists state to sessionStorage for refresh recovery.
 */

import { useState, useEffect, useCallback } from 'react'
import type {
  WorkspaceView,
  WriterSubView,
  ScopeLevel,
  WorkspaceState,
  AskActorMode,
} from '../lib/types/new-operations'

const STORAGE_KEY = (projectId: string) => `ll-workspace-${projectId}`

interface UseWorkspaceOptions {
  projectId: string
}

const DEFAULT_STATE: Omit<WorkspaceState, 'scope'> = {
  activeView: 'writer',
  writerSubView: 'script',
  selection: null,
  activeThreadId: null,
  askActor: {
    mode: null,
    characterId: null,
    highlightedBeatIds: [],
    isPinnedToMargin: false,
  },
  isTaggerEnabled: true,
  pendingReviewQueue: [],
  stagedProse: null,
}

export function useWorkspace({ projectId }: UseWorkspaceOptions) {
  // Load persisted state
  const loadPersistedState = useCallback((): Partial<WorkspaceState> => {
    try {
      const stored = sessionStorage.getItem(STORAGE_KEY(projectId))
      if (stored) {
        return JSON.parse(stored)
      }
    } catch {
      // ignore parse errors
    }
    return {}
  }, [projectId])

  const persisted = loadPersistedState()

  // Navigation state
  const [activeView, setActiveView] = useState<WorkspaceView>(
    persisted.activeView ?? DEFAULT_STATE.activeView
  )
  const [writerSubView, setWriterSubView] = useState<WriterSubView>(
    persisted.writerSubView ?? DEFAULT_STATE.writerSubView
  )

  // Scope state (drill-down hierarchy)
  const [scope, setScope] = useState<{
    level: ScopeLevel
    cp3Id?: string
    cp2Id?: string
    cp1Id?: string
    sceneId?: string
    beatId?: string
  }>({
    level: 'cp2',
    ...persisted.scope,
  })

  // Selection state
  const [selection, setSelection] = useState<WorkspaceState['selection']>(
    persisted.selection ?? DEFAULT_STATE.selection
  )

  // Thread filter
  const [activeThreadId, setActiveThreadId] = useState<string | null>(
    persisted.activeThreadId ?? DEFAULT_STATE.activeThreadId
  )

  // Ask Actor state
  const [askActorMode, setAskActorMode] = useState<AskActorMode>(
    persisted.askActor?.mode ?? DEFAULT_STATE.askActor.mode
  )
  const [askActorCharacterId, setAskActorCharacterId] = useState<string | null>(
    persisted.askActor?.characterId ?? DEFAULT_STATE.askActor.characterId
  )
  const [highlightedBeatIds, setHighlightedBeatIds] = useState<string[]>(
    persisted.askActor?.highlightedBeatIds ?? DEFAULT_STATE.askActor.highlightedBeatIds
  )
  const [isAskActorPinned, setIsAskActorPinned] = useState(
    persisted.askActor?.isPinnedToMargin ?? DEFAULT_STATE.askActor.isPinnedToMargin
  )

  // Tagger state
  const [isTaggerEnabled, setIsTaggerEnabled] = useState(
    persisted.isTaggerEnabled ?? DEFAULT_STATE.isTaggerEnabled
  )
  const [pendingReviewQueue, setPendingReviewQueue] = useState(
    persisted.pendingReviewQueue ?? DEFAULT_STATE.pendingReviewQueue
  )

  // Staged prose state
  const [stagedProse, setStagedProse] = useState(
    persisted.stagedProse ?? DEFAULT_STATE.stagedProse
  )

  // Persist state changes
  useEffect(() => {
    const state: WorkspaceState = {
      activeView,
      writerSubView,
      scope,
      selection,
      activeThreadId,
      askActor: {
        mode: askActorMode,
        characterId: askActorCharacterId,
        highlightedBeatIds,
        isPinnedToMargin: isAskActorPinned,
      },
      isTaggerEnabled,
      pendingReviewQueue,
      stagedProse,
    }
    sessionStorage.setItem(STORAGE_KEY(projectId), JSON.stringify(state))
  }, [
    projectId,
    activeView,
    writerSubView,
    scope,
    selection,
    activeThreadId,
    askActorMode,
    askActorCharacterId,
    highlightedBeatIds,
    isAskActorPinned,
    isTaggerEnabled,
    pendingReviewQueue,
    stagedProse,
  ])

  // Scope navigation helpers
  const navigateToCP3 = useCallback(() => {
    setScope({ level: 'cp2' })
    setSelection(null)
  }, [])

  const navigateToCP2 = useCallback((cp2Id: string) => {
    setScope({ level: 'cp2', cp2Id })
    setSelection(null)
  }, [])

  const navigateToCP1 = useCallback((cp2Id: string, cp1Id: string) => {
    setScope({ level: 'cp1', cp2Id, cp1Id })
    setSelection(null)
  }, [])

  const navigateToScene = useCallback((cp2Id: string, cp1Id: string, sceneId: string) => {
    setScope({ level: 'scene', cp2Id, cp1Id, sceneId })
    setSelection({ type: 'scene', id: sceneId })
  }, [])

  const navigateToBeat = useCallback((cp2Id: string, cp1Id: string, sceneId: string, beatId: string) => {
    setScope({ level: 'beat', cp2Id, cp1Id, sceneId, beatId })
    setSelection({ type: 'beat', id: beatId })
  }, [])

  // Ask Actor helpers
  const openAskActorSidebar = useCallback((characterId: string) => {
    setAskActorCharacterId(characterId)
    setAskActorMode('sidebar')
    setIsAskActorPinned(false)
  }, [])

  const openAskActorInline = useCallback((characterId: string, beatIds: string[]) => {
    setAskActorCharacterId(characterId)
    setHighlightedBeatIds(beatIds)
    setAskActorMode('inline')
    setIsAskActorPinned(false)
  }, [])

  const closeAskActor = useCallback(() => {
    setAskActorMode(null)
    setAskActorCharacterId(null)
    setHighlightedBeatIds([])
    setIsAskActorPinned(false)
  }, [])

  const pinAskActor = useCallback(() => {
    setIsAskActorPinned(true)
  }, [])

  // Selection helpers
  const selectPoint = useCallback((pointId: string) => {
    setSelection({ type: 'point', id: pointId })
  }, [])

  const selectEntity = useCallback((entityId: string) => {
    setSelection({ type: 'entity', id: entityId })
  }, [])

  const clearSelection = useCallback(() => {
    setSelection(null)
  }, [])

  return {
    // Navigation
    activeView,
    setActiveView,
    writerSubView,
    setWriterSubView,

    // Scope
    scope,
    setScope,
    navigateToCP3,
    navigateToCP2,
    navigateToCP1,
    navigateToScene,
    navigateToBeat,

    // Selection
    selection,
    selectPoint,
    selectEntity,
    clearSelection,

    // Thread filter
    activeThreadId,
    setActiveThreadId,

    // Ask Actor
    askActorMode,
    askActorCharacterId,
    highlightedBeatIds,
    isAskActorPinned,
    openAskActorSidebar,
    openAskActorInline,
    closeAskActor,
    pinAskActor,

    // Tagger
    isTaggerEnabled,
    setIsTaggerEnabled,
    pendingReviewQueue,
    setPendingReviewQueue,

    // Staged prose
    stagedProse,
    setStagedProse,
  }
}
