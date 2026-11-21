/**
 * ENTITY RESOLUTION — SWEEP PANEL
 *
 * Batch resolution panel (right pane) for deferred resolution of
 * all pending unknowns in the current CP1.
 *
 * Workflow:
 *  - Shows count of unresolved entities in the header
 *  - Each item displays the surrounding sentence for context
 *  - Same resolution options as ResolutionPopover (assign, quick create, ignore)
 *  - Auto-advances to next unresolved after each resolution
 *  - Keyboard shortcuts for rapid sweep-through
 *  - Shows "All resolved" when empty
 *
 * Keyboard shortcuts:
 *  Cmd+1 = Character | Cmd+2 = Location | Cmd+3 = Prop
 *  Enter = Accept top match | Backspace = Ignore
 */

import React, { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Zap,
  CheckCircle2,
  UserPlus,
  MapPin,
  Box,
  Globe,
  Check,
  ChevronDown,
  ChevronUp,
  Keyboard,
} from 'lucide-react'

// ============================================================
// TYPES
// ============================================================

export type EntityType = 'character' | 'location' | 'prop' | 'world'

export interface FuzzyMatch {
  entityId: string
  name: string
  type: EntityType
  matchScore: number
}

export interface UnresolvedEntity {
  /** Unique key for this unresolved item */
  id: string
  /** The unknown word */
  word: string
  /** Surrounding sentence for context (word highlighted with <mark>) */
  contextSentence: string
  /** Position in the document (for navigation) */
  docPosition: number
  /** Fuzzy match suggestions */
  fuzzyMatches: FuzzyMatch[]
}

export interface ResolveAction {
  type: 'assign' | 'create' | 'ignore'
  unresolvedId: string
  /** Set when type='assign' */
  entityId?: string
  /** Set when type='create' */
  newEntityName?: string
  newEntityType?: EntityType
}

export interface SweepPanelProps {
  /** All unresolved entities in current CP1 */
  unresolvedEntities: UnresolvedEntity[]
  /** Called when an entity is resolved (assign, create, or ignore) */
  onResolve: (action: ResolveAction) => void
  /** Navigate editor to the next unresolved entity position */
  onNavigateToNext: (docPosition: number) => void
}

// ============================================================
// TYPE METADATA
// ============================================================

const TYPE_META: Record<EntityType, { label: string; icon: React.ReactNode; shortCode: string; shortcut: string }> = {
  character: { label: 'Character', icon: <UserPlus size={14} />, shortCode: 'chr', shortcut: '1' },
  location:  { label: 'Location',  icon: <MapPin size={14} />,   shortCode: 'loc', shortcut: '2' },
  prop:      { label: 'Prop',      icon: <Box size={14} />,      shortCode: 'prp', shortcut: '3' },
  world:     { label: 'World Detail', icon: <Globe size={14} />,  shortCode: 'wld', shortcut: '4' },
}

const TYPE_COLORS: Record<EntityType, string> = {
  character: 'text-green-400',
  location:  'text-orange-400',
  prop:      'text-yellow-400',
  world:     'text-blue-400',
}

// ============================================================
// COMPONENT
// ============================================================

export default function SweepPanel({
  unresolvedEntities,
  onResolve,
  onNavigateToNext,
}: SweepPanelProps) {
  const [currentIndex, setCurrentIndex] = useState(0)
  const [showShortcuts, setShowShortcuts] = useState(false)

  const remaining = unresolvedEntities.length
  const current = unresolvedEntities[currentIndex] ?? null

  // Clamp index when list shrinks
  useEffect(() => {
    if (currentIndex >= remaining) {
      setCurrentIndex(Math.max(0, remaining - 1))
    }
  }, [remaining, currentIndex])

  // Navigate editor to current entity position
  useEffect(() => {
    if (current) {
      onNavigateToNext(current.docPosition)
    }
  }, [current?.id])

  // Advance to next after resolution
  const handleResolve = useCallback(
    (action: ResolveAction) => {
      onResolve(action)
      // Parent will remove from list, index auto-clamps via effect
    },
    [onResolve],
  )

  const handleAssign = useCallback(
    (entityId: string) => {
      if (!current) return
      handleResolve({ type: 'assign', unresolvedId: current.id, entityId })
    },
    [current, handleResolve],
  )

  const handleQuickCreate = useCallback(
    (type: EntityType) => {
      if (!current) return
      handleResolve({
        type: 'create',
        unresolvedId: current.id,
        newEntityName: current.word,
        newEntityType: type,
      })
    },
    [current, handleResolve],
  )

  const handleIgnore = useCallback(() => {
    if (!current) return
    handleResolve({ type: 'ignore', unresolvedId: current.id })
  }, [current, handleResolve])

  // Keyboard shortcuts
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (!current) return
      const isMeta = e.metaKey || e.ctrlKey

      // Cmd+1..4 = quick create by type
      if (isMeta && e.key === '1') { e.preventDefault(); handleQuickCreate('character'); return }
      if (isMeta && e.key === '2') { e.preventDefault(); handleQuickCreate('location'); return }
      if (isMeta && e.key === '3') { e.preventDefault(); handleQuickCreate('prop'); return }
      if (isMeta && e.key === '4') { e.preventDefault(); handleQuickCreate('world'); return }

      // Enter = accept top match
      if (e.key === 'Enter' && !isMeta) {
        e.preventDefault()
        const topMatch = [...current.fuzzyMatches].sort((a, b) => b.matchScore - a.matchScore)[0]
        if (topMatch) handleAssign(topMatch.entityId)
        return
      }

      // Backspace = ignore
      if (e.key === 'Backspace' && !isMeta) {
        e.preventDefault()
        handleIgnore()
        return
      }

      // Arrow down/up = navigate items
      if (e.key === 'ArrowDown') {
        e.preventDefault()
        setCurrentIndex((i) => Math.min(i + 1, remaining - 1))
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault()
        setCurrentIndex((i) => Math.max(i - 1, 0))
      }
    }

    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [current, remaining, handleQuickCreate, handleAssign, handleIgnore])

  // Sorted matches for current item
  const sortedMatches = useMemo(() => {
    if (!current) return []
    return [...current.fuzzyMatches].sort((a, b) => b.matchScore - a.matchScore)
  }, [current])

  // ---- All Resolved State ----
  if (remaining === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 bg-[#0a0a0a] px-6">
        <CheckCircle2 size={40} className="text-green-500" />
        <p className="text-sm font-medium text-gray-300">All resolved</p>
        <p className="text-xs text-gray-600">No unresolved entities in this CP</p>
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col bg-[#0a0a0a]">
      {/* ---- Header ---- */}
      <div className="flex items-center justify-between border-b border-[#1a1a1a] px-4 py-3">
        <div className="flex items-center gap-2">
          <Zap size={16} className="text-yellow-400" />
          <span className="text-sm font-semibold text-gray-200">
            {remaining} Unresolved
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-gray-600">
            {currentIndex + 1} / {remaining}
          </span>
          <button
            onClick={() => setShowShortcuts((v) => !v)}
            className="rounded p-1 text-gray-600 transition-colors hover:bg-[#1a1a1a] hover:text-gray-400"
            title="Keyboard shortcuts"
          >
            <Keyboard size={14} />
          </button>
        </div>
      </div>

      {/* ---- Shortcuts Help (collapsible) ---- */}
      {showShortcuts && (
        <div className="border-b border-[#1a1a1a] bg-[#0d0d0d] px-4 py-2">
          <div className="grid grid-cols-2 gap-1 text-[11px]">
            <span className="text-gray-500"><kbd className="rounded bg-[#1a1a1a] px-1 py-0.5 font-mono text-gray-400">Cmd+1</kbd> Character</span>
            <span className="text-gray-500"><kbd className="rounded bg-[#1a1a1a] px-1 py-0.5 font-mono text-gray-400">Cmd+2</kbd> Location</span>
            <span className="text-gray-500"><kbd className="rounded bg-[#1a1a1a] px-1 py-0.5 font-mono text-gray-400">Cmd+3</kbd> Prop</span>
            <span className="text-gray-500"><kbd className="rounded bg-[#1a1a1a] px-1 py-0.5 font-mono text-gray-400">Enter</kbd> Top match</span>
            <span className="text-gray-500"><kbd className="rounded bg-[#1a1a1a] px-1 py-0.5 font-mono text-gray-400">Bksp</kbd> Ignore</span>
            <span className="text-gray-500"><kbd className="rounded bg-[#1a1a1a] px-1 py-0.5 font-mono text-gray-400">&darr; &uarr;</kbd> Navigate</span>
          </div>
        </div>
      )}

      {/* ---- Current Entity ---- */}
      <div className="flex-1 overflow-y-auto">
        {current && (
          <div className="border-b border-[#1a1a1a] px-4 py-3">
            {/* Word */}
            <div className="mb-2 flex items-center gap-2">
              <span className="text-base font-semibold text-gray-100">{current.word}</span>
            </div>

            {/* Context Sentence */}
            <div className="mb-3 rounded-md border border-[#1a1a1a] bg-[#0d0d0d] px-3 py-2">
              <p
                className="text-xs leading-relaxed text-gray-400 [&>mark]:rounded [&>mark]:bg-yellow-500/20 [&>mark]:px-0.5 [&>mark]:text-yellow-300"
                dangerouslySetInnerHTML={{ __html: current.contextSentence }}
              />
            </div>

            {/* Fuzzy Matches */}
            {sortedMatches.length > 0 && (
              <div className="mb-3">
                <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-gray-600">
                  Suggestions
                </span>
                <div className="space-y-0.5">
                  {sortedMatches.map((match, idx) => {
                    const pct = Math.round(match.matchScore * 100)
                    const meta = TYPE_META[match.type]
                    return (
                      <button
                        key={match.entityId}
                        onClick={() => handleAssign(match.entityId)}
                        className={`
                          flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm
                          transition-colors hover:bg-green-500/10
                          ${idx === 0 ? 'border border-green-500/20 bg-green-500/5' : ''}
                        `}
                      >
                        <span className={`flex-shrink-0 ${TYPE_COLORS[match.type]}`}>
                          {meta.icon}
                        </span>
                        <span className="flex-1 truncate text-gray-300">
                          <span className="text-gray-500">[{meta.shortCode}]</span> {match.name}
                        </span>
                        <span
                          className={`
                            flex-shrink-0 rounded px-1.5 py-0.5 text-[11px] font-mono
                            ${pct >= 90 ? 'bg-green-500/15 text-green-400' : ''}
                            ${pct >= 70 && pct < 90 ? 'bg-yellow-500/15 text-yellow-400' : ''}
                            ${pct < 70 ? 'bg-gray-500/15 text-gray-500' : ''}
                          `}
                        >
                          {pct}%
                        </span>
                        {idx === 0 && (
                          <span className="text-[10px] text-gray-600">Enter</span>
                        )}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}

            {/* Quick Create */}
            <div className="mb-3">
              <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-gray-600">
                Quick Create
              </span>
              <div className="flex flex-wrap gap-1.5">
                {(Object.keys(TYPE_META) as EntityType[]).map((type) => {
                  const meta = TYPE_META[type]
                  return (
                    <button
                      key={type}
                      onClick={() => handleQuickCreate(type)}
                      className={`
                        flex items-center gap-1 rounded-md border border-[#1a1a1a] px-2 py-1 text-xs
                        transition-colors hover:border-green-500/30 hover:bg-green-500/5
                        ${TYPE_COLORS[type]}
                      `}
                    >
                      {meta.icon}
                      <span>+ {meta.label}</span>
                      <kbd className="ml-1 rounded bg-[#1a1a1a] px-1 py-0.5 font-mono text-[10px] text-gray-600">
                        {meta.shortcut}
                      </kbd>
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Ignore */}
            <button
              onClick={handleIgnore}
              className="
                w-full rounded-md border border-[#1a1a1a] px-2 py-1.5 text-xs text-gray-500
                transition-colors hover:border-gray-600 hover:bg-[#111] hover:text-gray-400
              "
            >
              Ignore — not an entity
              <kbd className="ml-2 rounded bg-[#1a1a1a] px-1 py-0.5 font-mono text-[10px] text-gray-600">
                Bksp
              </kbd>
            </button>
          </div>
        )}

        {/* ---- Remaining Items Preview ---- */}
        {remaining > 1 && (
          <div className="px-4 py-2">
            <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-gray-600">
              Queue
            </span>
            {unresolvedEntities.map((entity, idx) => {
              if (idx === currentIndex) return null
              return (
                <button
                  key={entity.id}
                  onClick={() => setCurrentIndex(idx)}
                  className={`
                    flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs
                    transition-colors hover:bg-[#111]
                    ${idx === currentIndex ? 'bg-[#111] text-gray-200' : 'text-gray-500'}
                  `}
                >
                  <span className="w-4 text-center text-gray-600">{idx + 1}</span>
                  <span className="truncate">{entity.word}</span>
                  {entity.fuzzyMatches.length > 0 && (
                    <span className="flex-shrink-0 text-gray-600">
                      {entity.fuzzyMatches.length} match{entity.fuzzyMatches.length !== 1 ? 'es' : ''}
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        )}
      </div>

      {/* ---- Progress Footer ---- */}
      <div className="border-t border-[#1a1a1a] px-4 py-2">
        <div className="h-1 w-full overflow-hidden rounded-full bg-[#1a1a1a]">
          <div
            className="h-full rounded-full bg-green-500/60 transition-all duration-300"
            style={{ width: `${remaining > 0 ? ((currentIndex) / remaining) * 100 : 100}%` }}
          />
        </div>
      </div>
    </div>
  )
}
