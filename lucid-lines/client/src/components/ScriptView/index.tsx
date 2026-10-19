import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from 'react'
import { EditorState } from 'prosemirror-state'
import { EditorView } from 'prosemirror-view'
import { keymap } from 'prosemirror-keymap'
import { baseKeymap } from 'prosemirror-commands'
import { history, undo, redo } from 'prosemirror-history'
import { scriptSchema } from './schema'
import { createTaggerPlugin, triggerManualAnalysis } from './tagger-plugin'
import { BEAT_TYPE_COLORS, getBeatsInRange, type BeatDecoration } from './beat-decorations'
import {
  createDocFromScenes,
  extractSceneMappings,
  getCombinedSceneText,
  type SceneDocMapping,
} from './scene-doc'
import FloatingToolbar from './floating-toolbar'
import StagingArea from './staging-area'
import PendingQueue from './pending-queue'
import { FileText, Save, Eye, EyeOff, AlertCircle, Sparkles } from 'lucide-react'
import {
  confirmPendingTaggerRecord,
  getPendingTaggerRecords,
  getPointsByScope,
  updatePoint,
  type PendingTaggerRecord,
  type ScopePoint,
} from '../../lib/api'

export interface ScriptViewRef {
  flushAll: () => Promise<void>
}

export interface ScriptViewProps {
  sourceId?: string
  cp1PointId?: string
  focusBeatId?: string
  zenMode?: boolean
  onContentChange?: (content: string) => void
  onBeatsUpdated?: (beats: BeatDecoration[]) => void
  onAskActor?: (selectedText: string, beatIds: string[]) => void
}

type ScenePoint = ScopePoint & {
  locationId?: string | null
  locationText?: string | null
  timeOfDay?: string | null
}

const ScriptView = forwardRef<ScriptViewRef, ScriptViewProps>(function ScriptView(
  {
    sourceId,
    cp1PointId,
    focusBeatId,
    zenMode = false,
    onContentChange,
    onBeatsUpdated,
    onAskActor,
  },
  ref,
) {
  const editorRef = useRef<HTMLDivElement>(null)
  const viewRef = useRef<EditorView | null>(null)
  const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const sceneTextRef = useRef<Record<string, string>>({})
  const beatsRef = useRef<BeatDecoration[]>([])

  const [scenes, setScenes] = useState<ScenePoint[]>([])
  const [beats, setBeats] = useState<BeatDecoration[]>([])
  const [pendingRecords, setPendingRecords] = useState<PendingTaggerRecord[]>([])
  const [showBeats, setShowBeats] = useState(true)
  const [wordCount, setWordCount] = useState(0)
  const [isSaving, setIsSaving] = useState(false)
  const [lastSaved, setLastSaved] = useState<Date | null>(null)
  const [isDirty, setIsDirty] = useState(false)
  const [isLoading, setIsLoading] = useState(true)

  const [toolbarVisible, setToolbarVisible] = useState(false)
  const [selectionRect, setSelectionRect] = useState<DOMRect | null>(null)
  const [selectedText, setSelectedText] = useState('')
  const [selectedBeatIds, setSelectedBeatIds] = useState<string[]>([])

  const [stagedText, setStagedText] = useState<string | null>(null)
  const [stagedGenerationId, setStagedGenerationId] = useState('')
  const [isGenerating, setIsGenerating] = useState(false)

  useEffect(() => {
    beatsRef.current = beats
  }, [beats])

  const refreshPendingQueue = useCallback(async () => {
    if (!sourceId) return

    const sceneIds = new Set(scenes.map((scene) => scene.id))
    if (sceneIds.size === 0) {
      setPendingRecords([])
      return
    }

    try {
      const records = await getPendingTaggerRecords(sourceId)
      setPendingRecords(records.filter((record) => sceneIds.has(record.pointId)))
    } catch (err) {
      console.error('[ScriptView] Failed to load pending queue:', err)
    }
  }, [scenes, sourceId])

  useEffect(() => {
    if (!sourceId || !cp1PointId) {
      setScenes([])
      sceneTextRef.current = {}
      setPendingRecords([])
      setIsLoading(false)
      return
    }

    setIsLoading(true)
    getPointsByScope(sourceId, 'grain', 1, cp1PointId)
      .then((points) => {
        const orderedScenes = (points as ScenePoint[]).sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
        setScenes(orderedScenes)
        sceneTextRef.current = Object.fromEntries(
          orderedScenes.map((scene) => [scene.id, scene.prose ?? scene.projectedProse ?? scene.summary ?? '']),
        )
        setWordCount(countWords(orderedScenes.map((scene) => scene.prose ?? scene.projectedProse ?? scene.summary ?? '').join('\n\n')))
      })
      .catch((err) => {
        console.error('[ScriptView] Failed to load scenes:', err)
        setScenes([])
        sceneTextRef.current = {}
      })
      .finally(() => setIsLoading(false))
  }, [cp1PointId, sourceId])

  useEffect(() => {
    void refreshPendingQueue()
  }, [refreshPendingQueue])

  const saveContent = useCallback(async () => {
    const view = viewRef.current
    if (!view) return

    const mappings = extractSceneMappings(view.state.doc)
    const changedScenes = mappings.filter((scene) => sceneTextRef.current[scene.sceneId] !== scene.prose)

    if (changedScenes.length === 0) {
      setIsDirty(false)
      return
    }

    setIsSaving(true)

    try {
      await Promise.all(
        changedScenes.map((scene) => updatePoint(scene.sceneId, { prose: scene.prose })),
      )

      const nextSnapshot = { ...sceneTextRef.current }
      for (const scene of changedScenes) {
        nextSnapshot[scene.sceneId] = scene.prose
      }
      sceneTextRef.current = nextSnapshot

      setLastSaved(new Date())
      setIsDirty(false)
    } catch (err) {
      console.error('[ScriptView] Save failed:', err)
    } finally {
      setIsSaving(false)
    }
  }, [])

  useImperativeHandle(ref, () => ({
    flushAll: saveContent,
  }), [saveContent])

  useEffect(() => {
    if (!editorRef.current || isLoading) return

    const doc = createDocFromScenes(scenes, scriptSchema)
    const callbackRefs = {
      onBeatsUpdated,
      onContentChange,
    }

    const plugins = [
      history(),
      keymap({
        'Mod-z': undo,
        'Mod-y': redo,
        'Mod-Shift-z': redo,
        'Mod-s': () => {
          void saveContent().finally(() => {
            if (viewRef.current) triggerManualAnalysis(viewRef.current)
          })
          return true
        },
      }),
      keymap(baseKeymap),
    ]

    if (sourceId) {
      plugins.push(createTaggerPlugin({
        apiUrl: '/api/tagger/analyze',
        projectId: '',
        fallbackSceneId: scenes.length === 1 ? scenes[0]?.id : undefined,
        onBeatsUpdated: (newBeats) => {
          setBeats(newBeats)
          callbackRefs.onBeatsUpdated?.(newBeats)
          void refreshPendingQueue()
        },
        onSceneBoundary: () => undefined,
      }))
    }

    const state = EditorState.create({ doc, plugins })

    const view = new EditorView(editorRef.current, {
      state,
      dispatchTransaction(tr) {
        const newState = view.state.apply(tr)
        view.updateState(newState)

        if (tr.docChanged) {
          setIsDirty(true)
          const mappings = extractSceneMappings(newState.doc)
          const combinedText = getCombinedSceneText(mappings)
          setWordCount(countWords(combinedText))
          callbackRefs.onContentChange?.(combinedText)

          if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
          saveTimerRef.current = setTimeout(() => {
            void saveContent()
          }, 30000)
        }

        const { from, to } = newState.selection
        if (from !== to) {
          const domSel = window.getSelection()
          if (domSel && domSel.rangeCount > 0) {
            const range = domSel.getRangeAt(0)
            setSelectionRect(range.getBoundingClientRect())
            setSelectedText(newState.doc.textBetween(from, to))
            setSelectedBeatIds(getBeatsInRange(beatsRef.current, from, to).map((beat) => beat.beatId))
            setToolbarVisible(true)
          }
        } else {
          setToolbarVisible(false)
        }
      },
      attributes: {
        class: 'script-view-editor',
        spellcheck: 'true',
      },
    })

    viewRef.current = view
    setWordCount(countWords(getCombinedSceneText(extractSceneMappings(doc))))

    const initialAnalysisTimer = window.setTimeout(() => {
      triggerManualAnalysis(view)
    }, 0)

    return () => {
      window.clearTimeout(initialAnalysisTimer)
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
      view.destroy()
      viewRef.current = null
    }
  }, [isLoading, onBeatsUpdated, onContentChange, refreshPendingQueue, saveContent, scenes, sourceId])

  useEffect(() => {
    if (!focusBeatId || !editorRef.current) return

    const sceneMatch = editorRef.current.querySelector<HTMLElement>(`[data-scene-id="${focusBeatId}"]`)
    if (sceneMatch) {
      sceneMatch.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [focusBeatId, scenes])

  const handleAcceptStaged = useCallback((text: string) => {
    setStagedText(null)
    const view = viewRef.current
    if (!view) return

    const { from, to } = view.state.selection
    const transaction = view.state.tr.insertText(text, from, to)
    view.dispatch(transaction)
    triggerManualAnalysis(view)
  }, [])

  const handleRejectStaged = useCallback(() => {
    setStagedText(null)
    setIsGenerating(false)
  }, [])

  const handleRegenerate = useCallback(() => {
    setIsGenerating(true)
  }, [])

  const handlePendingAction = useCallback(async (
    pendingId: string,
    action: 'confirm' | 'reject' | 'reassign',
    entityId?: string,
  ) => {
    if (action === 'reassign' && !entityId) return

    try {
      await confirmPendingTaggerRecord(pendingId, action, entityId)
      await refreshPendingQueue()
      if (viewRef.current) {
        triggerManualAnalysis(viewRef.current)
      }
    } catch (err) {
      console.error('[ScriptView] Pending action failed:', err)
    }
  }, [refreshPendingQueue])

  const pendingBeats = useMemo(() => {
    const mappings = viewRef.current ? extractSceneMappings(viewRef.current.state.doc) : []
    const mappingByScene = new Map(mappings.map((mapping) => [mapping.sceneId, mapping]))

    return pendingRecords.map((record) => {
      const payload = record.irPayload as Record<string, unknown>
      const compiledBeat = (payload.compiled_beat ?? {}) as Record<string, unknown>
      const mapping = mappingByScene.get(record.pointId)
      const proseSpan = (
        (compiledBeat.prose_span as string | undefined)
        ?? (payload.raw_text as string | undefined)
        ?? ''
      )
      const type = (
        (compiledBeat.beat_type as string | undefined)
        ?? (payload.type as string | undefined)
        ?? 'action'
      )
      const itemName = (
        (compiledBeat.item_text as string | undefined)
        ?? ((payload.item as { name?: string } | undefined)?.name)
        ?? 'Unknown'
      )
      const verb = (
        (compiledBeat.verb_canonical as string | undefined)
        ?? (payload.verb_hint as string | undefined)
        ?? ''
      )
      const objectText = (
        (compiledBeat.object_text as string | undefined)
        ?? ((payload.object as { text?: string } | undefined)?.text)
      )

      let offset = 0
      const rawStart = (
        compiledBeat.prose_offset_start
        ?? ((payload.prose_span as { start?: number } | undefined)?.start)
      )
      if (mapping && typeof rawStart === 'number') {
        offset = sceneOffsetToOffsetIndex(mapping, rawStart)
      }

      return {
        id: record.id,
        beatId: String(compiledBeat.beat_id ?? payload.beat_id ?? record.id),
        type,
        itemName,
        verb,
        objectText,
        confidence: record.confidence,
        rawText: proseSpan,
        suggestion: record.confidenceTier === 'low' ? 'Needs review before it becomes a beat.' : '',
        offset,
      }
    })
  }, [pendingRecords])

  const effectiveShowBeats = showBeats && !zenMode

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-full gap-3">
        <Sparkles className="w-5 h-5 text-green-400 animate-pulse" />
        <span className="text-sm text-gray-500">Loading script...</span>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-full bg-[#0a0a0a]">
      {!zenMode && (
        <div className="flex items-center justify-between px-4 py-2 border-b border-[#1a1a1a] bg-[#0f0f0f] shrink-0">
          <div className="flex items-center gap-3">
            <FileText className="w-4 h-4 text-gray-500" />
            <span className="text-sm text-gray-300 font-medium">Script View</span>

            <button
              onClick={() => setShowBeats(!showBeats)}
              className={`flex items-center gap-1.5 px-2 py-1 rounded text-xs transition-colors ${
                effectiveShowBeats
                  ? 'bg-green-500/10 text-green-400 hover:bg-green-500/20'
                  : 'text-gray-500 hover:text-gray-400'
              }`}
            >
              {effectiveShowBeats ? <Eye className="w-3 h-3" /> : <EyeOff className="w-3 h-3" />}
              {effectiveShowBeats ? 'Beats On' : 'Beats Off'}
            </button>

            {effectiveShowBeats && (
              <div className="flex items-center gap-2 ml-2">
                {Object.entries(BEAT_TYPE_COLORS).map(([type, colors]) => (
                  <span
                    key={type}
                    className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded"
                    style={{
                      backgroundColor: colors.bg,
                      color: colors.text,
                      border: `1px solid ${colors.border}`,
                    }}
                  >
                    {type}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center gap-3">
            <span className="text-xs text-gray-500">{wordCount.toLocaleString()} words</span>
            <span className="text-xs text-gray-500">{beats.filter((beat) => beat.confidence >= 0.7).length} beats</span>

            {pendingBeats.length > 0 && (
              <span className="text-xs text-amber-400 flex items-center gap-1">
                <AlertCircle className="w-3 h-3" />
                {pendingBeats.length} pending
              </span>
            )}

            <div className="flex items-center gap-1.5">
              {isSaving ? (
                <span className="text-xs text-amber-400 animate-pulse">Saving...</span>
              ) : isDirty ? (
                <span className="text-xs text-gray-500">Unsaved</span>
              ) : lastSaved ? (
                <span className="text-xs text-green-500/70">
                  Saved {formatTimeAgo(lastSaved)}
                </span>
              ) : null}

              <button
                onClick={() => { void saveContent() }}
                disabled={!isDirty || isSaving}
                className="p-1 rounded hover:bg-[#1a1a1a] disabled:opacity-30 transition-colors"
              >
                <Save className="w-3.5 h-3.5 text-gray-400" />
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="flex-1 overflow-auto">
        <div className="max-w-[720px] mx-auto py-8 px-8 md:px-12">
          <div
            ref={editorRef}
            className={`script-editor-container max-w-none
              focus-within:outline-none
              [&_.ProseMirror]:outline-none
              [&_.ProseMirror]:min-h-[60vh]
              [&_.ProseMirror]:text-[18px]
              [&_.ProseMirror]:leading-[1.75]
              [&_.ProseMirror]:text-gray-200
              [&_.ProseMirror_p]:mb-5
              [&_.ProseMirror_p]:text-[18px]
              [&_.ProseMirror_p]:leading-[1.75]
              [&_.scene-header]:text-[15px]
              [&_.scene-header]:font-[small-caps]
              [&_.scene-header]:tracking-wide
              [&_.scene-header]:text-gray-500
              [&_.scene-header]:border-t
              [&_.scene-header]:border-[#1e1e1e]
              [&_.scene-header]:pt-4
              [&_.scene-header]:mt-6
              [&_.scene-header]:mb-4
              [&_.scene-block]:mb-10
              [&_.scene-block]:scroll-mt-24
              [&_.staging]:bg-emerald-500/8
              [&_.staging]:pl-3
              [&_.staging]:border-l-2
              [&_.staging]:border-emerald-500/20
              ${!effectiveShowBeats ? '[&_.beat-highlight]:bg-transparent' : ''}
            `}
          />

          {stagedText && (
            <StagingArea
              generatedText={stagedText}
              generationId={stagedGenerationId}
              isStreaming={isGenerating}
              onAccept={handleAcceptStaged}
              onReject={handleRejectStaged}
              onRegenerate={handleRegenerate}
            />
          )}
        </div>
      </div>

      <FloatingToolbar
        isVisible={toolbarVisible && !zenMode}
        referenceRect={selectionRect}
        onBold={() => undefined}
        onItalic={() => undefined}
        onAskActor={() => onAskActor?.(selectedText, selectedBeatIds)}
        onGenerate={() => undefined}
      />

      {!zenMode && (
        <PendingQueue
          pendingBeats={pendingBeats}
          onConfirm={(id) => { void handlePendingAction(id, 'confirm') }}
          onReject={(id) => { void handlePendingAction(id, 'reject') }}
          onReassign={(id, entityId) => { void handlePendingAction(id, 'reassign', entityId) }}
          onNavigate={() => undefined}
        />
      )}
    </div>
  )
})

export default ScriptView

function countWords(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length
}

function formatTimeAgo(date: Date): string {
  const seconds = Math.floor((Date.now() - date.getTime()) / 1000)
  if (seconds < 5) return 'just now'
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  return `${Math.floor(minutes / 60)}h ago`
}

function sceneOffsetToOffsetIndex(mapping: SceneDocMapping, offset: number): number {
  if (mapping.segments.length === 0) return 0

  let accumulated = 0
  for (let index = 0; index < mapping.segments.length; index += 1) {
    const segment = mapping.segments[index]
    if (offset <= segment.textEnd) {
      return accumulated + Math.max(0, offset - segment.textStart)
    }

    accumulated += segment.textEnd - segment.textStart
    if (index < mapping.segments.length - 1) {
      accumulated += 2
    }
  }

  return accumulated
}
