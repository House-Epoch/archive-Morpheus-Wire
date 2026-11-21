import { useEffect, useRef, useState, useCallback } from 'react'
import { useNavigate, useParams, useLocation } from 'react-router-dom'
import { X, Plus, Check } from 'lucide-react'
import {
  getJobStatus,
  getJobEntities,
  confirmEntities,
  type Job,
  type ExtractedEntity,
  type EntityEdit,
  type PipelineLogEntry,
} from '../lib/api'
import PipelineDebug from '../components/PipelineDebug'

// ─── Types ───────────────────────────────────────────────────────────────────

type EntityType = 'character' | 'location' | 'faction' | 'prop'

interface ReviewEntity {
  id?: string
  name: string
  entityType: EntityType
  mentionCount: number
  action: 'keep' | 'remove' | 'add' | 'merge'
  mergeIntoId?: string  // target entity when merged
  mergedAliases?: string[]  // names that were merged into this entity
  isNew?: boolean
}

// ─── Constants ───────────────────────────────────────────────────────────────

const ENTITY_TYPE_COLORS: Record<EntityType, { bg: string; border: string; text: string; badge: string }> = {
  character: { bg: 'bg-green-500/10', border: 'border-green-500/40', text: 'text-green-400', badge: 'bg-green-500/20' },
  location: { bg: 'bg-orange-500/10', border: 'border-orange-500/40', text: 'text-orange-400', badge: 'bg-orange-500/20' },
  faction: { bg: 'bg-purple-500/10', border: 'border-purple-500/40', text: 'text-purple-400', badge: 'bg-purple-500/20' },
  prop: { bg: 'bg-yellow-500/10', border: 'border-yellow-500/40', text: 'text-yellow-400', badge: 'bg-yellow-500/20' },
}

const ENTITY_TYPES: EntityType[] = ['character', 'location', 'faction', 'prop']

const PHASE1_PHASES = [
  {
    label: 'Ingesting source material',
    detail: 'Parsing and tokenizing your content',
    minProgress: 0,
    messages: [
      'Reading your script...',
      'Detecting format and structure...',
      'Normalizing scene markers...',
      'Scanning dialogue patterns...',
    ],
  },
  {
    label: 'Extracting entities',
    detail: 'Identifying characters, locations, and factions',
    minProgress: 40,
    messages: [
      'Finding characters in scenes...',
      'Analyzing behavioral signals...',
      'Scoring entity confidence...',
      'Filtering noise candidates...',
      'Building co-occurrence graph...',
    ],
  },
]

const PHASE2_PHASES = [
  {
    label: 'Building point hierarchy',
    detail: 'Creating scenes, beats, and frames',
    minProgress: 0,
    messages: [
      'Mapping scene boundaries...',
      'Extracting dialogue beats...',
      'Building frame components...',
      'Linking characters to scenes...',
      'Assembling narrative structure...',
    ],
  },
  {
    label: 'Building world context',
    detail: 'Assembling era, tone, and environment data',
    minProgress: 25,
    messages: [
      'Analyzing world setting...',
      'Extracting character descriptions...',
      'Synthesizing appearance fields...',
      'Building cultural context...',
      'Mapping visual identity...',
    ],
  },
  {
    label: 'Threading narratives',
    detail: 'Mapping character arcs across scenes',
    minProgress: 50,
    messages: [
      'Tracing character journeys...',
      'Detecting relationship dynamics...',
      'Mapping scene transitions...',
      'Building narrative threads...',
    ],
  },
  {
    label: 'Mapping glyphs',
    detail: 'Assigning visual identifiers to entities',
    minProgress: 75,
    messages: [
      'Encoding visual attributes...',
      'Generating glyph chains...',
      'Mapping entity signatures...',
      'Finalizing visual language...',
    ],
  },
]

// ─── Helpers ─────────────────────────────────────────────────────────────────

function currentPhaseIndex(progress: number, phases: typeof PHASE1_PHASES): number {
  for (let i = phases.length - 1; i >= 0; i--) {
    if (progress >= phases[i].minProgress) return i
  }
  return 0
}

// ─── Component ───────────────────────────────────────────────────────────────

export default function ProjectInit() {
  const { id } = useParams<{ id: string }>()
  const location = useLocation()
  const navigate = useNavigate()

  const state = location.state as { jobId?: string; projectName?: string } | null
  const jobId = state?.jobId
  const projectName = state?.projectName ?? 'Untitled Project'

  // Flow state: 'phase1' | 'confirm' | 'phase2'
  const [flowState, setFlowState] = useState<'phase1' | 'confirm' | 'phase2'>('phase1')
  const [progress, setProgress] = useState(0)
  const [status, setStatus] = useState<Job['status']>('pending')
  const [error, setError] = useState('')
  const [failedStage, setFailedStage] = useState<string | null>(null)
  const [failedLogs, setFailedLogs] = useState<PipelineLogEntry[]>([])
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Entity confirmation state
  const [reviewEntities, setReviewEntities] = useState<ReviewEntity[]>([])
  const [loadingEntities, setLoadingEntities] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [showAddForm, setShowAddForm] = useState(false)
  const [newEntityName, setNewEntityName] = useState('')
  const [newEntityType, setNewEntityType] = useState<EntityType>('character')

  // Drag-to-merge state
  const [dragIndex, setDragIndex] = useState<number | null>(null)
  const [dropTarget, setDropTarget] = useState<number | null>(null)

  // Rotating status messages
  const [msgTick, setMsgTick] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const phaseStartRef = useRef(Date.now())

  // Elapsed timer — ticks every 1s independently of polling
  useEffect(() => {
    if (flowState === 'confirm') return
    phaseStartRef.current = Date.now()
    setElapsed(0)
    const timerInterval = setInterval(() => {
      setElapsed(Math.floor((Date.now() - phaseStartRef.current) / 1000))
    }, 1000)
    return () => clearInterval(timerInterval)
  }, [flowState])

  // Rotate status messages every 3s
  useEffect(() => {
    if (flowState === 'confirm') return
    setMsgTick(0)
    const msgInterval = setInterval(() => setMsgTick((t) => t + 1), 3000)
    return () => clearInterval(msgInterval)
  }, [flowState])

  const clearPoll = useCallback(() => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current)
      intervalRef.current = null
    }
  }, [])

  // Load entities when phase1 completes
  const loadEntities = useCallback(async () => {
    if (!jobId) return
    setLoadingEntities(true)
    try {
      const entityList = await getJobEntities(jobId)
      setReviewEntities(
        entityList.map((e) => ({
          id: e.id,
          name: e.name,
          entityType: e.entityType === 'world' ? 'character' : e.entityType as EntityType,
          mentionCount: e.mentionCount ?? 0,
          action: 'keep' as const,
        })),
      )
    } catch {
      setError('Failed to load entities')
    } finally {
      setLoadingEntities(false)
    }
  }, [jobId])

  // Poll job status
  useEffect(() => {
    if (!jobId) {
      navigate(`/project/${id}`, { replace: true })
      return
    }
    let pollErrors = 0

    async function poll() {
      try {
        const job = await getJobStatus(jobId!)
        pollErrors = 0
        console.log(`[ProjectInit:poll] status=${job.status} progress=${job.progress} stage=${job.stage} flowState=${flowState}`, { result: job.result })
        setProgress(job.progress ?? 0)
        setStatus(job.status)

        if (job.status === 'awaiting_confirmation' && flowState === 'phase1') {
          console.log('[ProjectInit] → phase1 complete, transitioning to entity confirmation', { entityCount: (job.result as Record<string, unknown>)?.entityCount })
          clearPoll()
          setFlowState('confirm')
          loadEntities()
        } else if (job.status === 'completed' && flowState !== 'confirm') {
          console.log('[ProjectInit] → job completed, navigating to workspace')
          clearPoll()
          setTimeout(() => navigate(`/project/${id}`, { replace: true }), 800)
        } else if (job.status === 'failed') {
          const logs = ((job.result as Record<string, unknown>)?.log ?? []) as PipelineLogEntry[]
          const lastStage = logs.length > 0 ? logs[logs.length - 1].stage : null
          const errorLog = logs.find((e) => e.level === 'error')
          console.error('[ProjectInit] → job failed', { error: job.error, lastStage, errorLog, logs })
          clearPoll()
          setError(job.error ?? 'Bootstrap failed')
          setFailedStage(lastStage)
          setFailedLogs(logs)
        }
      } catch (err) {
        pollErrors += 1
        const message = err instanceof Error ? err.message : String(err)
        if (/session expired|401|unauthorized/i.test(message) || pollErrors >= 3) {
          clearPoll()
          setError(message || 'Failed to poll bootstrap status')
        }
      }
    }

    poll()
    intervalRef.current = setInterval(poll, 2000)

    return clearPoll
  }, [jobId, id, navigate, flowState, clearPoll, loadEntities])

  // Start phase2 polling when user confirms
  function startPhase2Poll() {
    setFlowState('phase2')
    setProgress(0)
    setStatus('running')
    let pollErrors = 0

    async function poll() {
      try {
        const job = await getJobStatus(jobId!)
        pollErrors = 0
        console.log(`[ProjectInit:phase2:poll] status=${job.status} progress=${job.progress} stage=${job.stage}`, { result: job.result })
        setProgress(job.progress ?? 0)
        setStatus(job.status)

        if (job.status === 'completed') {
          console.log('[ProjectInit:phase2] → completed, navigating to workspace')
          clearPoll()
          setTimeout(() => navigate(`/project/${id}`, { replace: true }), 800)
        } else if (job.status === 'failed') {
          const logs = ((job.result as Record<string, unknown>)?.log ?? []) as PipelineLogEntry[]
          const lastStage = logs.length > 0 ? logs[logs.length - 1].stage : null
          const errorLog = logs.find((e) => e.level === 'error')
          console.error('[ProjectInit:phase2] → failed', { error: job.error, lastStage, errorLog, logs })
          clearPoll()
          setError(job.error ?? 'Phase 2 failed')
          setFailedStage(lastStage)
          setFailedLogs(logs)
        }
      } catch (err) {
        pollErrors += 1
        const message = err instanceof Error ? err.message : String(err)
        if (/session expired|401|unauthorized/i.test(message) || pollErrors >= 3) {
          clearPoll()
          setError(message || 'Failed to poll phase 2 status')
        }
      }
    }

    poll()
    intervalRef.current = setInterval(poll, 2000)
  }

  // Entity actions
  function toggleEntityRemoval(index: number) {
    setReviewEntities((prev) =>
      prev.map((e, i) =>
        i === index ? { ...e, action: e.action === 'remove' ? 'keep' : 'remove' } : e,
      ),
    )
  }

  function updateEntityName(index: number, name: string) {
    setReviewEntities((prev) =>
      prev.map((e, i) => (i === index ? { ...e, name } : e)),
    )
  }

  function cycleEntityType(index: number) {
    setReviewEntities((prev) =>
      prev.map((e, i) => {
        if (i !== index) return e
        const currentIdx = ENTITY_TYPES.indexOf(e.entityType)
        const nextType = ENTITY_TYPES[(currentIdx + 1) % ENTITY_TYPES.length]
        return { ...e, entityType: nextType }
      }),
    )
  }

  function mergeEntities(sourceIdx: number, targetIdx: number) {
    if (sourceIdx === targetIdx) return
    setReviewEntities((prev) => {
      const next = [...prev]
      const src = next[sourceIdx]
      const tgt = next[targetIdx]
      // Mark source as merged into target
      next[sourceIdx] = { ...src, action: 'merge', mergeIntoId: tgt.id }
      // Track alias on the target + accumulate mentions
      next[targetIdx] = {
        ...tgt,
        mergedAliases: [...(tgt.mergedAliases || []), src.name],
        mentionCount: tgt.mentionCount + src.mentionCount,
      }
      return next
    })
  }

  function unmergeEntity(index: number) {
    setReviewEntities((prev) => {
      const next = [...prev]
      const entity = next[index]
      if (entity.action !== 'merge' || !entity.mergeIntoId) return prev
      // Find the target and remove this alias
      const targetIdx = next.findIndex((e) => e.id === entity.mergeIntoId)
      if (targetIdx >= 0) {
        const tgt = next[targetIdx]
        next[targetIdx] = {
          ...tgt,
          mergedAliases: (tgt.mergedAliases || []).filter((a) => a !== entity.name),
          mentionCount: tgt.mentionCount - entity.mentionCount,
        }
      }
      next[index] = { ...entity, action: 'keep', mergeIntoId: undefined }
      return next
    })
  }

  function addEntity() {
    if (!newEntityName.trim()) return
    setReviewEntities((prev) => [
      ...prev,
      {
        name: newEntityName.trim(),
        entityType: newEntityType,
        mentionCount: 0,
        action: 'add',
        isNew: true,
      },
    ])
    setNewEntityName('')
    setNewEntityType('character')
    setShowAddForm(false)
  }

  async function handleConfirm() {
    if (!jobId) return
    setConfirming(true)
    setError('')
    try {
      const edits: EntityEdit[] = reviewEntities.map((e) => {
        const raw = e.entityType as string
        const entityType = (
          raw === 'faction'
            ? 'world_detail'
            : ['character', 'location', 'prop', 'world', 'world_detail'].includes(raw)
              ? raw
              : 'world_detail'
        ) as EntityEdit['entityType']
        return {
          id: e.id,
          name: e.name,
          entityType,
          action: e.action,
          mergeIntoId: e.mergeIntoId,
        }
      })
      await confirmEntities(jobId, edits)
      startPhase2Poll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Confirmation failed')
    } finally {
      setConfirming(false)
    }
  }

  // Stats
  const kept = reviewEntities.filter((e) => e.action === 'keep').length
  const removed = reviewEntities.filter((e) => e.action === 'remove').length
  const added = reviewEntities.filter((e) => e.action === 'add').length
  const merged = reviewEntities.filter((e) => e.action === 'merge').length

  // ─── Render: Entity Confirmation Screen ────────────────────────────────────

  if (flowState === 'confirm') {
    return (
      <>
      <div className="h-screen bg-[#0a0a0a] flex flex-col items-center px-4 sm:px-6 py-8 sm:py-12 overflow-y-auto">
        {/* Ambient glow */}
        <div className="fixed inset-0 pointer-events-none">
          <div className="absolute top-1/3 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[600px] bg-green-500/5 rounded-full blur-3xl" />
        </div>

        <div className="relative z-10 w-full max-w-3xl">
          {/* Header */}
          <div className="text-center mb-8">
            <div className="inline-flex items-center gap-2 text-xs text-green-500/60 uppercase tracking-[0.2em] mb-3">
              <span className="w-6 h-px bg-green-500/40" />
              Review Checkpoint
              <span className="w-6 h-px bg-green-500/40" />
            </div>
            <h1 className="text-2xl font-semibold text-white mb-1">Review Extracted Entities</h1>
            <p className="text-sm text-gray-500">
              {projectName} — {reviewEntities.length} entities found
            </p>
          </div>

          {/* Stats bar */}
          <div className="flex items-center justify-center gap-6 mb-6 text-xs">
            <span className="text-green-400">{kept} confirmed</span>
            {merged > 0 && <span className="text-cyan-400">{merged} merged</span>}
            {removed > 0 && <span className="text-red-400">{removed} removed</span>}
            {added > 0 && <span className="text-blue-400">{added} added</span>}
          </div>

          {/* Entity Grid */}
          {loadingEntities ? (
            <div className="flex items-center justify-center py-20 text-gray-600">
              Loading entities...
            </div>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 mb-6">
              {[...reviewEntities].sort((a, b) => {
                // Group by entity type, then action rank (merged/removed at bottom)
                const typeOrder: Record<string, number> = { character: 0, location: 1, faction: 2, prop: 3 }
                const typeA = typeOrder[a.entityType] ?? 4
                const typeB = typeOrder[b.entityType] ?? 4
                if (typeA !== typeB) return typeA - typeB
                const rank = (e: ReviewEntity) => e.action === 'merge' ? 2 : e.action === 'remove' ? 1 : 0
                const r = rank(a) - rank(b)
                if (r !== 0) return r
                return a.name.localeCompare(b.name)
              }).map((entity, _si) => {
                const i = reviewEntities.indexOf(entity)
                const colors = ENTITY_TYPE_COLORS[entity.entityType]
                const isRemoved = entity.action === 'remove'
                const isMerged = entity.action === 'merge'
                const isDragging = dragIndex === i
                const isDropTarget = dropTarget === i && dragIndex !== null && dragIndex !== i

                // Skip rendering merged entities as full cards — show inline on target
                if (isMerged) {
                  return (
                    <div
                      key={entity.id ?? `new-${i}`}
                      className="relative p-3 rounded-xl border border-cyan-500/20 bg-cyan-500/5 opacity-60"
                    >
                      <button
                        onClick={() => unmergeEntity(i)}
                        className="absolute top-2 right-2 w-5 h-5 rounded-full flex items-center justify-center bg-cyan-500/20 text-cyan-400 hover:bg-cyan-500/30 text-[10px]"
                        title="Undo merge"
                      >
                        ↩
                      </button>
                      <p className="text-xs text-cyan-300 font-medium">{entity.name}</p>
                      <p className="text-[10px] text-cyan-500/60 mt-1">
                        merged → {reviewEntities.find((e) => e.id === entity.mergeIntoId)?.name}
                      </p>
                    </div>
                  )
                }

                return (
                  <div
                    key={entity.id ?? `new-${i}`}
                    draggable={!isRemoved && !entity.isNew && !!entity.id}
                    onDragStart={() => setDragIndex(i)}
                    onDragEnd={() => { setDragIndex(null); setDropTarget(null) }}
                    onDragOver={(e) => {
                      e.preventDefault()
                      if (dragIndex !== null && dragIndex !== i && !isRemoved) {
                        setDropTarget(i)
                      }
                    }}
                    onDragLeave={() => { if (dropTarget === i) setDropTarget(null) }}
                    onDrop={(e) => {
                      e.preventDefault()
                      if (dragIndex !== null && dragIndex !== i && !isRemoved) {
                        mergeEntities(dragIndex, i)
                      }
                      setDragIndex(null)
                      setDropTarget(null)
                    }}
                    className={`relative p-4 rounded-xl border transition-all ${
                      isDragging
                        ? 'opacity-40 scale-95 border-cyan-500/50 bg-cyan-500/5'
                        : isDropTarget
                        ? 'border-cyan-400/60 bg-cyan-500/10 ring-2 ring-cyan-400/30 scale-[1.02]'
                        : isRemoved
                        ? 'border-red-500/30 bg-red-500/5 opacity-50'
                        : entity.isNew
                        ? 'border-blue-500/30 bg-blue-500/5'
                        : `${colors.border} ${colors.bg}`
                    } ${!isRemoved && entity.id ? 'cursor-grab active:cursor-grabbing' : ''}`}
                  >
                    {/* Remove button */}
                    <button
                      onClick={() => toggleEntityRemoval(i)}
                      className={`absolute top-2 right-2 w-6 h-6 rounded-full flex items-center justify-center transition-colors ${
                        isRemoved
                          ? 'bg-red-500/20 text-red-400 hover:bg-red-500/30'
                          : 'bg-[#1a1a1a] text-gray-600 hover:text-red-400 hover:bg-red-500/10'
                      }`}
                      title={isRemoved ? 'Restore' : 'Remove'}
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>

                    {/* Entity name — editable */}
                    <input
                      value={entity.name}
                      onChange={(e) => updateEntityName(i, e.target.value)}
                      className={`w-full bg-transparent text-sm font-medium mb-2 pr-6 focus:outline-none ${
                        isRemoved ? 'text-gray-600 line-through' : 'text-white'
                      }`}
                    />

                    {/* Type badge — clickable to cycle */}
                    <button
                      onClick={() => cycleEntityType(i)}
                      className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-medium uppercase tracking-wider ${colors.badge} ${colors.text} hover:opacity-80 transition-opacity`}
                    >
                      {entity.entityType}
                    </button>

                    {/* Mention count */}
                    {entity.mentionCount > 0 && (
                      <p className="text-[10px] text-gray-600 mt-2">
                        {entity.mentionCount} mention{entity.mentionCount !== 1 ? 's' : ''}
                      </p>
                    )}

                    {entity.isNew && (
                      <p className="text-[10px] text-blue-400 mt-1">manually added</p>
                    )}

                    {/* Merged aliases badge */}
                    {entity.mergedAliases && entity.mergedAliases.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {entity.mergedAliases.map((alias) => (
                          <span key={alias} className="inline-flex items-center px-1.5 py-0.5 rounded-full text-[9px] bg-cyan-500/15 text-cyan-400 border border-cyan-500/20">
                            aka {alias}
                          </span>
                        ))}
                      </div>
                    )}

                    {/* Drop hint overlay */}
                    {isDropTarget && (
                      <div className="absolute inset-0 rounded-xl flex items-center justify-center bg-cyan-500/10 pointer-events-none">
                        <span className="text-xs text-cyan-400 font-medium">Merge as alias</span>
                      </div>
                    )}
                  </div>
                )
              })}

              {/* Add entity card */}
              {showAddForm ? (
                <div className="p-4 rounded-xl border border-dashed border-[#2a2a2a] bg-[#0d0d0d]">
                  <input
                    value={newEntityName}
                    onChange={(e) => setNewEntityName(e.target.value)}
                    placeholder="Entity name"
                    autoFocus
                    className="w-full bg-transparent text-sm text-white placeholder-gray-600 mb-2 focus:outline-none"
                    onKeyDown={(e) => { if (e.key === 'Enter') addEntity() }}
                  />
                  <div className="flex items-center gap-2 mb-3">
                    {ENTITY_TYPES.map((t) => {
                      const c = ENTITY_TYPE_COLORS[t]
                      return (
                        <button
                          key={t}
                          onClick={() => setNewEntityType(t)}
                          className={`px-2 py-0.5 rounded-full text-[10px] font-medium uppercase tracking-wider transition-all ${
                            newEntityType === t
                              ? `${c.badge} ${c.text}`
                              : 'bg-[#1a1a1a] text-gray-600 hover:text-gray-400'
                          }`}
                        >
                          {t}
                        </button>
                      )
                    })}
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={addEntity}
                      disabled={!newEntityName.trim()}
                      className="flex-1 py-1.5 bg-green-600 hover:bg-green-500 disabled:opacity-30 rounded-lg text-xs font-medium text-white transition-colors"
                    >
                      Add
                    </button>
                    <button
                      onClick={() => { setShowAddForm(false); setNewEntityName('') }}
                      className="px-3 py-1.5 text-xs text-gray-500 hover:text-gray-300 transition-colors"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  onClick={() => setShowAddForm(true)}
                  className="flex flex-col items-center justify-center gap-2 p-4 rounded-xl border border-dashed border-[#2a2a2a] text-gray-600 hover:border-green-500/30 hover:text-green-500/60 transition-all"
                >
                  <Plus className="w-5 h-5" />
                  <span className="text-xs">Add Entity</span>
                </button>
              )}
            </div>
          )}

          {/* Actions */}
          <div className="flex items-center justify-between pt-4 border-t border-[#1e1e1e]">
            <button
              onClick={() => navigate(`/project/${id}`, { replace: true })}
              className="text-xs text-gray-600 hover:text-gray-400 transition-colors"
            >
              Skip and open project
            </button>

            <div className="flex items-center gap-3">
              <button
                onClick={handleConfirm}
                disabled={confirming || kept + added === 0}
                className="flex items-center gap-2 px-6 py-2.5 bg-green-600 hover:bg-green-500 disabled:opacity-40 disabled:cursor-not-allowed rounded-lg text-sm font-medium text-white transition-colors"
              >
                <Check className="w-4 h-4" />
                {confirming ? 'Confirming...' : 'Confirm & Continue'}
              </button>
            </div>
          </div>

          {/* Error */}
          {error && (
            <div className="mt-6 p-4 rounded-xl border border-red-500/30 bg-red-500/5">
              <p className="text-sm text-red-400">{error}</p>
            </div>
          )}
        </div>
      </div>

      {/* Pipeline debug overlay — DEV only */}
      <PipelineDebug jobId={jobId} />
      </>
    )
  }

  // ─── Render: Loading Screen (Phase 1 or Phase 2) ───────────────────────────

  const phases = flowState === 'phase1' ? PHASE1_PHASES : PHASE2_PHASES
  const phaseIdx = currentPhaseIndex(progress, phases)
  const phaseLabel = flowState === 'phase1' ? 'Phase 1 — Extraction' : 'Phase 2 — World Building'

  return (
    <>
    <div className="h-screen bg-[#0a0a0a] flex flex-col items-center justify-center px-4 sm:px-6 overflow-y-auto">
      {/* Ambient glow */}
      <div className="fixed inset-0 pointer-events-none">
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[600px] h-[600px] bg-green-500/5 rounded-full blur-3xl" />
      </div>

      <div className="relative z-10 w-full max-w-md">
        {/* Header */}
        <div className="text-center mb-12">
          <div className="inline-flex items-center gap-2 text-xs text-green-500/60 uppercase tracking-[0.2em] mb-4">
            <span className="w-6 h-px bg-green-500/40" />
            {phaseLabel}
            <span className="w-6 h-px bg-green-500/40" />
          </div>
          <h1 className="text-2xl font-semibold text-white mb-1">{projectName}</h1>
          <p className="text-sm text-gray-600">
            {flowState === 'phase1' ? 'Analyzing your story...' : 'Building your story world...'}
          </p>
          {elapsed > 0 && (
            <p className="text-[10px] text-gray-700 mt-1">
              {elapsed < 60 ? `${elapsed}s` : `${Math.floor(elapsed / 60)}m ${elapsed % 60}s`}
            </p>
          )}
        </div>

        {/* Progress bar */}
        <div className="mb-10">
          <div className="flex justify-between text-xs text-gray-600 mb-2">
            <span>Progress</span>
            <span>{progress}%</span>
          </div>
          <div className="h-1 bg-[#1a1a1a] rounded-full overflow-hidden">
            <div
              className="h-full bg-green-500 rounded-full transition-all duration-700 ease-out"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>

        {/* Phases */}
        <div className="space-y-3">
          {phases.map((phase, i) => {
            const isDone = i < phaseIdx || status === 'completed'
            const isActive = i === phaseIdx && status !== 'completed' && status !== 'failed'
            const isPending = i > phaseIdx && status !== 'completed'

            return (
              <div
                key={i}
                className={`flex items-start gap-4 p-4 rounded-xl border transition-all duration-500 ${
                  isActive
                    ? 'border-green-500/30 bg-green-500/5'
                    : isDone
                    ? 'border-[#1e1e1e] bg-[#0d0d0d]'
                    : 'border-[#141414] bg-transparent'
                }`}
              >
                {/* Status indicator */}
                <div className="mt-0.5 shrink-0">
                  {isDone ? (
                    <div className="w-5 h-5 rounded-full bg-green-500/20 border border-green-500/40 flex items-center justify-center">
                      <svg className="w-3 h-3 text-green-400" viewBox="0 0 12 12" fill="none">
                        <path d="M2 6l3 3 5-5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    </div>
                  ) : isActive ? (
                    <div className="w-5 h-5 rounded-full border border-green-500/60 flex items-center justify-center">
                      <div className="w-2 h-2 rounded-full bg-green-500 animate-pulse" />
                    </div>
                  ) : (
                    <div className="w-5 h-5 rounded-full border border-[#2a2a2a]" />
                  )}
                </div>

                {/* Label */}
                <div>
                  <p className={`text-sm font-medium ${
                    isActive ? 'text-white' : isDone ? 'text-gray-400' : 'text-gray-600'
                  }`}>
                    {phase.label}
                  </p>
                  {isActive && phase.messages && (
                    <p className="text-xs text-gray-500 mt-0.5 transition-opacity duration-500">
                      {phase.messages[msgTick % phase.messages.length]}
                    </p>
                  )}
                  {isDone && (
                    <p className="text-xs text-green-600/50 mt-0.5">Complete</p>
                  )}
                </div>
              </div>
            )
          })}
        </div>

        {/* Error state */}
        {error && (
          <div className="mt-8 rounded-xl border border-red-500/30 bg-red-500/5 overflow-hidden">
            <div className="p-4">
              <p className="text-sm font-medium text-red-400 mb-1">Initialization failed</p>
              {failedStage && (
                <p className="text-xs text-gray-500 mb-2">
                  Failed at stage: <span className="font-mono text-red-300">{failedStage}</span>
                </p>
              )}
              <p className="text-xs text-gray-500 mb-4 font-mono">{error}</p>
              <button
                onClick={() => navigate(`/project/${id}`, { replace: true })}
                className="px-4 py-2 text-sm text-gray-300 border border-[#2a2a2a] rounded-lg hover:border-gray-500 transition-colors"
              >
                Open project anyway
              </button>
            </div>
            {/* Inline error log from result.log */}
            {failedLogs.length > 0 && (
              <div className="border-t border-red-500/20">
                <p className="px-4 pt-3 pb-1 text-[10px] font-mono text-gray-600 uppercase tracking-widest">Pipeline log</p>
                <div className="px-2 pb-3 max-h-52 overflow-y-auto space-y-0.5 font-mono">
                  {failedLogs.map((entry, i) => (
                    <div
                      key={i}
                      className={`flex gap-2 text-[10px] px-2 py-0.5 rounded ${entry.level === 'error' ? 'bg-red-500/10 text-red-300' : 'text-gray-600'}`}
                    >
                      <span className="shrink-0 text-gray-700">{entry.timestamp.slice(11, 19)}</span>
                      <span className="shrink-0 w-12 font-bold">{entry.level.toUpperCase()}</span>
                      <span className="shrink-0 w-24 text-purple-400/60 truncate">{entry.stage}</span>
                      <span className="flex-1 break-all">{entry.message}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Skip link */}
        {!error && status !== 'completed' && (
          <div className="mt-8 text-center">
            <button
              onClick={() => navigate(`/project/${id}`, { replace: true })}
              className="text-xs text-gray-600 hover:text-gray-400 transition-colors"
            >
              Skip and open project
            </button>
          </div>
        )}
      </div>
    </div>

    {/* Pipeline debug overlay — DEV only */}
    <PipelineDebug jobId={jobId} />
    </>
  )
}
