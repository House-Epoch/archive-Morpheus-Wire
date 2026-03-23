/**
 * ENTITY MERGE — SIDE-BY-SIDE MERGE MODAL
 *
 * Full-screen overlay for merging duplicate entities.
 *
 * Layout:
 *  - Two columns: Entity A vs Entity B
 *  - "Make Primary" button on each column (selected gets green outline)
 *  - Sub-entry review with checkboxes (defaults ON)
 *  - Conflicting sub-entries highlighted in yellow — user picks which value
 *  - Auto-alias: secondary entity name becomes alias (aliasType='alter_ego')
 *  - Impact warning: "N beats will be repointed"
 *  - Footer: [Cancel] [Confirm Merge]
 */

import React, { useState, useMemo, useCallback, useEffect } from 'react'
import {
  X,
  GitMerge,
  Crown,
  AlertTriangle,
  CheckSquare,
  Square,
  ArrowRight,
  Zap,
} from 'lucide-react'

// ============================================================
// TYPES
// ============================================================

export type EntityType = 'character' | 'location' | 'prop' | 'world'

export interface SubEntry {
  id: string
  key: string
  value: string
  scope?: string
  source?: 'manual' | 'inferred'
}

export interface MergeEntity {
  id: string
  name: string
  type: EntityType
  aliases?: string[]
  subEntries: SubEntry[]
  /** Number of beats referencing this entity */
  beatCount: number
}

export interface EntityMergeModalProps {
  entityA: MergeEntity
  entityB: MergeEntity
  /** Called when merge is confirmed */
  onConfirm: (primaryId: string, selectedSubEntries: string[]) => void
  /** Called when modal is cancelled */
  onCancel: () => void
}

// ============================================================
// HELPERS
// ============================================================

const TYPE_COLORS: Record<EntityType, { badge: string; border: string }> = {
  character: { badge: 'bg-green-500/15 text-green-400 border-green-500/30', border: 'border-green-500/40' },
  location:  { badge: 'bg-orange-500/15 text-orange-400 border-orange-500/30', border: 'border-orange-500/40' },
  prop:      { badge: 'bg-yellow-500/15 text-yellow-400 border-yellow-500/30', border: 'border-yellow-500/40' },
  world:     { badge: 'bg-blue-500/15 text-blue-400 border-blue-500/30', border: 'border-blue-500/40' },
}

/** Find sub-entries that share the same key but have different values. */
function findConflicts(a: SubEntry[], b: SubEntry[]): Set<string> {
  const conflicts = new Set<string>()
  const bByKey = new Map(b.map((s) => [s.key, s]))
  for (const entry of a) {
    const counterpart = bByKey.get(entry.key)
    if (counterpart && counterpart.value !== entry.value) {
      conflicts.add(entry.key)
    }
  }
  return conflicts
}

// ============================================================
// COMPONENT
// ============================================================

export default function EntityMergeModal({
  entityA,
  entityB,
  onConfirm,
  onCancel,
}: EntityMergeModalProps) {
  const [primaryId, setPrimaryId] = useState<string>(entityA.id)
  const [selectedSubEntries, setSelectedSubEntries] = useState<Set<string>>(() => {
    // Default: all sub-entries selected
    const all = new Set<string>()
    entityA.subEntries.forEach((s) => all.add(s.id))
    entityB.subEntries.forEach((s) => all.add(s.id))
    return all
  })

  // For conflicting keys, track which side the user picked
  const [conflictPicks, setConflictPicks] = useState<Record<string, 'a' | 'b'>>({})

  const conflictingKeys = useMemo(
    () => findConflicts(entityA.subEntries, entityB.subEntries),
    [entityA.subEntries, entityB.subEntries],
  )

  const primary = primaryId === entityA.id ? entityA : entityB
  const secondary = primaryId === entityA.id ? entityB : entityA
  const totalImpactedBeats = entityA.beatCount + entityB.beatCount

  // Toggle sub-entry selection
  const toggleSubEntry = useCallback((id: string) => {
    setSelectedSubEntries((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }, [])

  // Pick a side for a conflicting key
  const pickConflict = useCallback((key: string, side: 'a' | 'b') => {
    setConflictPicks((prev) => ({ ...prev, [key]: side }))
    // Ensure the picked entry is selected, unpick the other
    const pickEntry = side === 'a'
      ? entityA.subEntries.find((s) => s.key === key)
      : entityB.subEntries.find((s) => s.key === key)
    const unpickEntry = side === 'a'
      ? entityB.subEntries.find((s) => s.key === key)
      : entityA.subEntries.find((s) => s.key === key)
    setSelectedSubEntries((prev) => {
      const next = new Set(prev)
      if (pickEntry) next.add(pickEntry.id)
      if (unpickEntry) next.delete(unpickEntry.id)
      return next
    })
  }, [entityA.subEntries, entityB.subEntries])

  // Keyboard: Escape closes
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onCancel()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [onCancel])

  const handleConfirm = () => {
    onConfirm(primaryId, Array.from(selectedSubEntries))
  }

  // Check if all conflicts have been resolved
  const unresolvedConflicts = [...conflictingKeys].filter((k) => !conflictPicks[k])
  const canConfirm = unresolvedConflicts.length === 0

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="flex h-[90vh] w-[90vw] max-w-5xl flex-col rounded-xl border border-[#1a1a1a] bg-[#0a0a0a] shadow-2xl">
        {/* ---- Header ---- */}
        <div className="flex items-center justify-between border-b border-[#1a1a1a] px-6 py-4">
          <div className="flex items-center gap-3">
            <GitMerge size={20} className="text-green-500" />
            <h2 className="text-base font-semibold text-gray-200">Merge Entities</h2>
          </div>
          <button
            onClick={onCancel}
            className="rounded p-1 text-gray-500 transition-colors hover:bg-[#1a1a1a] hover:text-gray-300"
          >
            <X size={18} />
          </button>
        </div>

        {/* ---- Body: Side-by-Side Columns ---- */}
        <div className="flex flex-1 gap-0 overflow-hidden">
          {/* Column renderer */}
          {[entityA, entityB].map((entity, colIdx) => {
            const side = colIdx === 0 ? 'a' : 'b'
            const isPrimary = entity.id === primaryId
            const colors = TYPE_COLORS[entity.type]

            return (
              <div
                key={entity.id}
                className={`
                  flex flex-1 flex-col overflow-y-auto border-r border-[#1a1a1a] last:border-r-0
                  ${isPrimary ? 'bg-green-500/[0.02]' : ''}
                `}
              >
                {/* Column Header */}
                <div className={`
                  sticky top-0 z-10 border-b px-5 py-4 backdrop-blur-sm
                  ${isPrimary ? 'border-green-500/30 bg-green-500/[0.04]' : 'border-[#1a1a1a] bg-[#0a0a0a]/95'}
                `}>
                  <div className="mb-2 flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <h3 className="text-lg font-bold text-gray-100">{entity.name}</h3>
                      <span className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${colors.badge}`}>
                        {entity.type}
                      </span>
                    </div>
                    {isPrimary && (
                      <span className="flex items-center gap-1 rounded-full bg-green-500/15 px-2 py-0.5 text-[11px] font-medium text-green-400">
                        <Crown size={12} /> Primary
                      </span>
                    )}
                  </div>

                  <button
                    onClick={() => setPrimaryId(entity.id)}
                    disabled={isPrimary}
                    className={`
                      w-full rounded-lg border px-3 py-1.5 text-xs font-medium transition-all
                      ${isPrimary
                        ? 'cursor-default border-green-500/40 bg-green-500/10 text-green-400'
                        : 'border-[#1a1a1a] text-gray-500 hover:border-green-500/30 hover:bg-green-500/5 hover:text-green-400'
                      }
                    `}
                  >
                    {isPrimary ? 'Primary Entity' : 'Make Primary'}
                  </button>

                  {/* Entity stats */}
                  <div className="mt-2 flex items-center gap-3 text-[11px] text-gray-600">
                    <span>{entity.beatCount} beat{entity.beatCount !== 1 ? 's' : ''}</span>
                    <span>{entity.subEntries.length} sub-entr{entity.subEntries.length !== 1 ? 'ies' : 'y'}</span>
                    {entity.aliases && entity.aliases.length > 0 && (
                      <span>{entity.aliases.length} alias{entity.aliases.length !== 1 ? 'es' : ''}</span>
                    )}
                  </div>
                </div>

                {/* Aliases */}
                {entity.aliases && entity.aliases.length > 0 && (
                  <div className="border-b border-[#1a1a1a] px-5 py-2">
                    <span className="text-[10px] font-medium uppercase tracking-wider text-gray-600">Aliases</span>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {entity.aliases.map((alias) => (
                        <span key={alias} className="rounded bg-[#1a1a1a] px-2 py-0.5 text-xs text-gray-400">
                          {alias}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {/* Auto-alias notice for secondary */}
                {!isPrimary && (
                  <div className="border-b border-[#1a1a1a] bg-blue-500/[0.03] px-5 py-2">
                    <div className="flex items-center gap-1.5 text-[11px] text-blue-400">
                      <ArrowRight size={12} />
                      <span>"{entity.name}" will become an alter_ego alias on {primary.name}</span>
                    </div>
                  </div>
                )}

                {/* Sub-entries */}
                <div className="px-5 py-3">
                  <span className="mb-2 block text-[10px] font-medium uppercase tracking-wider text-gray-600">
                    Sub-Entries
                  </span>
                  {entity.subEntries.length === 0 && (
                    <p className="text-xs text-gray-600">No sub-entries</p>
                  )}
                  <div className="space-y-1">
                    {entity.subEntries.map((entry) => {
                      const isConflict = conflictingKeys.has(entry.key)
                      const isSelected = selectedSubEntries.has(entry.id)
                      const conflictPick = isConflict ? conflictPicks[entry.key] : null
                      const isPickedSide = conflictPick === side
                      const isUnpickedConflict = isConflict && conflictPick && !isPickedSide

                      return (
                        <div
                          key={entry.id}
                          className={`
                            flex items-start gap-2 rounded-md border px-3 py-2 transition-colors
                            ${isConflict && !conflictPick
                              ? 'border-yellow-500/30 bg-yellow-500/[0.05]'
                              : isUnpickedConflict
                                ? 'border-[#1a1a1a] bg-[#0a0a0a] opacity-40'
                                : isSelected
                                  ? 'border-[#1a1a1a] bg-[#0d0d0d]'
                                  : 'border-[#1a1a1a] bg-[#0a0a0a] opacity-40'
                            }
                          `}
                        >
                          {/* Checkbox (only for non-conflict entries) */}
                          {!isConflict ? (
                            <button
                              onClick={() => toggleSubEntry(entry.id)}
                              className="mt-0.5 flex-shrink-0 text-gray-500 hover:text-green-400"
                            >
                              {isSelected
                                ? <CheckSquare size={14} className="text-green-500" />
                                : <Square size={14} />
                              }
                            </button>
                          ) : (
                            <button
                              onClick={() => pickConflict(entry.key, side as 'a' | 'b')}
                              className={`
                                mt-0.5 flex-shrink-0 rounded-full border-2 p-0.5 transition-colors
                                ${isPickedSide
                                  ? 'border-green-500 bg-green-500'
                                  : 'border-yellow-500/50 hover:border-yellow-400'
                                }
                              `}
                            >
                              <div className={`h-1.5 w-1.5 rounded-full ${isPickedSide ? 'bg-white' : ''}`} />
                            </button>
                          )}

                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="text-xs font-medium text-gray-400">{entry.key}</span>
                              {entry.scope && (
                                <span className="rounded bg-[#1a1a1a] px-1 py-0.5 text-[9px] text-gray-600">
                                  {entry.scope}
                                </span>
                              )}
                              {isConflict && !conflictPick && (
                                <span className="flex items-center gap-0.5 text-[10px] text-yellow-400">
                                  <AlertTriangle size={10} /> conflict
                                </span>
                              )}
                            </div>
                            <p className="mt-0.5 text-sm text-gray-300 break-words">{entry.value}</p>
                            {entry.source && (
                              <span className="mt-0.5 text-[10px] text-gray-600">{entry.source}</span>
                            )}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              </div>
            )
          })}
        </div>

        {/* ---- Footer ---- */}
        <div className="flex items-center justify-between border-t border-[#1a1a1a] px-6 py-4">
          <div className="flex items-center gap-4">
            {/* Impact Warning */}
            <div className="flex items-center gap-2 rounded-lg border border-yellow-500/20 bg-yellow-500/[0.05] px-3 py-1.5">
              <Zap size={14} className="text-yellow-400" />
              <span className="text-xs text-yellow-400">
                {totalImpactedBeats} beat{totalImpactedBeats !== 1 ? 's' : ''} will be repointed
              </span>
            </div>

            {/* Unresolved conflicts warning */}
            {unresolvedConflicts.length > 0 && (
              <div className="flex items-center gap-1.5 text-xs text-yellow-400">
                <AlertTriangle size={14} />
                <span>{unresolvedConflicts.length} conflict{unresolvedConflicts.length !== 1 ? 's' : ''} need resolution</span>
              </div>
            )}
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={onCancel}
              className="rounded-lg border border-[#1a1a1a] px-4 py-2 text-sm text-gray-400 transition-colors hover:bg-[#111] hover:text-gray-300"
            >
              Cancel
            </button>
            <button
              onClick={handleConfirm}
              disabled={!canConfirm}
              className={`
                flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition-all
                ${canConfirm
                  ? 'bg-green-600 text-white hover:bg-green-500'
                  : 'cursor-not-allowed bg-[#1a1a1a] text-gray-600'
                }
              `}
            >
              <GitMerge size={14} />
              Confirm Merge
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
