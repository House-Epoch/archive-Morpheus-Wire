/**
 * Writer Stage
 * 
 * The main authoring environment containing:
 * - Script View (ProseMirror + auto-tagger)
 * - Chronograph (drag-drop scene management)
 * - Point Summary View (hierarchical summaries)
 * 
 * Coordinates with right sidebar for thread/entity panels.
 */

import React from 'react'
import type {
  WorkspaceView,
  WriterSubView,
  Thread,
  Scene,
  Beat,
} from '../../lib/types/new-operations'

import ScriptView from './ScriptView'
import Chronograph from './Chronograph'

interface WriterStageProps {
  // Navigation
  activeView: WorkspaceView
  writerSubView: WriterSubView
  onChangeSubView: (view: WriterSubView) => void

  // Scope
  cp1Id?: string
  sceneId?: string
  beatId?: string

  // Data
  threads: Thread[]
  scenes: Scene[]
  beats: Beat[]
  sourceId: string | null

  // Selection
  selectedBeatId?: string
  onBeatSelect: (beatId: string) => void

  // Ask Actor
  askActorMode: 'sidebar' | 'inline' | null
  askActorCharacterId: string | null
  onOpenAskActor: (characterId: string, beatIds: string[]) => void

  // Thread filter
  activeThreadId: string | null
  onThreadSelect: (threadId: string | null) => void

  // Operations
  onSceneMove: (sceneId: string, targetCp1Id: string, targetOrdinal: number) => void
  onSceneSelect: (sceneId: string) => void
  onBeatUpdate: (beatId: string, updates: Partial<Beat>) => void
  onProseGenerate: (beatId: string) => void
  onProseAccept: (stagedProseId: string) => void
  onProseReject: (stagedProseId: string) => void

  // Tagger
  isTaggerEnabled: boolean
  pendingReviewQueue: Beat[]
  onTaggerToggle: (enabled: boolean) => void
}

export default function WriterStage({
  writerSubView,
  onChangeSubView,
  cp1Id,
  sceneId,
  beatId,
  threads,
  scenes,
  beats,
  sourceId,
  selectedBeatId,
  onBeatSelect,
  askActorMode,
  askActorCharacterId,
  onOpenAskActor,
  activeThreadId,
  onThreadSelect,
  onSceneMove,
  onSceneSelect,
  onBeatUpdate,
  onProseGenerate,
  onProseAccept,
  onProseReject,
  isTaggerEnabled,
  pendingReviewQueue,
  onTaggerToggle,
}: WriterStageProps) {
  // Get filtered scenes based on active thread
  const filteredScenes = React.useMemo(() => {
    if (!activeThreadId) return scenes
    return scenes.filter(scene =>
      scene.threadTags.some(tag => tag.threadId === activeThreadId)
    )
  }, [scenes, activeThreadId])

  // Get beats for current scene
  const currentSceneBeats = React.useMemo(() => {
    if (!sceneId) return []
    return beats.filter(b => b.sceneId === sceneId)
  }, [beats, sceneId])

  return (
    <div className="flex flex-col h-full bg-[#0a0a0a]">
      {/* Sub-view tabs */}
      <div className="flex items-center justify-between px-6 py-3 border-b border-[#1a1a1a] shrink-0">
        <div className="flex items-center gap-6">
          {[
            { key: 'script' as const, label: 'Script View' },
            { key: 'chronograph' as const, label: 'Chronograph' },
            { key: 'summary' as const, label: 'Point Summary' },
          ].map((tab, i) => (
            <React.Fragment key={tab.key}>
              {i > 0 && <span className="text-gray-700">|</span>}
              <button
                onClick={() => onChangeSubView(tab.key)}
                className={`text-sm font-medium transition-colors pb-0.5 ${
                  writerSubView === tab.key
                    ? 'text-green-500 border-b-2 border-green-500'
                    : 'text-gray-500 hover:text-gray-300'
                }`}
              >
                {tab.label}
              </button>
            </React.Fragment>
          ))}
        </div>

        {/* Tagger toggle */}
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-xs text-gray-400 cursor-pointer">
            <input
              type="checkbox"
              checked={isTaggerEnabled}
              onChange={(e) => onTaggerToggle(e.target.checked)}
              className="rounded border-gray-600 bg-transparent accent-green-500"
            />
            Auto-tagger
          </label>
          {pendingReviewQueue.length > 0 && (
            <span className="px-2 py-0.5 bg-yellow-500/20 text-yellow-500 text-xs rounded-full">
              {pendingReviewQueue.length} pending
            </span>
          )}
        </div>
      </div>

      {/* Sub-view content */}
      <div className="flex-1 overflow-hidden">
        {writerSubView === 'script' && (
          <ScriptView
            cp1Id={cp1Id}
            sceneId={sceneId}
            beats={currentSceneBeats}
            sourceId={sourceId}
            selectedBeatId={selectedBeatId}
            onBeatSelect={onBeatSelect}
            askActorMode={askActorMode}
            askActorCharacterId={askActorCharacterId}
            onOpenAskActor={onOpenAskActor}
            isTaggerEnabled={isTaggerEnabled}
            pendingReviewQueue={pendingReviewQueue}
            onBeatUpdate={onBeatUpdate}
            onProseGenerate={onProseGenerate}
            onProseAccept={onProseAccept}
            onProseReject={onProseReject}
          />
        )}

        {writerSubView === 'chronograph' && (
          <Chronograph
            threads={threads}
            scenes={filteredScenes}
            activeThreadId={activeThreadId}
            onThreadSelect={onThreadSelect}
            onSceneMove={onSceneMove}
            onSceneSelect={(sceneId) => {
              onSceneSelect(sceneId)
              onChangeSubView('script')
            }}
          />
        )}

        {writerSubView === 'summary' && (
          <PointSummaryView
            cp1Id={cp1Id}
            scenes={filteredScenes}
            beats={beats}
          />
        )}
      </div>
    </div>
  )
}

// Placeholder for Point Summary View
function PointSummaryView({
  cp1Id,
  scenes,
  beats,
}: {
  cp1Id?: string
  scenes: Scene[]
  beats: Beat[]
}) {
  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-4xl mx-auto space-y-6">
        <h2 className="text-xl font-semibold text-white">Point Summary</h2>
        
        {scenes.map((scene) => {
          const sceneBeats = beats.filter(b => b.sceneId === scene.id)
          return (
            <div key={scene.id} className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-lg font-medium text-gray-200">
                  {scene.title || `Scene ${scene.ordinal}`}
                </h3>
                <span className={`px-2 py-0.5 text-xs rounded ${
                  scene.isComplete
                    ? 'bg-green-500/20 text-green-400'
                    : 'bg-red-500/20 text-red-400'
                }`}>
                  {scene.isComplete ? 'Complete' : 'Incomplete'}
                </span>
              </div>
              
              {scene.summary && (
                <p className="text-sm text-gray-400 mb-3">{scene.summary}</p>
              )}
              
              <div className="space-y-2">
                {sceneBeats.map((beat) => (
                  <div
                    key={beat.id}
                    className="flex items-center gap-3 text-sm"
                  >
                    <span className={`w-2 h-2 rounded-full ${
                      beat.type === 'action' ? 'bg-blue-500' :
                      beat.type === 'dialogue' ? 'bg-yellow-500' :
                      beat.type === 'setting' ? 'bg-green-500' :
                      beat.type === 'relation' ? 'bg-purple-500' :
                      'bg-orange-500'
                    }`} />
                    <span className="text-gray-500 font-mono text-xs">
                      {beat.verb.canonical}
                    </span>
                    <span className="text-gray-300 truncate">
                      {beat.rawProse.slice(0, 60)}...
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
