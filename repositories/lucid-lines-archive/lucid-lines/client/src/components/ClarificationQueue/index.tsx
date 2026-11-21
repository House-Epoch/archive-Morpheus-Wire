/**
 * CLARIFICATION QUEUE — PRE-WRITTEN PROSE REVIEW MODAL
 *
 * Opens when a writer drops or pastes pre-written prose into the Chronograph.
 * The prose must pass through review before being placed in the Thread Matrix.
 *
 * Layout:
 *  - LEFT pane:  Original prose with Opus-detected entities highlighted
 *                and scene boundaries marked
 *  - RIGHT pane: Checklist of decisions per scene:
 *                1. Thread Assignment (dropdown, auto-suggested)
 *                2. Episode Placement (dropdown)
 *                3. Entity Disambiguation (match / new entity)
 *
 * Footer: [Cancel] [Lock In]
 *
 * On "Lock In":
 *  - Creates Outline Blocks from scene summaries -> Thread Matrix
 *  - Block status = COMMITTED (prose already exists)
 *  - GP1 scenes created with extracted beats
 */

import React, { useState, useMemo, useCallback } from 'react'
import {
  X,
  Lock,
  ChevronDown,
  ChevronRight,
  Check,
  Plus,
  Link2,
  AlertTriangle,
} from 'lucide-react'

// ============================================================
// TYPES
// ============================================================

export interface SceneExtraction {
  id: string
  summary: string
  proseRange: { start: number; end: number }
  entities: Array<{
    name: string
    type: string
    matchedEntityId?: string
    matchScore?: number
  }>
  suggestedThreadId?: string
}

export interface EntityExtraction {
  name: string
  type: string
  isNew: boolean
  matchedEntityId?: string
  matchScore?: number
}

export interface ClarificationQueueProps {
  /** The dropped/pasted prose text */
  proseText: string
  /** Opus extraction results */
  extraction: {
    scenes: SceneExtraction[]
    entities: EntityExtraction[]
  }
  /** Available threads for assignment */
  threads: Array<{ id: string; name: string; color: string }>
  /** Available episodes for placement */
  episodes: Array<{ id: string; title: string; ordinal: number }>
  /** Existing entities for disambiguation */
  existingEntities: Array<{ id: string; name: string; type: string }>
  /** Callback on lock-in */
  onLockIn: (decisions: {
    scenes: Array<{
      sceneId: string
      threadId: string
      episodeId: string
      entityMappings: Record<string, string>
    }>
  }) => void
  /** Close modal */
  onCancel: () => void
}

// ============================================================
// CONSTANTS
// ============================================================

const ENTITY_TYPE_COLORS: Record<string, string> = {
  character: 'bg-green-500/20 text-green-400 border-green-500/30',
  location: 'bg-orange-500/20 text-orange-400 border-orange-500/30',
  prop: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30',
  world: 'bg-blue-500/20 text-blue-400 border-blue-500/30',
}

const ENTITY_HIGHLIGHT_COLORS: Record<string, string> = {
  character: 'bg-green-500/15 border-b border-green-500/40',
  location: 'bg-orange-500/15 border-b border-orange-500/40',
  prop: 'bg-yellow-500/15 border-b border-yellow-500/40',
  world: 'bg-blue-500/15 border-b border-blue-500/40',
}

type DisambiguationChoice = 'match' | 'new' | 'unresolved'

interface SceneDecisions {
  threadId: string
  episodeId: string
  entityMappings: Record<string, { choice: DisambiguationChoice; entityId: string }>
}

// ============================================================
// SUB-COMPONENTS
// ============================================================

/** Dropdown styled for the dark theme */
function DarkSelect({
  value,
  onChange,
  options,
  placeholder,
  accentColor,
}: {
  value: string
  onChange: (v: string) => void
  options: Array<{ value: string; label: string; color?: string }>
  placeholder: string
  accentColor?: string
}) {
  return (
    <div className="relative">
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={`
          w-full appearance-none rounded-md border bg-[#111111] px-3 py-2 pr-8
          text-sm text-gray-200 outline-none transition-colors
          focus:ring-1 focus:ring-green-500/50
          ${value ? 'border-green-500/40' : 'border-[#2a2a2a]'}
        `}
        style={accentColor && value ? { borderColor: accentColor } : undefined}
      >
        <option value="" className="text-gray-500">
          {placeholder}
        </option>
        {options.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-500" />
    </div>
  )
}

/** Entity disambiguation row */
function EntityDisambRow({
  detectedName,
  detectedType,
  matchedEntityId,
  matchScore,
  existingEntities,
  choice,
  resolvedEntityId,
  onChoose,
}: {
  detectedName: string
  detectedType: string
  matchedEntityId?: string
  matchScore?: number
  existingEntities: Array<{ id: string; name: string; type: string }>
  choice: DisambiguationChoice
  resolvedEntityId: string
  onChoose: (choice: DisambiguationChoice, entityId: string) => void
}) {
  const matchedEntity = matchedEntityId
    ? existingEntities.find((e) => e.id === matchedEntityId)
    : null

  const scoreLabel = matchScore != null ? `${Math.round(matchScore * 100)}%` : null
  const typeColor = ENTITY_TYPE_COLORS[detectedType] ?? 'bg-gray-500/20 text-gray-400 border-gray-500/30'

  return (
    <div className="rounded-md border border-[#1a1a1a] bg-[#0f0f0f] p-3 space-y-2">
      {/* Detected entity */}
      <div className="flex items-center gap-2 text-sm">
        <span className={`inline-flex items-center rounded px-1.5 py-0.5 text-xs font-medium border ${typeColor}`}>
          {detectedType}
        </span>
        <span className="font-medium text-gray-200">"{detectedName}"</span>
      </div>

      {/* Match suggestion */}
      {matchedEntity && (
        <div className="flex items-center gap-2 text-xs text-gray-400 pl-1">
          <Link2 className="h-3 w-3" />
          <span>
            Possible match: <span className="text-gray-300">{matchedEntity.name}</span>
            {' '}[{matchedEntity.id}]
          </span>
          {scoreLabel && (
            <span className="rounded bg-green-500/10 px-1.5 py-0.5 text-green-400 font-mono">
              {scoreLabel}
            </span>
          )}
        </div>
      )}

      {/* Choices */}
      <div className="flex items-center gap-2 pl-1">
        {matchedEntity && (
          <button
            onClick={() => onChoose('match', matchedEntity.id)}
            className={`
              flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium
              border transition-colors
              ${
                choice === 'match'
                  ? 'bg-green-500/15 text-green-400 border-green-500/40'
                  : 'bg-[#111111] text-gray-400 border-[#2a2a2a] hover:border-green-500/30 hover:text-gray-300'
              }
            `}
          >
            <Check className="h-3 w-3" />
            Yes, same entity
          </button>
        )}
        <button
          onClick={() => onChoose('new', '')}
          className={`
            flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium
            border transition-colors
            ${
              choice === 'new'
                ? 'bg-blue-500/15 text-blue-400 border-blue-500/40'
                : 'bg-[#111111] text-gray-400 border-[#2a2a2a] hover:border-blue-500/30 hover:text-gray-300'
            }
          `}
        >
          <Plus className="h-3 w-3" />
          New Entity
        </button>
      </div>
    </div>
  )
}

// ============================================================
// PROSE RENDERER (LEFT PANE)
// ============================================================

function ProsePane({
  proseText,
  scenes,
  activeSceneId,
  onSelectScene,
}: {
  proseText: string
  scenes: SceneExtraction[]
  activeSceneId: string | null
  onSelectScene: (id: string) => void
}) {
  // Build segments: interleave scene boundaries with prose text
  const segments = useMemo(() => {
    const result: Array<{
      type: 'boundary' | 'prose'
      sceneId?: string
      sceneIndex?: number
      text: string
      entities?: SceneExtraction['entities']
    }> = []

    const sorted = [...scenes].sort((a, b) => a.proseRange.start - b.proseRange.start)

    let cursor = 0
    sorted.forEach((scene, idx) => {
      // Gap before this scene
      if (scene.proseRange.start > cursor) {
        result.push({
          type: 'prose',
          text: proseText.slice(cursor, scene.proseRange.start),
        })
      }

      // Scene boundary marker
      result.push({
        type: 'boundary',
        sceneId: scene.id,
        sceneIndex: idx + 1,
        text: scene.summary,
      })

      // Scene prose
      result.push({
        type: 'prose',
        sceneId: scene.id,
        text: proseText.slice(scene.proseRange.start, scene.proseRange.end),
        entities: scene.entities,
      })

      cursor = scene.proseRange.end
    })

    // Trailing prose
    if (cursor < proseText.length) {
      result.push({
        type: 'prose',
        text: proseText.slice(cursor),
      })
    }

    return result
  }, [proseText, scenes])

  return (
    <div className="h-full overflow-y-auto px-6 py-5 prose-pane custom-scrollbar">
      {segments.map((seg, i) => {
        if (seg.type === 'boundary') {
          const isActive = seg.sceneId === activeSceneId
          return (
            <button
              key={`boundary-${i}`}
              onClick={() => seg.sceneId && onSelectScene(seg.sceneId)}
              className={`
                my-4 flex w-full items-center gap-3 rounded-md border px-4 py-2.5
                text-left text-sm transition-all
                ${
                  isActive
                    ? 'border-green-500/50 bg-green-500/10 text-green-400'
                    : 'border-[#1a1a1a] bg-[#0e0e0e] text-gray-400 hover:border-green-500/30 hover:text-gray-300'
                }
              `}
            >
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-green-500/15 text-xs font-bold text-green-400">
                {seg.sceneIndex}
              </span>
              <span className="truncate">{seg.text}</span>
            </button>
          )
        }

        // Prose segment — highlight entity names inline
        const isSceneProse = !!seg.sceneId
        const isActive = seg.sceneId === activeSceneId

        return (
          <div
            key={`prose-${i}`}
            className={`
              whitespace-pre-wrap font-serif text-sm leading-relaxed
              ${isSceneProse && isActive ? 'text-gray-200' : 'text-gray-400'}
              ${isSceneProse && !isActive ? 'opacity-60' : ''}
            `}
          >
            {seg.entities && seg.entities.length > 0
              ? highlightEntities(seg.text, seg.entities)
              : seg.text}
          </div>
        )
      })}
    </div>
  )
}

/** Highlight entity names within a text string */
function highlightEntities(
  text: string,
  entities: Array<{ name: string; type: string }>,
): React.ReactNode[] {
  if (!entities.length) return [text]

  // Build a regex from all entity names (longest first to avoid partial matches)
  const sorted = [...entities].sort((a, b) => b.name.length - a.name.length)
  const escaped = sorted.map((e) => e.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const pattern = new RegExp(`(${escaped.join('|')})`, 'gi')

  const parts = text.split(pattern)
  const entityMap = new Map(entities.map((e) => [e.name.toLowerCase(), e]))

  return parts.map((part, idx) => {
    const entity = entityMap.get(part.toLowerCase())
    if (entity) {
      const hlClass =
        ENTITY_HIGHLIGHT_COLORS[entity.type] ?? 'bg-gray-500/10 border-b border-gray-500/40'
      return (
        <span key={idx} className={`${hlClass} rounded-sm px-0.5`} title={`${entity.type}: ${entity.name}`}>
          {part}
        </span>
      )
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>
  })
}

// ============================================================
// MAIN COMPONENT
// ============================================================

export default function ClarificationQueue({
  proseText,
  extraction,
  threads,
  episodes,
  existingEntities,
  onLockIn,
  onCancel,
}: ClarificationQueueProps) {
  // Per-scene decisions
  const [decisions, setDecisions] = useState<Record<string, SceneDecisions>>(() => {
    const initial: Record<string, SceneDecisions> = {}
    for (const scene of extraction.scenes) {
      // Build initial entity mappings
      const entityMappings: Record<string, { choice: DisambiguationChoice; entityId: string }> = {}
      for (const ent of scene.entities) {
        if (ent.matchedEntityId && ent.matchScore != null && ent.matchScore >= 0.9) {
          // High-confidence auto-match
          entityMappings[ent.name] = { choice: 'match', entityId: ent.matchedEntityId }
        } else {
          entityMappings[ent.name] = { choice: 'unresolved', entityId: ent.matchedEntityId ?? '' }
        }
      }

      initial[scene.id] = {
        threadId: scene.suggestedThreadId ?? '',
        episodeId: '',
        entityMappings,
      }
    }
    return initial
  })

  const [activeSceneId, setActiveSceneId] = useState<string | null>(
    extraction.scenes[0]?.id ?? null,
  )

  // Expanded scenes in the right pane
  const [expandedScenes, setExpandedScenes] = useState<Set<string>>(
    () => new Set(extraction.scenes.map((s) => s.id)),
  )

  // ---- Updaters ----

  const updateSceneThread = useCallback((sceneId: string, threadId: string) => {
    setDecisions((prev) => ({
      ...prev,
      [sceneId]: { ...prev[sceneId], threadId },
    }))
  }, [])

  const updateSceneEpisode = useCallback((sceneId: string, episodeId: string) => {
    setDecisions((prev) => ({
      ...prev,
      [sceneId]: { ...prev[sceneId], episodeId },
    }))
  }, [])

  const updateEntityChoice = useCallback(
    (sceneId: string, entityName: string, choice: DisambiguationChoice, entityId: string) => {
      setDecisions((prev) => ({
        ...prev,
        [sceneId]: {
          ...prev[sceneId],
          entityMappings: {
            ...prev[sceneId].entityMappings,
            [entityName]: { choice, entityId },
          },
        },
      }))
    },
    [],
  )

  const toggleScene = useCallback((sceneId: string) => {
    setExpandedScenes((prev) => {
      const next = new Set(prev)
      if (next.has(sceneId)) next.delete(sceneId)
      else next.add(sceneId)
      return next
    })
  }, [])

  // ---- Validation ----

  const unresolvedCount = useMemo(() => {
    let count = 0
    for (const scene of extraction.scenes) {
      const d = decisions[scene.id]
      if (!d) continue
      if (!d.threadId) count++
      if (!d.episodeId) count++
      for (const ent of scene.entities) {
        const mapping = d.entityMappings[ent.name]
        if (!mapping || mapping.choice === 'unresolved') count++
      }
    }
    return count
  }, [decisions, extraction.scenes])

  const canLockIn = unresolvedCount === 0

  // ---- Lock In ----

  const handleLockIn = useCallback(() => {
    if (!canLockIn) return

    const sceneDecisions = extraction.scenes.map((scene) => {
      const d = decisions[scene.id]
      const entityMappings: Record<string, string> = {}
      for (const [name, mapping] of Object.entries(d.entityMappings)) {
        if (mapping.choice === 'match' && mapping.entityId) {
          entityMappings[name] = mapping.entityId
        }
        // 'new' entities get empty string — caller creates new entity
      }
      return {
        sceneId: scene.id,
        threadId: d.threadId,
        episodeId: d.episodeId,
        entityMappings,
      }
    })

    onLockIn({ scenes: sceneDecisions })
  }, [canLockIn, decisions, extraction.scenes, onLockIn])

  // ---- Sorted episodes ----

  const sortedEpisodes = useMemo(
    () => [...episodes].sort((a, b) => a.ordinal - b.ordinal),
    [episodes],
  )

  // ============================================================
  // RENDER
  // ============================================================

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/80 backdrop-blur-sm"
        onClick={onCancel}
      />

      {/* Modal container */}
      <div className="relative z-10 flex h-[90vh] w-[95vw] max-w-[1600px] flex-col rounded-xl border border-[#1a1a1a] bg-[#0a0a0a] shadow-2xl">
        {/* ---- HEADER ---- */}
        <div className="flex shrink-0 items-center justify-between border-b border-[#1a1a1a] px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-green-500/15">
              <Lock className="h-4 w-4 text-green-400" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-gray-100">Clarification Queue</h2>
              <p className="text-xs text-gray-500">
                {extraction.scenes.length} scene{extraction.scenes.length !== 1 ? 's' : ''} detected
                {' \u00b7 '}
                {extraction.entities.length} entit{extraction.entities.length !== 1 ? 'ies' : 'y'}
              </p>
            </div>
          </div>

          <button
            onClick={onCancel}
            className="rounded-md p-1.5 text-gray-500 transition-colors hover:bg-[#1a1a1a] hover:text-gray-300"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* ---- BODY: TWO PANES ---- */}
        <div className="flex min-h-0 flex-1">
          {/* LEFT PANE — Original prose */}
          <div className="flex w-1/2 flex-col border-r border-[#1a1a1a]">
            <div className="shrink-0 border-b border-[#1a1a1a] px-6 py-3">
              <h3 className="text-sm font-medium text-gray-300">Original Prose</h3>
              <p className="text-xs text-gray-600">
                Entities highlighted. Click a scene marker to focus.
              </p>
            </div>
            <ProsePane
              proseText={proseText}
              scenes={extraction.scenes}
              activeSceneId={activeSceneId}
              onSelectScene={setActiveSceneId}
            />
          </div>

          {/* RIGHT PANE — Decision checklist */}
          <div className="flex w-1/2 flex-col">
            <div className="shrink-0 border-b border-[#1a1a1a] px-6 py-3">
              <h3 className="text-sm font-medium text-gray-300">Decisions</h3>
              <p className="text-xs text-gray-600">
                Assign threads, episodes, and resolve entities for each scene.
              </p>
            </div>

            <div className="flex-1 overflow-y-auto px-6 py-4 space-y-3 custom-scrollbar">
              {extraction.scenes.map((scene, idx) => {
                const d = decisions[scene.id]
                const isExpanded = expandedScenes.has(scene.id)
                const isActive = scene.id === activeSceneId
                const entitiesNeedingResolution = scene.entities.filter((ent) => {
                  const mapping = d?.entityMappings[ent.name]
                  return !mapping || mapping.choice === 'unresolved'
                })
                const sceneComplete =
                  !!d?.threadId && !!d?.episodeId && entitiesNeedingResolution.length === 0

                return (
                  <div
                    key={scene.id}
                    className={`
                      rounded-lg border transition-colors
                      ${isActive ? 'border-green-500/30 bg-[#0e0e0e]' : 'border-[#1a1a1a] bg-[#0c0c0c]'}
                    `}
                  >
                    {/* Scene header */}
                    <button
                      onClick={() => {
                        toggleScene(scene.id)
                        setActiveSceneId(scene.id)
                      }}
                      className="flex w-full items-center gap-3 px-4 py-3 text-left"
                    >
                      {isExpanded ? (
                        <ChevronDown className="h-4 w-4 shrink-0 text-gray-500" />
                      ) : (
                        <ChevronRight className="h-4 w-4 shrink-0 text-gray-500" />
                      )}
                      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-green-500/15 text-xs font-bold text-green-400">
                        {idx + 1}
                      </span>
                      <span className="flex-1 truncate text-sm font-medium text-gray-200">
                        {scene.summary}
                      </span>
                      {sceneComplete ? (
                        <Check className="h-4 w-4 shrink-0 text-green-500" />
                      ) : (
                        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-500" />
                      )}
                    </button>

                    {/* Expanded decisions */}
                    {isExpanded && (
                      <div className="space-y-4 border-t border-[#1a1a1a] px-4 py-4">
                        {/* 1. Thread Assignment */}
                        <div className="space-y-1.5">
                          <label className="text-xs font-medium uppercase tracking-wide text-gray-500">
                            Thread Assignment
                          </label>
                          <DarkSelect
                            value={d?.threadId ?? ''}
                            onChange={(v) => updateSceneThread(scene.id, v)}
                            placeholder="Which thread does this scene progress?"
                            accentColor={
                              d?.threadId
                                ? threads.find((t) => t.id === d.threadId)?.color
                                : undefined
                            }
                            options={threads.map((t) => ({
                              value: t.id,
                              label: `${t.name}${scene.suggestedThreadId === t.id ? ' (suggested)' : ''}`,
                              color: t.color,
                            }))}
                          />
                        </div>

                        {/* 2. Episode Placement */}
                        <div className="space-y-1.5">
                          <label className="text-xs font-medium uppercase tracking-wide text-gray-500">
                            Episode Placement
                          </label>
                          <DarkSelect
                            value={d?.episodeId ?? ''}
                            onChange={(v) => updateSceneEpisode(scene.id, v)}
                            placeholder="Where in the timeline does this scene land?"
                            options={sortedEpisodes.map((ep) => ({
                              value: ep.id,
                              label: `E${ep.ordinal}: ${ep.title}`,
                            }))}
                          />
                        </div>

                        {/* 3. Entity Disambiguation */}
                        {scene.entities.length > 0 && (
                          <div className="space-y-1.5">
                            <label className="text-xs font-medium uppercase tracking-wide text-gray-500">
                              Entity Disambiguation
                            </label>
                            <div className="space-y-2">
                              {scene.entities.map((ent) => {
                                const mapping = d?.entityMappings[ent.name]
                                return (
                                  <EntityDisambRow
                                    key={`${scene.id}-${ent.name}`}
                                    detectedName={ent.name}
                                    detectedType={ent.type}
                                    matchedEntityId={ent.matchedEntityId}
                                    matchScore={ent.matchScore}
                                    existingEntities={existingEntities}
                                    choice={mapping?.choice ?? 'unresolved'}
                                    resolvedEntityId={mapping?.entityId ?? ''}
                                    onChoose={(choice, entityId) =>
                                      updateEntityChoice(scene.id, ent.name, choice, entityId)
                                    }
                                  />
                                )
                              })}
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>
        </div>

        {/* ---- FOOTER ---- */}
        <div className="flex shrink-0 items-center justify-between border-t border-[#1a1a1a] px-6 py-4">
          <div className="text-xs text-gray-500">
            {unresolvedCount > 0 ? (
              <span className="flex items-center gap-1.5 text-amber-500">
                <AlertTriangle className="h-3.5 w-3.5" />
                {unresolvedCount} unresolved decision{unresolvedCount !== 1 ? 's' : ''} remaining
              </span>
            ) : (
              <span className="flex items-center gap-1.5 text-green-500">
                <Check className="h-3.5 w-3.5" />
                All decisions resolved
              </span>
            )}
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={onCancel}
              className="rounded-md border border-[#2a2a2a] bg-[#111111] px-4 py-2 text-sm font-medium text-gray-400 transition-colors hover:border-[#3a3a3a] hover:text-gray-300"
            >
              Cancel
            </button>
            <button
              onClick={handleLockIn}
              disabled={!canLockIn}
              className={`
                flex items-center gap-2 rounded-md px-5 py-2 text-sm font-semibold
                transition-all
                ${
                  canLockIn
                    ? 'bg-green-600 text-white shadow-lg shadow-green-600/20 hover:bg-green-500'
                    : 'cursor-not-allowed bg-[#1a1a1a] text-gray-600'
                }
              `}
            >
              <Lock className="h-4 w-4" />
              Lock In
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
