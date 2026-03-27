/**
 * Workspace Redesigned - Integration Component
 * 
 * This is the new main workspace that wires up all the redesigned components
 * with the new operations from the master spec.
 * 
 * Key integration points:
 * - Writer Stage with ScriptView, Chronograph, and PointSummary
 * - Ask Actor system (sidebar + inline)
 * - Thread management sidebar
 * - New beat/scene operations
 */

import React, { useState, useCallback, useEffect } from 'react'
import { ArrowLeft, Loader2 } from 'lucide-react'
import { useParams, useNavigate } from 'react-router-dom'

// Hooks
import { useWorkspace } from '../hooks/useWorkspace'

// Components
import WriterStage from './writer-stage'
import MorpheusSidebar from './ask-actor/MorpheusSidebar'
import InlinePopover from './ask-actor/InlinePopover'

// Types
import type {
  Thread,
  Scene,
  Beat,
  BeatType,
  ControlledVerb,
  StagedProse,
} from '../lib/types/new-operations'

// API
import {
  getThreads,
  getScenes,
  getBeats,
  moveScene,
  updateBeat,
  generateProse,
  acceptStagedProse,
  rejectStagedProse,
} from '../lib/api-new-operations'

// Mock data for development
const MOCK_THREADS: Thread[] = [
  {
    id: 'thread-1',
    name: 'Main Plot',
    color: '#22c55e',
    narrativeType: 'main_plot',
    isUserCreated: true,
    isMainPlot: true,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
  {
    id: 'thread-2',
    name: 'Romance Arc',
    color: '#ec4899',
    narrativeType: 'character_arc',
    isUserCreated: true,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
  {
    id: 'thread-3',
    name: 'Mystery',
    color: '#8b5cf6',
    narrativeType: 'subplot',
    isUserCreated: true,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
]

const MOCK_SCENES: Scene[] = [
  {
    id: 'scene-1',
    cp1Id: 'cp1-1',
    title: 'Opening Scene',
    summary: 'Marcus enters the tavern looking for Elena',
    ordinal: 1,
    timeOfDay: 'NIGHT',
    locationId: 'loc-1',
    beats: [],
    threadTags: [{ sceneId: 'scene-1', threadId: 'thread-1', addedBy: 'USER', addedAt: new Date().toISOString() }],
    isComplete: true,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
  {
    id: 'scene-2',
    cp1Id: 'cp1-1',
    title: 'The Confrontation',
    summary: 'Elena reveals her true identity',
    ordinal: 2,
    timeOfDay: 'NIGHT',
    locationId: 'loc-1',
    beats: [],
    threadTags: [
      { sceneId: 'scene-2', threadId: 'thread-1', addedBy: 'USER', addedAt: new Date().toISOString() },
      { sceneId: 'scene-2', threadId: 'thread-2', addedBy: 'USER', addedAt: new Date().toISOString() },
    ],
    isComplete: false,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
  {
    id: 'scene-3',
    cp1Id: 'cp1-2',
    title: 'Journey Begins',
    summary: 'The group sets out at dawn',
    ordinal: 1,
    timeOfDay: 'DAWN',
    locationId: 'loc-2',
    beats: [],
    threadTags: [{ sceneId: 'scene-3', threadId: 'thread-1', addedBy: 'USER', addedAt: new Date().toISOString() }],
    isComplete: false,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
]

const MOCK_BEATS: Beat[] = [
  {
    id: 'b_scene-1_001',
    sceneId: 'scene-1',
    sequence: 1,
    type: 'action',
    proseSpan: { start: 0, end: 45 },
    item: { entityId: 'chr-1', name: 'Marcus', confidence: 0.95 },
    verb: { canonical: 'ENTER', original: 'walked into' },
    rawProse: 'Marcus walked into the tavern, his cloak dripping with rain.',
    shorthandLine: '→ [chr:1]Marcus ENTER [loc:1]tavern',
    isConfirmed: true,
    confidence: 0.95,
  },
  {
    id: 'b_scene-1_002',
    sceneId: 'scene-1',
    sequence: 2,
    type: 'state',
    proseSpan: { start: 46, end: 78 },
    item: { entityId: 'chr-1', name: 'Marcus', confidence: 0.88 },
    verb: { canonical: 'FEEL', original: 'felt' },
    object: { text: 'a chill run down his spine', confidence: 0.72 },
    rawProse: 'He felt a chill run down his spine as he scanned the room.',
    shorthandLine: '∅ [chr:1]Marcus FEEL "a chill run down his spine"',
    isConfirmed: false,
    confidence: 0.72,
  },
  {
    id: 'b_scene-1_003',
    sceneId: 'scene-1',
    sequence: 3,
    type: 'dialogue',
    proseSpan: { start: 79, end: 112 },
    item: { entityId: 'chr-2', name: 'Bartender', confidence: 0.91 },
    verb: { canonical: 'SAY', original: 'called out' },
    object: { text: "You're late, Aurelius", confidence: 0.95 },
    rawProse: '"You\'re late, Aurelius," the bartender called out.',
    shorthandLine: '◈ [chr:2]Bartender SAY "You\'re late, Aurelius"',
    isConfirmed: true,
    confidence: 0.91,
  },
]

export default function WorkspaceRedesigned() {
  const { id: projectId } = useParams<{ id: string }>()
  const navigate = useNavigate()

  // Workspace state management
  const workspace = useWorkspace({ projectId: projectId || '' })

  // Data state
  const [threads, setThreads] = useState<Thread[]>(MOCK_THREADS)
  const [scenes, setScenes] = useState<Scene[]>(MOCK_SCENES)
  const [beats, setBeats] = useState<Beat[]>(MOCK_BEATS)
  const [isLoading, setIsLoading] = useState(false)

  // Load data on mount
  useEffect(() => {
    // In real implementation:
    // - Load threads for source
    // - Load scenes for current CP1 scope
    // - Load beats for current scene scope
  }, [projectId, workspace.scope])

  // ─────────────────────────────────────────────────────────────────────────────
  // Operation Handlers (wired to new API operations)
  // ─────────────────────────────────────────────────────────────────────────────

  // Thread operations
  const handleThreadSelect = useCallback((threadId: string | null) => {
    workspace.setActiveThreadId(threadId)
  }, [workspace])

  // Scene operations
  const handleSceneMove = useCallback(async (
    sceneId: string,
    targetCp1Id: string,
    targetOrdinal: number
  ) => {
    try {
      // Optimistic update
      setScenes(prev => prev.map(s => 
        s.id === sceneId 
          ? { ...s, cp1Id: targetCp1Id, ordinal: targetOrdinal }
          : s
      ))

      // API call
      // await moveScene({ sceneId, targetCp1Id, targetOrdinal })
      
      // Refresh scenes
      // const updatedScenes = await getScenes(workspace.scope.cp1Id)
      // setScenes(updatedScenes)
    } catch (error) {
      console.error('Scene move failed:', error)
      // Revert optimistic update
    }
  }, [])

  const handleSceneSelect = useCallback((sceneId: string) => {
    const scene = scenes.find(s => s.id === sceneId)
    if (scene) {
      workspace.navigateToScene(
        workspace.scope.cp2Id || '',
        scene.cp1Id,
        sceneId
      )
    }
  }, [scenes, workspace])

  // Beat operations
  const handleBeatSelect = useCallback((beatId: string) => {
    // Navigate to beat level
  }, [])

  const handleBeatUpdate = useCallback(async (
    beatId: string,
    updates: Partial<Beat>
  ) => {
    try {
      // Optimistic update
      setBeats(prev => prev.map(b =>
        b.id === beatId ? { ...b, ...updates } : b
      ))

      // API call
      // await updateBeat(beatId, updates)
    } catch (error) {
      console.error('Beat update failed:', error)
    }
  }, [])

  // Prose generation operations
  const handleProseGenerate = useCallback(async (beatId: string) => {
    setIsLoading(true)
    try {
      // const staged = await generateProse(beatId)
      // workspace.setStagedProse(staged)
      
      // Mock staged prose
      workspace.setStagedProse({
        id: 'staged-1',
        content: 'Marcus paused at the threshold, his hand resting on the worn oak doorframe. The familiar scent of pipe smoke and spilled ale washed over him, but something felt different tonight. The shadows in the corners seemed deeper, more purposeful. He adjusted his cloak, making sure his blade remained hidden but accessible, and stepped fully into the warm glow of the hearth.',
        generatedAt: new Date().toISOString(),
        status: 'staging',
        sourceBeatId: beatId,
      })
    } finally {
      setIsLoading(false)
    }
  }, [workspace])

  const handleProseAccept = useCallback(async (stagedProseId: string) => {
    try {
      // await acceptStagedProse(stagedProseId)
      workspace.setStagedProse(null)
      // Refresh beats
    } catch (error) {
      console.error('Accept prose failed:', error)
    }
  }, [workspace])

  const handleProseReject = useCallback(async (stagedProseId: string) => {
    try {
      // await rejectStagedProse(stagedProseId)
      workspace.setStagedProse(null)
    } catch (error) {
      console.error('Reject prose failed:', error)
    }
  }, [workspace])

  // Ask Actor operations
  const handleOpenAskActor = useCallback((characterId: string, beatIds: string[]) => {
    if (workspace.askActorMode === 'sidebar') {
      // Switch to inline mode if sidebar is already open
      workspace.openAskActorInline(characterId, beatIds)
    } else {
      workspace.openAskActorSidebar(characterId)
    }
  }, [workspace])

  const handleInsertToDraft = useCallback((text: string) => {
    // Insert text at current cursor position in ScriptView
    console.log('Insert to draft:', text)
  }, [])

  const handleMoveToSidebar = useCallback(() => {
    workspace.openAskActorSidebar(workspace.askActorCharacterId || '')
  }, [workspace])

  // Tagger operations
  const handleTaggerToggle = useCallback((enabled: boolean) => {
    workspace.setIsTaggerEnabled(enabled)
  }, [workspace])

  // ─────────────────────────────────────────────────────────────────────────────
  // Render
  // ─────────────────────────────────────────────────────────────────────────────

  return (
    <div className="h-screen flex flex-col bg-[#0a0a0a]">
      {/* Top bar */}
      <header className="flex items-center justify-between px-4 py-3 border-b border-[#1a1a1a] shrink-0">
        <div className="flex items-center gap-3">
          <button
            onClick={() => navigate('/dashboard')}
            className="text-gray-400 hover:text-white transition-colors"
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
          <h1 className="text-lg font-medium text-white">Project Name</h1>
        </div>

        {/* View switcher */}
        <div className="flex items-center gap-1 bg-[#1a1a1a] rounded-lg p-1">
          {[
            { key: 'world' as const, label: 'World' },
            { key: 'writer' as const, label: 'Writer' },
            { key: 'boards' as const, label: 'Boards' },
          ].map(view => (
            <button
              key={view.key}
              onClick={() => workspace.setActiveView(view.key)}
              className={`px-4 py-1.5 rounded-md text-sm font-medium transition-colors ${
                workspace.activeView === view.key
                  ? 'bg-green-600 text-white'
                  : 'text-gray-400 hover:text-white'
              }`}
            >
              {view.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-3">
          {isLoading && (
            <Loader2 className="w-5 h-5 text-green-500 animate-spin" />
          )}
          <div className="w-8 h-8 rounded-full bg-gray-700" />
        </div>
      </header>

      {/* Main content */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left sidebar - Thread panel (when in Writer view) */}
        {workspace.activeView === 'writer' && (
          <aside className="w-64 border-r border-[#1a1a1a] bg-[#0d0d0d] flex flex-col">
            <div className="p-4 border-b border-[#1a1a1a]">
              <h2 className="text-sm font-medium text-gray-300">Narrative Threads</h2>
            </div>
            <div className="flex-1 overflow-y-auto p-2 space-y-1">
              <button
                onClick={() => handleThreadSelect(null)}
                className={`w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors ${
                  workspace.activeThreadId === null
                    ? 'bg-green-600/20 text-green-400'
                    : 'text-gray-400 hover:bg-[#1a1a1a]'
                }`}
              >
                <span className="w-2 h-2 rounded-full bg-gray-500" />
                All Scenes
              </button>
              {threads.map(thread => (
                <button
                  key={thread.id}
                  onClick={() => handleThreadSelect(thread.id)}
                  className={`w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors ${
                    workspace.activeThreadId === thread.id
                      ? 'text-white'
                      : 'text-gray-400 hover:bg-[#1a1a1a]'
                  }`}
                  style={{
                    backgroundColor: workspace.activeThreadId === thread.id 
                      ? `${thread.color}20` 
                      : undefined,
                  }}
                >
                  <span
                    className="w-2 h-2 rounded-full"
                    style={{ backgroundColor: thread.color }}
                  />
                  {thread.name}
                </button>
              ))}
            </div>
          </aside>
        )}

        {/* Center stage */}
        <main className="flex-1 overflow-hidden">
          {workspace.activeView === 'writer' && (
            <WriterStage
              activeView={workspace.activeView}
              writerSubView={workspace.writerSubView}
              onChangeSubView={workspace.setWriterSubView}
              cp1Id={workspace.scope.cp1Id}
              sceneId={workspace.scope.sceneId}
              beats={beats}
              sourceId={projectId || null}
              selectedBeatId={workspace.scope.beatId}
              onBeatSelect={handleBeatSelect}
              threads={threads}
              scenes={scenes}
              askActorMode={workspace.askActorMode}
              askActorCharacterId={workspace.askActorCharacterId}
              onOpenAskActor={handleOpenAskActor}
              activeThreadId={workspace.activeThreadId}
              onThreadSelect={handleThreadSelect}
              onSceneMove={handleSceneMove}
              onSceneSelect={handleSceneSelect}
              onBeatUpdate={handleBeatUpdate}
              onProseGenerate={handleProseGenerate}
              onProseAccept={handleProseAccept}
              onProseReject={handleProseReject}
              isTaggerEnabled={workspace.isTaggerEnabled}
              pendingReviewQueue={beats.filter(b => !b.isConfirmed && b.confidence < 0.7)}
              onTaggerToggle={handleTaggerToggle}
            />
          )}

          {workspace.activeView === 'world' && (
            <div className="h-full flex items-center justify-center text-gray-500">
              World View (Entity management)
            </div>
          )}

          {workspace.activeView === 'boards' && (
            <div className="h-full flex items-center justify-center text-gray-500">
              Board View (Draft + Production)
            </div>
          )}
        </main>

        {/* Right sidebar - Context panel */}
        {workspace.activeView === 'writer' && (
          <aside className="w-64 border-l border-[#1a1a1a] bg-[#0d0d0d] p-4">
            <h3 className="text-sm font-medium text-gray-300 mb-3">Context</h3>
            <div className="text-xs text-gray-500">
              <p>Scope: {workspace.scope.level}</p>
              {workspace.selection && (
                <p className="mt-2">
                  Selected: {workspace.selection.type} ({workspace.selection.id.slice(0, 8)})
                </p>
              )}
            </div>
          </aside>
        )}
      </div>

      {/* Ask Actor Sidebar */}
      <MorpheusSidebar
        characterId={workspace.askActorCharacterId}
        characterName={workspace.askActorCharacterId || 'Character'}
        isOpen={workspace.askActorMode === 'sidebar'}
        onClose={workspace.closeAskActor}
        onPin={workspace.pinAskActor}
        isPinned={workspace.isAskActorPinned}
        sourceId={projectId || null}
        currentSceneId={workspace.scope.sceneId}
      />

      {/* Ask Actor Inline Popover */}
      {workspace.askActorMode === 'inline' && workspace.askActorCharacterId && (
        <InlinePopover
          characterId={workspace.askActorCharacterId}
          characterName={workspace.askActorCharacterId}
          highlightedText="Selected prose text..."
          beatIds={workspace.highlightedBeatIds}
          position={{ x: 400, y: 300 }}
          isPinned={workspace.isAskActorPinned}
          onClose={workspace.closeAskActor}
          onPin={workspace.pinAskActor}
          onMoveToSidebar={handleMoveToSidebar}
          onInsertToDraft={handleInsertToDraft}
        />
      )}
    </div>
  )
}
