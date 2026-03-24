import React, { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react'
import { AlignLeft, CheckCircle2, Loader2, MapPin, Save, User } from 'lucide-react'
import { getScriptView, updatePoint, type ScriptBeat } from '../lib/api'

const ENTITY_TAG_STYLES: Record<string, string> = {
  character: 'border-green-600/40 text-green-500',
  location: 'border-orange-600/40 text-orange-400',
  prop: 'border-yellow-600/40 text-yellow-400',
  faction: 'border-purple-600/40 text-purple-400',
}

export interface ScriptViewRef {
  flushAll: () => Promise<void>
}

interface ScriptViewProps {
  sourceId: string | undefined
  /** When set, filter beats to only those belonging to this CP1 (episode/chapter/issue) */
  cp1PointId?: string
  focusBeatId?: string
}

const ScriptView = forwardRef<ScriptViewRef, ScriptViewProps>(
  ({ sourceId, cp1PointId, focusBeatId }, ref) => {
    const [allBeats, setAllBeats] = useState<ScriptBeat[]>([])
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState<string | null>(null)

    // Local prose draft: pointId → text
    const [prose, setProse] = useState<Record<string, string>>({})
    // Dirty tracking: pointId → true means unsaved local change
    const [dirty, setDirty] = useState<Record<string, boolean>>({})
    // Per-beat saving indicator
    const [saving, setSaving] = useState<Record<string, boolean>>({})
    // Briefly-shown saved flash
    const [saved, setSaved] = useState<Record<string, boolean>>({})
    // Focus highlight ring (fades after 2.5s)
    const [focusHighlight, setFocusHighlight] = useState<string | null>(null)

    // Debounce timers keyed by pointId
    const debounceRefs = useRef<Record<string, ReturnType<typeof setTimeout>>>({})
    // Textarea refs for Tab/Shift+Tab keyboard nav — keyed by pointId
    const textareaRefs = useRef<Record<string, HTMLTextAreaElement | null>>({})
    // Beat div refs for scroll-to
    const beatRefs = useRef<Record<string, HTMLDivElement | null>>({})
    // Scrollable container ref
    const scrollContainerRef = useRef<HTMLDivElement | null>(null)
    // Track whether we have already scrolled to focusBeatId (so we don't re-scroll on every rerender)
    const scrolledToRef = useRef<string | null>(null)

    // ── Expose flushAll via ref ───────────────────────────────────────────────
    useImperativeHandle(ref, () => ({
      flushAll: handleSaveAll,
    }), [handleSaveAll])

    // ── Fetch ──────────────────────────────────────────────────────────────────

    useEffect(() => {
      if (!sourceId) return
      setLoading(true)
      setError(null)
      getScriptView(sourceId)
        .then((data) => {
          setAllBeats(data)
          const initial: Record<string, string> = {}
          for (const b of data) {
            initial[b.id] = b.prose ?? b.summary ?? ''
          }
          setProse(initial)
          setDirty({})
        })
        .catch((err: unknown) =>
          setError(err instanceof Error ? err.message : 'Failed to load script'),
        )
        .finally(() => setLoading(false))
    }, [sourceId])

    // Filter beats to this CP1 (episode/chapter/issue) when cp1PointId is provided
    const beats = useMemo(() => {
      if (!cp1PointId) return allBeats
      // GP1 scenes whose parent is this CP1
      const gp1Ids = new Set(
        allBeats.filter((b) => b.grainLevel === 1 && b.parentId === cp1PointId).map((b) => b.id)
      )
      // GP2 beats whose parent is one of those GP1 scenes
      const gp2Ids = new Set(
        allBeats.filter((b) => b.grainLevel === 2 && b.parentId != null && gp1Ids.has(b.parentId)).map((b) => b.id)
      )
      return allBeats.filter((b) => {
        if (b.grainLevel === 1) return gp1Ids.has(b.id)
        if (b.grainLevel === 2) return gp2Ids.has(b.id)
        if (b.grainLevel === 3) return b.parentId != null && gp2Ids.has(b.parentId)
        return false
      })
    }, [allBeats, cp1PointId])

    // Cleanup debounce timers on unmount
    useEffect(() => {
      return () => {
        Object.values(debounceRefs.current).forEach(clearTimeout)
      }
    }, [])

    // ── Auto-scroll to focusBeatId ─────────────────────────────────────────────

    useEffect(() => {
      if (!focusBeatId) return
      if (scrolledToRef.current === focusBeatId) return
      // Wait one tick for refs to be populated after render
      const timer = setTimeout(() => {
        const el = beatRefs.current[focusBeatId]
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'center' })
          setFocusHighlight(focusBeatId)
          scrolledToRef.current = focusBeatId
          // Fade out the highlight after 2.5s
          setTimeout(() => setFocusHighlight(null), 2500)
        }
      }, 80)
      return () => clearTimeout(timer)
    }, [focusBeatId, beats])

    // Reset scroll tracking when focusBeatId changes so a fresh navigation re-scrolls
    useEffect(() => {
      if (focusBeatId !== scrolledToRef.current) {
        scrolledToRef.current = null
      }
    }, [focusBeatId])

    // ── Save ───────────────────────────────────────────────────────────────────

    const saveBeat = useCallback(async (pointId: string, text: string) => {
      setSaving((prev) => ({ ...prev, [pointId]: true }))
      try {
        await updatePoint(pointId, { prose: text })
        setDirty((prev) => {
          const next = { ...prev }
          delete next[pointId]
          return next
        })
        setSaved((prev) => ({ ...prev, [pointId]: true }))
        setTimeout(() => {
          setSaved((prev) => {
            const next = { ...prev }
            delete next[pointId]
            return next
          })
        }, 1500)
      } catch (err) {
        console.error('[ScriptView] save failed', err)
        // Surface error to user via a toast-like inline message
        setError(err instanceof Error ? err.message : 'Failed to save')
      } finally {
        setSaving((prev) => {
          const next = { ...prev }
          delete next[pointId]
          return next
        })
      }
    }, [])

    const handleChange = useCallback(
      (pointId: string, value: string) => {
        setProse((prev) => ({ ...prev, [pointId]: value }))
        setDirty((prev) => ({ ...prev, [pointId]: true }))

        if (debounceRefs.current[pointId]) clearTimeout(debounceRefs.current[pointId])
        debounceRefs.current[pointId] = setTimeout(() => {
          saveBeat(pointId, value)
        }, 500)
      },
      [saveBeat],
    )

    const handleBlur = useCallback(
      (pointId: string) => {
        if (debounceRefs.current[pointId]) {
          clearTimeout(debounceRefs.current[pointId])
          delete debounceRefs.current[pointId]
        }
        setDirty((prev) => {
          if (prev[pointId]) {
            saveBeat(pointId, prose[pointId] ?? '')
          }
          return prev
        })
      },
      [prose, saveBeat],
    )

    const handleSaveAll = useCallback(async () => {
      const dirtyIds = Object.keys(dirty).filter((id) => dirty[id])
      await Promise.all(dirtyIds.map((id) => saveBeat(id, prose[id] ?? '')))
    }, [dirty, prose, saveBeat])

    // ── Keyboard shortcuts (Cmd+S / Cmd+B / Cmd+I) ───────────────────────────

    // Global Cmd+S to force-save all dirty beats
    useEffect(() => {
      const handler = (e: KeyboardEvent) => {
        if ((e.metaKey || e.ctrlKey) && e.key === 's') {
          e.preventDefault()
          handleSaveAll()
        }
      }
      window.addEventListener('keydown', handler)
      return () => window.removeEventListener('keydown', handler)
    }, [handleSaveAll])

    // ── Keyboard nav ───────────────────────────────────────────────────────────

    // Build a flat ordered list of prose beat ids for Tab navigation
    const proseBeatIds = beats.filter((b) => b.grainLevel !== 1).map((b) => b.id)

    const handleKeyDown = useCallback(
      (e: React.KeyboardEvent<HTMLTextAreaElement>, currentId: string) => {
        const isMeta = e.metaKey || e.ctrlKey
        if (isMeta && e.key === 'b') {
          // Bold: wrap selection in **...**
          e.preventDefault()
          const ta = textareaRefs.current[currentId]
          if (!ta) return
          const { selectionStart: ss, selectionEnd: se, value } = ta
          const selected = value.slice(ss, se)
          const newVal = value.slice(0, ss) + `**${selected}**` + value.slice(se)
          handleChange(currentId, newVal)
          // Restore cursor after React re-render
          requestAnimationFrame(() => {
            ta.setSelectionRange(ss + 2, se + 2)
            ta.focus()
          })
          return
        }
        if (isMeta && e.key === 'i') {
          // Italic: wrap selection in _..._
          e.preventDefault()
          const ta = textareaRefs.current[currentId]
          if (!ta) return
          const { selectionStart: ss, selectionEnd: se, value } = ta
          const selected = value.slice(ss, se)
          const newVal = value.slice(0, ss) + `_${selected}_` + value.slice(se)
          handleChange(currentId, newVal)
          requestAnimationFrame(() => {
            ta.setSelectionRange(ss + 1, se + 1)
            ta.focus()
          })
          return
        }
        if (e.key === 'Tab') {
          e.preventDefault()
          const idx = proseBeatIds.indexOf(currentId)
          const nextIdx = e.shiftKey ? idx - 1 : idx + 1
          const nextId = proseBeatIds[nextIdx]
          if (nextId) {
            textareaRefs.current[nextId]?.focus()
          }
        }
      },
      [proseBeatIds, handleChange],
    )

    // ── Stats ──────────────────────────────────────────────────────────────────

    const totalWords = Object.values(prose).reduce((acc, text) => {
      if (!text) return acc
      return acc + text.split(/\s+/).filter(Boolean).length
    }, 0)

    const dirtyCount = Object.values(dirty).filter(Boolean).length

    // ── Grouping ───────────────────────────────────────────────────────────────

    // GP1 points serve as section headers; GP2/GP3 are prose beats grouped by parentId (GP1)
    const sections = beats.filter((b) => b.grainLevel === 1)
    const proseBeats = beats.filter((b) => b.grainLevel !== 1)

    const grouped = new Map<string, ScriptBeat[]>()
    for (const beat of proseBeats) {
      const key = beat.parentId ?? 'ungrouped'
      if (!grouped.has(key)) grouped.set(key, [])
      grouped.get(key)!.push(beat)
    }

    // Beats that have no GP1 parent go into an ungrouped fallback section
    const ungroupedBeats = grouped.get('ungrouped') ?? []

    // ── Render helpers ─────────────────────────────────────────────────────────

    const renderBeat = (beat: ScriptBeat, globalIndex: number) => {
      const beatProse = prose[beat.id] ?? ''
      const isDirty = dirty[beat.id] ?? false
      const isSaving = saving[beat.id] ?? false
      const isSaved = saved[beat.id] ?? false
      const isGP3 = beat.grainLevel === 3
      const isFocused = focusHighlight === beat.id
      const blockBg = globalIndex % 2 === 0 ? 'bg-[#0a0a0a]' : 'bg-[#0e0e0e]'

      const lineBreaks = (beatProse.match(/\n/g) ?? []).length
      const wrapLines = Math.ceil(beatProse.length / 72)
      const rows = Math.max(3, lineBreaks + wrapLines)

      return (
        <div
          key={beat.id}
          ref={(el) => { beatRefs.current[beat.id] = el }}
          className={[
            'group transition-all duration-300',
            blockBg,
            isGP3 ? 'pl-8' : '',
            isFocused
              ? 'ring-1 ring-inset ring-green-500/40 rounded-sm'
              : '',
          ].join(' ')}
        >
          {/* Beat header */}
          <div className="flex items-center justify-between px-6 pt-4 pb-1.5">
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-[10px] font-mono text-gray-700 tabular-nums shrink-0">
                {String(globalIndex + 1).padStart(2, '0')}
              </span>
              <span className="text-[10px] text-gray-600 uppercase tracking-widest shrink-0">
                {beat.pointType ?? (isGP3 ? 'Frame' : 'Beat')}
              </span>
              {beat.title && (
                <>
                  <span className="text-gray-800 text-[10px] shrink-0">·</span>
                  <span className="text-xs text-gray-500 italic truncate">{beat.title}</span>
                </>
              )}
              {/* Entity presence tags */}
              {beat.entityPresence && beat.entityPresence.length > 0 && (
                <div className="flex items-center gap-1 ml-1">
                  {beat.entityPresence.filter(e => e.entityType === 'location').slice(0, 1).map((ep) => (
                    <span key={ep.entityId} className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] border ${ENTITY_TAG_STYLES[ep.entityType] || 'border-gray-600 text-gray-400'}`}>
                      <MapPin className="w-2.5 h-2.5" />
                      {ep.name}
                    </span>
                  ))}
                  {beat.entityPresence.filter(e => e.entityType === 'character').slice(0, 3).map((ep) => (
                    <span key={ep.entityId} className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] border ${ENTITY_TAG_STYLES[ep.entityType] || 'border-gray-600 text-gray-400'}`}>
                      <User className="w-2.5 h-2.5" />
                      {ep.name}
                    </span>
                  ))}
                  {beat.entityPresence.filter(e => e.entityType === 'character').length > 3 && (
                    <span className="text-[9px] text-gray-600">+{beat.entityPresence.filter(e => e.entityType === 'character').length - 3}</span>
                  )}
                </div>
              )}
            </div>
            <div className="flex items-center gap-1.5 shrink-0 ml-2">
              {isSaving && <Loader2 className="w-3 h-3 text-gray-600 animate-spin" />}
              {isSaved && !isDirty && <CheckCircle2 className="w-3 h-3 text-green-700" />}
              {isDirty && !isSaving && (
                <span className="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0" title="Unsaved changes" />
              )}
            </div>
          </div>

          {/* Editable prose area */}
          <div className="px-6 pb-5">
            <textarea
              ref={(el) => { textareaRefs.current[beat.id] = el }}
              value={beatProse}
              rows={rows}
              onChange={(e) => handleChange(beat.id, e.target.value)}
              onBlur={() => handleBlur(beat.id)}
              onKeyDown={(e) => handleKeyDown(e, beat.id)}
              placeholder={`Write beat ${globalIndex + 1}…`}
              className="w-full bg-transparent text-sm text-gray-300 leading-relaxed resize-none outline-none placeholder:text-gray-700 focus:text-white transition-colors font-normal"
              spellCheck
            />
          </div>
        </div>
      )
    }

    // ── Guards ─────────────────────────────────────────────────────────────────

    if (!sourceId) {
      return (
        <div className="flex flex-col items-center justify-center h-full gap-3 text-center px-6">
          <AlignLeft className="w-8 h-8 text-gray-700" />
          <p className="text-gray-500 text-sm">No source selected.</p>
          <p className="text-gray-700 text-xs max-w-xs">
            Select a source to view and edit the script.
          </p>
        </div>
      )
    }

    if (loading) {
      return (
        <div className="flex items-center justify-center h-full gap-2 text-gray-600 text-sm">
          <Loader2 className="w-4 h-4 animate-spin" />
          Loading script…
        </div>
      )
    }

    if (error) {
      return (
        <div className="flex flex-col items-center justify-center h-full gap-3 text-center px-6">
          <div className="text-red-400 text-sm">{error}</div>
          <button
            onClick={() => { setError(null); setLoading(true); getScriptView(sourceId!).then(data => { setAllBeats(data); setLoading(false) }).catch((err: unknown) => setError(err instanceof Error ? err.message : 'Failed to load')).finally(() => setLoading(false)) }}
            className="text-xs text-gray-400 hover:text-white border border-[#2a2a2a] rounded px-3 py-1.5 transition-colors"
          >
            Retry
          </button>
        </div>
      )
    }

    // ── Main render ────────────────────────────────────────────────────────────

    let globalBeatIndex = 0

    return (
      <div className="flex flex-col h-full">
        {/* ── Toolbar ── */}
        <div className="flex items-center justify-between px-6 py-2.5 border-b border-[#1a1a1a] shrink-0 bg-[#0a0a0a]">
          <div className="flex items-center gap-4">
            <span className="text-[11px] text-gray-700 tabular-nums">
              {sections.length} section{sections.length !== 1 ? 's' : ''}
            </span>
            <span className="text-[11px] text-gray-700 tabular-nums">
              {proseBeats.length} beat{proseBeats.length !== 1 ? 's' : ''}
            </span>
            <span className="text-[11px] text-gray-700 tabular-nums">
              {totalWords.toLocaleString()} word{totalWords !== 1 ? 's' : ''}
            </span>
            {dirtyCount > 0 && (
              <span className="text-[11px] text-amber-600 tabular-nums">
                {dirtyCount} unsaved
              </span>
            )}
          </div>
          <button
            onClick={handleSaveAll}
            disabled={dirtyCount === 0}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg text-xs text-gray-400 hover:text-white hover:border-gray-600 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <Save className="w-3 h-3" />
            {dirtyCount > 0 ? `Save All (${dirtyCount})` : 'Save All'}
          </button>
        </div>

        {/* ── Beat list ── */}
        <div ref={scrollContainerRef} className="flex-1 overflow-y-auto">
          {proseBeats.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-full gap-3 text-center px-6">
              <AlignLeft className="w-8 h-8 text-gray-700" />
              <p className="text-gray-500 text-sm">No beats yet.</p>
              <p className="text-gray-700 text-xs max-w-xs">
                Run the pipeline to generate beats, or add them manually in the Scripts view.
              </p>
            </div>
          ) : (
            <div className="max-w-3xl mx-auto w-full">
              {/* Sections with GP1 headers */}
              {sections.map((section, sectionIdx) => {
                const beatsInSection = grouped.get(section.id) ?? []
                return (
                  <div key={section.id}>
                    {/* Section header — sticky, minimal */}
                    <div className="sticky top-0 z-10 bg-[#0a0a0a]/95 backdrop-blur-sm border-b border-[#1a1a1a] px-6 py-3">
                      <div className="flex items-center gap-3">
                        <span className="text-[10px] font-mono text-gray-700 uppercase tracking-widest">
                          Scene
                        </span>
                        <span className="text-sm font-medium text-gray-400">
                          {section.title ?? `Scene ${sectionIdx + 1}`}
                        </span>
                        <span className="text-[10px] text-gray-700">
                          {beatsInSection.length} beat{beatsInSection.length !== 1 ? 's' : ''}
                        </span>
                        {section.entityPresence && section.entityPresence.length > 0 && (
                          <div className="flex items-center gap-1 ml-auto">
                            {section.entityPresence.filter(e => e.entityType === 'location').slice(0, 1).map((ep) => (
                              <span key={ep.entityId} className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] border ${ENTITY_TAG_STYLES.location}`}>
                                <MapPin className="w-2.5 h-2.5" />
                                {ep.name}
                              </span>
                            ))}
                            {section.entityPresence.filter(e => e.entityType === 'character').slice(0, 4).map((ep) => (
                              <span key={ep.entityId} className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] border ${ENTITY_TAG_STYLES.character}`}>
                                {ep.name}
                              </span>
                            ))}
                            {section.entityPresence.filter(e => e.entityType === 'character').length > 4 && (
                              <span className="text-[9px] text-gray-600">+{section.entityPresence.filter(e => e.entityType === 'character').length - 4}</span>
                            )}
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Beats under this section */}
                    <div className="divide-y divide-[#1a1a1a]">
                      {beatsInSection.map((beat) => {
                        const idx = globalBeatIndex++
                        return renderBeat(beat, idx)
                      })}
                    </div>
                  </div>
                )
              })}

              {/* Ungrouped beats (no GP1 parent) */}
              {ungroupedBeats.length > 0 && (
                <div>
                  {sections.length > 0 && (
                    <div className="sticky top-0 z-10 bg-[#0a0a0a]/95 backdrop-blur-sm border-b border-[#1a1a1a] px-6 py-3">
                      <div className="flex items-center gap-3">
                        <span className="text-[10px] font-mono text-gray-700 uppercase tracking-widest">
                          Scene
                        </span>
                        <span className="text-sm font-medium text-gray-400">Unassigned</span>
                        <span className="text-[10px] text-gray-700">
                          {ungroupedBeats.length} beat{ungroupedBeats.length !== 1 ? 's' : ''}
                        </span>
                      </div>
                    </div>
                  )}
                  <div className="divide-y divide-[#1a1a1a]">
                    {ungroupedBeats.map((beat) => {
                      const idx = globalBeatIndex++
                      return renderBeat(beat, idx)
                    })}
                  </div>
                </div>
              )}

              {/* Bottom spacer */}
              <div className="h-24 bg-[#0a0a0a]" />
            </div>
          )}
        </div>
      </div>
    )
  }
)

ScriptView.displayName = 'ScriptView'
export default ScriptView
