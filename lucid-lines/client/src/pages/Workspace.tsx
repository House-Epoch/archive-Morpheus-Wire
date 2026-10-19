import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  Plus,
  Upload,
  Play,
  Loader2,
  CheckCircle2,
  XCircle,
  Send,
  // Paperclip,
  History,
  RotateCcw,
  Eye,
  Edit3,
  ChevronDown,
  ChevronRight,
  RefreshCw,
  Trash2,
  Check,
  X,
  Sparkles,
  Volume2,
  Mic,
  Pause,
  FileText,
  AlertCircle,
  Inbox,
} from 'lucide-react'
import * as pdfjsLib from 'pdfjs-dist'

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.mjs',
  import.meta.url,
).toString()
import {
  getSources,
  createSource,
  bootstrapSource,
  rerunStages,
  type RerunStage,
  getJobStatus,
  getEntities,
  getEntity,
  getChronograph,
  getWorldContext,
  getPointsByScope,
  getPointDetail,
  getPointContext,
  getEntityContext,
  getProject,
  updateProjectType,
  updateProjectMediaStyle,
  regenerateProjectPortraits,
  getScopeLabels,
  updateSource,
  updatePoint,
  createPoint,
  deletePoint,
  summarizeScope,
  generateFrames,
  getSourceVersions,
  revertSource,
  confirmEntities,
  getJobEntities,
  getBeatShots,
  getSceneBeats,
  // getTableRead,
  // type TableReadLine,
  type BeatShot,
  type Source,
  type Entity,
  type ChronoThread,
  type CP2Container,
  type Job,
  type SourceVersion,
  type WorldContext,
  type ScopePoint,
  type Project,
  type ProjectType,
  type ExtractedEntity,
  // type EntityImage,
  uploadEntityImage,
  generateEntityPortrait,
  enrichEntity,
  updateEntity,
  updateEntityFields,
  getEntityVoiceStatus,
  generateEntityVoice,
  updateEntityVoiceDescription,
  getEntitySampleDialogue,
  generateDialogueAudio,
  type EntityVoiceStatus,
  // type GenerateImageResult,
  type OutlineBlock,
  getOutlineBlocks,
  createOutlineBlock,
  updateOutlineBlock,
  moveOutlineBlock,
  executeOutlineBlock,
  runProjection,
  acceptProjection,
  dismissProjection,
} from '../lib/api'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import WorkspaceHeader from '../components/WorkspaceHeader'
import TensionGraph from '../components/TensionGraph'
import type { TensionBlock } from '../components/TensionGraph/TensionNode'
import TableReadView from '../components/TableReadView'
import ChatSidebar from '../components/ChatSidebar'
import { LucidboardRoot } from '../components/lucidboard/lucidboard'
import { FORMAT_CONFIGS } from '../lib/lucidboard-types'
import type { TimelineCard } from '../lib/lucidboard-types'

import EntityProfileModal from '../components/EntityProfileModal'
import ScriptView from '../components/ScriptView'
import type { ScriptViewRef } from '../components/ScriptView'
import SystemMessenger from '../components/SystemMessenger'
import { useKeyboardShortcuts } from '../hooks/useKeyboardShortcuts'
import { getUnseenChanges } from '../lib/changelog'
import { logger } from '../lib/logger'
import { useToast } from '../hooks/useToast'

const ENTITY_TAG_COLORS: Record<string, string> = {
  character: 'border-green-500 text-green-500',
  prop: 'border-yellow-500 text-yellow-500',
  location: 'border-orange-500 text-orange-500',
  faction: 'border-purple-500 text-purple-500',
  world: 'border-purple-500 text-purple-500',
  world_detail: 'border-pink-500 text-pink-500',
}

type SidebarView = 'world' | 'writer' | 'boards'
type CenterTab = 'scripts' | 'chronograph' | 'table-read' | 'board'
type WorldSubTab = 'world' | 'characters' | 'locations' | 'factions' | 'props' | 'technology' | 'events' | 'flora' | 'clocks'
type ScopeLevel = 'cp3' | 'cp2' | 'cp1' | 'scenes' | 'beats' | 'prose'

interface ScopeState {
  level: ScopeLevel
  cp2Point?: ScopePoint    // selected CP2 container
  cp1Point?: ScopePoint    // selected CP1 unit
  scenePoint?: ScopePoint  // selected GP1 scene
  beatPoint?: ScopePoint   // selected GP2 beat
}

// Workflow route types — used by both Workspace and NewWorldEmptyState
type WorkflowRoute = 'world-first' | 'chronograph-first' | 'direct-write' | 'board-first'
const WORKFLOW_LABELS: Record<WorkflowRoute, { label: string; emoji: string; description: string }> = {
  'world-first': { label: 'World-First', emoji: '🌱', description: 'Building world before writing' },
  'chronograph-first': { label: 'Chronograph-First', emoji: '📜', description: 'Structuring narrative timeline first' },
  'direct-write': { label: 'Direct-Write', emoji: '✍️', description: 'Writing script directly' },
  'board-first': { label: 'Board-First', emoji: '🎨', description: 'Visual storyboarding first' },
}

const ADDITIVE_WORLD_BUILD_STAGES: RerunStage[] = ['points', 'world', 'threads']

export default function Workspace() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { addToast } = useToast()

  // Layout state — persisted across refresh via sessionStorage
  const SIDEBAR_VIEWS: SidebarView[] = ['world', 'writer', 'boards']
  const CENTER_TABS: CenterTab[] = ['chronograph', 'scripts', 'table-read', 'board']
  const WORLD_SUBTABS: WorldSubTab[] = ['world', 'characters', 'locations', 'factions', 'props', 'technology', 'events', 'flora', 'clocks']

  // ── Workflow route detection ──────────────────────────────────────────────
  const readStorage = <T extends string>(key: string, valid: T[], fallback: T): T => {
    const v = sessionStorage.getItem(key) as T | null
    return v && valid.includes(v) ? v : fallback
  }

  const [sidebarView, setSidebarView] = useState<SidebarView>(() =>
    readStorage(`ws-${id}-sidebar`, SIDEBAR_VIEWS, 'world')
  )
  const [centerTab, setCenterTab] = useState<CenterTab>(() =>
    readStorage(`ws-${id}-center`, CENTER_TABS, 'scripts')
  )
  const [worldSubTab, setWorldSubTab] = useState<WorldSubTab>(() =>
    readStorage(`ws-${id}-worldTab`, WORLD_SUBTABS, 'world')
  )
  const [scriptFocusBeatId, setScriptFocusBeatId] = useState<string | undefined>()

  const currentWorkflow = useMemo<WorkflowRoute>(() => {
    if (sidebarView === 'boards' || centerTab === 'board') return 'board-first'
    if (sidebarView === 'writer' || centerTab === 'scripts') return 'direct-write'
    if (sidebarView === 'world' && centerTab === 'chronograph') return 'chronograph-first'
    return 'world-first'
  }, [centerTab, sidebarView])
  const workflow = WORKFLOW_LABELS[currentWorkflow]

  // Restore tabs when navigating between projects (id changes without remount)
  useEffect(() => {
    setSidebarView(readStorage(`ws-${id}-sidebar`, SIDEBAR_VIEWS, 'world'))
    setCenterTab(readStorage(`ws-${id}-center`, CENTER_TABS, 'scripts'))
    setWorldSubTab(readStorage(`ws-${id}-worldTab`, WORLD_SUBTABS, 'world'))
  }, [id])

  useEffect(() => { sessionStorage.setItem(`ws-${id}-sidebar`, sidebarView) }, [id, sidebarView])
  useEffect(() => { sessionStorage.setItem(`ws-${id}-center`, centerTab) }, [id, centerTab])
  useEffect(() => { sessionStorage.setItem(`ws-${id}-worldTab`, worldSubTab) }, [id, worldSubTab])

  const [selectedEntityId, setSelectedEntityId] = useState<string | null>(null)
  const [selectedEntityDetail, setSelectedEntityDetail] = useState<Entity | null>(null)
  const [showTypeMenu, setShowTypeMenu] = useState(false)
  const [showJobError, setShowJobError] = useState(false)

  // Scope state
  const [scope, setScope] = useState<ScopeState>({ level: 'cp2' })
  const [scopePoints, setScopePoints] = useState<ScopePoint[]>([])
  const [loadingScopePoints, setLoadingScopePoints] = useState(false)
  const [cp3Point, setCp3Point] = useState<ScopePoint | null>(null)

  // Project state
  const [project, setProject] = useState<Project | null>(null)

  // Data state
  const [sources, setSources] = useState<Source[]>([])
  const [sourceTitle, setSourceTitle] = useState('')
  const [sourceContent, setSourceContent] = useState('')
  const [uploading, setUploading] = useState(false)
  const [entities, setEntities] = useState<Entity[]>([])
  const [threads, setThreads] = useState<ChronoThread[]>([])
  const [cp2Containers, setCp2Containers] = useState<CP2Container[]>([])
  const [chronographError, setChronographError] = useState<string | null>(null)
  const [job, setJob] = useState<Job | null>(null)
  const [bootstrapping, setBootstrapping] = useState(false)
  const [summarizing, setSummarizing] = useState(false)
  const [generatingFrames, setGeneratingFrames] = useState(false)
  const [selectedBeatIds, setSelectedBeatIds] = useState<string[]>([])

  // Entity profile modal state
  const [extractedEntities, setExtractedEntities] = useState<ExtractedEntity[]>([])
  const [showEntityProfileModal, setShowEntityProfileModal] = useState(false)

  // World view data
  const [worldContext, setWorldContext] = useState<WorldContext | null>(null)
  const [scenePoints, setScenePoints] = useState<ScopePoint[]>([])

  // System messenger — unseen changelog entries
  const unseenChanges = React.useMemo(() => {
    const hasImages = entities.some((e) => e.images && e.images.length > 0)
    const hasThreads = threads.length > 0
    return getUnseenChanges({ hasImages, hasThreads })
  }, [entities, threads])

  // Outline blocks state (for ThreadMatrix)
  const [outlineBlocks, setOutlineBlocks] = useState<OutlineBlock[]>([])
  const [projectionBusy, setProjectionBusy] = useState(false)

  // Chronograph state (lifted from component so sidebar can share it)
  const [activeThread, setActiveThread] = useState<string | null>(null)
  const [chronoPointSummary, setChronoPointSummary] = useState<{ title: string; summary: string } | null>(null)

  // Unified selection state — shared between Chronograph and right-sidebar panels
  const [activeSelection, setActiveSelection] = useState<
    | { type: 'point'; pointId: string; position?: number }
    | { type: 'entity'; entityId: string }
    | null
  >(null)
  const [activePointContext, setActivePointContext] = useState<{ entities: Entity[]; threads: ChronoThread[] } | null>(null)
  const [activeEntityContext, setActiveEntityContext] = useState<{ entity: Entity; threads: ChronoThread[] } | null>(null)

  // ScriptView ref for imperative access (e.g., force-save on Cmd+S)
  const scriptViewRef = useRef<ScriptViewRef>(null)
  const outlineSaveTimersRef = useRef<Record<string, ReturnType<typeof setTimeout>>>({})

  // ── Keyboard shortcuts ──────────────────────────────────────────────────────
  useKeyboardShortcuts([
    {
      key: 's',
      meta: true,
      action: () => scriptViewRef.current?.flushAll(),
      description: 'Force save all beats (Cmd+S)',
    },
    {
      key: 'Escape',
      action: () => {
        if (showTypeMenu) setShowTypeMenu(false)
        if (showJobError) setShowJobError(false)
      },
      description: 'Close open modals (Escape)',
    },
  ])

  // Logger instance
  const workspaceLogger = logger

  // Board tab state — beat shots loaded as TimelineCards
  const [boardCards, setBoardCards] = useState<TimelineCard[]>([])
  const [boardLoading, setBoardLoading] = useState(false)
  const [boardError, setBoardError] = useState<string | null>(null)
  const [shotErrorsCount, setShotErrorsCount] = useState(0)

  const projectType: ProjectType = project?.projectType ?? 'series'
  const labels = getScopeLabels(projectType)
  const projectName = project?.name ?? 'Project'

  useEffect(() => {
    if (!id) return
    loadProject()
    loadSources()
  }, [id])

  useEffect(() => {
    return () => {
      Object.values(outlineSaveTimersRef.current).forEach(clearTimeout)
    }
  }, [])

  // Reload scope grid points when scope level/selection changes
  useEffect(() => {
    const sourceId = sources[0]?.id
    if (!sourceId) return
    if (scope.level === 'cp3') {
      getPointsByScope(sourceId, 'coarse', 3)
        .then((pts) => setCp3Point(pts[0] ?? null))
        .catch(() => setCp3Point(null))
    } else if (scope.level === 'cp2') {
      loadCoarsePoints(sourceId, 2, undefined)              // CP2 containers
    } else if (scope.level === 'cp1' && scope.cp2Point) {
      loadCoarsePoints(sourceId, 1, scope.cp2Point.id)      // CP1 units within CP2
    } else if (scope.level === 'scenes') {
      loadScopeGridPoints(sourceId, 1, scope.cp1Point?.id)  // GP1 scenes within CP1
    } else if (scope.level === 'beats' && scope.scenePoint) {
      loadScopeGridPoints(sourceId, 2, scope.scenePoint.id) // GP2 beats for selected scene
    }
  }, [scope, sources])


  // Load world data when entering world view
  useEffect(() => {
    if (sidebarView === 'world' && sources.length > 0) {
      loadWorldContext(sources[0].id)
      loadScenePoints(sources[0].id)
    }
  }, [sidebarView, sources])

  // Auto-switch center tab when sidebar nav changes
  useEffect(() => {
    if (sidebarView === 'boards') {
      setCenterTab('board')
    } else if (sidebarView === 'writer' && centerTab === 'board') {
      setCenterTab('scripts')
    }
  }, [sidebarView])

  // Load board cards when board tab becomes active
  useEffect(() => {
    if (centerTab === 'board' && sources.length > 0) {
      loadBoardCards(sources[0].id)
    }
  }, [centerTab, sources])

  // Fetch full entity (with enriched fields) when one is selected
  useEffect(() => {
    if (!selectedEntityId) {
      setSelectedEntityDetail(null)
      return
    }
    getEntity(selectedEntityId).then(setSelectedEntityDetail).catch((err) => {
      console.error('Failed to fetch entity detail:', err)
    })
  }, [selectedEntityId])

  // Resume / open entity review when phase-1 job is waiting on the user
  useEffect(() => {
    if (!job || job.status !== 'awaiting_confirmation') return
    let cancelled = false
    ;(async () => {
      try {
        const ents = await getJobEntities(job.id)
        if (cancelled) return
        setExtractedEntities(ents)
        setShowEntityProfileModal(true)
      } catch (err) {
        console.error('[Pipeline] getJobEntities failed:', err)
      }
    })()
    return () => { cancelled = true }
  }, [job?.id, job?.status])

  // Poll pipeline job while pending/running (not while waiting for entity confirm)
  useEffect(() => {
    if (!job || !id) return
    if (job.status === 'completed' || job.status === 'failed' || job.status === 'awaiting_confirmation') {
      return
    }

    const jobId = job.id
    let pollErrors = 0
    let cancelled = false
    let interval: ReturnType<typeof setInterval> | null = null

    const stopPolling = () => {
      if (interval) {
        clearInterval(interval)
        interval = null
      }
    }

    const poll = async () => {
      try {
        const updated = await getJobStatus(jobId)
        if (cancelled) return
        pollErrors = 0
        setJob(updated)
        if (updated.status === 'failed') {
          stopPolling()
          console.error('[Pipeline] job failed — id:', updated.id, '| error:', updated.error ?? '(no error field)')
        }
        if (updated.status === 'awaiting_confirmation') {
          stopPolling()
          // Modal open handled by dedicated effect on status change
        }
        if (updated.status === 'completed') {
          stopPolling()
          const sourceId = sources[0]?.id
          if (sourceId) {
            loadEntities(sourceId)
            loadChronograph(sourceId)
          }
          loadOutlineBlocks()
        }
      } catch (err) {
        if (cancelled) return
        pollErrors += 1
        const message = err instanceof Error ? err.message : String(err)
        console.error('[Pipeline] getJobStatus poll error:', err)
        if (/session expired|401|unauthorized/i.test(message) || pollErrors >= 3) {
          stopPolling()
          setJob((current) => current ? {
            ...current,
            status: 'failed',
            error: message || 'Polling failed',
          } : current)
        }
      }
    }

    void poll()
    interval = setInterval(poll, 2000)
    return () => {
      cancelled = true
      stopPolling()
    }
    // Depend on job id + status only — not the whole job object — to avoid restart loops
  }, [job?.id, job?.status, id, sources])

  async function loadProject() {
    try {
      const p = await getProject(id!)
      setProject(p)
    } catch {
      /* ignore — use defaults */
    }
  }

  async function loadScopeGridPoints(sourceId: string, grainLevel: number, parentId?: string) {
    setLoadingScopePoints(true)
    try {
      const pts = await getPointsByScope(sourceId, 'grain', grainLevel, parentId)
      setScopePoints(pts.sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0)))
    } catch {
      setScopePoints([])
    } finally {
      setLoadingScopePoints(false)
    }
  }

  async function loadCoarsePoints(sourceId: string, coarseLevel: number, parentId?: string) {
    setLoadingScopePoints(true)
    try {
      const pts = await getPointsByScope(sourceId, 'coarse', coarseLevel, parentId)
      setScopePoints(pts.sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0)))
    } catch {
      setScopePoints([])
    } finally {
      setLoadingScopePoints(false)
    }
  }

  async function handleChangeProjectType(type: ProjectType) {
    setShowTypeMenu(false)
    if (!id) return
    if (project) setProject({ ...project, projectType: type }) // optimistic
    try {
      const updated = await updateProjectType(id, type)
      setProject(updated)
    } catch {
      if (project) setProject(project) // revert
    }
  }

  async function handleChangeMediaStyle(style: string) {
    if (!id) return
    const prev = project?.mediaStyle
    if (project) setProject({ ...project, mediaStyle: style }) // optimistic
    try {
      const updated = await updateProjectMediaStyle(id, style)
      setProject(updated)
      // Track that style changed — WorldSettingsPanel shows regen button
      if (prev && prev !== style) setStyleJustChanged(true)
    } catch {
      if (project) setProject(project) // revert
    }
  }

  const [styleJustChanged, setStyleJustChanged] = useState(false)

  async function handleRegeneratePortraits() {
    if (!id) return
    setRegeneratingPortraits(true)
    try {
      const result = await regenerateProjectPortraits(id)
      console.log('Portrait regeneration kicked off:', result)
      setStyleJustChanged(false)

      // Backend runs generation in background — poll entities to pick up new images
      const sourceId = sources[0]?.id
      if (sourceId && result.total > 0) {
        let polls = 0
        const maxPolls = result.total * 3 // ~3 polls per entity
        const interval = setInterval(async () => {
          polls++
          try {
            await loadEntities(sourceId)
          } catch { /* ignore */ }
          if (polls >= maxPolls) {
            clearInterval(interval)
            setRegeneratingPortraits(false)
          }
        }, 8000) // poll every 8 seconds
        return // keep regeneratingPortraits=true until polling finishes
      }
    } catch (err) {
      console.error('Portrait regeneration failed:', err)
    }
    setRegeneratingPortraits(false)
  }

  const [regeneratingPortraits, setRegeneratingPortraits] = useState(false)

  function drillIntoScenes() {
    setScope({ level: 'cp2' })
  }

  function drillIntoCP1(point: ScopePoint) {
    setScope({ level: 'cp1', cp2Point: point })
  }

  function drillIntoScenesFromCP1(point: ScopePoint) {
    setScope((prev) => ({ level: 'scenes', cp2Point: prev.cp2Point, cp1Point: point }))
  }

  function drillIntoBeats(point: ScopePoint) {
    setScope((prev) => ({ level: 'beats', cp2Point: prev.cp2Point, cp1Point: prev.cp1Point, scenePoint: point }))
  }

  function backToCP3() {
    setScope({ level: 'cp2' })
  }

  function backToCP2() {
    setScope({ level: 'cp2' })
  }

  function backToCP1() {
    setScope((prev) => ({ level: 'cp1', cp2Point: prev.cp2Point }))
  }

  function backToScenes() {
    setScope((prev) => ({ level: 'scenes', cp2Point: prev.cp2Point, cp1Point: prev.cp1Point }))
  }

  function backToBeats() {
    setScope((prev) => ({ level: 'beats', cp2Point: prev.cp2Point, cp1Point: prev.cp1Point, scenePoint: prev.scenePoint }))
  }

  async function loadSources(): Promise<Source[]> {
    try {
      const srcs = await getSources(id!)
      setSources(srcs)
      if (srcs.length > 0) {
        await Promise.all([
          loadEntities(srcs[0].id),
          loadChronograph(srcs[0].id),
          loadOutlineBlocks(),
        ])
      } else {
        setEntities([])
        setThreads([])
        setCp2Containers([])
        setWorldContext(null)
        setScenePoints([])
        await loadOutlineBlocks()
      }
      return srcs
    } catch {
      return []
    }
  }

  async function loadEntities(sourceId: string) {
    try {
      const data = await getEntities(sourceId)
      setEntities(data)
    } catch {
      /* no entities */
    }
  }

  async function loadWorldContext(sourceId: string) {
    try {
      const wc = await getWorldContext(sourceId)
      setWorldContext(wc)
    } catch { /* not found */ }
  }

  async function loadScenePoints(sourceId: string) {
    try {
      const pts = await getPointsByScope(sourceId, 'grain')
      setScenePoints(pts.filter((p) => p.grainLevel === 1))
    } catch { /* no points */ }
  }

  async function loadBoardCards(sourceId: string) {
    setBoardLoading(true)
    setBoardError(null)
    setShotErrorsCount(0)
    try {
      const formatKey = ['comic_book'].includes(project?.projectType ?? '')
        ? 'comic'
        : 'storyboard'
      const config = FORMAT_CONFIGS[formatKey]
      const scenesWithBeats = await getSceneBeats(sourceId)
      const cards: TimelineCard[] = []
      let shotErrors = 0

      await Promise.all(
        scenesWithBeats.map(async ({ scene, beats }, sceneIdx) => {
          const sceneGroupLabel = `${config.groupLabel} ${scene.ordinal ?? sceneIdx + 1}`
          const groupNumber = scene.ordinal ?? sceneIdx + 1

          await Promise.all(
            beats.map(async (beat, beatIdx) => {
              let shots: BeatShot[] = []
              try {
                shots = await getBeatShots(beat.id)
              } catch {
                shotErrors++
              }
              // Extract entity presence from beat, falling back to parent scene if missing
              const beatPresence = beat.entityPresence ?? []
              const scenePresence = scene.entityPresence ?? []

              // Characters: beat's own → fall back to scene's if beat has none
              const beatCharsRaw = beatPresence.filter(e => e.entityType === 'character').map(e => e.name)
              const beatCharacters = beatCharsRaw.length > 0
                ? beatCharsRaw
                : scenePresence.filter(e => e.entityType === 'character').map(e => e.name)

              // Props: beat's own → fall back to scene's
              const beatPropsRaw = beatPresence.filter(e => e.entityType === 'prop').map(e => e.name)
              const beatProps = beatPropsRaw.length > 0
                ? beatPropsRaw
                : scenePresence.filter(e => e.entityType === 'prop').map(e => e.name)

              // Location: beat's own → scene's entity → scene title → group label (always required)
              const beatLocation =
                beatPresence.find(e => e.entityType === 'location')?.name
                ?? scenePresence.find(e => e.entityType === 'location')?.name
                ?? scene.title
                ?? sceneGroupLabel

              if (shots.length === 0) {
                // Create an empty placeholder card so the beat appears on the board
                cards.push({
                  id: `placeholder-${beat.id}`,
                  pointId: beat.id,
                  label: `${config.cardLabel} ${beat.ordinal ?? beatIdx + 1}`,
                  groupLabel: sceneGroupLabel,
                  groupNumber,
                  imagePrompt: beat.summary ?? beat.title ?? '',
                  imageUrl: null,
                  generatedAt: null,
                  aspectRatio: config.aspectRatio,
                  characters: beatCharacters,
                  location: beatLocation,
                  props: beatProps.length > 0 ? beatProps : undefined,
                  beat: beat.prose ?? beat.summary ?? undefined,
                })
              } else {
                for (const shot of shots) {
                  cards.push({
                    id: shot.id,
                    pointId: beat.id,
                    label: `${config.cardLabel} ${beat.ordinal ?? beatIdx + 1}`,
                    groupLabel: sceneGroupLabel,
                    groupNumber,
                    imagePrompt: shot.prompt,
                    imageUrl: shot.imageUrl,
                    generatedAt: shot.createdAt ?? null,
                    aspectRatio: config.aspectRatio,
                    characters: beatCharacters,
                    location: beatLocation,
                    props: beatProps.length > 0 ? beatProps : undefined,
                    beat: beat.prose ?? beat.summary ?? undefined,
                  })
                }
              }
            }),
          )
        }),
      )

      // Sort by scene then beat ordinal
      cards.sort((a, b) => {
        if (a.groupNumber !== b.groupNumber) return a.groupNumber - b.groupNumber
        return a.label.localeCompare(b.label)
      })
      setShotErrorsCount(shotErrors)
      setBoardCards(cards)
    } catch (err) {
      setBoardError(err instanceof Error ? err.message : 'Failed to load board')
    } finally {
      setBoardLoading(false)
    }
  }

  async function loadChronograph(sourceId: string) {
    try {
      const { threads: t, cp2Containers: containers } = await getChronograph(sourceId)
      setThreads(t)
      setCp2Containers(containers)
      setChronographError(
        t.length === 0
          ? 'No narrative threads yet. Finish bootstrap (points + threading) or re-run the threads stage.'
          : null,
      )
    } catch (err) {
      setThreads([])
      setCp2Containers([])
      setChronographError(
        err instanceof Error ? err.message : 'Failed to load chronograph',
      )
    }
  }

  async function loadOutlineBlocks() {
    if (!id) return
    try {
      const blocks = await getOutlineBlocks(id)
      setOutlineBlocks(blocks)
    } catch {
      setOutlineBlocks([])
    }
  }

  function queueOutlineBlockTextSave(blockId: string, blockText: string) {
    setOutlineBlocks((prev) =>
      prev.map((block) => (
        block.id === blockId
          ? { ...block, blockText }
          : block
      )),
    )

    const existingTimer = outlineSaveTimersRef.current[blockId]
    if (existingTimer) clearTimeout(existingTimer)

    outlineSaveTimersRef.current[blockId] = setTimeout(async () => {
      try {
        await updateOutlineBlock(blockId, { blockText })
      } catch (err) {
        console.error('Failed to save outline block text:', err)
      } finally {
        delete outlineSaveTimersRef.current[blockId]
      }
    }, 300)
  }

  async function handleRunProjection() {
    const sourceId = sources[0]?.id
    if (!sourceId) return

    setProjectionBusy(true)
    try {
      const result = await runProjection(sourceId)
      await loadOutlineBlocks()
      addToast(
        `${result.seeding.seededCount} suggested block${result.seeding.seededCount === 1 ? '' : 's'} seeded into the Chronograph.`,
        'success',
      )
    } catch (err) {
      console.error('Projection run failed:', err)
      addToast(err instanceof Error ? err.message : 'Failed to run projection.', 'error')
    } finally {
      setProjectionBusy(false)
    }
  }

  async function handleAcceptSuggestedBlock(blockId: string) {
    try {
      await acceptProjection(blockId)
      await loadOutlineBlocks()
    } catch (err) {
      console.error('Accept suggested block failed:', err)
    }
  }

  async function handleDismissSuggestedBlock(_blockId: string, projectionResultId?: string | null) {
    if (!projectionResultId) return

    try {
      await dismissProjection(projectionResultId)
      await loadOutlineBlocks()
    } catch (err) {
      console.error('Dismiss suggested block failed:', err)
    }
  }

  async function handleUploadSource() {
    if (!sourceTitle.trim() || !sourceContent.trim()) return
    setUploading(true)
    try {
      await createSource(id!, sourceTitle, sourceContent)
      setSourceTitle('')
      setSourceContent('')
      loadSources()
    } catch {
      /* error */
    } finally {
      setUploading(false)
    }
  }

  async function handleBootstrap() {
    if (!sources.length) return
    setBootstrapping(true)
    try {
      const res = await bootstrapSource(sources[0].id)
      setJob({ id: res.id, status: 'pending', progress: 0 })
    } catch (err) {
      console.error('[Pipeline] bootstrapSource failed:', err)
      setJob({ id: 'local-err', status: 'failed', progress: 0, error: err instanceof Error ? err.message : String(err) })
    } finally {
      setBootstrapping(false)
    }
  }

  async function handleRerun(stages: RerunStage[], force?: boolean) {
    if (!sources.length) return
    setBootstrapping(true)
    try {
      const res = await rerunStages(sources[0].id, stages, force)
      setJob({ id: res.id, status: 'pending', progress: 0 })
    } catch (err) {
      console.error('[Update Project] rerunStages failed:', err)
      setJob({ id: 'local-err', status: 'failed', progress: 0, error: err instanceof Error ? err.message : String(err) })
    } finally {
      setBootstrapping(false)
    }
  }

  async function handleSummarize() {
    if (!sources.length || !scopePoints.length) return
    setSummarizing(true)
    try {
      const pointIds = scopePoints.map((p) => p.id)
      const res = await summarizeScope(sources[0].id, pointIds)
      setScopePoints((prev) =>
        prev.map((p) => {
          const match = res.summaries.find((s) => s.id === p.id)
          return match ? { ...p, summary: match.summary } : p
        }),
      )
    } catch (err) {
      console.error('[Summarize] failed:', err)
    } finally {
      setSummarizing(false)
    }
  }

  async function handleGenerateFrames() {
    if (!sources.length) return
    setGeneratingFrames(true)
    try {
      // Use selected beats, or fall back to all ungenerated
      const beatIds = selectedBeatIds.length > 0
        ? [...new Set(boardCards.filter((c) => selectedBeatIds.includes(c.id)).map((c) => c.pointId))]
        : boardCards.filter((c) => !c.imageUrl).map((c) => c.pointId)
      if (beatIds.length === 0) return
      const res = await generateFrames(sources[0].id, beatIds, 'draft')
      if (res.generated > 0) {
        await loadBoardCards(sources[0].id)
      }
    } catch (err) {
      console.error('[GenerateFrames] failed:', err)
    } finally {
      setGeneratingFrames(false)
    }
  }

  // Group entities by type
  const entityGroups = entities.reduce<Record<string, Entity[]>>((acc, e) => {
    ;(acc[e.entityType] = acc[e.entityType] || []).push(e)
    return acc
  }, {})

  const selectedEntity = selectedEntityDetail ?? entities.find((e) => e.id === selectedEntityId)

  function handleEntitySelect(id: string | null) {
    setSelectedEntityId(id)
    if (!id) {
      setActiveSelection(null)
      setActiveEntityContext(null)
      return
    }
    setActiveSelection({ type: 'entity', entityId: id })
    setActivePointContext(null)
    getEntityContext(id)
      .then(setActiveEntityContext)
      .catch(() => setActiveEntityContext(null))
  }

  async function handleEntityConfirm() {
    if (!job) {
      throw new Error('No active job to confirm — re-run the pipeline and try again.')
    }
    // Normalize types for confirm-entities (DB uses world_detail; legacy UI may send faction)
    const confirmed = extractedEntities.map((e) => {
      const raw = e.entityType as string
      const entityType = (
        raw === 'faction'
          ? 'world_detail'
          : ['character', 'location', 'prop', 'world', 'world_detail'].includes(raw)
            ? raw
            : 'world_detail'
      ) as 'character' | 'location' | 'prop' | 'world' | 'world_detail'
      return {
        id: e.id,
        name: e.name,
        entityType,
        action: 'keep' as const,
      }
    })
    await confirmEntities(job.id, confirmed)
    setShowEntityProfileModal(false)
    setExtractedEntities([])
    // Flip to running so the existing job poll effect resumes phase 2
    setJob((current) => current ? {
      ...current,
      status: 'running',
      stage: 'extract_points',
      progress: 0,
      error: undefined,
    } : current)
  }

  const scopePath = buildScopePath(scope, labels, projectName)


  const sidebarButtons: { key: SidebarView; label: string }[] = [
    { key: 'world', label: 'World' },
    { key: 'writer', label: 'Writer' },
    { key: 'boards', label: 'Boards' },
  ]

  const centerTabs: { key: CenterTab; label: string }[] = [
    { key: 'scripts', label: 'Scripts' },
    { key: 'chronograph', label: 'Chronograph' },
    { key: 'table-read', label: 'Table Read' },
  ]

  const worldSubTabs: { key: WorldSubTab; label: string }[] = [
    { key: 'characters', label: 'Characters' },
    { key: 'locations', label: 'Locations' },
    { key: 'factions', label: 'Factions' },
    { key: 'props', label: 'Props' },
    { key: 'technology', label: 'Technology' },
    { key: 'events', label: 'Events' },
    { key: 'flora', label: 'Flora' },
    { key: 'clocks', label: 'Clocks' },
  ]

  const entityTagColors = ENTITY_TAG_COLORS

  return (
    <div className="h-screen flex flex-col bg-[#0a0a0a] overflow-hidden">
      {/* ═══ Top Bar — extracted to WorkspaceHeader */}
      <WorkspaceHeader
        projectName={projectName}
        labels={labels}
        projectType={projectType}
        job={job}
        showTypeMenu={showTypeMenu}
        showJobError={showJobError}
        onToggleTypeMenu={() => setShowTypeMenu((v) => !v)}
        onChangeProjectType={handleChangeProjectType}
        onToggleJobError={() => setShowJobError((v) => !v)}
        onDismissJob={() => { setJob(null); setShowJobError(false) }}
        onNavigateBack={() => navigate('/dashboard')}
      />

      {/* ═══ Main 3-Panel Layout ═══ */}
      <div className="flex flex-1 overflow-hidden">
        {/* ─── Left Sidebar ─── */}
        <aside className="w-[180px] lg:w-[226px] border-r border-[#1a1a1a] flex flex-col shrink-0">
          {/* Navigation buttons */}
          <div className="p-3 space-y-1 border-b border-[#1a1a1a]">
            {sidebarButtons.map((btn) => (
              <button
                key={btn.key}
                onClick={() => setSidebarView(btn.key)}
                className={`w-full py-2 rounded-lg text-sm font-medium transition-colors ${
                  sidebarView === btn.key
                    ? 'bg-green-600 text-white'
                    : 'text-gray-400 hover:text-white hover:bg-[#1a1a1a]'
                }`}
              >
                {btn.label}
              </button>
            ))}
          </div>

          {/* Permanent Chat Panel - 65% of sidebar height */}
          <div className="flex-1 border-t border-[#1a1a1a] min-h-0" style={{ height: '65%' }}>
            <ChatSidebar 
              sourceId={sources[0]?.id ?? null}
              projectType={projectType}
              scopePath={scopePath}
            />
          </div>
        </aside>

        {/* ─── Center Content ─── */}
        <main className="flex-1 flex flex-col overflow-hidden">
          {/* World sub-view (replaces center tabs when World is selected in sidebar) */}
          {sidebarView === 'world' ? (
            <WorldView
              entities={entities}
              entityGroups={entityGroups}
              job={job}
              setJob={setJob}
              worldSubTab={worldSubTab}
              setWorldSubTab={setWorldSubTab}
              worldSubTabs={worldSubTabs}
              selectedEntity={selectedEntity}
              selectedEntityId={selectedEntityId}
              setSelectedEntityId={handleEntitySelect}
              entityTagColors={entityTagColors}
              worldContext={worldContext}
              scenePoints={scenePoints}
              projectName={projectName}
              project={project}
              threads={threads}
              sourceId={sources[0]?.id ?? null}
              projectId={id!}
              sources={sources}
              onSourceCreated={async () => {
                const srcs = await getSources(id!)
                setSources(srcs)
              }}
              onBuildComplete={async () => {
                const srcs = await loadSources()
                if (srcs.length > 0) {
                  const [wc] = await Promise.all([
                    getWorldContext(srcs[0].id).catch(() => null),
                    loadScenePoints(srcs[0].id),
                    centerTab === 'board' ? loadBoardCards(srcs[0].id) : Promise.resolve(),
                  ])
                  setWorldContext(wc)
                } else {
                  setWorldContext(null)
                  setScenePoints([])
                }
              }}
              onProjectTypeChange={handleChangeProjectType}
              onMediaStyleChange={handleChangeMediaStyle}
              styleJustChanged={styleJustChanged}
              regeneratingPortraits={regeneratingPortraits}
              onRegeneratePortraits={handleRegeneratePortraits}
            />
          ) : (
            <>
              {/* Center tabs */}
              <div className="flex items-center justify-between px-6 py-3 border-b border-[#1a1a1a] shrink-0">
                <div className="flex items-center gap-4">
                  {/* Workflow route indicator */}
                  <span className="text-xs text-gray-600 flex items-center gap-1.5 shrink-0" title={workflow.description}>
                    <span>{workflow.emoji}</span>
                    <span className="hidden sm:inline text-gray-500">{workflow.label}</span>
                  </span>
                  <span className="text-gray-700">|</span>
                  {centerTabs.map((t, i) => (
                    <div key={t.key} className="flex items-center gap-6">
                      {i > 0 && <span className="text-gray-700">|</span>}
                      <button
                        onClick={() => setCenterTab(t.key)}
                        className={`text-sm font-medium transition-colors ${
                          centerTab === t.key
                            ? 'text-green-500 border-b-2 border-green-500 pb-0.5'
                            : 'text-gray-500 hover:text-gray-300'
                        }`}
                      >
                        {t.label}
                      </button>
                    </div>
                  ))}
                </div>
                <div className="flex items-center gap-2">
                  {centerTab !== 'board' && (
                    <button
                      title="Add a new segment at the current scope level"
                      className="flex items-center gap-2 px-5 py-2 bg-green-600 hover:bg-green-500 rounded-lg text-sm font-medium text-white transition-colors"
                    >
                      <Plus className="w-4 h-4" />
                      Add Segment
                    </button>
                  )}
                  {centerTab === 'board' && (
                    <button
                      onClick={handleGenerateFrames}
                      disabled={generatingFrames || !boardCards.length}
                      className="flex items-center gap-2 px-5 py-2 bg-orange-600 hover:bg-orange-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg text-sm font-medium text-white transition-colors"
                    >
                      {generatingFrames ? (
                        <svg className="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" className="opacity-25" /><path d="M4 12a8 8 0 018-8" stroke="currentColor" strokeWidth="3" strokeLinecap="round" className="opacity-75" /></svg>
                      ) : (
                        <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3" y="3" width="18" height="18" rx="2" /><circle cx="8.5" cy="8.5" r="1.5" /><path d="m21 15-5-5L5 21" /></svg>
                      )}
                      {generatingFrames
                        ? 'Generating…'
                        : selectedBeatIds.length > 1
                        ? `Generate (${selectedBeatIds.length})`
                        : selectedBeatIds.length === 1
                        ? 'Generate'
                        : `Generate All (${boardCards.filter((c) => !c.imageUrl).length})`}
                    </button>
                  )}
                  {centerTab !== 'board' && (
                    <button
                      onClick={handleSummarize}
                      disabled={summarizing || !scopePoints.length}
                      className="flex items-center gap-2 px-5 py-2 bg-purple-600 hover:bg-purple-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg text-sm font-medium text-white transition-colors"
                    >
                      {summarizing ? (
                        <svg className="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" className="opacity-25" /><path d="M4 12a8 8 0 018-8" stroke="currentColor" strokeWidth="3" strokeLinecap="round" className="opacity-75" /></svg>
                      ) : (
                        <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M4 6h16M4 12h10M4 18h14" strokeLinecap="round" /></svg>
                      )}
                      {summarizing ? 'Summarizing…' : 'Summarize'}
                    </button>
                  )}
                </div>
              </div>

              {/* Scope breadcrumb — hidden on board tab */}
              {centerTab !== 'board' && (
                <div className="px-6 py-2 border-b border-[#1a1a1a] shrink-0">
                  <ScopeBreadcrumb
                    scope={scope}
                    projectName={projectName}
                    labels={labels}
                    onBackToCP3={backToCP3}
                    onBackToCP2={backToCP2}
                    onBackToCP1={backToCP1}
                    onBackToScenes={backToScenes}
                    onBackToBeats={backToBeats}
                  />
                </div>
              )}

              {/* System messenger */}
              {id && unseenChanges.length > 0 && (
                <SystemMessenger
                  projectId={id}
                  entries={unseenChanges}
                  onApply={(stages) => handleRerun(stages)}
                />
              )}

              {/* Board tab — full-height, no padding wrapper */}
              {centerTab === 'board' && (
                <div className="flex-1 min-h-0 overflow-hidden flex flex-col">
                  {shotErrorsCount > 0 && (
                    <div className="flex items-center gap-2 px-4 py-2 bg-yellow-500/10 border-b border-yellow-500/20 shrink-0">
                      <AlertCircle className="w-4 h-4 text-yellow-500 shrink-0" />
                      <span className="text-yellow-500 text-xs">
                        {shotErrorsCount} shot{shotErrorsCount !== 1 ? 's' : ''} failed to load — cards shown as placeholders
                      </span>
                      <button
                        onClick={() => loadBoardCards(sources[0].id)}
                        className="ml-auto text-xs text-yellow-500/70 hover:text-yellow-400 transition-colors"
                      >
                        Retry
                      </button>
                    </div>
                  )}
                  {boardLoading ? (
                    <div className="flex items-center justify-center h-full gap-3">
                      <Loader2 className="w-5 h-5 text-green-400 animate-spin" />
                      <span className="text-gray-500 text-sm">Loading board...</span>
                    </div>
                  ) : boardError ? (
                    <div className="flex flex-col items-center justify-center h-full gap-3">
                      <p className="text-red-400 text-sm">{boardError}</p>
                      <button
                        onClick={() => loadBoardCards(sources[0].id)}
                        className="px-4 py-2 bg-[#1a1a1a] border border-[#2a2a2a] rounded text-xs text-gray-400 hover:text-white transition-colors"
                      >
                        Retry
                      </button>
                    </div>
                  ) : (
                    <LucidboardRoot
                      projectId={id ?? ''}
                      sourceId={sources[0]?.id}
                      format={['comic_book'].includes(project?.projectType ?? '') ? 'comic' : 'storyboard'}
                      initialCards={boardCards}
                      onCardClick={async (card) => {
                        // Resolve beat → scene (GP1) → CP1, then navigate to ScriptView
                        try {
                          const beatPt = await getPointDetail(card.pointId)
                          // beatPt.parentId = GP1 scene
                          if (beatPt.parentId) {
                            const scenePt = await getPointDetail(beatPt.parentId)
                            // scenePt.parentId = CP1
                            if (scenePt.parentId) {
                              const cp1Pt = await getPointDetail(scenePt.parentId)
                              setScope((prev) => ({
                                ...prev,
                                level: 'scenes',
                                cp1Point: {
                                  id: cp1Pt.id,
                                  title: cp1Pt.title ?? null,
                                  summary: cp1Pt.summary ?? null,
                                  prose: cp1Pt.prose ?? null,
                                  ordinal: cp1Pt.ordinal ?? null,
                                  coarseLevel: cp1Pt.coarseLevel ?? null,
                                  grainLevel: cp1Pt.grainLevel ?? null,
                                  parentId: cp1Pt.parentId ?? null,
                                  pointClass: cp1Pt.pointClass,
                                  pointType: cp1Pt.pointType ?? null,
                                  breadcrumb: cp1Pt.breadcrumb ?? null,
                                },
                              }))
                            } else {
                              setScope((prev) => ({ ...prev, level: 'scenes' }))
                            }
                          } else {
                            setScope((prev) => ({ ...prev, level: 'scenes' }))
                          }
                        } catch {
                          setScope((prev) => ({ ...prev, level: 'scenes' }))
                        }
                        setScriptFocusBeatId(card.pointId)
                        setCenterTab('scripts')
                        setSidebarView('writer')
                      }}
                      onSelectionChange={setSelectedBeatIds}
                    />
                  )}
                </div>
              )}

              {/* ScriptView — full-height, shown when drilled into a CP1 (scenes/beats/prose scope) */}
              {centerTab === 'scripts' && (scope.level === 'scenes' || scope.level === 'beats' || scope.level === 'prose') && (
                <div className="flex-1 overflow-hidden flex flex-col min-h-0">
                  <ScriptView
                    ref={scriptViewRef}
                    sourceId={sources[0]?.id}
                    cp1PointId={scope.cp1Point?.id}
                    focusBeatId={scriptFocusBeatId}
                  />
                </div>
              )}

              {/* Tab content — scrollable, for non-board tabs */}
              <div className={`flex-1 overflow-y-auto p-6 ${centerTab === 'board' || (centerTab === 'scripts' && (scope.level === 'scenes' || scope.level === 'beats' || scope.level === 'prose')) ? 'hidden' : ''}`}>
                {/* New World / Start From Scratch — shown when no sources exist yet */}
                {sources.length === 0 && (
                  <NewWorldEmptyState
                    currentWorkflow={currentWorkflow}
                    onSelectWorkflow={(route) => {
                      // Switch to the appropriate view for the selected workflow
                      if (route === 'world-first') {
                        setSidebarView('world')
                      } else if (route === 'chronograph-first') {
                        setSidebarView('world')
                        setCenterTab('chronograph')
                      } else if (route === 'direct-write') {
                        setSidebarView('writer')
                        setCenterTab('scripts')
                      } else if (route === 'board-first') {
                        setSidebarView('boards')
                      }
                    }}
                  />
                )}

                {/* Level cp3 — Project overview */}
                {sources.length > 0 && centerTab === 'scripts' && scope.level === 'cp3' && (
                  <ProjectOverviewCard
                    projectName={projectName}
                    source={sources[0]}
                    cp3Point={cp3Point}
                    entryLabel={labels.cp2}
                    onEnterProject={drillIntoScenes}
                  />
                )}

                {/* Level cp2 — CP2 containers */}
                {sources.length > 0 && centerTab === 'scripts' && scope.level === 'cp2' && (
                  <ScopeGridView
                    points={scopePoints}
                    loading={loadingScopePoints}
                    cardLabel={labels.cp2}
                    emptyLabel={`No ${labels.cp2.toLowerCase()}s yet`}
                    onDrillDown={drillIntoCP1}
                    onViewScript={() => {}}
                    sourceId={sources[0]?.id}
                    parentPointId={null}
                    pointType={labels.cp2.toLowerCase()}
                    pointClass="coarse"
                    coarseLevel={2}
                    onPointsChange={setScopePoints}
                  />
                )}

                {/* Level cp1 — CP1 units within a CP2 */}
                {sources.length > 0 && centerTab === 'scripts' && scope.level === 'cp1' && (
                  <ScopeGridView
                    points={scopePoints}
                    loading={loadingScopePoints}
                    cardLabel={labels.cp1}
                    emptyLabel={`No ${labels.cp1.toLowerCase()}s yet`}
                    onDrillDown={drillIntoScenesFromCP1}
                    onViewScript={() => {}}
                    sourceId={sources[0]?.id}
                    parentPointId={scope.cp2Point?.id ?? null}
                    pointType={labels.cp1.toLowerCase()}
                    pointClass="coarse"
                    coarseLevel={1}
                    onPointsChange={setScopePoints}
                  />
                )}

                {/* scenes, beats, and prose scope levels are handled by ScriptView above the scrollable div */}
                {sources.length > 0 && centerTab === 'chronograph' && (
                  <div className="flex flex-col h-full">
                    {chronographError && (
                      <div className="mx-3 mt-3 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-sm text-amber-100">
                        {chronographError}
                      </div>
                    )}
                    {!chronographError && threads.length === 0 && (
                      <div className="mx-3 mt-3 rounded-md border border-slate-600 bg-slate-800/60 px-3 py-2 text-sm text-slate-300">
                        Chronograph is empty — waiting for threads from the bootstrap pipeline.
                      </div>
                    )}
                    <TensionGraph
                      threads={threads.map((t) => ({
                        id: t.threadId,
                        name: t.name,
                        color: t.color ?? '#888',
                      }))}
                      episodes={(cp2Containers.length > 0
                        ? cp2Containers
                        : threads.flatMap((t) => t.data).reduce<CP2Container[]>((acc, p) => {
                            if (!p.pointId || acc.some((c) => c.id === p.pointId)) return acc
                            acc.push({
                              id: p.pointId,
                              label: p.label ?? `Beat ${p.position}`,
                              ordinal: p.position,
                              startPosition: p.position,
                              endPosition: p.position,
                            })
                            return acc
                          }, [])
                      ).map((c) => ({
                        id: c.id,
                        title: c.label,
                        ordinal: c.ordinal,
                      }))}
                      outlineBlocks={outlineBlocks.map((b) => ({
                        id: b.id,
                        threadId: b.threadId,
                        columnId: b.targetPointId,
                        status: b.status as 'outline' | 'committed' | 'stale' | 'suggested',
                        blockText: b.blockText,
                        tensionTarget: b.tensionTarget ?? 0.5,
                        sortOrder: b.sortOrder,
                        projectionResultId: b.projectionResultId ?? null,
                      }))}
                      activeThreads={activeThread ? new Set([activeThread]) : new Set()}
                      onThreadToggle={(threadId) => setActiveThread(
                        activeThread === threadId ? null : threadId
                      )}
                      onNodeCreate={async (threadId, episodeId, tensionTarget) => {
                        if (!id) return
                        await createOutlineBlock(id, {
                          blockText: '',
                          threadId,
                          targetPointId: episodeId,
                          tensionTarget,
                        })
                        loadOutlineBlocks()
                      }}
                      onNodeDrag={async (blockId, tensionTarget, episodeId) => {
                        await moveOutlineBlock(blockId, {
                          targetPointId: episodeId,
                          tensionTarget,
                        })
                        loadOutlineBlocks()
                      }}
                      onNodeExecute={async (blockId, engine) => {
                        await executeOutlineBlock(blockId, engine === 'opus')
                        loadOutlineBlocks()
                      }}
                      onAcceptSuggested={handleAcceptSuggestedBlock}
                      onDismissSuggested={handleDismissSuggestedBlock}
                      onRunProjection={handleRunProjection}
                      projectionBusy={projectionBusy}
                      onBlockTextChange={queueOutlineBlockTextSave}
                      onWriteManually={() => {
                        setCenterTab('scripts')
                      }}
                      breadcrumbPath={[
                        { label: labels.cp3, id: 'cp3', level: 'series' as const },
                        { label: labels.cp2, id: 'cp2', level: 'season' as const },
                      ]}
                      onBreadcrumbClick={() => {}}
                    />
                  </div>
                )}
                {sources.length > 0 && centerTab === 'table-read' && (
                  <TableReadView sourceId={sources[0]?.id ?? null} />
                )}
                {/* Swimlanes moved into Chronograph as a view mode toggle */}
              </div>
            </>
          )}
        </main>

        {/* ─── Right Sidebar (writer + chronograph only — World has upload in settings panel) ─── */}
        {sidebarView !== 'world' && (sidebarView === 'writer' || centerTab === 'chronograph') && (
        <aside className="w-[220px] border-l border-[#1a1a1a] p-4 space-y-6 shrink-0 overflow-y-auto">
          {centerTab === 'chronograph' ? (
            <>
              {/* Selection indicator badge */}
              {activeSelection && (
                <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[#111] border border-[#2a2a2a] text-xs">
                  <span className="text-gray-500 shrink-0">Viewing:</span>
                  <span className="text-white font-medium truncate flex-1">
                    {activeSelection.type === 'point'
                      ? (chronoPointSummary?.title ?? `Point ${activeSelection.position ?? activeSelection.pointId}`)
                      : (activeEntityContext?.entity.name ?? activeSelection.entityId)}
                  </span>
                  <button
                    onClick={() => {
                      setActiveSelection(null)
                      setActivePointContext(null)
                      setActiveEntityContext(null)
                    }}
                    className="text-gray-600 hover:text-gray-300 shrink-0 transition-colors"
                    aria-label="Clear selection"
                  >
                    ✕
                  </button>
                </div>
              )}

              {/* Narratives — click to set active thread (highlights in chronograph) */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 mb-3">Narratives</h4>
                {(() => {
                  const baseThreads = activePointContext
                    ? activePointContext.threads
                    : activeEntityContext
                    ? activeEntityContext.threads
                    : threads
                  const allThreads = baseThreads
                  const mainPlot = allThreads.filter((t) => t.isMainPlot)
                  const storyNarratives = allThreads.filter((t) => !t.isMainPlot && t.narrativeType === 'story_narrative')
                  const characterArcs = allThreads.filter((t) => !t.isMainPlot && (t.narrativeType === 'character_arc' || !t.narrativeType))
                  const subplots = allThreads.filter((t) => t.narrativeType === 'subplot' || t.threadType === 'subplot')
                  const thematicArcs = allThreads.filter((t) => t.narrativeType === 'thematic_arc')

                  if (allThreads.length === 0) {
                    return <p className="text-[10px] text-gray-600">No narrative threads yet</p>
                  }

                  const renderThread = (t: typeof allThreads[0]) => {
                    const isActive = activeThread === t.threadId
                    return (
                      <button
                        key={t.threadId}
                        onClick={() => setActiveThread(isActive ? null : t.threadId)}
                        className="w-full flex items-center gap-2 px-3 py-2 rounded-lg border text-xs font-semibold transition-all"
                        style={{
                          borderColor: isActive ? t.color : '#2a2a2a',
                          color: isActive ? t.color : '#666',
                          backgroundColor: isActive ? `${t.color}12` : 'transparent',
                          boxShadow: isActive ? `0 0 8px ${t.color}40` : 'none',
                        }}
                      >
                        <div
                          className="w-2 h-2 rounded-full shrink-0"
                          style={{
                            background: t.color,
                            boxShadow: isActive ? `0 0 5px ${t.color}` : 'none',
                          }}
                        />
                        <span className="truncate text-left">{t.name}</span>
                      </button>
                    )
                  }

                  return (
                    <div className="space-y-4">
                      {mainPlot.length > 0 && (
                        <div className="space-y-2">
                          {mainPlot.map((t) => {
                            const isActive = activeThread === t.threadId
                            return (
                              <button
                                key={t.threadId}
                                onClick={() => setActiveThread(isActive ? null : t.threadId)}
                                className="w-full flex items-center gap-2 px-3 py-2 rounded-lg border text-xs font-semibold transition-all"
                                style={{
                                  borderColor: t.color,
                                  color: t.color,
                                  backgroundColor: isActive ? `${t.color}20` : `${t.color}08`,
                                  boxShadow: isActive ? `0 0 8px ${t.color}40` : `inset 0 0 0 1px ${t.color}30`,
                                }}
                              >
                                <span className="shrink-0 text-[11px]">★</span>
                                <div
                                  className="w-2 h-2 rounded-full shrink-0"
                                  style={{
                                    background: t.color,
                                    boxShadow: isActive ? `0 0 5px ${t.color}` : 'none',
                                  }}
                                />
                                <span className="truncate text-left">{t.name}</span>
                              </button>
                            )
                          })}
                        </div>
                      )}
                      {storyNarratives.length > 0 && (
                        <div className="space-y-2">
                          <p className="text-[10px] uppercase tracking-wider text-gray-600 px-1">Story Narratives</p>
                          {storyNarratives.map(renderThread)}
                        </div>
                      )}
                      {characterArcs.length > 0 && (
                        <div className="space-y-2">
                          <p className="text-[10px] uppercase tracking-wider text-gray-600 px-1">Character Arcs</p>
                          {characterArcs.map(renderThread)}
                        </div>
                      )}
                      {subplots.length > 0 && (
                        <div className="space-y-2">
                          <p className="text-[10px] uppercase tracking-wider text-gray-600 px-1">Subplots</p>
                          {subplots.map(renderThread)}
                        </div>
                      )}
                      {thematicArcs.length > 0 && (
                        <div className="space-y-2">
                          <p className="text-[10px] uppercase tracking-wider text-gray-600 px-1">Thematic Arcs</p>
                          {thematicArcs.map(renderThread)}
                        </div>
                      )}
                    </div>
                  )
                })()}
              </div>

              {/* Narrative Detail Card — shown when a thread is active */}
              {activeThread && (() => {
                const thread = threads.find(
                  (t) => t.threadId === activeThread,
                )
                if (!thread) return null
                return (
                  <div className="border border-[#2a2a2a] rounded-lg bg-[#111] p-3 space-y-2">
                    <div className="flex items-center gap-2">
                      <div
                        className="w-2.5 h-2.5 rounded-full"
                        style={{ backgroundColor: thread.color }}
                      />
                      <span className="text-xs font-semibold text-white">{thread.name}</span>
                    </div>
                    {thread.description && (
                      <p className="text-[11px] text-gray-400 leading-relaxed">{thread.description}</p>
                    )}
                    {thread.threadType && (
                      <p className="text-[10px] text-gray-600">
                        Type: <span className="text-gray-400">{thread.threadType}</span>
                      </p>
                    )}
                    {/* Data points list */}
                    <div>
                      <p className="text-[10px] text-gray-600 mb-1">
                        Events ({thread.data.length})
                      </p>
                      <div
                        className="space-y-1 overflow-y-auto"
                        style={{ maxHeight: 140 }}
                      >
                        {thread.data
                          .slice()
                          .sort((a, b) => a.position - b.position)
                          .map((dp, i) => (
                            <div
                              key={i}
                              className="flex items-center justify-between text-[11px] px-2 py-1 rounded"
                              style={{ backgroundColor: 'transparent' }}
                            >
                              <span className="text-gray-300 truncate mr-2">
                                {dp.label || `Point ${dp.position}`}
                              </span>
                              <span className="text-gray-600 shrink-0">{dp.intensity}</span>
                            </div>
                          ))}
                      </div>
                    </div>
                  </div>
                )
              })()}

              {/* Characters — context-aware for active selection */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 mb-1">Characters</h4>
                {(() => {
                  if (activePointContext) {
                    const ctxChars = activePointContext.entities.filter((e) => e.entityType === 'character')
                    if (ctxChars.length === 0) {
                      return <p className="text-[10px] text-gray-600">No characters at this point</p>
                    }
                    return (
                      <div className="space-y-2">
                        {ctxChars.map((e) => (
                          <span key={e.id} className="px-3 py-1.5 rounded-lg bg-orange-500/10 border border-orange-500/20 text-xs font-medium text-orange-300">{e.name}</span>
                        ))}
                      </div>
                    )
                  }
                  if (activeEntityContext) {
                    const ent = activeEntityContext.entity
                    return (
                      <div className="space-y-2">
                        <span className="px-3 py-1.5 rounded-lg bg-orange-500/10 border border-orange-500/20 text-xs font-medium text-orange-300">{ent.name}</span>
                        {(entityGroups['character'] || []).filter((e) => e.id !== ent.id).slice(0, 5).map((e) => (
                          <span key={e.id} className="px-3 py-1.5 rounded-lg bg-orange-500/10 border border-orange-500/20 text-xs font-medium text-orange-300">{e.name}</span>
                        ))}
                      </div>
                    )
                  }
                  const chars = entityGroups['character'] || []
                  if (chars.length === 0) {
                    return (
                      <p className="text-[10px] text-gray-600">No entities extracted yet</p>
                    )
                  }
                  return (
                    <div className="space-y-2">
                      {chars.slice(0, 6).map((e) => (
                        <span key={e.id} className="px-3 py-1.5 rounded-lg bg-orange-500/10 border border-orange-500/20 text-xs font-medium text-orange-300">{e.name}</span>
                      ))}
                    </div>
                  )
                })()}
              </div>
            </>
          ) : (
            <>
              {/* Entities */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 mb-3">Entities</h4>
                {(() => {
                  // Aggregate unique entities from visible scope points
                  const seen = new Map<string, { entityId: string; name: string; entityType: string }>()
                  for (const pt of scopePoints) {
                    for (const ep of pt.entityPresence ?? []) {
                      if (!seen.has(ep.entityId)) {
                        seen.set(ep.entityId, ep)
                      }
                    }
                  }
                  const grouped = new Map<string, Array<{ entityId: string; name: string; entityType: string }>>()
                  for (const ep of seen.values()) {
                    const arr = grouped.get(ep.entityType) ?? []
                    arr.push(ep)
                    grouped.set(ep.entityType, arr)
                  }
                  if (seen.size === 0) {
                    return (
                      <p className="text-[10px] text-gray-600">No entities tagged at this level</p>
                    )
                  }
                  return (
                    <div className="space-y-3">
                      {(['character', 'location', 'faction', 'prop'] as const).map((type) => {
                        const items = grouped.get(type)
                        if (!items?.length) return null
                        return (
                          <div key={type}>
                            <p className={`text-[10px] font-medium mb-1 capitalize ${entityTagColors[type]?.split(' ')[1] || 'text-gray-500'}`}>{type}s</p>
                            <div className="flex flex-wrap gap-1">
                              {items.map((ep) => (
                                <span
                                  key={ep.entityId}
                                  className={`px-2 py-1 rounded-full border text-[10px] font-medium ${entityTagColors[type]}`}
                                >
                                  {ep.name}
                                </span>
                              ))}
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  )
                })()}
              </div>
            </>
          )}
        </aside>
        )}
      </div>

      {/* ═══ Entity Profile Modal ═══ */}
      {showEntityProfileModal && extractedEntities.length > 0 && (
        <EntityProfileModal
          entities={extractedEntities}
          onConfirm={handleEntityConfirm}
        />
      )}



      {/* Close type menu on outside click */}
      {showTypeMenu && (
        <div className="fixed inset-0 z-40" onClick={() => setShowTypeMenu(false)} />
      )}
    </div>
  )
}

/* ════════════════════════════════════
   Helpers
   ════════════════════════════════════ */
function buildScopePath(
  scope: ScopeState,
  labels: { cp2: string; cp1: string; gp1: string; gp2: string },
  projectName: string,
): string {
  if (scope.level === 'cp3' || scope.level === 'cp2') return projectName
  const cp2Label = scope.cp2Point?.title ?? labels.cp2
  const cp1Label = scope.cp1Point?.title ?? labels.cp1
  if (scope.level === 'cp1') return `${projectName} > ${cp2Label} > ${labels.cp1}`
  if (scope.level === 'scenes') return `${projectName} > ${cp2Label} > ${cp1Label} > ${labels.gp1}`
  const sceneLabel = scope.scenePoint?.title ?? labels.gp1
  if (scope.level === 'beats') return `${projectName} > ${cp2Label} > ${cp1Label} > ${sceneLabel} > ${labels.gp2}`
  const beatLabel = scope.beatPoint?.title ?? labels.gp2
  return `${projectName} > ${cp2Label} > ${cp1Label} > ${sceneLabel} > ${beatLabel} > Script`
}

/* ════════════════════════════════════
   Scope Breadcrumb
   ════════════════════════════════════ */
function ScopeBreadcrumb({
  scope,
  projectName,
  labels,
  onBackToCP3,
  onBackToCP2,
  onBackToCP1,
  onBackToScenes,
  onBackToBeats,
}: {
  scope: ScopeState
  projectName: string
  labels: { cp2: string; cp1: string; gp1: string; gp2: string }
  onBackToCP3: () => void
  onBackToCP2: () => void
  onBackToCP1: () => void
  onBackToScenes: () => void
  onBackToBeats: () => void
}) {
  const cp2Label = scope.cp2Point?.title ?? labels.cp2
  const cp1Label = scope.cp1Point?.title ?? labels.cp1
  const sceneLabel = scope.scenePoint
    ? (scope.scenePoint.title ?? `${labels.gp1} ${scope.scenePoint.ordinal ?? ''}`)
    : null
  const beatLabel = scope.beatPoint
    ? (scope.beatPoint.title ?? `${labels.gp2} ${scope.beatPoint.ordinal ?? ''}`)
    : null
  const atRoot = scope.level === 'cp3' || scope.level === 'cp2'

  return (
    <div className="flex items-center gap-1 text-sm font-bold flex-wrap font-mono">
      {/* Project name */}
      {atRoot ? (
        <span className="text-green-400">{projectName}</span>
      ) : (
        <button onClick={onBackToCP3} className="text-green-400 hover:text-green-300 transition-colors">
          {projectName}
        </button>
      )}

      {/* CP2 segment — only show when deeper than cp2 (cp2 is the new root) */}
      {(['cp1', 'scenes', 'beats', 'prose'] as ScopeLevel[]).includes(scope.level) && (
        <>
          <span className="text-green-600">{'>'}</span>
          <button onClick={onBackToCP2} className="text-green-400 hover:text-green-300 transition-colors">
            {cp2Label}
          </button>
        </>
      )}

      {/* CP1 segment */}
      {(['cp1', 'scenes', 'beats', 'prose'] as ScopeLevel[]).includes(scope.level) && (
        <>
          <span className="text-green-600">{'>'}</span>
          {scope.level === 'cp1' ? (
            <span className="text-green-400">{labels.cp1}</span>
          ) : (
            <button onClick={onBackToCP1} className="text-green-400 hover:text-green-300 transition-colors">
              {cp1Label}
            </button>
          )}
        </>
      )}

      {/* GP1 scenes segment */}
      {(['scenes', 'beats', 'prose'] as ScopeLevel[]).includes(scope.level) && (
        <>
          <span className="text-green-600">{'>'}</span>
          {scope.level === 'scenes' ? (
            <span className="text-green-400">{labels.gp1}</span>
          ) : (
            <button onClick={onBackToScenes} className="text-green-400 hover:text-green-300 transition-colors">
              {labels.gp1}
            </button>
          )}
        </>
      )}

      {/* Scene title (beats / prose) */}
      {(['beats', 'prose'] as ScopeLevel[]).includes(scope.level) && sceneLabel && (
        <>
          <span className="text-green-600">{'>'}</span>
          {scope.level === 'beats' ? (
            <span className="text-green-400">{sceneLabel}</span>
          ) : (
            <button onClick={onBackToBeats} className="text-green-400 hover:text-green-300 transition-colors">
              {sceneLabel}
            </button>
          )}
        </>
      )}

      {/* Beat title (prose) */}
      {scope.level === 'prose' && beatLabel && (
        <>
          <span className="text-green-600">{'>'}</span>
          <span className="text-green-400">{beatLabel}</span>
        </>
      )}
    </div>
  )
}

/* ════════════════════════════════════
   Project Overview Card — cp3 level
   ════════════════════════════════════ */
function ProjectOverviewCard({
  projectName,
  source,
  cp3Point,
  entryLabel,
  onEnterProject,
}: {
  projectName: string
  source?: Source
  cp3Point: ScopePoint | null
  entryLabel: string
  onEnterProject: () => void
}) {
  return (
    <div className="max-w-2xl mx-auto w-full">
      <div className="bg-[#0f0f0f] border border-[#2a2a2a] rounded-xl p-8 space-y-6">
        {/* Header */}
        <div>
          <p className="text-xs text-gray-600 font-mono mb-1 uppercase tracking-widest">Project</p>
          <h2 className="text-2xl font-semibold text-white">{projectName}</h2>
          {source && <p className="text-sm text-gray-500 mt-1">{source.name}</p>}
        </div>

        {/* CP3 summary */}
        {cp3Point?.summary && (
          <div className="bg-[#111] border border-[#1e1e1e] rounded-lg p-4">
            <p className="text-xs text-green-600 font-mono mb-2 uppercase tracking-widest">Overview</p>
            <p className="text-sm text-gray-300 leading-relaxed">{cp3Point.summary}</p>
          </div>
        )}

        {/* Enter project */}
        <button
          onClick={onEnterProject}
          className="flex items-center gap-2 px-5 py-2.5 bg-green-600 hover:bg-green-500 rounded-lg text-sm font-medium text-white transition-colors"
        >
          View {entryLabel}s
          <ChevronRight className="w-4 h-4" />
        </button>
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   Swimlane View — ◈SWL
   Narrative threads as horizontal timelines.
   Each thread is a lane; plot points are nodes placed by position.
   CP2 container spans shown as section backgrounds.
   ════════════════════════════════════ */
function SwimlaneView({
  threads,
  cp2Containers,
  sourceId,
}: {
  threads: ChronoThread[]
  cp2Containers: CP2Container[]
  sourceId: string | null
}) {
  const [hoveredPoint, setHoveredPoint] = React.useState<{ threadName: string; label: string; intensity: number; position: number } | null>(null)

  const activeThreads = threads.filter((t) => t.data.length > 0)

  if (!sourceId || activeThreads.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <p className="text-gray-500 text-sm">No narrative threads yet.</p>
        <p className="text-gray-700 text-xs mt-1">Run the pipeline to extract story structure.</p>
      </div>
    )
  }

  const allPositions = activeThreads.flatMap((t) => t.data.map((d) => d.position))
  const minPos = Math.min(...allPositions, 0)
  const maxPos = Math.max(...allPositions, 1)
  const range = maxPos - minPos || 1

  function posToPercent(pos: number) {
    return ((pos - minPos) / range) * 100
  }

  return (
    <div className="w-full overflow-x-auto">
      {/* Section header: CP2 containers as column spans */}
      {cp2Containers.length > 0 && (
        <div className="relative h-7 mb-1 ml-[160px]">
          {cp2Containers.map((c) => {
            const left = posToPercent(c.startPosition)
            const width = posToPercent(c.endPosition) - left
            return (
              <div
                key={c.id}
                className="absolute top-0 h-full flex items-center justify-center text-[10px] text-gray-600 border-l border-[#2a2a2a] overflow-hidden"
                style={{ left: `${left}%`, width: `${width}%` }}
                title={c.label}
              >
                <span className="truncate px-1">{c.label}</span>
              </div>
            )
          })}
        </div>
      )}

      {/* Swimlanes */}
      <div className="space-y-px">
        {activeThreads.map((thread) => (
          <div key={thread.threadId ?? thread.name} className="flex items-center group">
            {/* Lane label */}
            <div
              className="w-[160px] shrink-0 pr-3 text-right text-[11px] text-gray-500 group-hover:text-gray-300 transition-colors truncate"
              style={{ color: thread.color }}
              title={thread.name}
            >
              {thread.name}
            </div>

            {/* Lane track */}
            <div className="flex-1 relative h-10 bg-[#0d0d0d] border-b border-[#1a1a1a]">
              {/* Track baseline */}
              <div className="absolute top-1/2 left-0 right-0 h-px" style={{ backgroundColor: thread.color + '22' }} />

              {/* Plot points */}
              {thread.data.map((dp, idx) => {
                const left = posToPercent(dp.position)
                const radius = 4 + (dp.intensity / 100) * 6
                const opacity = 0.4 + (dp.intensity / 100) * 0.6

                return (
                  <div
                    key={dp.pointId ?? idx}
                    className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 rounded-full cursor-pointer transition-all hover:scale-150 hover:z-10"
                    style={{
                      left: `${left}%`,
                      width: radius * 2,
                      height: radius * 2,
                      backgroundColor: thread.color,
                      opacity,
                    }}
                    onMouseEnter={() => setHoveredPoint({
                      threadName: thread.name,
                      label: dp.label ?? `Point ${dp.position}`,
                      intensity: dp.intensity,
                      position: dp.position,
                    })}
                    onMouseLeave={() => setHoveredPoint(null)}
                  />
                )
              })}
            </div>
          </div>
        ))}
      </div>

      {/* Hover tooltip */}
      {hoveredPoint && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg px-4 py-2 text-xs text-gray-300 pointer-events-none z-50 shadow-lg">
          <span className="text-gray-500">{hoveredPoint.threadName} · </span>
          <span className="text-white font-medium">{hoveredPoint.label}</span>
          <span className="text-gray-600 ml-2">intensity {Math.round(hoveredPoint.intensity)}</span>
        </div>
      )}

      {/* Legend */}
      <div className="mt-6 flex flex-wrap gap-3">
        {activeThreads.map((t) => (
          <div key={t.threadId ?? t.name} className="flex items-center gap-1.5 text-xs text-gray-500">
            <div className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: t.color }} />
            <span>{t.name}</span>
            {t.isMainPlot && <span className="text-[10px] text-gray-700">(main)</span>}
          </div>
        ))}
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   Scope Grid View — Editable outline cards (◈OUI-34)
   CP2/CP1/beat level — each card is an editable block with inline title + summary.
   Supports add, delete, drill-down.
   ════════════════════════════════════ */
function ScopeGridView({
  points: initialPoints,
  loading,
  cardLabel,
  emptyLabel,
  onDrillDown,
  onViewScript,
  sourceId,
  parentPointId,
  pointType,
  pointClass,
  coarseLevel,
  grainLevel,
  onPointsChange,
}: {
  points: ScopePoint[]
  loading: boolean
  cardLabel: string
  emptyLabel: string
  onDrillDown: (point: ScopePoint) => void
  onViewScript: () => void
  sourceId?: string
  parentPointId?: string | null
  pointType?: string
  pointClass?: 'coarse' | 'grain'
  coarseLevel?: number
  grainLevel?: number
  onPointsChange?: (pts: ScopePoint[]) => void
}) {
  const [localPoints, setLocalPoints] = React.useState<ScopePoint[]>(initialPoints)
  const [editingId, setEditingId] = React.useState<string | null>(null)
  const [editTitle, setEditTitle] = React.useState('')
  const [editSummary, setEditSummary] = React.useState('')
  const [savingId, setSavingId] = React.useState<string | null>(null)
  const [deletingId, setDeletingId] = React.useState<string | null>(null)
  const [adding, setAdding] = React.useState(false)

  React.useEffect(() => {
    setLocalPoints(initialPoints)
  }, [initialPoints])

  function startEdit(pt: ScopePoint) {
    setEditingId(pt.id)
    setEditTitle(pt.title ?? '')
    setEditSummary(pt.summary ?? '')
  }

  async function saveEdit(pt: ScopePoint) {
    setSavingId(pt.id)
    try {
      const updated = await updatePoint(pt.id, { title: editTitle, summary: editSummary })
      const next = localPoints.map((p) => p.id === pt.id ? { ...p, title: updated.title, summary: updated.summary } : p)
      setLocalPoints(next)
      onPointsChange?.(next)
    } catch {
      /* keep editing on error */
    } finally {
      setSavingId(null)
      setEditingId(null)
    }
  }

  async function handleDelete(pt: ScopePoint) {
    if (!confirm(`Delete "${pt.title ?? cardLabel}"? This cannot be undone.`)) return
    setDeletingId(pt.id)
    try {
      await deletePoint(pt.id)
      const next = localPoints.filter((p) => p.id !== pt.id)
      setLocalPoints(next)
      onPointsChange?.(next)
    } catch {
      /* ignore */
    } finally {
      setDeletingId(null)
    }
  }

  async function handleAdd() {
    if (!sourceId) return
    setAdding(true)
    try {
      const next = localPoints.length > 0
        ? (Math.max(...localPoints.map((p) => p.ordinal ?? 0)) + 1)
        : 1
      const created = await createPoint(sourceId, {
        pointClass: pointClass ?? 'coarse',
        coarseLevel,
        grainLevel,
        pointType: pointType ?? cardLabel.toLowerCase(),
        parentId: parentPointId ?? undefined,
        title: `New ${cardLabel}`,
        ordinal: next,
      })
      const updated = [...localPoints, created]
      setLocalPoints(updated)
      onPointsChange?.(updated)
      startEdit(created)
    } catch {
      /* ignore */
    } finally {
      setAdding(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="w-5 h-5 text-green-400 animate-spin" />
      </div>
    )
  }

  if (localPoints.length === 0 && !sourceId) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <p className="text-gray-500 mb-1">{emptyLabel}</p>
        <p className="text-gray-700 text-sm">Run the pipeline to generate structure</p>
        <button
          onClick={onViewScript}
          className="mt-4 px-4 py-2 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg text-xs text-gray-400 hover:text-white hover:border-gray-500 transition-colors"
        >
          View Script
        </button>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {localPoints.map((pt, i) => {
          const isEditing = editingId === pt.id
          const isSaving = savingId === pt.id
          const isDeleting = deletingId === pt.id

          if (isEditing) {
            return (
              <div key={pt.id} className="bg-[#111] border border-green-600/50 rounded-lg p-4 flex flex-col gap-2">
                <p className="text-xs text-gray-600 font-mono">{cardLabel} {pt.ordinal ?? i + 1}</p>
                <input
                  autoFocus
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="bg-[#1a1a1a] border border-[#2a2a2a] rounded px-2 py-1 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-green-600"
                  placeholder={`${cardLabel} title`}
                  onKeyDown={(e) => { if (e.key === 'Enter') saveEdit(pt); if (e.key === 'Escape') setEditingId(null) }}
                />
                <textarea
                  value={editSummary}
                  onChange={(e) => setEditSummary(e.target.value)}
                  className="bg-[#1a1a1a] border border-[#2a2a2a] rounded px-2 py-1 text-xs text-gray-300 placeholder-gray-600 focus:outline-none focus:border-green-600 resize-none"
                  placeholder="Summary / notes..."
                  rows={3}
                />
                <div className="flex items-center gap-2 justify-end">
                  <button
                    onClick={() => setEditingId(null)}
                    className="p-1 text-gray-500 hover:text-white transition-colors"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => saveEdit(pt)}
                    disabled={isSaving}
                    className="flex items-center gap-1 px-2 py-1 bg-green-600 hover:bg-green-500 rounded text-xs text-white transition-colors disabled:opacity-50"
                  >
                    {isSaving ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
                    Save
                  </button>
                </div>
              </div>
            )
          }

          return (
            <div
              key={pt.id}
              className={`bg-[#111] border border-[#2a2a2a] rounded-lg p-4 group relative transition-all ${isDeleting ? 'opacity-40' : 'hover:border-[#3a3a3a]'}`}
            >
              {/* Edit / Delete controls */}
              <div className="absolute top-2 right-2 flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                <button
                  onClick={(e) => { e.stopPropagation(); startEdit(pt) }}
                  className="p-1 text-gray-600 hover:text-gray-300 transition-colors"
                  title="Edit"
                >
                  <Edit3 className="w-3 h-3" />
                </button>
                <button
                  onClick={(e) => { e.stopPropagation(); handleDelete(pt) }}
                  className="p-1 text-gray-600 hover:text-red-400 transition-colors"
                  title="Delete"
                  disabled={isDeleting}
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>

              {/* Drill-down click area */}
              <button
                onClick={() => onDrillDown(pt)}
                className="w-full text-left"
              >
                <p className="text-xs text-gray-600 mb-1 font-mono pr-12">
                  {cardLabel} {pt.ordinal ?? i + 1}
                </p>
                <h4 className="font-medium text-white mb-2 text-sm leading-snug hover:text-green-400 transition-colors pr-12">
                  {pt.title ?? `Untitled ${cardLabel}`}
                </h4>
                {pt.summary && (
                  <p className="text-xs text-gray-500 leading-relaxed line-clamp-3">{pt.summary}</p>
                )}
                {pt.entityPresence && pt.entityPresence.length > 0 && (
                  <div className="flex flex-wrap gap-1 mt-2">
                    {pt.entityPresence.slice(0, 4).map((ep) => (
                      <span
                        key={ep.entityId}
                        className={`px-1.5 py-0.5 rounded-full text-[10px] font-medium border ${ENTITY_TAG_COLORS[ep.entityType] || 'border-gray-600 text-gray-400'}`}
                      >
                        {ep.name}
                      </span>
                    ))}
                    {pt.entityPresence.length > 4 && (
                      <span className="text-[10px] text-gray-600">+{pt.entityPresence.length - 4}</span>
                    )}
                  </div>
                )}
              </button>
            </div>
          )
        })}

        {/* Add new card */}
        {sourceId && (
          <button
            onClick={handleAdd}
            disabled={adding}
            className="bg-[#0d0d0d] border border-dashed border-[#2a2a2a] rounded-lg p-4 flex flex-col items-center justify-center gap-2 hover:border-green-700/50 hover:bg-[#111] transition-colors min-h-[100px] disabled:opacity-50"
          >
            {adding ? <Loader2 className="w-4 h-4 text-green-400 animate-spin" /> : <Plus className="w-4 h-4 text-gray-600" />}
            <span className="text-xs text-gray-600">Add {cardLabel}</span>
          </button>
        )}
      </div>

      <div className="flex justify-center pt-2">
        <button
          onClick={onViewScript}
          className="px-5 py-2 bg-green-700/20 border border-green-700/40 rounded-lg text-xs text-green-400 hover:bg-green-700/30 hover:border-green-600/60 transition-colors"
        >
          View Full Script
        </button>
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   Scene Grid Level — Level 1 (G1 scenes + pipeline controls)
   ════════════════════════════════════ */
function SceneGridLevel({
  points,
  loading,
  source,
  job,
  setJob,
  handleBootstrap,
  bootstrapping,
  label,
  onDrillDown,
}: {
  points: ScopePoint[]
  loading: boolean
  source: Source
  job: Job | null
  setJob: (j: Job | null) => void
  handleBootstrap: () => void
  bootstrapping: boolean
  label: string
  onDrillDown: (point: ScopePoint) => void
}) {
  return (
    <div className="space-y-5">
      {/* Pipeline controls */}
      <div className="flex items-center justify-between py-3 px-4 bg-[#111] border border-[#2a2a2a] rounded-lg">
        <div className="flex items-center gap-3 min-w-0">
          <span className="text-xs text-gray-500 truncate">{source.name}</span>
          {job && (
            <div className="flex items-center gap-2">
              {(job.status === 'pending' || job.status === 'running') && (
                <Loader2 className="w-3.5 h-3.5 text-green-400 animate-spin" />
              )}
              {job.status === 'completed' && <CheckCircle2 className="w-3.5 h-3.5 text-green-400" />}
              {job.status === 'failed' && <XCircle className="w-3.5 h-3.5 text-red-400" />}
              <span className="text-xs text-gray-500 capitalize">{job.status}</span>
              {job.stage && <span className="text-xs text-gray-700">· {job.stage}</span>}
              {(job.status === 'completed' || job.status === 'failed') && (
                <button onClick={() => setJob(null)} className="text-[11px] text-gray-600 hover:text-gray-400 ml-1">
                  dismiss
                </button>
              )}
            </div>
          )}
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {!job && (
            <button
              onClick={handleBootstrap}
              disabled={bootstrapping}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-green-600 hover:bg-green-500 disabled:opacity-50 rounded text-xs font-medium text-white transition-colors"
            >
              <Play className="w-3 h-3" />
              {bootstrapping ? 'Starting...' : 'Run Pipeline'}
            </button>
          )}
        </div>
      </div>

      {/* Job progress bar */}
      {job && (job.status === 'pending' || job.status === 'running') && (
        <div className="h-1 bg-[#1a1a1a] rounded-full overflow-hidden -mt-3">
          <div
            className="h-full bg-green-500 rounded-full transition-all duration-500"
            style={{ width: `${job.progress}%` }}
          />
        </div>
      )}

      {/* Scene cards grid */}
      {loading && (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="w-5 h-5 text-green-400 animate-spin" />
        </div>
      )}

      {!loading && points.length === 0 && (
        <div className="flex flex-col items-center justify-center py-20 text-center">
          <p className="text-gray-500 mb-1">No {label.toLowerCase()}s yet</p>
          <p className="text-gray-700 text-sm">Run the pipeline to extract {label.toLowerCase()}s</p>
        </div>
      )}

      {!loading && points.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {points.map((pt, i) => (
            <button
              key={pt.id}
              onClick={() => onDrillDown(pt)}
              className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4 text-left hover:border-green-600/50 hover:bg-[#141414] transition-colors group"
            >
              <p className="text-xs text-gray-600 mb-1 font-mono">
                {label} {pt.ordinal ?? i + 1}
              </p>
              <h4 className="font-medium text-white mb-2 group-hover:text-green-400 transition-colors text-sm leading-snug">
                {pt.title ?? `${label} ${pt.ordinal ?? i + 1}`}
              </h4>
              {pt.summary && (
                <p className="text-xs text-gray-500 leading-relaxed line-clamp-3">{pt.summary}</p>
              )}
              {pt.entityPresence && pt.entityPresence.length > 0 && (
                <div className="flex flex-wrap gap-1 mt-2">
                  {pt.entityPresence.slice(0, 4).map((ep) => (
                    <span
                      key={ep.entityId}
                      className={`px-1.5 py-0.5 rounded-full text-[10px] font-medium border ${ENTITY_TAG_COLORS[ep.entityType] || 'border-gray-600 text-gray-400'}`}
                    >
                      {ep.name}
                    </span>
                  ))}
                  {pt.entityPresence.length > 4 && (
                    <span className="text-[10px] text-gray-600">+{pt.entityPresence.length - 4}</span>
                  )}
                </div>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/* ════════════════════════════════════
   Source Upload Form (no-source state)
   ════════════════════════════════════ */
function SourceUploadForm({
  sourceTitle,
  setSourceTitle,
  sourceContent,
  setSourceContent,
  uploading,
  handleUploadSource,
}: {
  sourceTitle: string
  setSourceTitle: (v: string) => void
  sourceContent: string
  setSourceContent: (v: string) => void
  uploading: boolean
  handleUploadSource: () => void
}) {
  return (
    <div className="max-w-2xl mx-auto">
      <div className="bg-[#111] border border-[#2a2a2a] rounded-xl p-6">
        <h3 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
          <Upload className="w-5 h-5 text-green-500" />
          Upload Source Text
        </h3>
        <div className="space-y-4">
          <div>
            <label className="block text-sm text-gray-400 mb-1.5">Title</label>
            <input
              type="text"
              value={sourceTitle}
              onChange={(e) => setSourceTitle(e.target.value)}
              className="w-full px-4 py-2.5 bg-black border border-[#333] rounded-lg text-white placeholder-gray-600 focus:outline-none focus:border-green-500/50"
              placeholder="e.g. Episode 1 - The Setup"
            />
          </div>
          <div>
            <label className="block text-sm text-gray-400 mb-1.5">Content</label>
            <textarea
              value={sourceContent}
              onChange={(e) => setSourceContent(e.target.value)}
              rows={14}
              className="w-full px-4 py-3 bg-black border border-[#333] rounded-lg text-white placeholder-gray-600 focus:outline-none focus:border-green-500/50 font-mono text-sm resize-none leading-relaxed"
              placeholder="Paste your script, manuscript, or prose here..."
            />
          </div>
          <button
            onClick={handleUploadSource}
            disabled={uploading || !sourceTitle.trim() || !sourceContent.trim()}
            className="flex items-center gap-2 px-5 py-2.5 bg-green-600 hover:bg-green-500 disabled:opacity-50 rounded-lg text-sm font-medium text-white transition-colors"
          >
            <Upload className="w-4 h-4" />
            {uploading ? 'Uploading...' : 'Upload Source'}
          </button>
        </div>
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   Writer Editor — auto-save + beat gutter + version history
   ════════════════════════════════════ */

type SaveStatus = 'idle' | 'pending' | 'saving' | 'saved' | 'error'
type ParseBeat = { index: number; sceneNumber: number; heading: string; characters: string[] }

function renderScriptLine(line: string, index: number): React.ReactNode {
  if (/^\s*\/\/r\s*/i.test(line)) {
    const label = line.replace(/^\s*\/\/r\s*/i, '').trim()
    return (
      <div key={index} className="my-4">
        <div className="flex items-center gap-3">
          <div className="flex-1 h-px bg-[#2a2a2a]" />
          {label && <span className="text-xs text-gray-500 uppercase tracking-widest shrink-0">{label}</span>}
          <div className="flex-1 h-px bg-[#2a2a2a]" />
        </div>
      </div>
    )
  }
  const parts: React.ReactNode[] = []
  let rem = line
  let k = 0
  while (rem.length > 0) {
    const bm = rem.match(/^([\s\S]*?)(\[\[[\s\S]*?\]\])([\s\S]*)$/)
    if (bm) {
      if (bm[1]) parts.push(<span key={k++}>{bm[1]}</span>)
      parts.push(<span key={k++} className="text-red-400 font-medium">{bm[2]}</span>)
      rem = bm[3]; continue
    }
    const fm = rem.match(/^([\s\S]*?)(\(f\)[^\n([\]]*)([\s\S]*)$/i)
    if (fm && fm[2]) {
      if (fm[1]) parts.push(<span key={k++}>{fm[1]}</span>)
      parts.push(<span key={k++} className="text-green-400">{fm[2]}</span>)
      rem = fm[3]; continue
    }
    const am = rem.match(/^([\s\S]*?)(\(a\)[^\n([\]]*)([\s\S]*)$/i)
    if (am && am[2]) {
      if (am[1]) parts.push(<span key={k++}>{am[1]}</span>)
      parts.push(<span key={k++} className="text-yellow-400">{am[2]}</span>)
      rem = am[3]; continue
    }
    parts.push(<span key={k++}>{rem}</span>)
    break
  }
  return <div key={index} className="leading-7 min-h-[1.75rem]">{parts.length > 0 ? parts : <>&nbsp;</>}</div>
}

function WriterEditor({ source, onSourceUpdate }: { source: Source; onSourceUpdate?: (src: Source) => void }) {
  // currentText is the live writer version; rawText is the immutable original (Stage 1 pipeline seed).
  const [text, setText] = useState(source.currentText ?? source.rawText ?? '')
  const [mode, setMode] = useState<'edit' | 'view'>('edit')
  const [saveStatus, setSaveStatus] = useState<SaveStatus>('idle')
  const [lastSaved, setLastSaved] = useState<Date | null>(null)
  const [parseBeats, setParseBeats] = useState<ParseBeat[]>([])
  const [sceneCount, setSceneCount] = useState(0)
  const [showHistory, setShowHistory] = useState(false)
  const [versions, setVersions] = useState<SourceVersion[]>([])
  const [loadingVersions, setLoadingVersions] = useState(false)
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const historyRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (historyRef.current && !historyRef.current.contains(e.target as Node)) setShowHistory(false)
    }
    if (showHistory) document.addEventListener('mousedown', onClickOutside)
    return () => document.removeEventListener('mousedown', onClickOutside)
  }, [showHistory])

  function handleTextChange(value: string) {
    setText(value)
    setSaveStatus('pending')
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => triggerSave(value), 10_000)
  }

  async function triggerSave(currentText: string) {
    setSaveStatus('saving')
    try {
      const result = await updateSource(source.id, currentText)
      setLastSaved(new Date())
      setSaveStatus('saved')
      setParseBeats(result.parseResult.beats)
      setSceneCount(result.parseResult.sceneCount)
      onSourceUpdate?.(result.source)
      setTimeout(() => setSaveStatus((s) => (s === 'saved' ? 'idle' : s)), 4000)
    } catch {
      setSaveStatus('error')
      setTimeout(() => setSaveStatus((s) => (s === 'error' ? 'idle' : s)), 4000)
    }
  }

  async function saveNow() {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    await triggerSave(text)
  }

  async function loadVersions() {
    setLoadingVersions(true)
    try { setVersions(await getSourceVersions(source.id)) }
    catch { /* ignore */ }
    finally { setLoadingVersions(false) }
  }

  async function handleRevert(versionId: string) {
    try {
      const result = await revertSource(source.id, versionId)
      setText(result.source.currentText ?? result.source.rawText ?? '')
      setSaveStatus('saved')
      setShowHistory(false)
      onSourceUpdate?.(result.source)
      setTimeout(() => setSaveStatus((s) => (s === 'saved' ? 'idle' : s)), 4000)
      loadVersions()
    } catch { /* ignore */ }
  }

  return (
    <div className="flex-1 flex flex-col min-h-0 bg-[#0d0d0d] border border-[#1e1e1e] rounded-lg overflow-hidden">
      {/* Toolbar */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-[#1e1e1e] shrink-0">
        <div className="flex items-center gap-1">
          <button
            onClick={() => setMode('edit')}
            className={`flex items-center gap-1.5 px-3 py-1 rounded text-xs font-medium transition-colors ${mode === 'edit' ? 'bg-[#1e1e1e] text-white' : 'text-gray-600 hover:text-gray-400'}`}
          >
            <Edit3 className="w-3 h-3" /> Edit
          </button>
          <button
            onClick={() => setMode('view')}
            className={`flex items-center gap-1.5 px-3 py-1 rounded text-xs font-medium transition-colors ${mode === 'view' ? 'bg-[#1e1e1e] text-white' : 'text-gray-600 hover:text-gray-400'}`}
          >
            <Eye className="w-3 h-3" /> Preview
          </button>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs flex items-center gap-1">
            {saveStatus === 'pending' && <span className="text-gray-600">Unsaved</span>}
            {saveStatus === 'saving' && (
              <span className="flex items-center gap-1 text-gray-500">
                <Loader2 className="w-3 h-3 animate-spin" />Saving...
              </span>
            )}
            {saveStatus === 'saved' && (
              <span className="flex items-center gap-1 text-green-600">
                <CheckCircle2 className="w-3 h-3" />
                Saved {lastSaved?.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </span>
            )}
            {saveStatus === 'error' && <span className="text-red-500">Save failed</span>}
          </span>
          {saveStatus === 'pending' && (
            <button onClick={saveNow} className="text-xs px-2 py-1 rounded bg-green-700 hover:bg-green-600 text-white transition-colors">
              Save now
            </button>
          )}
          {sceneCount > 0 && <span className="text-xs text-gray-600">{sceneCount} scene{sceneCount !== 1 ? 's' : ''}</span>}
          <div className="relative" ref={historyRef}>
            <button
              onClick={() => { setShowHistory(!showHistory); if (!showHistory) loadVersions() }}
              className="flex items-center gap-1.5 px-3 py-1 rounded text-xs text-gray-500 hover:text-gray-300 hover:bg-[#1e1e1e] border border-[#2a2a2a] transition-colors"
            >
              <History className="w-3 h-3" /> History
            </button>
            {showHistory && (
              <div className="absolute right-0 top-full mt-1 w-80 bg-[#111] border border-[#2a2a2a] rounded-lg shadow-xl z-50 overflow-hidden">
                <div className="px-3 py-2 border-b border-[#1e1e1e]">
                  <p className="text-xs font-medium text-gray-400">Version History</p>
                </div>
                <div className="max-h-64 overflow-y-auto">
                  {loadingVersions && (
                    <div className="flex justify-center py-6">
                      <Loader2 className="w-4 h-4 text-gray-600 animate-spin" />
                    </div>
                  )}
                  {!loadingVersions && versions.length === 0 && (
                    <p className="text-xs text-gray-600 text-center py-6">No versions yet — save to create one</p>
                  )}
                  {versions.map((v) => (
                    <div key={v.id} className="flex items-start gap-2 px-3 py-2.5 border-b border-[#1a1a1a] hover:bg-[#161616] group">
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 mb-0.5">
                          <span className="text-xs font-medium text-gray-400">v{v.versionNumber}</span>
                          <span className="text-[10px] text-gray-600">
                            {new Date(v.createdAt).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}
                          </span>
                        </div>
                        <p className="text-[10px] text-gray-600 truncate">{v.contentPreview}</p>
                      </div>
                      <button
                        onClick={() => handleRevert(v.id)}
                        className="flex items-center gap-1 px-2 py-1 rounded text-[10px] text-gray-600 hover:text-white hover:bg-[#2a2a2a] opacity-0 group-hover:opacity-100 transition-all shrink-0"
                      >
                        <RotateCcw className="w-2.5 h-2.5" /> Revert
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Editor body */}
      <div className="flex flex-1 min-h-0">
        {parseBeats.length > 0 && (
          <div className="w-8 shrink-0 border-r border-[#1a1a1a] overflow-hidden bg-[#0a0a0a]">
            {parseBeats.map((beat, i) => (
              <div
                key={i}
                title={beat.heading}
                className="h-6 flex items-center justify-center"
                style={{ backgroundColor: i % 2 === 0 ? 'rgba(34,197,94,0.04)' : 'rgba(34,197,94,0.07)' }}
              >
                <span className="text-[8px] text-green-900 font-mono leading-none">{beat.sceneNumber}</span>
              </div>
            ))}
          </div>
        )}
        {mode === 'edit' ? (
          <textarea
            value={text}
            onChange={(e) => handleTextChange(e.target.value)}
            className="flex-1 bg-transparent text-[13px] text-gray-300 font-mono leading-7 resize-none focus:outline-none p-5"
            placeholder={'Begin writing your script...\n\nUse //r Scene Title to mark scene breaks\n(f) frame annotation    (a) action note    [[ beat point ]]'}
            spellCheck={false}
          />
        ) : (
          <div className="flex-1 overflow-y-auto p-5 font-mono text-[13px] text-gray-300">
            {text.split('\n').map((line, i) => renderScriptLine(line, i))}
          </div>
        )}
      </div>

      {/* Legend */}
      <div className="flex items-center gap-4 px-4 py-1.5 border-t border-[#1a1a1a] shrink-0 bg-[#0a0a0a]">
        <span className="text-[10px] text-gray-700">Markers:</span>
        <span className="text-[10px] text-gray-600"><code className="text-gray-500">//r</code> scene break</span>
        <span className="text-[10px]"><code className="text-green-800">(f)</code> <span className="text-green-900">frame</span></span>
        <span className="text-[10px]"><code className="text-yellow-800">(a)</code> <span className="text-yellow-900">action</span></span>
        <span className="text-[10px]"><code className="text-red-800">[[…]]</code> <span className="text-red-900">beat</span></span>
        <span className="text-[10px] text-gray-700 ml-auto">Auto-saves after 10s idle</span>
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   World View (replaces center when sidebar=world)
   ════════════════════════════════════ */
const ENTITY_TABS: WorldSubTab[] = ['characters', 'locations', 'factions', 'props']
const WORLD_LEVEL_TABS: WorldSubTab[] = ['technology', 'events', 'flora', 'clocks']

/* ═══════════════════════════════════════════════════════════════════════════════
   World Right Panel — Document Upload + Build
   ════════════════════════════════════════════════════════════════════════════════ */

function WorldRightPanel({
  projectId,
  sources,
  entityCount,
  hasWorldContext,
  job,
  setJob,
  onSourceCreated,
  onBuildComplete,
}: {
  projectId: string
  sources: Source[]
  entityCount: number
  hasWorldContext: boolean
  job: Job | null
  setJob: React.Dispatch<React.SetStateAction<Job | null>>
  onSourceCreated: () => Promise<void>
  onBuildComplete: () => Promise<void>
}) {
  const [dragOver, setDragOver] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [building, setBuilding] = useState(false)
  const [buildProgress, setBuildProgress] = useState('')
  const [error, setError] = useState('')
  const fileInputRef = useRef<HTMLInputElement>(null)

  const IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp']
  function isImage(name: string) {
    return IMAGE_EXTENSIONS.includes(name.toLowerCase().slice(name.lastIndexOf('.')))
  }

  async function extractPdfText(file: File): Promise<string> {
    const buffer = await file.arrayBuffer()
    const pdf = await pdfjsLib.getDocument({ data: buffer }).promise
    const pages: string[] = []
    for (let i = 1; i <= pdf.numPages; i++) {
      const page = await pdf.getPage(i)
      const content = await page.getTextContent()
      pages.push(content.items.map((item: any) => item.str).join(' '))
    }
    return pages.join('\n\n')
  }

  async function handleFiles(files: File[]) {
    if (files.length === 0) return
    setError('')
    setUploading(true)

    try {
      const docFiles = files.filter(f => !isImage(f.name))
      if (docFiles.length === 0) {
        setError('Please upload text documents (.txt, .md, .fountain, .fdx, .pdf)')
        return
      }

      const segments: string[] = []
      const names = docFiles.map(f => f.name)

      for (const file of docFiles) {
        if (file.name.toLowerCase().endsWith('.pdf')) {
          segments.push(await extractPdfText(file))
        } else {
          segments.push((await file.text()).replace(/\0/g, ''))
        }
      }

      const combined = segments.length === 1
        ? segments[0]
        : segments.map((t, idx) => `--- ${names[idx]} ---\n${t}`).join('\n\n')

      const displayName = names.length === 1 ? names[0] : `${names[0]} (+${names.length - 1} more)`

      // Create source record
      await createSource(projectId, displayName, combined)
      await onSourceCreated()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  async function handleBuild() {
    if (sources.length === 0) return
    setBuilding(true)
    setBuildProgress('Starting extraction…')
    setError('')
    if (additiveWorldBuild) {
      setBuildProgress('Refreshing world, script, and chronograph...')
    }

    try {
      const source = sources[0]
      const job = additiveWorldBuild
        ? await rerunStages(source.id, ADDITIVE_WORLD_BUILD_STAGES)
        : await bootstrapSource(source.id)
      setJob(job)

      // Poll job status
      let attempts = 0
      let pollErrors = 0
      const maxAttempts = 180
      let lastStage: string | undefined
      let confirmedPhase1 = false
      while (attempts < maxAttempts) {
        await new Promise(r => setTimeout(r, 2000))
        let status
        try {
          status = await getJobStatus(job.id)
          pollErrors = 0
        } catch (err) {
          pollErrors += 1
          const message = err instanceof Error ? err.message : String(err)
          if (/session expired|401|unauthorized/i.test(message) || pollErrors >= 3) {
            throw new Error(message || 'Failed to poll build status')
          }
          continue
        }

        setJob(status)
        lastStage = status.stage
        if (status.status === 'completed') {
          setBuildProgress('Build complete!')
          await onBuildComplete()
          setTimeout(() => {
            setBuilding(false)
            setBuildProgress('')
          }, 1500)
          return
        }
        if (status.status === 'failed') {
          throw new Error(status.error || 'Build failed')
        }
        if (!additiveWorldBuild && status.status === 'awaiting_confirmation' && !confirmedPhase1) {
          confirmedPhase1 = true
          setBuildProgress('Entities extracted — confirming…')
          const extracted = await getJobEntities(job.id)
          await confirmEntities(job.id, extracted.map((entity) => {
            const raw = entity.entityType as string
            const entityType = (
              raw === 'faction'
                ? 'world_detail'
                : ['character', 'location', 'prop', 'world', 'world_detail'].includes(raw)
                  ? raw
                  : 'world_detail'
            ) as 'character' | 'location' | 'prop' | 'world' | 'world_detail'
            return {
              id: entity.id,
              name: entity.name,
              entityType,
              action: 'keep' as const,
            }
          }))
          setJob((current) => current ? {
            ...current,
            status: 'running',
            stage: 'extract_points',
            progress: current.progress ?? 40,
          } : current)
          // Continue polling for phase 2
        }
        // Update progress text from job stage
        const stage = status.stage
        if (stage) {
          const labels: Record<string, string> = {
            ingest: 'Parsing document…',
            extract_entities: 'Extracting entities…',
            extract: 'Extracting entities…',
            extract_points: 'Building narrative points…',
            enrich: 'Enriching world data…',
            points: 'Building narrative points…',
            world: 'Generating world context…',
            threads: 'Threading narratives…',
            glyphs: 'Mapping glyphs…',
            summarize: 'Summarizing…',
          }
          setBuildProgress(labels[stage] || `Processing: ${stage}…`)
        }
        attempts++
      }
      throw new Error(lastStage ? `Build timed out during ${lastStage}` : 'Build timed out')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Build failed')
      setBuilding(false)
      setBuildProgress('')
    }
  }

  const hasSources = sources.length > 0
  const additiveWorldBuild = hasWorldContext || entityCount > 0

  return (
    <>
      {/* Header */}
      <div>
        <p className="text-[10px] font-medium text-gray-500 uppercase tracking-wider mb-3">Source Documents</p>
      </div>

      {/* Existing sources */}
      {hasSources && (
        <div className="space-y-1.5">
          {sources.map(s => (
            <div key={s.id} className="flex items-center gap-2 px-2 py-1.5 rounded bg-[#111] border border-[#1e1e1e]">
              <FileText className="w-3 h-3 text-green-500 shrink-0" />
              <span className="text-[11px] text-gray-300 truncate">{s.name}</span>
              <CheckCircle2 className="w-3 h-3 text-green-600 shrink-0 ml-auto" />
            </div>
          ))}
        </div>
      )}

      {/* Upload area */}
      <div>
        <input
          ref={fileInputRef}
          type="file"
          accept=".txt,.md,.fountain,.fdx,.pdf"
          onChange={(e) => {
            if (e.target.files?.length) handleFiles(Array.from(e.target.files))
            e.target.value = ''
          }}
          multiple
          className="hidden"
        />
        <div
          onClick={() => !uploading && fileInputRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragOver(false)
            if (e.dataTransfer.files.length) handleFiles(Array.from(e.dataTransfer.files))
          }}
          className={`flex flex-col items-center gap-2 w-full px-3 py-4 border rounded-lg text-xs transition-all cursor-pointer ${
            dragOver
              ? 'border-green-500 bg-green-500/10 text-green-400'
              : 'border-[#2a2a2a] border-dashed text-gray-500 hover:border-[#3a3a3a] hover:text-gray-400'
          }`}
        >
          {uploading ? (
            <Loader2 className="w-4 h-4 animate-spin text-green-500" />
          ) : (
            <>
              <Upload className="w-4 h-4" />
              <span className="text-center leading-tight">
                {hasSources ? 'Add more documents' : 'Drop files or click to upload'}
              </span>
              <span className="text-[9px] text-gray-600">.txt .md .fountain .fdx .pdf</span>
            </>
          )}
        </div>
      </div>

      {/* Build World button */}
      {hasSources && (
        <button
          onClick={handleBuild}
          disabled={building}
          className={`w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-lg text-xs font-medium transition-all ${
            building
              ? 'bg-green-900/30 border border-green-800/50 text-green-400 cursor-wait'
              : 'bg-green-600 hover:bg-green-500 text-white'
          }`}
        >
          {building ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>{buildProgress}</span>
            </>
          ) : (
            <>
              <Sparkles className="w-3.5 h-3.5" />
              {additiveWorldBuild ? 'Refresh World + Structure' : 'Build World'}
            </>
          )}
        </button>
      )}

      {/* Error */}
      {error && (
        <p className="text-[10px] text-red-400 leading-tight">{error}</p>
      )}

      {/* Help text removed — upload area is self-explanatory */}
    </>
  )
}

/* ════════════════════════════════════
   New World Empty State — Start from scratch with a workflow route
   Shown when sources.length === 0 in the center content area.
   ════════════════════════════════════ */
function NewWorldEmptyState({
  currentWorkflow,
  onSelectWorkflow,
}: {
  currentWorkflow: WorkflowRoute
  onSelectWorkflow: (route: WorkflowRoute) => void
}) {
  const routes: { key: WorkflowRoute; emoji: string; title: string; description: string; accent: string }[] = [
    {
      key: 'world-first',
      emoji: '🌱',
      title: 'World-First',
      description: 'Build your world bible — characters, locations, lore — before writing a single scene.',
      accent: 'border-green-600 hover:border-green-500',
    },
    {
      key: 'chronograph-first',
      emoji: '📜',
      title: 'Chronograph-First',
      description: 'Map your narrative timeline and story structure first, then fill in the scenes.',
      accent: 'border-yellow-600 hover:border-yellow-500',
    },
    {
      key: 'direct-write',
      emoji: '✍️',
      title: 'Direct-Write',
      description: 'Start writing script pages directly. Lucid Lines structures your prose as you go.',
      accent: 'border-blue-600 hover:border-blue-500',
    },
    {
      key: 'board-first',
      emoji: '🎨',
      title: 'Board-First',
      description: 'Board your story visually with beat shots and scene cards before writing.',
      accent: 'border-purple-600 hover:border-purple-500',
    },
  ]

  return (
    <div className="max-w-4xl mx-auto w-full py-8">
      {/* Header */}
      <div className="text-center mb-10">
        <h2 className="text-2xl font-semibold text-white mb-2">Start Building Your World</h2>
        <p className="text-gray-500 text-sm">
          Choose a workflow to begin — or switch between them anytime.
        </p>
        {currentWorkflow && (
          <div className="mt-3 inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#111] border border-[#2a2a2a] text-xs text-gray-400">
            <span>Currently in</span>
            <span className="text-white font-medium">
              {WORKFLOW_LABELS[currentWorkflow]?.emoji} {WORKFLOW_LABELS[currentWorkflow]?.label}
            </span>
          </div>
        )}
      </div>

      {/* Workflow route cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {routes.map((route) => {
          const isActive = route.key === currentWorkflow
          return (
            <button
              key={route.key}
              onClick={() => onSelectWorkflow(route.key)}
              className={`bg-[#111] border rounded-xl p-5 text-left transition-all group hover:scale-[1.02] hover:bg-[#141414] ${route.accent} ${isActive ? 'ring-1 ring-green-500/40' : 'border-[#2a2a2a]'}`}
            >
              <div className="flex items-start gap-3">
                <span className="text-3xl shrink-0 mt-0.5">{route.emoji}</span>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <h3 className="font-semibold text-white text-sm">{route.title}</h3>
                    {isActive && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-green-600/20 text-green-400 border border-green-600/30">
                        Current
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-gray-500 leading-relaxed">{route.description}</p>
                </div>
                <ChevronRight className="w-4 h-4 text-gray-600 group-hover:text-gray-400 transition-colors shrink-0 mt-1" />
              </div>
            </button>
          )
        })}
      </div>

      {/* Bottom hint */}
      <p className="text-center text-[11px] text-gray-700 mt-8">
        You can also upload a source document in the World panel to get started
      </p>
    </div>
  )
}

/* ════════════════════════════════════
   World Level Detail — Technology / Events / Flora / Clocks tabs
   ════════════════════════════════════ */
function WorldLevelDetail({
  worldSubTab,
  worldContext,
}: {
  worldSubTab: WorldSubTab
  worldContext: WorldContext | null
}) {
  const tabConfig: Record<string, { title: string; icon: string; fields: { key: string; label: string }[] }> = {
    technology: {
      title: 'Technology',
      icon: '⚙️',
      fields: [
        { key: 'technologyLevel', label: 'Technology Level' },
        { key: 'technologyItems', label: 'Key Technologies' },
        { key: 'infrastructure', label: 'Infrastructure' },
      ],
    },
    events: {
      title: 'Events',
      icon: '📅',
      fields: [
        { key: 'keyEvents', label: 'Key Events' },
        { key: 'historicalEvents', label: 'Historical Events' },
        { key: 'majorConflicts', label: 'Major Conflicts' },
      ],
    },
    flora: {
      title: 'Flora',
      icon: '🌿',
      fields: [
        { key: 'floraDesc', label: 'Flora Description' },
        { key: 'biome', label: 'Biome' },
        { key: 'naturalMood', label: 'Natural Mood' },
      ],
    },
    clocks: {
      title: 'Clocks',
      icon: '🕐',
      fields: [
        { key: 'temporalRules', label: 'Temporal Rules' },
        { key: 'calendarSystem', label: 'Calendar System' },
        { key: 'timePeriods', label: 'Time Periods' },
      ],
    },
  }

  const config = tabConfig[worldSubTab]
  if (!config) return null

  const hasAnyData = config.fields.some(
    (f) => worldContext && (worldContext as any)[f.key]
  )

  if (!hasAnyData) {
    return (
      <div className="flex flex-col items-center justify-center py-24 text-center">
        <span className="text-4xl mb-4">{config.icon}</span>
        <h3 className="text-lg font-semibold text-white mb-2">{config.title}</h3>
        <p className="text-gray-500 text-sm mb-1">No {config.title.toLowerCase()} data yet.</p>
        <p className="text-gray-700 text-xs">Build your world to populate {config.title.toLowerCase()} details.</p>
      </div>
    )
  }

  return (
    <div className="max-w-3xl mx-auto w-full space-y-6">
      <div className="flex items-center gap-3 mb-2">
        <span className="text-2xl">{config.icon}</span>
        <h3 className="text-lg font-semibold text-white">{config.title}</h3>
      </div>
      <div className="space-y-4">
        {config.fields.map((f) => {
          const value = worldContext ? (worldContext as any)[f.key] : null
          if (!value) return null
          return (
            <div key={f.key} className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4">
              <p className="text-xs text-green-600 font-mono uppercase tracking-widest mb-2">{f.label}</p>
              <p className="text-sm text-gray-300 leading-relaxed">{value}</p>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function WorldView({
  entities,
  entityGroups,
  job,
  setJob,
  worldSubTab,
  setWorldSubTab,
  worldSubTabs,
  selectedEntity,
  selectedEntityId,
  setSelectedEntityId,
  entityTagColors,
  worldContext,
  scenePoints,
  projectName,
  project,
  threads,
  projectId,
  sources,
  onSourceCreated,
  onBuildComplete,
  sourceId,
  onProjectTypeChange,
  onMediaStyleChange,
  styleJustChanged,
  regeneratingPortraits,
  onRegeneratePortraits,
}: {
  entities: Entity[]
  entityGroups: Record<string, Entity[]>
  job: Job | null
  setJob: React.Dispatch<React.SetStateAction<Job | null>>
  worldSubTab: WorldSubTab
  setWorldSubTab: (t: WorldSubTab) => void
  worldSubTabs: { key: WorldSubTab; label: string }[]
  selectedEntity: Entity | undefined
  selectedEntityId: string | null
  setSelectedEntityId: (id: string | null) => void
  entityTagColors: Record<string, string>
  worldContext: WorldContext | null
  scenePoints: ScopePoint[]
  projectName: string
  project: Project | null
  threads: ChronoThread[]
  sourceId: string | null
  projectId: string
  sources: Source[]
  onSourceCreated: () => Promise<void>
  onBuildComplete: () => Promise<void>
  onProjectTypeChange: (type: ProjectType) => void
  onMediaStyleChange: (style: string) => void
  styleJustChanged: boolean
  regeneratingPortraits: boolean
  onRegeneratePortraits: () => void
}) {
  const isEntityTab = ENTITY_TABS.includes(worldSubTab)
  const isWorldLevelTab = WORLD_LEVEL_TABS.includes(worldSubTab)
  // entity type key = tab name without trailing 's' (characters→character, etc.)
  const currentEntities = isEntityTab ? (entityGroups[worldSubTab.slice(0, -1)] || []) : []

  function switchTab(key: WorldSubTab) {
    setWorldSubTab(key)
    setSelectedEntityId(null)
  }

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      {/* ── Tab bar ── */}
      <div className="flex items-center gap-1 px-4 py-3 border-b border-[#1a1a1a] shrink-0 overflow-x-auto">
        {/* World entity tab */}
        <button
          onClick={() => switchTab('world')}
          className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors shrink-0 ${
            worldSubTab === 'world' ? 'bg-green-600 text-white' : 'text-gray-500 hover:text-white hover:bg-[#1a1a1a]'
          }`}
        >
          World
        </button>
        <span className="text-gray-700 mx-1 shrink-0">|</span>
        {/* Entity type tabs */}
        {ENTITY_TABS.map((key) => {
          const t = worldSubTabs.find((x) => x.key === key)!
          return (
            <button
              key={key}
              onClick={() => switchTab(key)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors shrink-0 ${
                worldSubTab === key ? 'bg-green-600 text-white' : 'text-gray-500 hover:text-white hover:bg-[#1a1a1a]'
              }`}
            >
              {t.label}
            </button>
          )
        })}
        <span className="text-gray-700 mx-1 shrink-0">|</span>
        {/* World-level detail tabs */}
        {WORLD_LEVEL_TABS.map((key) => {
          const t = worldSubTabs.find((x) => x.key === key)!
          return (
            <button
              key={key}
              onClick={() => switchTab(key)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors shrink-0 ${
                worldSubTab === key ? 'bg-green-600 text-white' : 'text-gray-500 hover:text-white hover:bg-[#1a1a1a]'
              }`}
            >
              {t.label}
            </button>
          )
        })}
      </div>

      {/* ── Entity tag quick-select row (entity tabs only) ── */}
      {isEntityTab && (
        <div className="flex items-center gap-2 px-4 py-2 border-b border-[#1a1a1a] shrink-0 overflow-x-auto">
          {currentEntities.map((e) => (
            <button
              key={e.id}
              onClick={() => setSelectedEntityId(e.id)}
              className={`px-3 py-1 rounded-full border text-xs font-medium whitespace-nowrap transition-colors ${
                selectedEntityId === e.id
                  ? 'bg-green-600/20 border-green-500 text-green-400'
                  : entityTagColors[e.entityType] || 'border-gray-600 text-gray-400'
              }`}
            >
              {e.name}
            </button>
          ))}
          {currentEntities.length === 0 && (
            <span className="text-xs text-gray-600">No entities extracted yet</span>
          )}
        </div>
      )}

      {/* ── Content area ── */}
      <div className="flex-1 overflow-y-auto p-6">
        {/* World entity view */}
        {worldSubTab === 'world' && (
          <WorldEntityView
            entityCount={entities.length}
            worldContext={worldContext}
            projectName={projectName}
            project={project}
            projectId={projectId}
            sources={sources}
            job={job}
            setJob={setJob}
            scenePoints={scenePoints}
            onSourceCreated={onSourceCreated}
            onBuildComplete={onBuildComplete}
            onProjectTypeChange={onProjectTypeChange}
            onMediaStyleChange={onMediaStyleChange}
            styleJustChanged={styleJustChanged}
            regeneratingPortraits={regeneratingPortraits}
            onRegeneratePortraits={onRegeneratePortraits}
          />
        )}

        {/* Technology/Events/Flora/Clocks — dedicated tab views */}
        {isWorldLevelTab && (
          <WorldLevelDetail
            worldSubTab={worldSubTab}
            worldContext={worldContext}
          />
        )}

        {/* Entity tabs */}
        {isEntityTab && (
          selectedEntity ? (
            <EntityDetail
              entity={selectedEntity}
              threads={threads}
              onRefresh={() => {
                // Re-select the entity to trigger a fresh fetch
                setSelectedEntityId(null)
                setTimeout(() => setSelectedEntityId(selectedEntity.id), 50)
              }}
            />
          ) : entities.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-20 text-center">
              <p className="text-gray-500 mb-2">No entities extracted yet</p>
              <p className="text-gray-700 text-sm">Upload a source and run the pipeline</p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {currentEntities.map((e) => {
                const profileImg = e.images?.find((img) => img.imageType === 'profile')
                return (
                  <button
                    key={e.id}
                    onClick={() => setSelectedEntityId(e.id)}
                    className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4 text-left hover:border-gray-600 transition-colors flex items-start gap-3"
                  >
                    {profileImg ? (
                      <img
                        src={profileImg.imageUrl}
                        alt={e.name}
                        className="w-10 h-10 rounded-md object-cover shrink-0"
                      />
                    ) : (
                      <div className="w-10 h-10 rounded-md bg-[#1a1a1a] border border-[#2a2a2a] shrink-0 flex items-center justify-center">
                        <span className="text-sm text-gray-600">{e.name[0]?.toUpperCase()}</span>
                      </div>
                    )}
                    <div>
                      <h4 className="font-medium text-white mb-1">{e.name}</h4>
                      <span className={`text-xs capitalize ${entityTagColors[e.entityType]?.split(' ')[1] || 'text-gray-500'}`}>
                        {e.entityType}
                      </span>
                      <p className="text-xs text-gray-500 mt-1">
                        {e.mentionCount} mention{e.mentionCount !== 1 ? 's' : ''}
                      </p>
                    </div>
                  </button>
                )
              })}
            </div>
          )
        )}
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   Entity Detail (character sheet style)
   ════════════════════════════════════ */

// Canonical character sections — match glyph breadcrumb reference field names
const CHAR_SECTIONS: { key: string; altKey?: string; label: string }[] = [
  { key: 'summary', altKey: 'enriched_summary', label: 'Summary' },
  { key: 'body', altKey: 'enriched_body', label: 'Body' },
  { key: 'head_face', altKey: 'enriched_head_face', label: 'Head & Face' },
  { key: 'clothing', altKey: 'enriched_clothing', label: 'Clothing' },
  { key: 'posture', altKey: 'enriched_posture', label: 'Posture' },
  { key: 'appearance', altKey: 'enriched_appearance', label: 'Appearance' },
  { key: 'psychology', altKey: 'enriched_psychology', label: 'Psychology' },
  { key: 'tendencies', altKey: 'enriched_tendencies', label: 'Tendencies' },
  { key: 'language', altKey: 'enriched_language', label: 'Language' },
]

const KNOWN_KEYS = new Set([
  ...CHAR_SECTIONS.flatMap((s) => [s.key, ...(s.altKey ? [s.altKey] : [])]),
  'phycology', // old typo variant
  'age',
  'gender',
  'rawDescription',
])

/** Entity state — a snapshot of an entity's fields at a given narrative point/span. */
interface EntityState {
  id: string
  label: string
  anchorPointId: string | null
  /** Positions of points assigned to this state (highlighted red when state is active). */
  positions: Set<number>
  fields: Record<string, string>
}

type MiniScope = 'cp2' | 'cp1' | 'gp1' | 'gp2'
const MINI_SCOPE_LABELS: Record<MiniScope, string> = { cp2: 'CP2', cp1: 'CP1', gp1: 'GP1', gp2: 'GP2' }

/** Flattened point from all threads where this entity appears. */
interface EntityPoint {
  position: number
  intensity: number
  label: string | null
  summary: string | null
  pointId: string | null
  /** Coarse or grain classification */
  pointClass: string | null
  coarseLevel: number | null
  grainLevel: number | null
  threadName: string
  threadColor: string
}

/**
 * Mini-chronograph with playhead, click-hold to assign points to active state,
 * scope view buttons, and per-point hover tooltips with CP/GP levels.
 */
function EntityMiniChronograph({
  points,
  states,
  activeStateId,
  onTogglePoint,
  hoveredPos,
  onHover,
  scope,
  onScopeChange,
}: {
  points: EntityPoint[]
  states: EntityState[]
  activeStateId: string | null
  onTogglePoint: (position: number) => void
  hoveredPos: number | null
  onHover: (position: number | null) => void
  scope: MiniScope
  onScopeChange: (scope: MiniScope) => void
}) {
  const svgRef = useRef<SVGSVGElement>(null)
  const [mouseX, setMouseX] = useState<number | null>(null)
  const [isDragging, setIsDragging] = useState(false)

  if (points.length === 0) return null

  const sorted = [...points].sort((a, b) => a.position - b.position)
  const minPos = sorted[0].position
  const maxPos = sorted[sorted.length - 1].position
  const range = Math.max(maxPos - minPos, 1)
  const maxInt = Math.max(...sorted.map((d) => d.intensity), 1)

  const W = 260
  const H = 56
  const PAD_X = 10
  const PAD_Y = 6
  const plotW = W - PAD_X * 2
  const plotH = H - PAD_Y * 2

  function posToX(pos: number) { return PAD_X + ((pos - minPos) / range) * plotW }
  function intToY(int: number) { return PAD_Y + plotH - (int / maxInt) * plotH }

  // Build a map: position → which state IDs own it
  const positionStateMap = useMemo(() => {
    const map = new Map<number, string[]>()
    for (const s of states) {
      for (const p of s.positions) {
        if (!map.has(p)) map.set(p, [])
        map.get(p)!.push(s.id)
      }
    }
    return map
  }, [states])

  // Active state's positions
  const activePositions = activeStateId
    ? (states.find((s) => s.id === activeStateId)?.positions ?? new Set<number>())
    : new Set<number>()

  // Any state's positions (for dim indicator)
  const anyAssigned = new Set<number>()
  for (const s of states) for (const p of s.positions) anyAssigned.add(p)

  function svgMouseX(e: React.MouseEvent<SVGSVGElement>) {
    const svg = svgRef.current
    if (!svg) return null
    const rect = svg.getBoundingClientRect()
    return ((e.clientX - rect.left) / rect.width) * W
  }

  function handleMouseMove(e: React.MouseEvent<SVGSVGElement>) {
    const mx = svgMouseX(e)
    setMouseX(mx)
    // Find nearest point for hover
    if (mx != null) {
      let nearest: EntityPoint | null = null
      let bestDist = Infinity
      for (const p of sorted) {
        const d = Math.abs(posToX(p.position) - mx)
        if (d < bestDist) { bestDist = d; nearest = p }
      }
      onHover(nearest && bestDist < 15 ? nearest.position : null)
    }
    // Drag selection
    if (isDragging && hoveredPos != null && activeStateId) {
      onTogglePoint(hoveredPos)
    }
  }

  const hoveredPoint = hoveredPos != null ? sorted.find((p) => p.position === hoveredPos) : null

  // Find contiguous red segments for the active state
  const activeSpanSegments: Array<[EntityPoint, EntityPoint]> = []
  if (activeStateId) {
    for (let i = 1; i < sorted.length; i++) {
      if (activePositions.has(sorted[i - 1].position) && activePositions.has(sorted[i].position)) {
        activeSpanSegments.push([sorted[i - 1], sorted[i]])
      }
    }
  }

  return (
    <div className="relative">
      {/* Scope buttons */}
      <div className="flex gap-1 mb-1">
        {(Object.keys(MINI_SCOPE_LABELS) as MiniScope[]).map((s) => (
          <button
            key={s}
            onClick={() => onScopeChange(s)}
            className={`px-1.5 py-0.5 rounded text-[9px] font-medium transition-colors ${
              scope === s
                ? 'bg-green-600 text-white'
                : 'text-gray-600 hover:text-gray-300 bg-[#111]'
            }`}
          >
            {MINI_SCOPE_LABELS[s]}
          </button>
        ))}
      </div>

      <svg
        ref={svgRef}
        viewBox={`0 0 ${W} ${H}`}
        className="w-full"
        style={{ height: 56 }}
        onMouseMove={handleMouseMove}
        onMouseLeave={() => { setMouseX(null); onHover(null); setIsDragging(false) }}
        onMouseDown={() => setIsDragging(true)}
        onMouseUp={() => setIsDragging(false)}
      >
        {/* Background */}
        <rect x="0" y="0" width={W} height={H} fill="#0a0a0a" rx="4" />

        {/* Baseline */}
        <line x1={PAD_X} y1={H - PAD_Y} x2={W - PAD_X} y2={H - PAD_Y} stroke="#1a1a1a" strokeWidth="0.5" />

        {/* Default thread line segments */}
        {sorted.length > 1 && sorted.map((d, i) => {
          if (i === 0) return null
          const prev = sorted[i - 1]
          return (
            <line
              key={`seg-${i}`}
              x1={posToX(prev.position)}
              y1={intToY(prev.intensity)}
              x2={posToX(d.position)}
              y2={intToY(d.intensity)}
              stroke={d.threadColor}
              strokeWidth={1}
              opacity={0.3}
            />
          )
        })}

        {/* Active state red segments (drawn on top) */}
        {activeSpanSegments.map(([a, b], i) => (
          <line
            key={`red-${i}`}
            x1={posToX(a.position)}
            y1={intToY(a.intensity)}
            x2={posToX(b.position)}
            y2={intToY(b.intensity)}
            stroke="#ef4444"
            strokeWidth={2.5}
            opacity={0.9}
          />
        ))}

        {/* Data points */}
        {sorted.map((d, i) => {
          const cx = posToX(d.position)
          const cy = intToY(d.intensity)
          const isActiveRed = activePositions.has(d.position)
          const isAnyAssigned = anyAssigned.has(d.position)
          const isHovered = hoveredPos === d.position

          return (
            <g key={`pt-${i}`}>
              {isHovered && (
                <circle cx={cx} cy={cy} r={8} fill={isActiveRed ? '#ef4444' : '#fff'} opacity={0.12} />
              )}
              {/* Tiny indicator dot if assigned to any state but not active */}
              {isAnyAssigned && !isActiveRed && (
                <circle cx={cx} cy={cy - 7} r={1.5} fill="#666" />
              )}
              <circle
                cx={cx}
                cy={cy}
                r={isActiveRed ? 4.5 : isHovered ? 4 : 3}
                fill={isActiveRed ? '#ef4444' : d.threadColor}
                stroke={isActiveRed ? '#fca5a5' : '#111'}
                strokeWidth={isActiveRed ? 1.5 : 0.5}
                style={{
                  cursor: activeStateId ? 'pointer' : 'default',
                  filter: isActiveRed ? 'drop-shadow(0 0 4px #ef4444)' : undefined,
                }}
                onClick={() => { if (activeStateId) onTogglePoint(d.position) }}
                onMouseEnter={() => onHover(d.position)}
              />
            </g>
          )
        })}

        {/* Playhead line following mouse */}
        {mouseX != null && mouseX >= PAD_X && mouseX <= W - PAD_X && (
          <line
            x1={mouseX}
            y1={PAD_Y}
            x2={mouseX}
            y2={H - PAD_Y}
            stroke="#facc15"
            strokeWidth={1}
            opacity={0.4}
            pointerEvents="none"
          />
        )}
      </svg>

      {/* Tooltip with CP/GP levels */}
      {hoveredPoint && (
        <div
          className="absolute z-10 pointer-events-none"
          style={{
            left: `${(posToX(hoveredPoint.position) / W) * 100}%`,
            top: -4,
            transform: 'translate(-50%, -100%)',
          }}
        >
          <div className="bg-[#0d0d0d] border border-[#2a2a2a] rounded-lg px-2.5 py-1.5 shadow-lg max-w-[220px]">
            <div className="flex items-center gap-2 mb-0.5">
              <span className="text-[10px] text-gray-500">Pt {hoveredPoint.position}</span>
              {hoveredPoint.coarseLevel != null && (
                <span className="text-[9px] px-1 py-0.5 rounded bg-blue-900/40 text-blue-400">
                  CP{hoveredPoint.coarseLevel}
                </span>
              )}
              {hoveredPoint.grainLevel != null && (
                <span className="text-[9px] px-1 py-0.5 rounded bg-purple-900/40 text-purple-400">
                  GP{hoveredPoint.grainLevel}
                </span>
              )}
            </div>
            {hoveredPoint.label && (
              <p className="text-[11px] text-white font-medium truncate">{hoveredPoint.label}</p>
            )}
            {hoveredPoint.summary && (
              <p className="text-[10px] text-gray-400 line-clamp-2">{hoveredPoint.summary}</p>
            )}
            {activeStateId && (
              <p className="text-[9px] text-gray-600 mt-0.5">
                {activePositions.has(hoveredPoint.position) ? 'Click to remove from state' : 'Click to add to state'}
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function EntityDetail({
  entity,
  threads,
  onRefresh,
}: {
  entity: Entity
  threads: ChronoThread[]
  onRefresh?: () => void
}) {
  const fields = entity.fieldsRecord || entity.fields || {}
  const isCharacter = entity.entityType === 'character'
  const profileImg = entity.images?.find((img) => img.imageType === 'profile')
  const referenceImgs = entity.images?.filter((img) => img.imageType === 'reference') || []
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [enriching, setEnriching] = useState(false)

  // Voice system
  const [voiceStatus, setVoiceStatus] = useState<EntityVoiceStatus | null>(null)
  const [voiceDesc, setVoiceDesc] = useState('')
  const [voiceDescDirty, setVoiceDescDirty] = useState(false)
  const [voiceGenerating, setVoiceGenerating] = useState(false)
  const [voiceSaving, setVoiceSaving] = useState(false)
  const [samplePlaying, setSamplePlaying] = useState(false)
  const sampleAudioRef = useRef<HTMLAudioElement | null>(null)

  // Load voice status on mount
  useEffect(() => {
    if (entity.entityType !== 'character') return
    getEntityVoiceStatus(entity.id)
      .then((status) => {
        setVoiceStatus(status)
        setVoiceDesc(status.voiceDescription ?? '')
      })
      .catch(() => {})
  }, [entity.id, entity.entityType])

  async function handleSaveVoiceDesc() {
    if (!voiceDesc.trim()) return
    setVoiceSaving(true)
    try {
      await updateEntityVoiceDescription(entity.id, voiceDesc.trim())
      setVoiceDescDirty(false)
      // Refresh status (voice ID cleared since description changed)
      const status = await getEntityVoiceStatus(entity.id)
      setVoiceStatus(status)
    } catch (err) {
      console.error('Voice description update failed:', err)
    } finally {
      setVoiceSaving(false)
    }
  }

  async function handleGenerateVoice() {
    setVoiceGenerating(true)
    try {
      // Save description first if dirty
      if (voiceDescDirty && voiceDesc.trim()) {
        await updateEntityVoiceDescription(entity.id, voiceDesc.trim())
        setVoiceDescDirty(false)
      }
      await generateEntityVoice(entity.id)
      const status = await getEntityVoiceStatus(entity.id)
      setVoiceStatus(status)
    } catch (err) {
      console.error('Voice generation failed:', err)
    } finally {
      setVoiceGenerating(false)
    }
  }

  async function handlePlaySample() {
    // Stop current playback
    if (sampleAudioRef.current) {
      sampleAudioRef.current.pause()
      sampleAudioRef.current = null
      setSamplePlaying(false)
      return
    }

    setSamplePlaying(true)
    try {
      const sample = await getEntitySampleDialogue(entity.id)
      if (!sample) {
        console.warn('No dialogue found for this entity')
        setSamplePlaying(false)
        return
      }

      const result = await generateDialogueAudio(sample.id, entity.id, sample.content)
      const audio = new Audio(result.audioUrl)
      sampleAudioRef.current = audio
      audio.onended = () => {
        sampleAudioRef.current = null
        setSamplePlaying(false)
      }
      audio.onerror = () => {
        sampleAudioRef.current = null
        setSamplePlaying(false)
      }
      await audio.play()
    } catch (err) {
      console.error('Sample playback failed:', err)
      setSamplePlaying(false)
    }
  }

  // States system — snapshots of entity at different narrative points
  const [states, setStates] = useState<EntityState[]>([])
  const [activeStateId, setActiveStateId] = useState<string | null>(null)
  const [showNewState, setShowNewState] = useState(false)
  const [newStateLabel, setNewStateLabel] = useState('')
  const [chronoHover, setChronoHover] = useState<number | null>(null)
  const [scope, setScope] = useState<MiniScope>('gp1')

  // Narrative line — use all threads (entity relevance determined by scope, not label matching)
  const entityThreads = threads

  // Flatten all points from all threads into a single timeline for this entity
  const entityPoints: EntityPoint[] = useMemo(() => {
    const pts: EntityPoint[] = []
    const seen = new Set<number>()
    for (const t of threads) {
      for (const dp of t.data) {
        if (!seen.has(dp.position)) {
          seen.add(dp.position)
          pts.push({
            position: dp.position,
            intensity: dp.intensity,
            label: dp.label ?? null,
            summary: (dp as any).summary ?? null,
            pointId: (dp as any).pointId ?? null,
            pointClass: (dp as any).pointClass ?? null,
            coarseLevel: (dp as any).coarseLevel ?? null,
            grainLevel: (dp as any).grainLevel ?? null,
            threadName: t.name,
            threadColor: t.color,
          })
        }
      }
    }
    return pts.sort((a, b) => a.position - b.position)
  }, [threads])

  // Sections for fields
  const charSections = isCharacter
    ? CHAR_SECTIONS.map((s) => ({
        label: s.label,
        fieldKey: s.altKey && fields[s.altKey] ? s.altKey : s.key,
        value: fields[s.key] || (s.altKey ? fields[s.altKey] : undefined) || '',
      }))
    : []

  const extraSections = Object.entries(fields)
    .filter(([k]) => !KNOWN_KEYS.has(k))
    .map(([k, v]) => ({ label: k, fieldKey: k, value: v }))

  const nonCharSections = !isCharacter
    ? Object.entries(fields).map(([k, v]) => ({ label: k, fieldKey: k, value: v }))
    : []

  const sections = isCharacter ? [...charSections, ...extraSections] : nonCharSections

  // Image upload handler
  async function handleImageUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    setUploading(true)
    try {
      await uploadEntityImage(entity.id, file, 'reference')
      onRefresh?.()
    } catch (err) {
      console.error('Image upload failed:', err)
    } finally {
      setUploading(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  async function handleGeneratePortrait() {
    setGenerating(true)
    try {
      await generateEntityPortrait(entity.id)
      onRefresh?.()
    } catch (err) {
      console.error('Portrait generation failed:', err)
    } finally {
      setGenerating(false)
    }
  }

  async function handleEnrichEntity() {
    setEnriching(true)
    try {
      await enrichEntity(entity.id)
      onRefresh?.()
    } catch (err) {
      console.error('Entity enrichment failed:', err)
    } finally {
      setEnriching(false)
    }
  }

  // Toggle a point into/out of the active state's positions
  function handleTogglePoint(position: number) {
    if (!activeStateId) return
    setStates((prev) =>
      prev.map((s) => {
        if (s.id !== activeStateId) return s
        const next = new Set(s.positions)
        if (next.has(position)) next.delete(position)
        else next.add(position)
        return { ...s, positions: next }
      }),
    )
  }

  // Create new state from label
  function handleCreateState() {
    if (!newStateLabel.trim()) return
    const state: EntityState = {
      id: crypto.randomUUID(),
      label: newStateLabel.trim(),
      anchorPointId: null,
      positions: new Set(),
      fields: { ...fields },
    }
    setStates((prev) => [...prev, state])
    setActiveStateId(state.id)
    setShowNewState(false)
    setNewStateLabel('')
  }

  // Active state data
  const activeState = states.find((s) => s.id === activeStateId)

  return (
    <div className="flex gap-4 h-full min-h-0">
      {/* ═══ LEFT COLUMN — Reference Image + States ═══ */}
      <div className="w-[280px] shrink-0 flex flex-col gap-4 overflow-y-auto pr-1">
        {/* Large reference image */}
        <div className="bg-[#111] border border-[#2a2a2a] rounded-lg overflow-hidden">
          {profileImg ? (
            <img
              src={profileImg.imageUrl}
              alt={entity.name}
              className="w-full aspect-[3/4] object-cover"
            />
          ) : (
            <div className="w-full aspect-[3/4] bg-[#0a0a0a] flex items-center justify-center">
              <span className="text-6xl text-gray-700">{entity.name[0]?.toUpperCase()}</span>
            </div>
          )}
        </div>

        {/* Reference image gallery */}
        {referenceImgs.length > 0 && (
          <div className="grid grid-cols-3 gap-1.5">
            {referenceImgs.map((img) => (
              <img
                key={img.id}
                src={img.imageUrl}
                alt="ref"
                className="w-full aspect-square object-cover rounded border border-[#2a2a2a] hover:border-gray-500 cursor-pointer transition-colors"
              />
            ))}
          </div>
        )}

        {/* Upload new reference image */}
        <button
          onClick={() => fileInputRef.current?.click()}
          disabled={uploading}
          className="w-full py-2.5 rounded-lg border border-dashed border-[#333] text-xs text-gray-500 hover:text-white hover:border-gray-500 transition-colors flex items-center justify-center gap-2"
        >
          {uploading ? (
            <><Loader2 className="w-3 h-3 animate-spin" /> Uploading...</>
          ) : (
            <><Upload className="w-3 h-3" /> Upload Reference Image</>
          )}
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept=".png,.jpg,.jpeg,.webp"
          className="hidden"
          onChange={handleImageUpload}
        />

        {/* Generate Portrait */}
        <button
          onClick={handleGeneratePortrait}
          disabled={generating}
          className="w-full py-2 rounded-lg border border-[#2a2a2a] text-xs text-gray-500 hover:text-white hover:border-gray-500 transition-colors flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {generating ? (
            <><Loader2 className="w-3 h-3 animate-spin" /> Generating...</>
          ) : (
            <><Sparkles className="w-3 h-3" /> Generate Portrait</>
          )}
        </button>

        {/* ── Entity States + Mini Chronograph ── */}
        <div className="border border-[#2a2a2a] rounded-lg bg-[#0d0d0d] p-3">
          <div className="flex items-center justify-between mb-2">
            <h4 className="text-xs font-semibold text-gray-400">States</h4>
            <button
              onClick={() => setShowNewState(!showNewState)}
              className="text-[10px] text-green-500 hover:text-green-400 transition-colors"
            >
              {showNewState ? 'Cancel' : '+ New State'}
            </button>
          </div>

          {/* Mini chronograph — entity narrative timeline */}
          <div className="mb-2">
            {entityPoints.length > 0 ? (
              <>
                <EntityMiniChronograph
                  points={entityPoints}
                  states={states}
                  activeStateId={activeStateId}
                  onTogglePoint={handleTogglePoint}
                  hoveredPos={chronoHover}
                  onHover={setChronoHover}
                  scope={scope}
                  onScopeChange={setScope}
                />
                {activeStateId && (
                  <p className="text-[9px] text-gray-600 mt-1 text-center">
                    Click or drag points to assign to active state
                  </p>
                )}
              </>
            ) : (
              <div className="bg-[#0a0a0a] rounded h-[52px] flex items-center justify-center">
                <p className="text-[10px] text-gray-600 italic">Run pipeline for narrative data</p>
              </div>
            )}
          </div>

          {/* New state form (label only — span set via chronograph) */}
          {showNewState && (
            <div className="space-y-2 mb-3 p-2 border border-[#2a2a2a] rounded bg-[#111]">
              <input
                value={newStateLabel}
                onChange={(e) => setNewStateLabel(e.target.value)}
                placeholder="State label (e.g. Post-battle)"
                className="w-full bg-[#0a0a0a] border border-[#2a2a2a] rounded px-2 py-1.5 text-xs text-white placeholder:text-gray-600 focus:border-green-600 outline-none"
                onKeyDown={(e) => e.key === 'Enter' && handleCreateState()}
              />
              <button
                onClick={handleCreateState}
                disabled={!newStateLabel.trim()}
                className="w-full py-1.5 text-xs bg-green-600 text-white rounded hover:bg-green-500 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Create State
              </button>
            </div>
          )}

          {/* State list */}
          <div className="space-y-1">
            <button
              onClick={() => setActiveStateId(null)}
              className={`w-full text-left px-2 py-1.5 rounded text-xs transition-colors ${
                activeStateId === null
                  ? 'bg-green-600/20 text-green-400 border border-green-600/40'
                  : 'text-gray-400 hover:text-white hover:bg-[#1a1a1a]'
              }`}
            >
              Current State
            </button>
            {states.map((s) => (
              <div
                key={s.id}
                className={`flex items-center gap-1 rounded text-xs transition-colors ${
                  activeStateId === s.id
                    ? 'bg-red-600/20 text-red-400 border border-red-600/40'
                    : 'text-gray-400 hover:text-white hover:bg-[#1a1a1a]'
                }`}
              >
                <button
                  onClick={() => setActiveStateId(s.id)}
                  className="flex-1 text-left px-2 py-1.5 min-w-0"
                >
                  <span className="truncate">{s.label}</span>
                  {s.positions.size > 0 && (
                    <span className="text-[10px] text-gray-600 ml-1">
                      {s.positions.size} pt{s.positions.size !== 1 ? 's' : ''}
                    </span>
                  )}
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation()
                    setStates((prev) => prev.filter((x) => x.id !== s.id))
                    if (activeStateId === s.id) setActiveStateId(null)
                  }}
                  className="px-1.5 py-1 text-gray-600 hover:text-red-400 shrink-0 transition-colors"
                  title="Delete state"
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* ═══ CENTER COLUMN — Fields (existing dossier) ═══ */}
      <div className="flex-1 min-w-0 overflow-y-auto px-2">
        {/* Entity header */}
        <div className="flex items-center justify-between mb-6">
          <div>
            <EditableName entityId={entity.id} name={entity.name} onSaved={onRefresh} />
            <p className="text-xs text-gray-500 capitalize mt-1">
              {entity.entityType}
              {fields.age && <span className="text-gray-400"> · {fields.age}</span>}
              {fields.gender && <span className="text-gray-400"> · {fields.gender}</span>}
              {' · '}{entity.mentionCount} mention{entity.mentionCount !== 1 ? 's' : ''}
              {activeState && (
                <span className="text-purple-400 ml-2">
                  State: {activeState.label}
                </span>
              )}
            </p>
          </div>
          <span className="px-3 py-1 bg-green-600 rounded-md text-xs font-medium text-white shrink-0">
            Saved
          </span>
        </div>

        {/* Field sections */}
        <div className="space-y-5">
          {sections.map((sec) => (
            <EntitySection key={sec.label} label={sec.label} fieldKey={sec.fieldKey} value={sec.value} entityId={entity.id} onSaved={onRefresh} />
          ))}
          {sections.length === 0 && (
            <EntitySection label="Summary" fieldKey="summary" value="" entityId={entity.id} onSaved={onRefresh} />
          )}
        </div>
      </div>

      {/* ═══ RIGHT COLUMN — Actions, Narratives, Settings ═══ */}
      <div className="w-[240px] shrink-0 flex flex-col gap-4 overflow-y-auto pl-1">
        {/* Re-extract Fields (top action) */}
        <button
          onClick={handleEnrichEntity}
          disabled={enriching}
          className="w-full py-2.5 rounded-lg border border-[#2a2a2a] text-xs text-gray-500 hover:text-white hover:border-gray-500 transition-colors shrink-0 flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {enriching ? (
            <><Loader2 className="w-3 h-3 animate-spin" /> Enriching...</>
          ) : (
            <><RefreshCw className="w-3 h-3" /> Re-extract Fields</>
          )}
        </button>

        {/* Entity Type selector */}
        <div className="border border-[#2a2a2a] rounded-lg bg-[#0d0d0d] p-3">
          <h4 className="text-xs font-semibold text-gray-400 mb-2">Entity Type</h4>
          <div className="flex flex-wrap gap-1">
            {(['character', 'location', 'faction', 'prop', 'world'] as const).map((t) => (
              <button
                key={t}
                onClick={async () => {
                  if (t === entity.entityType) return
                  try {
                    await updateEntity(entity.id, { entityType: t })
                    onRefresh?.()
                  } catch (err) {
                    console.error('Failed to update entity type:', err)
                  }
                }}
                className={`px-2.5 py-1 rounded text-[10px] font-medium capitalize transition-colors ${
                  entity.entityType === t
                    ? 'bg-green-600 text-white'
                    : 'bg-[#1a1a1a] text-gray-500 hover:text-white hover:bg-[#2a2a2a]'
                }`}
              >
                {t}
              </button>
            ))}
          </div>
        </div>

        {/* Voice panel — character entities only */}
        {isCharacter && (
          <div className="border border-[#2a2a2a] rounded-lg bg-[#0d0d0d] p-3">
            <div className="flex items-center justify-between mb-2">
              <h4 className="text-xs font-semibold text-gray-400 flex items-center gap-1.5">
                <Mic className="w-3 h-3" />
                Voice
              </h4>
              {voiceStatus?.hasVoice && (
                <span className="flex items-center gap-1 text-[9px] text-green-400 bg-green-500/10 px-2 py-0.5 rounded-full">
                  <Volume2 className="w-3 h-3" />
                  Ready
                </span>
              )}
            </div>

            {/* Voice description — read-only display from enrichment */}
            {voiceDesc && (
              <p className="text-[11px] text-gray-500 mb-2 leading-relaxed">{voiceDesc}</p>
            )}

            {/* Generate / Regenerate Voice */}
            <button
              onClick={handleGenerateVoice}
              disabled={voiceGenerating || !voiceDesc.trim()}
              className="w-full py-1.5 rounded-lg border border-[#2a2a2a] text-xs text-gray-500 hover:text-white hover:border-purple-500/50 transition-colors flex items-center justify-center gap-2 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              {voiceGenerating ? (
                <><Loader2 className="w-3 h-3 animate-spin" /> Generating Voice...</>
              ) : voiceStatus?.hasVoice ? (
                <><RefreshCw className="w-3 h-3" /> Regenerate Voice</>
              ) : (
                <><Sparkles className="w-3 h-3" /> Generate Voice</>
              )}
            </button>

            {/* Play example buttons — only when voice is ready */}
            {voiceStatus?.hasVoice && (
              <div className="mt-2 space-y-1.5">
                <button
                  onClick={handlePlaySample}
                  className={`w-full py-1.5 rounded-lg border text-xs flex items-center justify-center gap-2 transition-colors ${
                    samplePlaying
                      ? 'border-green-500/40 bg-green-600/20 text-green-400'
                      : 'border-[#2a2a2a] text-gray-500 hover:text-white hover:border-green-500/50'
                  }`}
                >
                  {samplePlaying ? (
                    <><Pause className="w-3 h-3" /> Stop</>
                  ) : (
                    <><Play className="w-3 h-3" /> Play Example</>
                  )}
                </button>
              </div>
            )}
          </div>
        )}

        {/* Narratives panel */}
        <div className="border border-[#2a2a2a] rounded-lg bg-[#0d0d0d] p-3 flex-1">
          <h4 className="text-xs font-semibold text-gray-400 mb-3">Narratives</h4>
          <div className="space-y-2">
            {(entityThreads.length > 0 ? entityThreads : threads.slice(0, 5)).map((t) => (
              <div
                key={t.name}
                className="flex items-center gap-2 px-2 py-1.5 rounded border border-[#2a2a2a] hover:border-gray-600 transition-colors"
              >
                <div
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{ backgroundColor: t.color }}
                />
                <span className="text-xs text-gray-400 truncate">{t.name}</span>
                <span className="text-[10px] text-gray-600 ml-auto shrink-0">
                  {t.data.length}pt
                </span>
              </div>
            ))}
            {threads.length === 0 && (
              <p className="text-[10px] text-gray-600 italic">Run pipeline to generate narratives</p>
            )}
          </div>
        </div>

        {/* Settings (bottom) */}
        <div className="border border-[#2a2a2a] rounded-lg bg-[#0d0d0d] p-3">
          <h4 className="text-xs font-semibold text-gray-400 mb-3">Settings</h4>
          <div className="space-y-2">
            <div>
              <label className="text-[10px] text-gray-600 block mb-1">Entity Type</label>
              <div className="bg-[#111] border border-[#2a2a2a] rounded px-2 py-1.5 text-xs text-gray-300 capitalize">
                {entity.entityType}
              </div>
            </div>
            <div>
              <label className="text-[10px] text-gray-600 block mb-1">Mentions</label>
              <div className="bg-[#111] border border-[#2a2a2a] rounded px-2 py-1.5 text-xs text-gray-300">
                {entity.mentionCount}
              </div>
            </div>
            <div>
              <label className="text-[10px] text-gray-600 block mb-1">States</label>
              <div className="bg-[#111] border border-[#2a2a2a] rounded px-2 py-1.5 text-xs text-gray-300">
                {states.length + 1} (incl. current)
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

function EditableName({ entityId, name, onSaved }: { entityId: string; name: string; onSaved?: () => void }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(name)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => { setDraft(name) }, [name])
  useEffect(() => { if (editing) inputRef.current?.focus() }, [editing])

  async function save() {
    const trimmed = draft.trim()
    if (!trimmed || trimmed === name) { setEditing(false); setDraft(name); return }
    try {
      await updateEntity(entityId, { name: trimmed })
      onSaved?.()
    } catch (err) {
      console.error('Failed to rename entity:', err)
      setDraft(name)
    }
    setEditing(false)
  }

  if (editing) {
    return (
      <input
        ref={inputRef}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => { if (e.key === 'Enter') save(); if (e.key === 'Escape') { setDraft(name); setEditing(false) } }}
        className="text-2xl font-bold text-white bg-transparent border-b border-green-500/40 focus:outline-none w-full"
      />
    )
  }

  return (
    <h2
      className="text-2xl font-bold text-white cursor-text hover:text-green-400 transition-colors"
      onClick={() => setEditing(true)}
      title="Click to rename"
    >
      {name}
    </h2>
  )
}

function EntitySection({ label, fieldKey, value, entityId, onSaved }: {
  label: string
  fieldKey?: string
  value: string
  entityId?: string
  onSaved?: () => void
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  const [saving, setSaving] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  // Sync draft when value changes externally
  useEffect(() => { setDraft(value) }, [value])

  // Auto-resize textarea
  useEffect(() => {
    if (editing && textareaRef.current) {
      textareaRef.current.style.height = 'auto'
      textareaRef.current.style.height = textareaRef.current.scrollHeight + 'px'
      textareaRef.current.focus()
    }
  }, [editing, draft])

  const isEditable = !!fieldKey && !!entityId

  async function save() {
    if (draft === value || !isEditable) { setEditing(false); return }
    setSaving(true)
    try {
      await updateEntityFields(entityId!, { [fieldKey!]: draft || null })
      onSaved?.()
    } catch (err) {
      console.error('Failed to save field:', err)
    } finally {
      setSaving(false)
      setEditing(false)
    }
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-sm font-semibold text-white capitalize">{label}</h3>
        {saving && <span className="text-[10px] text-gray-500">Saving...</span>}
      </div>
      <div
        onClick={() => { if (!editing && isEditable) setEditing(true) }}
        className={`bg-[#111] border rounded-lg p-4 transition-colors ${isEditable ? 'cursor-text' : ''} ${
          editing ? 'border-green-500/40' : 'border-[#2a2a2a] hover:border-[#3a3a3a]'
        }`}
      >
        {editing ? (
          <textarea
            ref={textareaRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={save}
            onKeyDown={(e) => { if (e.key === 'Escape') { setDraft(value); setEditing(false) } }}
            className="w-full bg-transparent text-sm text-gray-300 leading-relaxed resize-none focus:outline-none"
            placeholder="Click to add content..."
          />
        ) : value ? (
          <p className="text-sm text-gray-400 leading-relaxed whitespace-pre-wrap">{value}</p>
        ) : (
          <p className="text-sm text-gray-600 italic">Click to add content...</p>
        )}
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   World Entity View (world tab)
   ════════════════════════════════════ */
function WorldEntityView({
  entityCount,
  worldContext,
  projectName,
  project,
  projectId,
  sources: wSources,
  job,
  setJob,
  scenePoints,
  onSourceCreated,
  onBuildComplete,
  onProjectTypeChange,
  onMediaStyleChange,
  styleJustChanged,
  regeneratingPortraits,
  onRegeneratePortraits,
}: {
  entityCount: number
  worldContext: WorldContext | null
  projectName: string
  project: Project | null
  projectId: string
  sources: Source[]
  job: Job | null
  setJob: React.Dispatch<React.SetStateAction<Job | null>>
  scenePoints: ScopePoint[]
  onSourceCreated: () => Promise<void>
  onBuildComplete: () => Promise<void>
  onProjectTypeChange: (type: ProjectType) => void
  onMediaStyleChange: (style: string) => void
  styleJustChanged: boolean
  regeneratingPortraits: boolean
  onRegeneratePortraits: () => void
}) {
  const hasData = !!(worldContext?.era || worldContext?.culture || worldContext?.mood)

  const sections = [
    {
      label: 'Principles',
      fields: [
        { key: 'Era', val: worldContext?.era },
        { key: 'Culture', val: worldContext?.culture },
        { key: 'Mood', val: worldContext?.mood },
      ],
    },
    {
      label: 'Technology',
      fields: [
        { key: 'Level', val: worldContext?.technologyLevel },
        { key: 'Items', val: worldContext?.technologyItems },
        { key: 'Infrastructure', val: worldContext?.infrastructure },
      ],
    },
    {
      label: 'Customs & Appearance',
      fields: [
        { key: 'Clothing', val: worldContext?.clothingNorms },
        { key: 'Architecture', val: worldContext?.architectureStyle },
        { key: 'Color Palette', val: worldContext?.colorPalette },
        { key: 'Lighting', val: worldContext?.lightingStyle },
      ],
    },
    {
      label: 'Natural World',
      fields: [
        { key: 'Biome', val: worldContext?.biome },
        { key: 'Climate', val: worldContext?.climate },
        { key: 'Flora', val: worldContext?.floraDesc },
        { key: 'Natural Mood', val: worldContext?.naturalMood },
      ],
    },
    {
      label: 'Civics',
      fields: [
        { key: 'Culture', val: worldContext?.culture },
        { key: 'Infrastructure', val: worldContext?.infrastructure },
      ],
    },
  ]

  return (
    <div className="flex gap-6 h-full min-h-0">
      {/* ═══ LEFT — Cover Image (large) ═══ */}
      <div className="w-[320px] shrink-0 flex flex-col gap-4 overflow-y-auto">
        <div className="bg-[#111] border border-[#2a2a2a] rounded-lg overflow-hidden">
          {project?.coverImageUrl ? (
            <img
              src={project.coverImageUrl}
              alt={projectName}
              className="w-full aspect-[180/260] object-cover"
            />
          ) : (
            <div className="w-full aspect-[180/260] bg-[#0a0a0a] flex items-center justify-center">
              <span className="text-6xl text-gray-700">W</span>
            </div>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button className="flex-1 py-2 text-[10px] border border-[#333] rounded text-gray-500 hover:text-white transition-colors">
            Generate Cover
          </button>
        </div>
      </div>

      {/* ═══ MIDDLE — World Fields ═══ */}
      <div className="flex-1 min-w-0 overflow-y-auto">
        <div className="flex items-center justify-between mb-6">
          <h2 className="text-2xl font-bold text-white">{projectName}</h2>
          <span className={`px-3 py-1 rounded-md text-xs font-medium ${hasData ? 'bg-green-600 text-white' : 'bg-orange-700/80 text-orange-200'}`}>
            {hasData ? 'Saved' : 'Unfinished'}
          </span>
        </div>
        <div className="space-y-6">
          {sections.map((section) => {
            const content = section.fields
              .filter((f) => f.val)
              .map((f) => `${f.key}: ${f.val}`)
              .join('\n')
            return <EntitySection key={section.label} label={section.label} value={content} />
          })}

          {/* Events — scene points */}
          {(() => {
            const gp1 = scenePoints.filter((p) => p.pointClass === 'grain' && p.grainLevel === 1)
            if (gp1.length === 0) return null
            return (
              <div>
                <p className="text-[10px] font-medium text-gray-500 uppercase tracking-wider mb-2">Events ({gp1.length})</p>
                <div className="space-y-1.5">
                  {gp1.slice(0, 8).map((p, i) => (
                    <div key={p.id} className="flex items-start gap-2 text-xs">
                      <span className="text-gray-600 tabular-nums shrink-0">#{i + 1}</span>
                      <span className="text-gray-400">{p.title || p.summary?.slice(0, 60) || 'Untitled'}</span>
                    </div>
                  ))}
                  {gp1.length > 8 && <p className="text-[10px] text-gray-600">+{gp1.length - 8} more</p>}
                </div>
              </div>
            )
          })()}

          {/* Time Distribution */}
          {worldContext?.timeDistribution && (
            <div>
              <p className="text-[10px] font-medium text-gray-500 uppercase tracking-wider mb-2">Time Distribution</p>
              <div className="flex flex-wrap gap-2">
                {Object.entries(worldContext.timeDistribution).map(([name, count]) => (
                  <span key={name} className="px-2 py-1 rounded bg-[#111] border border-[#2a2a2a] text-[10px] text-gray-400">
                    {name}: {count as number}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ═══ RIGHT — Settings ═══ */}
      <div className="w-56 shrink-0 overflow-y-auto space-y-4">
        {/* Source Documents — top of settings */}
        <WorldRightPanel
          projectId={projectId}
          sources={wSources}
          entityCount={entityCount}
          hasWorldContext={hasData}
          job={job}
          setJob={setJob}
          onSourceCreated={onSourceCreated}
          onBuildComplete={onBuildComplete}
        />

        <div className="border-t border-[#1e1e1e]" />

        <WorldSettingsPanel
          project={project}
          onProjectTypeChange={onProjectTypeChange}
          onMediaStyleChange={onMediaStyleChange}
          styleJustChanged={styleJustChanged}
          regeneratingPortraits={regeneratingPortraits}
          onRegeneratePortraits={onRegeneratePortraits}
        />
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   World Settings Panel
   ════════════════════════════════════ */

const PROJECT_TYPE_OPTIONS: { value: ProjectType; label: string }[] = [
  { value: 'series', label: 'Series' },
  { value: 'feature', label: 'Feature' },
  { value: 'short_film', label: 'Short Film' },
  { value: 'comic_book', label: 'Comic Book' },
  { value: 'novel', label: 'Novel' },
]

const MEDIA_STYLE_OPTIONS: Array<{
  value: string
  label: string
  children?: { value: string; label: string }[]
}> = [
  { value: 'live_action', label: 'Live Action' },
  {
    value: 'anime',
    label: 'Anime',
    children: [
      { value: 'anime_hand_drawn', label: 'Hand Drawn' },
      { value: 'anime_modern', label: 'Modern' },
      { value: 'anime_stylized', label: 'Stylized' },
    ],
  },
  { value: '2d_animation', label: '2D Animation' },
  { value: '3d_animation', label: '3D Animation' },
  { value: 'unreal_render', label: 'Unreal Render' },
  { value: 'mixed_reality', label: 'Mixed Reality' },
]

const ANIME_VALUES = new Set(['anime_hand_drawn', 'anime_modern', 'anime_stylized'])

function WorldSettingsPanel({
  project,
  onProjectTypeChange,
  onMediaStyleChange,
  styleJustChanged,
  regeneratingPortraits,
  onRegeneratePortraits,
}: {
  project: Project | null
  onProjectTypeChange: (type: ProjectType) => void
  onMediaStyleChange: (style: string) => void
  styleJustChanged: boolean
  regeneratingPortraits: boolean
  onRegeneratePortraits: () => void
}) {
  const currentType = project?.projectType ?? 'series'
  const currentStyle = project?.mediaStyle ?? 'live_action'
  const [animeExpanded, setAnimeExpanded] = useState(ANIME_VALUES.has(currentStyle))

  const isAnimeActive = ANIME_VALUES.has(currentStyle)

  function handleStyleClick(value: string, hasChildren?: boolean) {
    if (hasChildren) {
      setAnimeExpanded((prev) => !prev)
      // If no sub-option selected yet, select first child
      if (!ANIME_VALUES.has(currentStyle)) {
        onMediaStyleChange('anime_hand_drawn')
      }
    } else {
      if (ANIME_VALUES.has(value) || value === 'anime') return // handled by children
      setAnimeExpanded(false)
      onMediaStyleChange(value)
    }
  }

  return (
    <div className="w-full space-y-5">
      {/* Project Type — dropdown */}
      <div>
        <p className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider mb-2">Project Type</p>
        <select
          value={currentType}
          onChange={(e) => onProjectTypeChange(e.target.value as ProjectType)}
          className="w-full px-3 py-1.5 bg-[#0a0a0a] border border-[#2a2a2a] rounded-lg text-xs text-gray-300 focus:outline-none focus:border-green-500/60 transition-colors appearance-none cursor-pointer"
        >
          {PROJECT_TYPE_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>{opt.label}</option>
          ))}
        </select>
      </div>

      {/* Media Style */}
      <div className="bg-[#0f0f0f] border border-[#1a1a1a] rounded-lg p-4">
        <p className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider mb-3">Media Style</p>
        <div className="flex flex-col gap-1.5">
          {MEDIA_STYLE_OPTIONS.map((opt) => {
            const isAnimeGroup = !!opt.children
            const active = isAnimeGroup ? isAnimeActive : currentStyle === opt.value
            return (
              <div key={opt.value}>
                <button
                  onClick={() => handleStyleClick(opt.value, isAnimeGroup)}
                  className={`w-full flex items-center justify-between px-2.5 py-1 rounded-full border text-[11px] font-medium transition-all ${
                    active
                      ? 'border-green-500 text-green-400 bg-green-600/10 shadow-[0_0_8px_rgba(34,197,94,0.3)]'
                      : 'border-[#2a2a2a] text-gray-500 hover:border-gray-500 hover:text-gray-300'
                  }`}
                >
                  <span>{opt.label}</span>
                  {isAnimeGroup && (
                    animeExpanded
                      ? <ChevronDown className="w-3 h-3" />
                      : <ChevronRight className="w-3 h-3" />
                  )}
                </button>
                {/* Anime sub-options */}
                {isAnimeGroup && animeExpanded && (
                  <div className="ml-3 mt-1 flex flex-col gap-1">
                    {opt.children!.map((child) => {
                      const childActive = currentStyle === child.value
                      return (
                        <button
                          key={child.value}
                          onClick={() => onMediaStyleChange(child.value)}
                          className={`px-2.5 py-1 rounded-full border text-[11px] font-medium transition-all text-left ${
                            childActive
                              ? 'border-green-500 text-green-400 bg-green-600/10 shadow-[0_0_8px_rgba(34,197,94,0.3)]'
                              : 'border-[#2a2a2a] text-gray-500 hover:border-gray-500 hover:text-gray-300'
                          }`}
                        >
                          {child.label}
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>
            )
          })}
        </div>

        {/* Regenerate portraits after style change */}
        {styleJustChanged && (
          <button
            onClick={onRegeneratePortraits}
            disabled={regeneratingPortraits}
            className="w-full mt-3 py-1.5 rounded-lg border border-amber-600/40 text-[11px] text-amber-400 hover:bg-amber-600/10 transition-colors flex items-center justify-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {regeneratingPortraits ? (
              <><Loader2 className="w-3 h-3 animate-spin" /> Regenerating...</>
            ) : (
              'Regenerate All Portraits'
            )}
          </button>
        )}
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   World-level analysis tab views
   ════════════════════════════════════ */
function WorldContextEmpty() {
  return (
    <div className="flex flex-col items-center justify-center py-20 text-center">
      <p className="text-gray-500 mb-2">No world context yet</p>
      <p className="text-gray-700 text-sm">Run the pipeline to generate world data</p>
    </div>
  )
}

function ContextField({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div>
      <p className="text-xs font-semibold text-gray-400 mb-1.5 uppercase tracking-wide">{label}</p>
      <div className="bg-[#111] border border-[#2a2a2a] rounded-lg px-4 py-3">
        {value ? (
          <p className="text-sm text-gray-300 leading-relaxed">{value}</p>
        ) : (
          <p className="text-sm text-gray-600 italic">Run the pipeline to generate this field</p>
        )}
      </div>
    </div>
  )
}

function TechnologyView({ worldContext }: { worldContext: WorldContext | null }) {
  if (!worldContext) return <WorldContextEmpty />
  return (
    <div className="max-w-2xl space-y-4">
      <ContextField label="Technology Level" value={worldContext.technologyLevel} />
      <ContextField label="Technology Items" value={worldContext.technologyItems} />
      <ContextField label="Infrastructure" value={worldContext.infrastructure} />
    </div>
  )
}

function EventsView({ scenePoints }: { scenePoints: ScopePoint[] }) {
  const gp1 = scenePoints.filter((p) => p.pointClass === 'grain' && p.grainLevel === 1)
  if (gp1.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <p className="text-gray-500 mb-2">No scene points yet</p>
        <p className="text-gray-700 text-sm">Run the pipeline to extract scene events</p>
      </div>
    )
  }
  return (
    <div className="max-w-2xl space-y-3">
      {gp1.map((p, i) => (
        <div key={p.id} className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4">
          <div className="flex items-start gap-3">
            <span className="text-xs text-gray-600 shrink-0 mt-0.5 tabular-nums">#{i + 1}</span>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-white mb-1">{p.title || 'Untitled Scene'}</p>
              {p.summary && <p className="text-xs text-gray-500 leading-relaxed">{p.summary}</p>}
              {p.breadcrumb && <p className="text-[10px] text-gray-700 mt-1">{p.breadcrumb}</p>}
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}

function FloraView({ worldContext }: { worldContext: WorldContext | null }) {
  if (!worldContext) return <WorldContextEmpty />
  return (
    <div className="max-w-2xl space-y-4">
      <ContextField label="Biome" value={worldContext.biome} />
      <ContextField label="Climate" value={worldContext.climate} />
      <ContextField label="Flora Description" value={worldContext.floraDesc} />
      <ContextField label="Natural Mood" value={worldContext.naturalMood} />
    </div>
  )
}

function ClocksView({ worldContext }: { worldContext: WorldContext | null }) {
  if (!worldContext?.timeDistribution) {
    return (
      <div className="max-w-2xl">
        <p className="text-sm font-semibold text-gray-400 mb-6 uppercase tracking-wide">
          Time of Day Distribution
        </p>
        <WorldContextEmpty />
      </div>
    )
  }

  const data = Object.entries(worldContext.timeDistribution).map(([name, count]) => ({
    name: name.charAt(0).toUpperCase() + name.slice(1),
    count,
  }))

  return (
    <div className="max-w-2xl">
      <p className="text-sm font-semibold text-gray-400 mb-6 uppercase tracking-wide">
        Scene Distribution by Time of Day
      </p>
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={data} barCategoryGap="30%">
          <CartesianGrid strokeDasharray="3 3" stroke="#1a1a1a" vertical={false} />
          <XAxis
            dataKey="name"
            tick={{ fill: '#9ca3af', fontSize: 12 }}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            tick={{ fill: '#6b7280', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
            allowDecimals={false}
          />
          <Tooltip
            contentStyle={{ background: '#111', border: '1px solid #2a2a2a', borderRadius: 6 }}
            labelStyle={{ color: '#fff', fontWeight: 600 }}
            itemStyle={{ color: '#22c55e' }}
            cursor={{ fill: 'rgba(255,255,255,0.03)' }}
          />
          <Bar dataKey="count" fill="#22c55e" radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
