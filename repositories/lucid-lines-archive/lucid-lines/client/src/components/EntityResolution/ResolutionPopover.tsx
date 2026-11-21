/**
 * ENTITY RESOLUTION — INLINE POPOVER
 *
 * When auto-tagger detects an unknown proper noun (confidence < 0.5),
 * a gray "?" pill tag appears after the word. Clicking the pill opens
 * this popover anchored to the pill position.
 *
 * Resolution paths:
 *  1. Assign — pick a fuzzy-matched existing entity -> gray pill -> colored pill
 *  2. Quick Create — stub a new entity (name+type) -> gray pill -> colored pill
 *  3. Ignore — add word to scene ignore list -> pill removed
 *
 * Uses @floating-ui/react for positioning relative to the entity pill widget.
 */

import React, { useRef, useState, useEffect } from 'react'
import {
  useFloating,
  offset,
  flip,
  shift,
  autoUpdate,
} from '@floating-ui/react'
import { Search, UserPlus, MapPin, Box, Globe, X, Check } from 'lucide-react'

// ============================================================
// TYPES
// ============================================================

export type EntityType = 'character' | 'location' | 'prop' | 'world'

export interface FuzzyMatch {
  entityId: string
  name: string
  type: EntityType
  matchScore: number // 0..1
}

export interface ResolutionPopoverProps {
  /** The unknown word detected by the auto-tagger */
  word: string
  /** Bounding rect of the squiggled word in the editor viewport */
  position: DOMRect
  /** Fuzzy match suggestions from the entity index */
  fuzzyMatches: FuzzyMatch[]
  /** Assign word to an existing entity */
  onAssign: (entityId: string) => void
  /** Quick-create a new entity stub with just name + type */
  onQuickCreate: (name: string, type: EntityType) => void
  /** Add word to scene ignore list */
  onIgnore: (word: string) => void
  /** Close popover without action */
  onClose: () => void
}

// ============================================================
// TYPE METADATA
// ============================================================

const TYPE_META: Record<EntityType, { label: string; icon: React.ReactNode; shortCode: string }> = {
  character: { label: 'Character', icon: <UserPlus size={14} />, shortCode: 'chr' },
  location:  { label: 'Location',  icon: <MapPin size={14} />,   shortCode: 'loc' },
  prop:      { label: 'Prop',      icon: <Box size={14} />,      shortCode: 'prp' },
  world:     { label: 'World Detail', icon: <Globe size={14} />,  shortCode: 'wld' },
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

export default function ResolutionPopover({
  word,
  position,
  fuzzyMatches,
  onAssign,
  onQuickCreate,
  onIgnore,
  onClose,
}: ResolutionPopoverProps) {
  const [hoveredMatch, setHoveredMatch] = useState<string | null>(null)

  // Virtual reference element anchored to the squiggle's DOMRect
  const virtualRef = useRef({
    getBoundingClientRect: () => position,
  })

  // Update virtual ref when position changes
  useEffect(() => {
    virtualRef.current = { getBoundingClientRect: () => position }
  }, [position])

  const { refs, floatingStyles } = useFloating({
    elements: { reference: virtualRef.current as any },
    placement: 'bottom-start',
    middleware: [offset(8), flip(), shift({ padding: 12 })],
    whileElementsMounted: autoUpdate,
  })

  // Keyboard: Escape closes
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [onClose])

  const sortedMatches = [...fuzzyMatches].sort((a, b) => b.matchScore - a.matchScore)

  return (
    <div
      ref={refs.setFloating}
      style={floatingStyles}
      className="z-50 w-[320px] rounded-lg border border-[#1a1a1a] bg-[#0a0a0a] shadow-2xl shadow-black/60"
      onClick={(e) => e.stopPropagation()}
    >
      {/* ---- Header ---- */}
      <div className="flex items-center justify-between border-b border-[#1a1a1a] px-3 py-2">
        <div className="flex items-center gap-2">
          <Search size={14} className="text-gray-500" />
          <span className="text-sm font-medium text-gray-200">{word}</span>
        </div>
        <button
          onClick={onClose}
          className="rounded p-0.5 text-gray-500 transition-colors hover:bg-[#1a1a1a] hover:text-gray-300"
        >
          <X size={14} />
        </button>
      </div>

      {/* ---- Fuzzy Matches ---- */}
      {sortedMatches.length > 0 && (
        <div className="max-h-[200px] overflow-y-auto border-b border-[#1a1a1a]">
          <div className="px-3 py-1.5">
            <span className="text-[10px] font-medium uppercase tracking-wider text-gray-600">
              Suggestions
            </span>
          </div>
          {sortedMatches.map((match) => {
            const pct = Math.round(match.matchScore * 100)
            const meta = TYPE_META[match.type]
            const isHovered = hoveredMatch === match.entityId
            return (
              <button
                key={match.entityId}
                onClick={() => onAssign(match.entityId)}
                onMouseEnter={() => setHoveredMatch(match.entityId)}
                onMouseLeave={() => setHoveredMatch(null)}
                className={`
                  flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm transition-colors
                  ${isHovered ? 'bg-green-500/10' : 'hover:bg-[#111]'}
                `}
              >
                <span className={`${TYPE_COLORS[match.type]} flex-shrink-0`}>
                  {meta.icon}
                </span>
                <span className="flex-1 truncate text-gray-300">
                  <span className="text-gray-500">[{meta.shortCode}:{match.entityId.slice(-4)}]</span>{' '}
                  {match.name}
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
                {isHovered && (
                  <Check size={12} className="flex-shrink-0 text-green-500" />
                )}
              </button>
            )
          })}
        </div>
      )}

      {/* ---- Quick Create Buttons ---- */}
      <div className="border-b border-[#1a1a1a] px-3 py-2">
        <span className="mb-1.5 block text-[10px] font-medium uppercase tracking-wider text-gray-600">
          Quick Create
        </span>
        <div className="flex flex-wrap gap-1.5">
          {(Object.keys(TYPE_META) as EntityType[]).map((type) => {
            const meta = TYPE_META[type]
            return (
              <button
                key={type}
                onClick={() => onQuickCreate(word, type)}
                className={`
                  flex items-center gap-1 rounded-md border border-[#1a1a1a] px-2 py-1 text-xs
                  transition-colors hover:border-green-500/30 hover:bg-green-500/5
                  ${TYPE_COLORS[type]}
                `}
              >
                {meta.icon}
                <span>+ {meta.label}</span>
              </button>
            )
          })}
        </div>
      </div>

      {/* ---- Ignore Button ---- */}
      <div className="px-3 py-2">
        <button
          onClick={() => onIgnore(word)}
          className="
            w-full rounded-md border border-[#1a1a1a] px-2 py-1.5 text-xs text-gray-500
            transition-colors hover:border-gray-600 hover:bg-[#111] hover:text-gray-400
          "
        >
          Ignore — not an entity
        </button>
      </div>
    </div>
  )
}
