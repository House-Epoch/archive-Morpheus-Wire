/**
 * Script View - Redesigned
 * 
 * ProseMirror-based editor with:
 * - Auto-tagger visual highlights (beat decorations)
 * - Floating toolbar for Ask Actor
 * - Staging area for LLM-generated prose
 * - Pending review queue integration
 * 
 * Key spec compliance:
 * - Shorthand is INVISIBLE (never shown to users)
 * - Beat spans as ProseMirror Decorations
 * - Confidence-gated visual feedback (>0.7 shows)
 */

import React, { useEffect, useRef, useState, useCallback } from 'react'
import { Loader2, Sparkles, Check, X, AlertCircle } from 'lucide-react'
import type { Beat, StagedProse } from '../../../lib/types/new-operations'

// ProseMirror imports
import { EditorState } from 'prosemirror-state'
import { EditorView } from 'prosemirror-view'
import { Schema, DOMParser, Text } from 'prosemirror-model'
import { schema as basicSchema } from 'prosemirror-schema-basic'
import { addListNodes } from 'prosemirror-schema-list'
import { exampleSetup } from 'prosemirror-example-setup'

import FloatingToolbar from './FloatingToolbar'
import StagingArea from './StagingArea'
import PendingQueue from './PendingQueue'

// Beat type colors for visual highlights
const BEAT_TYPE_COLORS: Record<Beat['type'], { bg: string; border: string; text: string }> = {
  action: { bg: 'bg-blue-500/10', border: 'border-blue-500/30', text: 'text-blue-400' },
  dialogue: { bg: 'bg-yellow-500/10', border: 'border-yellow-500/30', text: 'text-yellow-400' },
  setting: { bg: 'bg-green-500/10', border: 'border-green-500/30', text: 'text-green-400' },
  relation: { bg: 'bg-purple-500/10', border: 'border-purple-500/30', text: 'text-purple-400' },
  state: { bg: 'bg-orange-500/10', border: 'border-orange-500/30', text: 'text-orange-400' },
}

interface ScriptViewProps {
  cp1Id?: string
  sceneId?: string
  beats: Beat[]
  sourceId: string | null
  selectedBeatId?: string
  onBeatSelect: (beatId: string) => void

  // Ask Actor
  askActorMode: 'sidebar' | 'inline' | null
  askActorCharacterId: string | null
  onOpenAskActor: (characterId: string, beatIds: string[]) => void

  // Tagger
  isTaggerEnabled: boolean
  pendingReviewQueue: Beat[]

  // Operations
  onBeatUpdate: (beatId: string, updates: Partial<Beat>) => void
  onProseGenerate: (beatId: string) => void
  onProseAccept: (stagedProseId: string) => void
  onProseReject: (stagedProseId: string) => void
}

export default function ScriptView({
  cp1Id,
  sceneId,
  beats,
  sourceId,
  selectedBeatId,
  onBeatSelect,
  askActorMode,
  askActorCharacterId,
  onOpenAskActor,
  isTaggerEnabled,
  pendingReviewQueue,
  onBeatUpdate,
  onProseGenerate,
  onProseAccept,
  onProseReject,
}: ScriptViewProps) {
  const editorRef = useRef<HTMLDivElement>(null)
  const viewRef = useRef<EditorView | null>(null)

  // Selection state for floating toolbar
  const [selection, setSelection] = useState<{
    from: number
    to: number
    text: string
    beatIds: string[]
  } | null>(null)

  // Staging area state
  const [stagedProse, setStagedProse] = useState<StagedProse | null>(null)
  const [isGenerating, setIsGenerating] = useState(false)

  // Pending review panel
  const [showPendingQueue, setShowPendingQueue] = useState(false)

  // Build prose document from beats
  const proseContent = React.useMemo(() => {
    return beats
      .sort((a, b) => a.sequence - b.sequence)
      .map(b => b.rawProse)
      .join('\n\n')
  }, [beats])

  // Initialize ProseMirror editor
  useEffect(() => {
    if (!editorRef.current) return

    // Create schema
    const schema = new Schema({
      nodes: addListNodes(basicSchema.spec.nodes, 'paragraph block*', 'block'),
      marks: basicSchema.spec.marks,
    })

    // Create initial content
    const content = proseContent || '<p></p>'
    const element = document.createElement('div')
    element.innerHTML = content
    const doc = DOMParser.fromSchema(schema).parse(element)

    // Create editor state
    const state = EditorState.create({
      doc,
      schema,
      plugins: exampleSetup({ schema }),
    })

    // Create editor view
    const view = new EditorView(editorRef.current, {
      state,
      dispatchTransaction(tr) {
        const newState = view.state.apply(tr)
        view.updateState(newState)

        // Track selection for floating toolbar
        if (newState.selection.empty) {
          setSelection(null)
        } else {
          const { from, to } = newState.selection
          const text = newState.doc.textBetween(from, to)
          
          // Find beats that overlap with selection
          // In real implementation, this would use ProseMirror decorations
          const selectedBeatIds = beats
            .filter(b => {
              // Simplified overlap detection
              const beatStart = getBeatOffset(b, beats)
              const beatEnd = beatStart + b.rawProse.length
              return from <= beatEnd && to >= beatStart
            })
            .map(b => b.id)

          setSelection({ from, to, text, beatIds: selectedBeatIds })
        }
      },
    })

    viewRef.current = view

    return () => {
      view.destroy()
      viewRef.current = null
    }
  }, [proseContent, beats])

  // Helper to calculate beat offset (simplified)
  function getBeatOffset(beat: Beat, allBeats: Beat[]): number {
    return allBeats
      .filter(b => b.sequence < beat.sequence)
      .reduce((acc, b) => acc + b.rawProse.length + 2, 0) // +2 for '\n\n'
  }

  // Handle prose generation
  const handleGenerate = useCallback(async () => {
    if (!selectedBeatId) return
    setIsGenerating(true)
    try {
      await onProseGenerate(selectedBeatId)
    } finally {
      setIsGenerating(false)
    }
  }, [selectedBeatId, onProseGenerate])

  // ProseMirror formatting helpers
  const handleBold = useCallback(() => {
    if (!viewRef.current) return
    const view = viewRef.current
    const { from, to } = view.state.selection
    if (from === to) return // no selection
    const tr = view.state.tr
    const mark = view.state.schema.marks.strong.create()
    view.dispatch(tr.addMark(from, to, mark))
  }, [])

  const handleItalic = useCallback(() => {
    if (!viewRef.current) return
    const view = viewRef.current
    const { from, to } = view.state.selection
    if (from === to) return // no selection
    const tr = view.state.tr
    const mark = view.state.schema.marks.em.create()
    view.dispatch(tr.addMark(from, to, mark))
  }, [])

  // Handle staged prose actions
  const handleAcceptStaged = useCallback(() => {
    if (!stagedProse || !viewRef.current) return

    // Insert staged prose at end of document via ProseMirror transaction
    const view = viewRef.current
    const { doc, schema } = view.state
    const textNode = Text.create(stagedProse.content)
    const paragraph = schema.nodes.paragraph.create({}, textNode)
    const tr = view.state.tr.insert(doc.content.size, paragraph)
    view.dispatch(tr)

    // Notify parent and clear staging area
    onProseAccept(stagedProse.id)
    setStagedProse(null)
  }, [stagedProse, onProseAccept])

  const handleRejectStaged = useCallback(() => {
    if (stagedProse) {
      onProseReject(stagedProse.id)
      setStagedProse(null)
    }
  }, [stagedProse, onProseReject])

  // Get characters in current scene for Ask Actor
  const sceneCharacters = React.useMemo(() => {
    const charIds = new Set<string>()
    beats.forEach(b => {
      if (b.item.entityId) charIds.add(b.item.entityId)
      if (b.object?.entityId) charIds.add(b.object.entityId)
    })
    return Array.from(charIds)
  }, [beats])

  if (!sceneId) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="text-center space-y-4">
          <p className="text-gray-500">Select a scene to start writing</p>
        </div>
      </div>
    )
  }

  return (
    <div className="h-full flex flex-col">
      {/* Toolbar */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-[#1a1a1a] shrink-0">
        <div className="flex items-center gap-2">
          {/* Beat type legend */}
          {Object.entries(BEAT_TYPE_COLORS).map(([type, colors]) => (
            <span
              key={type}
              className={`flex items-center gap-1 px-2 py-0.5 rounded text-xs ${colors.bg} ${colors.text} border ${colors.border}`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${colors.text.replace('text-', 'bg-')}`} />
              {type.charAt(0).toUpperCase() + type.slice(1)}
            </span>
          ))}
        </div>

        <div className="flex items-center gap-2">
          {/* Pending review button */}
          {pendingReviewQueue.length > 0 && (
            <button
              onClick={() => setShowPendingQueue(!showPendingQueue)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs transition-colors ${
                showPendingQueue
                  ? 'bg-yellow-500/20 text-yellow-400 border border-yellow-500/30'
                  : 'bg-[#1a1a1a] text-gray-400 hover:text-white border border-[#2a2a2a]'
              }`}
            >
              <AlertCircle className="w-3.5 h-3.5" />
              {pendingReviewQueue.length} pending
            </button>
          )}

          {/* Generate button */}
          <button
            onClick={handleGenerate}
            disabled={!selectedBeatId || isGenerating}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-purple-600 hover:bg-purple-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg text-xs text-white transition-colors"
          >
            {isGenerating ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" />
            )}
            Generate
          </button>
        </div>
      </div>

      {/* Main content */}
      <div className="flex-1 flex overflow-hidden">
        {/* Editor */}
        <div className="flex-1 relative">
          {/* ProseMirror editor mount point */}
          <div
            ref={editorRef}
            className="h-full overflow-y-auto px-8 py-6 prose prose-invert max-w-none"
          />

          {/* Floating toolbar for Ask Actor */}
          {selection && (
            <FloatingToolbar
              position={selection}
              characters={sceneCharacters}
              onAskActor={(characterId) => {
                onOpenAskActor(characterId, selection.beatIds)
              }}
              onBold={handleBold}
              onItalic={handleItalic}
            />
          )}

          {/* Staging area for generated prose */}
          {stagedProse && (
            <StagingArea
              content={stagedProse.content}
              onAccept={handleAcceptStaged}
              onReject={handleRejectStaged}
              onEdit={(content) => {
                setStagedProse(prev => prev ? { ...prev, content, status: 'editing' } : null)
              }}
            />
          )}
        </div>

        {/* Pending review sidebar */}
        {showPendingQueue && (
          <div className="w-80 border-l border-[#1a1a1a] bg-[#0d0d0d]">
            <PendingQueue
              beats={pendingReviewQueue}
              onConfirm={(beatId) => {
                onBeatUpdate(beatId, { isConfirmed: true, confidence: 1 })
              }}
              onEdit={(beatId, updates) => {
                onBeatUpdate(beatId, updates)
              }}
              onDismiss={(beatId) => {
                // Mark beat as rejected so it doesn't appear in pending queue
                onBeatUpdate(beatId, { isConfirmed: false, confidence: 0 })
              }}
              onReassign={(beatId) => {
                // Trigger edit mode for this beat to reassign entity
                onBeatSelect(beatId)
              }}
              onNavigate={(beatId) => {
                // Scroll to and select the beat in the editor
                onBeatSelect(beatId)
              }}
            />
          </div>
        )}
      </div>

      {/* Beat markers (visual decoration showing beat boundaries) */}
      <div className="px-4 py-2 border-t border-[#1a1a1a] shrink-0">
        <div className="flex items-center gap-1 overflow-x-auto">
          {beats.map((beat, i) => {
            const colors = BEAT_TYPE_COLORS[beat.type]
            const isSelected = beat.id === selectedBeatId
            return (
              <button
                key={beat.id}
                onClick={() => onBeatSelect(beat.id)}
                className={`flex-shrink-0 w-8 h-8 rounded flex items-center justify-center text-xs font-mono transition-all ${
                  isSelected
                    ? `${colors.bg} ${colors.border} ${colors.text} ring-2 ring-offset-1 ring-offset-[#0a0a0a] ${colors.text.replace('text-', 'ring-')}`
                    : beat.confidence > 0.7
                    ? `${colors.bg} ${colors.border} ${colors.text}`
                    : beat.confidence > 0.5
                    ? 'bg-[#1a1a1a] border border-[#2a2a2a] text-gray-500'
                    : 'bg-[#111] border border-dashed border-[#2a2a2a] text-gray-600'
                }`}
                title={`${beat.verb.canonical} (confidence: ${Math.round(beat.confidence * 100)}%)`}
              >
                {i + 1}
              </button>
            )
          })}
          <button
            className="flex-shrink-0 w-8 h-8 rounded flex items-center justify-center text-xs text-gray-600 border border-dashed border-[#2a2a2a] hover:border-gray-500 hover:text-gray-400 transition-colors"
            title="Add beat"
          >
            +
          </button>
        </div>
      </div>
    </div>
  )
}
