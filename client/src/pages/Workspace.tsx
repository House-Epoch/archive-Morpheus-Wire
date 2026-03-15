import React, { useEffect, useRef, useState } from 'react'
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
  Paperclip,
  History,
  RotateCcw,
  Eye,
  Edit3,
  ChevronDown,
  ChevronRight,
  RefreshCw,
} from 'lucide-react'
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
  getProject,
  updateProjectType,
  updateProjectMediaStyle,
  getScopeLabels,
  updateSource,
  getSourceVersions,
  revertSource,
  confirmEntities,
  getJobEntities,
  type Source,
  type Entity,
  type ChronoThread,
  type Job,
  type SourceVersion,
  type WorldContext,
  type ScopePoint,
  type Project,
  type ProjectType,
  type PointDetail,
  type ExtractedEntity,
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
import Chronograph from '../components/Chronograph'
import MorpheusModal from '../components/MorpheusModal'
import EntityProfileModal from '../components/EntityProfileModal'
import SystemMessenger from '../components/SystemMessenger'
import { getUnseenChanges } from '../lib/changelog'

type SidebarView = 'world' | 'writer' | 'boards'
type CenterTab = 'scripts' | 'chronograph' | 'prompts'
type WorldSubTab = 'world' | 'characters' | 'locations' | 'factions' | 'props' | 'technology' | 'events' | 'flora' | 'clocks'
type ScopeLevel = 'cp3' | 'scenes' | 'beats' | 'prose'

interface ScopeState {
  level: ScopeLevel
  scenePoint?: ScopePoint  // selected G1 scene
  beatPoint?: ScopePoint   // selected G2 beat
}

// Placeholder threads for demo
const placeholderThreads: ChronoThread[] = [
  {
    name: 'Main Plot',
    color: '#22c55e',
    data: [
      { position: 1, intensity: 40 },
      { position: 2, intensity: 20 },
      { position: 3, intensity: 45 },
      { position: 4, intensity: 55 },
      { position: 5, intensity: 35 },
      { position: 6, intensity: 30 },
      { position: 7, intensity: 50 },
      { position: 8, intensity: 60 },
      { position: 9, intensity: 55 },
      { position: 10, intensity: 70 },
    ],
  },
  {
    name: 'Romance',
    color: '#a3a300',
    data: [
      { position: 1, intensity: 10 },
      { position: 2, intensity: 15 },
      { position: 3, intensity: 35 },
      { position: 4, intensity: 40 },
      { position: 5, intensity: 25 },
      { position: 6, intensity: 45 },
      { position: 7, intensity: 35 },
      { position: 8, intensity: 50 },
      { position: 9, intensity: 30 },
      { position: 10, intensity: 45 },
    ],
  },
  {
    name: 'Finances',
    color: '#ec4899',
    data: [
      { position: 1, intensity: 30 },
      { position: 2, intensity: 15 },
      { position: 3, intensity: 30 },
      { position: 4, intensity: 25 },
      { position: 5, intensity: 30 },
      { position: 6, intensity: 25 },
      { position: 7, intensity: 20 },
      { position: 8, intensity: 25 },
      { position: 9, intensity: 40 },
      { position: 10, intensity: 30 },
    ],
  },
]

export default function Workspace() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()

  // Layout state
  const [sidebarView, setSidebarView] = useState<SidebarView>('writer')
  const [centerTab, setCenterTab] = useState<CenterTab>('scripts')
  const [worldSubTab, setWorldSubTab] = useState<WorldSubTab>('characters')
  const [showMorpheus, setShowMorpheus] = useState(false)
  const [selectedEntityId, setSelectedEntityId] = useState<string | null>(null)
  const [selectedEntityDetail, setSelectedEntityDetail] = useState<Entity | null>(null)
  const [showTypeMenu, setShowTypeMenu] = useState(false)

  // Scope state
  const [scope, setScope] = useState<ScopeState>({ level: 'cp3' })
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
  const [job, setJob] = useState<Job | null>(null)
  const [bootstrapping, setBootstrapping] = useState(false)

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

  // Chronograph state (lifted from component so sidebar can share it)
  const [activeThread, setActiveThread] = useState<string | null>(null)
  const [playhead, setPlayhead] = useState(1)
  const [hoveredPosition, setHoveredPosition] = useState<number | null>(null)
  const [chronoPointSummary, setChronoPointSummary] = useState<{ title: string; summary: string } | null>(null)

  // Morpheus sidebar chat
  const [morpheusInput, setMorpheusInput] = useState('')

  const projectType: ProjectType = project?.projectType ?? 'series'
  const labels = getScopeLabels(projectType)
  const projectName = project?.name ?? 'Project'

  useEffect(() => {
    if (!id) return
    loadProject()
    loadSources()
  }, [id])

  // Reload scope grid points when scope level/selection changes
  useEffect(() => {
    const sourceId = sources[0]?.id
    if (!sourceId) return
    if (scope.level === 'cp3') {
      getPointsByScope(sourceId, 'coarse', 3)
        .then((pts) => setCp3Point(pts[0] ?? null))
        .catch(() => setCp3Point(null))
    } else if (scope.level === 'scenes') {
      loadScopeGridPoints(sourceId, 1, undefined)          // G1 scenes
    } else if (scope.level === 'beats' && scope.scenePoint) {
      loadScopeGridPoints(sourceId, 2, scope.scenePoint.id) // G2 beats for selected scene
    }
  }, [scope, sources])


  // Load world data when entering world view
  useEffect(() => {
    if (sidebarView === 'world' && sources.length > 0) {
      loadWorldContext(sources[0].id)
      loadScenePoints(sources[0].id)
    }
  }, [sidebarView, sources])

  // Fetch full entity (with enriched fields) when one is selected
  useEffect(() => {
    if (!selectedEntityId) {
      setSelectedEntityDetail(null)
      return
    }
    getEntity(selectedEntityId).then(setSelectedEntityDetail).catch(() => {})
  }, [selectedEntityId])

  useEffect(() => {
    if (!job || !id || job.status === 'completed' || job.status === 'failed') return
    const interval = setInterval(async () => {
      try {
        const updated = await getJobStatus(job.id)
        setJob(updated)
        if (updated.status === 'awaiting_confirmation') {
          // Phase 1 done — load extracted entities and show profile modal
          try {
            const ents = await getJobEntities(updated.id)
            setExtractedEntities(ents)
            setShowEntityProfileModal(true)
          } catch { /* ignore */ }
        }
        if (updated.status === 'completed') {
          const sourceId = sources[0]?.id
          if (sourceId) {
            loadEntities(sourceId)
            loadChronograph(sourceId)
          }
        }
      } catch {
        /* ignore */
      }
    }, 2000)
    return () => clearInterval(interval)
  }, [job, id, sources])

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
    if (project) setProject({ ...project, mediaStyle: style }) // optimistic
    try {
      const updated = await updateProjectMediaStyle(id, style)
      setProject(updated)
    } catch {
      if (project) setProject(project) // revert
    }
  }

  function drillIntoScenes() {
    setScope({ level: 'scenes' })
  }

  function drillIntoBeats(point: ScopePoint) {
    setScope({ level: 'beats', scenePoint: point })
  }

  function drillIntoProse(point: ScopePoint) {
    setScope((prev) => ({ level: 'prose', scenePoint: prev.scenePoint, beatPoint: point }))
  }

  function backToCP3() {
    setScope({ level: 'cp3' })
  }

  function backToScenes() {
    setScope({ level: 'scenes' })
  }

  function backToBeats() {
    setScope((prev) => ({ level: 'beats', scenePoint: prev.scenePoint }))
  }

  async function loadSources() {
    try {
      const srcs = await getSources(id!)
      setSources(srcs)
      if (srcs.length > 0) {
        loadEntities(srcs[0].id)
        loadChronograph(srcs[0].id)
      }
    } catch {
      /* no sources */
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

  async function loadChronograph(sourceId: string) {
    try {
      const t = await getChronograph(sourceId)
      const loaded = t.length > 0 ? t : placeholderThreads
      setThreads(loaded)
    } catch {
      setThreads(placeholderThreads)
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
    } catch {
      /* error */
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
    } catch {
      /* error */
    } finally {
      setBootstrapping(false)
    }
  }

  // Group entities by type
  const entityGroups = entities.reduce<Record<string, Entity[]>>((acc, e) => {
    ;(acc[e.entityType] = acc[e.entityType] || []).push(e)
    return acc
  }, {})

  const selectedEntity = selectedEntityDetail ?? entities.find((e) => e.id === selectedEntityId)

  async function handleEntityConfirm() {
    if (!job) return
    // Confirm all entities with 'keep' action to trigger Phase 2
    const confirmed = extractedEntities.map((e) => ({
      id: e.id,
      name: e.name,
      entityType: e.entityType,
      action: 'keep' as const,
    }))
    await confirmEntities(job.id, confirmed)
    setShowEntityProfileModal(false)
    // Job will transition to running (Phase 2) — polling will pick it up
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
    { key: 'prompts', label: 'Prompts' },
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

  const entityTagColors: Record<string, string> = {
    character: 'border-green-500 text-green-500',
    prop: 'border-yellow-500 text-yellow-500',
    location: 'border-orange-500 text-orange-500',
    faction: 'border-purple-500 text-purple-500',
  }

  return (
    <div className="h-screen flex flex-col bg-[#0a0a0a] overflow-hidden">
      {/* ═══ Top Bar ═══ */}
      <header className="flex items-center justify-between px-4 py-3 border-b border-[#1a1a1a] shrink-0">
        <button
          onClick={() => navigate('/dashboard')}
          className="flex items-center gap-2 text-gray-400 hover:text-white transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          <span className="text-sm font-light text-gray-300">Lucid Lines</span>
        </button>
        <h1 className="text-base font-medium text-white">{projectName}</h1>
        <div className="flex items-center gap-3">
          {/* Project type switcher */}
          <div className="relative">
            <button
              onClick={() => setShowTypeMenu((v) => !v)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg text-xs text-gray-400 hover:text-white hover:border-gray-600 transition-colors"
            >
              <span>{labels.cp3}</span>
              <ChevronDown className="w-3 h-3" />
            </button>
            {showTypeMenu && (
              <div className="absolute right-0 top-full mt-1 w-44 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg shadow-xl z-50 overflow-hidden">
                {(['series', 'feature', 'book'] as ProjectType[]).map((type) => {
                  const l = getScopeLabels(type)
                  return (
                    <button
                      key={type}
                      onClick={() => handleChangeProjectType(type)}
                      className={`w-full px-3 py-2 text-xs text-left transition-colors ${
                        projectType === type
                          ? 'text-green-400 bg-green-600/10'
                          : 'text-gray-400 hover:text-white hover:bg-[#2a2a2a]'
                      }`}
                    >
                      {l.cp3}
                      <span className="text-gray-600"> / {l.cp2} / {l.cp1}</span>
                    </button>
                  )
                })}
              </div>
            )}
          </div>
          <div className="w-9 h-9 rounded-full bg-gray-700 border-2 border-green-500" />
        </div>
      </header>

      {/* ═══ Main 3-Panel Layout ═══ */}
      <div className="flex flex-1 overflow-hidden">
        {/* ─── Left Sidebar ─── */}
        <aside className="w-[190px] border-r border-[#1a1a1a] flex flex-col shrink-0">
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

          {/* Morpheus mini sidebar */}
          <div className="flex-1 flex flex-col p-3">
            <p className="text-xs text-gray-500 mb-2">Morpheus</p>
            <button
              onClick={() => setShowMorpheus(true)}
              className="bg-[#2a1a5e] border border-[#3a2a7e] rounded-lg p-3 text-xs text-purple-300 text-left mb-3 hover:border-purple-500 transition-colors"
            >
              Side Chat powered by Gemini. Ask me anything! (Read-only — won't affect the pipeline.)
            </button>

            <div className="flex-1" />

            {/* Mini chat input */}
            <div className="flex items-center gap-1 bg-[#111] border border-[#2a2a2a] rounded-lg px-2 py-1.5">
              <input
                type="text"
                value={morpheusInput}
                onChange={(e) => setMorpheusInput(e.target.value)}
                className="flex-1 bg-transparent text-xs text-white placeholder-gray-600 focus:outline-none"
                placeholder="Ask Gemini..."
              />
              <Paperclip className="w-3.5 h-3.5 text-gray-500 cursor-pointer hover:text-gray-300" />
              <button
                onClick={() => setShowMorpheus(true)}
                className="w-5 h-5 bg-green-600 rounded flex items-center justify-center hover:bg-green-500"
              >
                <Send className="w-3 h-3 text-white" />
              </button>
            </div>

            <p className="text-[10px] text-red-500 mt-2">{'[[= Beat Point'}</p>
          </div>
        </aside>

        {/* ─── Center Content ─── */}
        <main className="flex-1 flex flex-col overflow-hidden">
          {/* World sub-view (replaces center tabs when World is selected in sidebar) */}
          {sidebarView === 'world' ? (
            <WorldView
              entities={entities}
              entityGroups={entityGroups}
              worldSubTab={worldSubTab}
              setWorldSubTab={setWorldSubTab}
              worldSubTabs={worldSubTabs}
              selectedEntity={selectedEntity}
              selectedEntityId={selectedEntityId}
              setSelectedEntityId={setSelectedEntityId}
              entityTagColors={entityTagColors}
              worldContext={worldContext}
              scenePoints={scenePoints}
              projectName={projectName}
              project={project}
              onProjectTypeChange={handleChangeProjectType}
              onMediaStyleChange={handleChangeMediaStyle}
            />
          ) : (
            <>
              {/* Center tabs */}
              <div className="flex items-center justify-between px-6 py-3 border-b border-[#1a1a1a] shrink-0">
                <div className="flex items-center gap-6">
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
                <button className="flex items-center gap-2 px-5 py-2 bg-green-600 hover:bg-green-500 rounded-lg text-sm font-medium text-white transition-colors">
                  <Plus className="w-4 h-4" />
                  Add Segment
                </button>
              </div>

              {/* Scope breadcrumb */}
              <div className="px-6 py-2 border-b border-[#1a1a1a] shrink-0">
                <ScopeBreadcrumb
                  scope={scope}
                  projectName={projectName}
                  onBackToCP3={backToCP3}
                  onBackToScenes={backToScenes}
                  onBackToBeats={backToBeats}
                />
              </div>

              {/* System messenger */}
              {id && unseenChanges.length > 0 && (
                <SystemMessenger
                  projectId={id}
                  entries={unseenChanges}
                  onApply={(stages) => handleRerun(stages)}
                />
              )}

              {/* Tab content */}
              <div className="flex-1 overflow-y-auto p-6">
                {/* Upload form when no source yet */}
                {centerTab === 'scripts' && sources.length === 0 && (
                  <SourceUploadForm
                    sourceTitle={sourceTitle}
                    setSourceTitle={setSourceTitle}
                    sourceContent={sourceContent}
                    setSourceContent={setSourceContent}
                    uploading={uploading}
                    handleUploadSource={handleUploadSource}
                  />
                )}

                {/* Level cp3 — Project overview */}
                {centerTab === 'scripts' && sources.length > 0 && scope.level === 'cp3' && (
                  <ProjectOverviewCard
                    projectName={projectName}
                    source={sources[0]}
                    cp3Point={cp3Point}
                    onEnterProject={drillIntoScenes}
                  />
                )}

                {/* Level scenes — G1 scene grid */}
                {centerTab === 'scripts' && sources.length > 0 && scope.level === 'scenes' && (
                  <SceneGridLevel
                    points={scopePoints}
                    loading={loadingScopePoints}
                    source={sources[0]}
                    job={job}
                    setJob={setJob}
                    handleBootstrap={handleBootstrap}
                    handleRerun={handleRerun}
                    bootstrapping={bootstrapping}
                    onDrillDown={drillIntoBeats}
                  />
                )}

                {/* Level beats — G2 beat grid for selected scene */}
                {centerTab === 'scripts' && sources.length > 0 && scope.level === 'beats' && (
                  <ScopeGridView
                    points={scopePoints}
                    loading={loadingScopePoints}
                    cardLabel="Beat"
                    emptyLabel="No beats yet"
                    onDrillDown={drillIntoProse}
                    onViewScript={() => drillIntoProse({ id: '__full__', title: null, summary: null, ordinal: null, coarseLevel: null, grainLevel: 2, parentId: scope.scenePoint?.id ?? null, pointClass: 'grain', pointType: 'beat', breadcrumb: null })}
                  />
                )}

                {/* Level prose — full prose document view */}
                {centerTab === 'scripts' && sources.length > 0 && scope.level === 'prose' && (
                  <ProseDocumentView
                    sourceId={sources[0].id}
                    scene={scope.scenePoint ?? null}
                    source={sources[0]}
                    job={job}
                    setJob={setJob}
                    handleBootstrap={handleBootstrap}
                    handleRerun={handleRerun}
                    bootstrapping={bootstrapping}
                    onSourceUpdate={(updated) => setSources((prev) => prev.map((s) => s.id === updated.id ? { ...s, ...updated } : s))}
                  />
                )}
                {centerTab === 'chronograph' && (
                  <Chronograph
                    threads={threads}
                    scopePath={scopePath}
                    scopeLevel="beat"
                    activeThread={activeThread}
                    onActiveThreadChange={(name) => setActiveThread(name === activeThread ? null : name)}
                    playhead={playhead}
                    onPlayheadChange={setPlayhead}
                    onPointHover={setHoveredPosition}
                    pointSummary={chronoPointSummary}
                    sourceId={sources[0]?.id}
                    onDrillDown={(pos) => {
                      // Find the grain point at this position and fetch its detail
                      const sourceId = sources[0]?.id
                      if (!sourceId) return
                      getPointsByScope(sourceId, 'grain', 1).then((pts) => {
                        const match = pts.find((p) => p.ordinal === pos)
                        if (match) {
                          setChronoPointSummary({
                            title: match.title ?? `Scene ${pos}`,
                            summary: match.summary ?? '',
                          })
                        } else {
                          setChronoPointSummary(null)
                        }
                      }).catch(() => setChronoPointSummary(null))
                    }}
                  />
                )}
                {centerTab === 'prompts' && (
                  <div className="text-gray-500 text-sm py-12 text-center">
                    Prompts view coming soon...
                  </div>
                )}
              </div>
            </>
          )}
        </main>

        {/* ─── Right Sidebar ─── */}
        <aside className="w-[220px] border-l border-[#1a1a1a] p-4 space-y-6 shrink-0 overflow-y-auto">
          {centerTab === 'chronograph' && sidebarView !== 'world' ? (
            <>
              {/* Narratives — click to set active thread (highlights in chronograph) */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 mb-3">Narratives</h4>
                <div className="space-y-2">
                  {(threads.length > 0 ? threads : placeholderThreads).map((t) => {
                    const isActive = activeThread === t.name
                    return (
                      <button
                        key={t.name}
                        onClick={() => setActiveThread(isActive ? null : t.name)}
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
                  })}
                </div>
              </div>

              {/* Narrative Detail Card — shown when a thread is active */}
              {activeThread && (() => {
                const thread = (threads.length > 0 ? threads : placeholderThreads).find(
                  (t) => t.name === activeThread,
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
                              style={{
                                backgroundColor:
                                  dp.position === playhead ? `${thread.color}15` : 'transparent',
                              }}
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

              {/* Characters — context-aware for hovered/selected position */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 mb-1">Characters</h4>
                {hoveredPosition != null && (
                  <p className="text-[10px] text-gray-600 mb-2">
                    at {hoveredPosition === playhead ? 'selected' : 'hovered'} point {hoveredPosition ?? playhead}
                  </p>
                )}
                <div className="space-y-2">
                  {(entityGroups['character'] || []).slice(0, 6).map((e) => (
                    <div
                      key={e.id}
                      className="px-3 py-2 rounded-lg border border-green-700/50 text-xs font-medium text-green-400 text-center"
                    >
                      {e.name}
                    </div>
                  ))}
                  {(!entityGroups['character'] || entityGroups['character'].length === 0) &&
                    Array.from({ length: 4 }).map((_, i) => (
                      <div
                        key={i}
                        className="px-3 py-2 rounded-lg border border-gray-700 text-xs font-medium text-gray-600 text-center"
                      >
                        Entity Tag
                      </div>
                    ))}
                </div>
              </div>
            </>
          ) : (
            <>
              {/* Entities */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 mb-3">Entities</h4>
                <div className="space-y-2">
                  {(['character', 'prop', 'location', 'faction'] as const).map((type) => (
                    <div
                      key={type}
                      className={`px-3 py-2 rounded-full border text-xs font-medium text-center capitalize ${entityTagColors[type]}`}
                    >
                      {type} tag
                    </div>
                  ))}
                </div>
              </div>

              {/* Morpheus Agent Chat */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 mb-3">
                  Morpheus Agent Chat
                </h4>
                <button
                  onClick={() => setShowMorpheus(true)}
                  className="w-full py-3 rounded-lg border border-[#2a2a2a] text-sm text-gray-500 hover:text-white hover:border-gray-500 transition-colors"
                >
                  Open Chat...
                </button>
              </div>
            </>
          )}
        </aside>
      </div>

      {/* ═══ Entity Profile Modal ═══ */}
      {showEntityProfileModal && extractedEntities.length > 0 && (
        <EntityProfileModal
          entities={extractedEntities}
          onConfirm={handleEntityConfirm}
        />
      )}

      {/* ═══ Morpheus Modal ═══ */}
      <MorpheusModal
        open={showMorpheus}
        onClose={() => setShowMorpheus(false)}
        projectName={projectName}
        scopePath={scopePath}
      />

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
  labels: { cp3: string; cp2: string; cp1: string },
  projectName: string,
): string {
  if (scope.level === 'cp3') return projectName
  if (scope.level === 'scenes') return `${projectName} > Scenes`
  const sceneLabel = scope.scenePoint?.title ?? 'Scene'
  if (scope.level === 'beats') return `${projectName} > ${sceneLabel} > Beats`
  const beatLabel = scope.beatPoint?.title ?? 'Beat'
  return `${projectName} > ${sceneLabel} > ${beatLabel} > Script`
}

/* ════════════════════════════════════
   Scope Breadcrumb
   ════════════════════════════════════ */
function ScopeBreadcrumb({
  scope,
  projectName,
  onBackToCP3,
  onBackToScenes,
  onBackToBeats,
}: {
  scope: ScopeState
  projectName: string
  onBackToCP3: () => void
  onBackToScenes: () => void
  onBackToBeats: () => void
}) {
  const sceneLabel = scope.scenePoint
    ? (scope.scenePoint.title ?? `Scene ${scope.scenePoint.ordinal ?? ''}`)
    : null
  const beatLabel = scope.beatPoint
    ? (scope.beatPoint.title ?? `Beat ${scope.beatPoint.ordinal ?? ''}`)
    : null
  const atRoot = scope.level === 'cp3'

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

      {/* Scenes level */}
      {(scope.level === 'scenes' || scope.level === 'beats' || scope.level === 'prose') && (
        <>
          <span className="text-green-600">{'>'}</span>
          {scope.level === 'scenes' ? (
            <span className="text-green-400">Scenes</span>
          ) : (
            <button onClick={onBackToScenes} className="text-green-400 hover:text-green-300 transition-colors">
              Scenes
            </button>
          )}
        </>
      )}

      {/* Scene title (beats / prose) */}
      {(scope.level === 'beats' || scope.level === 'prose') && sceneLabel && (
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
  onEnterProject,
}: {
  projectName: string
  source: Source
  cp3Point: ScopePoint | null
  onEnterProject: () => void
}) {
  return (
    <div className="max-w-2xl mx-auto w-full">
      <div className="bg-[#0f0f0f] border border-[#2a2a2a] rounded-xl p-8 space-y-6">
        {/* Header */}
        <div>
          <p className="text-xs text-gray-600 font-mono mb-1 uppercase tracking-widest">Project</p>
          <h2 className="text-2xl font-semibold text-white">{projectName}</h2>
          <p className="text-sm text-gray-500 mt-1">{source.name}</p>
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
          View Scenes
          <ChevronRight className="w-4 h-4" />
        </button>
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   Scope Grid View — Level 2 beat cards
   ════════════════════════════════════ */
function ScopeGridView({
  points,
  loading,
  cardLabel,
  emptyLabel,
  onDrillDown,
  onViewScript,
}: {
  points: ScopePoint[]
  loading: boolean
  cardLabel: string
  emptyLabel: string
  onDrillDown: (point: ScopePoint) => void
  onViewScript: () => void
}) {
  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="w-5 h-5 text-green-400 animate-spin" />
      </div>
    )
  }

  if (points.length === 0) {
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
        {points.map((pt, i) => (
          <button
            key={pt.id}
            onClick={() => onDrillDown(pt)}
            className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4 text-left hover:border-green-600/50 hover:bg-[#141414] transition-colors group"
          >
            <p className="text-xs text-gray-600 mb-1 font-mono">
              {cardLabel} {pt.ordinal ?? i + 1}
            </p>
            <h4 className="font-medium text-white mb-2 group-hover:text-green-400 transition-colors text-sm leading-snug">
              {pt.title ?? `Untitled ${cardLabel}`}
            </h4>
            {pt.summary && (
              <p className="text-xs text-gray-500 leading-relaxed line-clamp-3">{pt.summary}</p>
            )}
          </button>
        ))}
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
  handleRerun,
  bootstrapping,
  onDrillDown,
}: {
  points: ScopePoint[]
  loading: boolean
  source: Source
  job: Job | null
  setJob: (j: Job | null) => void
  handleBootstrap: () => void
  handleRerun: (stages: RerunStage[], force?: boolean) => void
  bootstrapping: boolean
  onDrillDown: (point: ScopePoint) => void
}) {
  const [showRerunMenu, setShowRerunMenu] = useState(false)
  const [rerunChecked, setRerunChecked] = useState<Record<RerunStage, boolean>>({
    extract: false, enrich: false, points: false, world: false,
    threads: false, glyphs: false, images: false, all: false,
  })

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
          <div className="relative">
            <button
              onClick={() => setShowRerunMenu((v) => !v)}
              disabled={bootstrapping}
              className="px-2 py-1.5 bg-[#1a1a1a] border border-[#2a2a2a] hover:border-gray-600 disabled:opacity-50 rounded text-gray-400 hover:text-white transition-colors"
              title="Update Project"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
            {showRerunMenu && (
              <div className="absolute right-0 top-full mt-1 w-52 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg shadow-xl z-50 p-3 space-y-1">
                <p className="text-xs text-gray-500 font-medium mb-2">Update Project</p>
                {([
                  ['extract', 'Entity Extraction'],
                  ['enrich', 'Enrichment'],
                  ['points', 'Points'],
                  ['world', 'World Context'],
                  ['threads', 'Threading'],
                  ['glyphs', 'Glyphs'],
                  ['images', 'Image Generation'],
                ] as [RerunStage, string][]).map(([key, label]) => (
                  <label key={key} className="flex items-center gap-2 text-xs text-gray-300 hover:text-white cursor-pointer py-0.5">
                    <input
                      type="checkbox"
                      checked={rerunChecked[key]}
                      onChange={() => setRerunChecked((prev) => ({ ...prev, [key]: !prev[key] }))}
                      className="rounded border-gray-600 bg-transparent accent-green-500"
                    />
                    {label}
                  </label>
                ))}
                <div className="pt-2 border-t border-[#2a2a2a] mt-2">
                  <button
                    onClick={() => {
                      const selected = (Object.entries(rerunChecked) as [RerunStage, boolean][])
                        .filter(([, v]) => v)
                        .map(([k]) => k)
                      if (selected.length === 0) return
                      setShowRerunMenu(false)
                      handleRerun(selected)
                    }}
                    disabled={!Object.values(rerunChecked).some(Boolean)}
                    className="w-full px-3 py-1.5 bg-green-600 hover:bg-green-500 disabled:opacity-30 rounded text-xs font-medium text-white transition-colors"
                  >
                    Apply Updates
                  </button>
                </div>
              </div>
            )}
          </div>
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
          <p className="text-gray-500 mb-1">No scenes yet</p>
          <p className="text-gray-700 text-sm">Run the pipeline to extract scenes</p>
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
                Scene {pt.ordinal ?? i + 1}
              </p>
              <h4 className="font-medium text-white mb-2 group-hover:text-green-400 transition-colors text-sm leading-snug">
                {pt.title ?? `Scene ${pt.ordinal ?? i + 1}`}
              </h4>
              {pt.summary && (
                <p className="text-xs text-gray-500 leading-relaxed line-clamp-3">{pt.summary}</p>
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
   Prose Document View — Level 3 (full scene script)
   ════════════════════════════════════ */
function ProseDocumentView({
  sourceId,
  scene,
  source,
  job,
  setJob,
  handleBootstrap,
  handleRerun,
  bootstrapping,
  onSourceUpdate,
}: {
  sourceId: string
  scene: ScopePoint | null
  source: Source
  job: Job | null
  setJob: (j: Job | null) => void
  handleBootstrap: () => void
  handleRerun: (stages: RerunStage[], force?: boolean) => void
  bootstrapping: boolean
  onSourceUpdate?: (src: Source) => void
}) {
  const [beats, setBeats] = useState<ScopePoint[]>([])
  const [loading, setLoading] = useState(false)
  const [showEditor, setShowEditor] = useState(false)

  useEffect(() => {
    if (!scene || scene.id === '__full__') { setBeats([]); return }
    setLoading(true)
    getPointsByScope(sourceId, 'grain', 2, scene.id)
      .then((pts) => setBeats(pts.sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))))
      .catch(() => setBeats([]))
      .finally(() => setLoading(false))
  }, [sourceId, scene?.id])

  if (showEditor) {
    return (
      <div className="flex flex-col h-full gap-3">
        <button
          onClick={() => setShowEditor(false)}
          className="self-start text-xs text-green-400 hover:text-green-300 transition-colors"
        >
          ← Back to Script
        </button>
        <WriterEditor source={source} onSourceUpdate={onSourceUpdate} />
      </div>
    )
  }

  return (
    <div className="max-w-3xl mx-auto w-full">
      {/* Header bar */}
      <div className="flex items-center justify-between mb-6 pb-4 border-b border-[#1a1a1a]">
        <div className="flex items-center gap-3">
          <span className="text-xs text-gray-600 font-mono">{source.name}</span>
        </div>
        <div className="flex items-center gap-2">
          {job && (job.status === 'pending' || job.status === 'running') && (
            <div className="flex items-center gap-1.5 text-xs text-gray-500">
              <Loader2 className="w-3 h-3 text-green-400 animate-spin" />
              <span>{job.stage ?? job.status}</span>
            </div>
          )}
          {job && job.status === 'completed' && (
            <button onClick={() => setJob(null)} className="text-xs text-green-600 hover:text-green-400 transition-colors">
              Pipeline done ✓
            </button>
          )}
          {!job && (
            <button
              onClick={handleBootstrap}
              disabled={bootstrapping}
              className="flex items-center gap-1 px-2.5 py-1 bg-[#1a1a1a] border border-[#2a2a2a] hover:border-gray-600 rounded text-xs text-gray-500 hover:text-white transition-colors disabled:opacity-50"
            >
              <Play className="w-3 h-3" />
              Pipeline
            </button>
          )}
          <button
            onClick={() => setShowEditor(true)}
            className="flex items-center gap-1 px-2.5 py-1 bg-[#1a1a1a] border border-[#2a2a2a] hover:border-gray-600 rounded text-xs text-gray-500 hover:text-white transition-colors"
          >
            <Edit3 className="w-3 h-3" />
            Edit Source
          </button>
        </div>
      </div>

      {/* Scene divider */}
      {scene && scene.id !== '__full__' && (
        <div className="my-6 flex items-center gap-4">
          <div className="flex-1 h-px bg-[#2a2a2a]" />
          <span className="text-xs text-gray-500 font-mono tracking-widest shrink-0">
            {'//r ─── Scene '}{scene.ordinal ?? ''}{scene.title ? ` — ${scene.title}` : ' ───────'}
          </span>
          <div className="flex-1 h-px bg-[#2a2a2a]" />
        </div>
      )}

      {loading && (
        <div className="flex items-center justify-center py-16">
          <Loader2 className="w-5 h-5 text-green-400 animate-spin" />
        </div>
      )}

      {!loading && beats.length === 0 && (
        <div className="text-center py-16">
          <p className="text-gray-600 text-sm">No beats for this scene yet.</p>
          <p className="text-gray-700 text-xs mt-1">Run the pipeline to extract story structure.</p>
        </div>
      )}

      {/* Beats stacked as prose */}
      {!loading && beats.map((beat) => (
        <div key={beat.id} className="mb-8">
          {beat.title && (
            <p className="text-[11px] text-red-400/60 font-mono mb-2 leading-none">
              {'[[= '}{beat.title}{' ]]'}
            </p>
          )}
          {beat.summary && (
            <div className="text-[13px] text-gray-300 leading-7 font-mono">
              {beat.summary.split('\n').map((line, li) => renderScriptLine(line, li))}
            </div>
          )}
          {!beat.summary && (
            <p className="text-[13px] text-gray-600 italic font-mono">— no prose yet —</p>
          )}
        </div>
      ))}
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
  const [text, setText] = useState(source.rawText ?? '')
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
      setText(result.source.rawText ?? '')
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

function WorldView({
  entities,
  entityGroups,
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
  onProjectTypeChange,
  onMediaStyleChange,
}: {
  entities: Entity[]
  entityGroups: Record<string, Entity[]>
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
  onProjectTypeChange: (type: ProjectType) => void
  onMediaStyleChange: (style: string) => void
}) {
  const isEntityTab = ENTITY_TABS.includes(worldSubTab)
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
        {/* World-level analysis tabs */}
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
          {currentEntities.length === 0 &&
            Array.from({ length: 6 }).map((_, i) => (
              <span key={i} className="px-3 py-1 rounded-full border border-gray-700 text-xs text-gray-600">
                Entity Tag
              </span>
            ))}
        </div>
      )}

      {/* ── Content area ── */}
      <div className="flex-1 overflow-y-auto p-6">
        {/* World entity view */}
        {worldSubTab === 'world' && (
          <WorldEntityView
            worldContext={worldContext}
            projectName={projectName}
            project={project}
            onProjectTypeChange={onProjectTypeChange}
            onMediaStyleChange={onMediaStyleChange}
          />
        )}

        {/* World-level analysis tabs */}
        {worldSubTab === 'technology' && <TechnologyView worldContext={worldContext} />}
        {worldSubTab === 'events' && <EventsView scenePoints={scenePoints} />}
        {worldSubTab === 'flora' && <FloraView worldContext={worldContext} />}
        {worldSubTab === 'clocks' && <ClocksView worldContext={worldContext} />}

        {/* Entity tabs */}
        {isEntityTab && (
          selectedEntity ? (
            <EntityDetail entity={selectedEntity} />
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
])

function EntityDetail({ entity }: { entity: Entity }) {
  const fields = entity.fieldsRecord || entity.fields || {}
  const isCharacter = entity.entityType === 'character'
  const profileImg = entity.images?.find((img) => img.imageType === 'profile')

  // For characters: always show canonical sections, fill from fields
  const charSections = isCharacter
    ? CHAR_SECTIONS.map((s) => ({
        label: s.label,
        value: fields[s.key] || (s.altKey ? fields[s.altKey] : undefined) || '',
      }))
    : []

  // Extra non-canonical fields (any entity type)
  const extraSections = Object.entries(fields)
    .filter(([k]) => !KNOWN_KEYS.has(k))
    .map(([k, v]) => ({ label: k, value: v }))

  // For non-characters: show whatever fields came back
  const nonCharSections = !isCharacter
    ? Object.entries(fields).map(([k, v]) => ({ label: k, value: v }))
    : []

  const sections = isCharacter ? [...charSections, ...extraSections] : nonCharSections

  return (
    <div className="max-w-3xl">
      <div className="flex items-start gap-6 mb-8">
        {/* Avatar */}
        {profileImg ? (
          <img
            src={profileImg.imageUrl}
            alt={entity.name}
            className="w-24 h-28 rounded-lg object-cover shrink-0 border border-[#2a2a2a]"
          />
        ) : (
          <div className="w-24 h-28 rounded-lg bg-[#1a1a1a] border border-[#2a2a2a] shrink-0 flex items-center justify-center">
            <span className="text-3xl text-gray-600">{entity.name[0]?.toUpperCase()}</span>
          </div>
        )}
        <div className="flex-1">
          <div className="flex items-center justify-between mb-2">
            <h2 className="text-2xl font-bold text-white">{entity.name}</h2>
            <span className="px-3 py-1 bg-green-600 rounded-md text-xs font-medium text-white">Saved</span>
          </div>
          <p className="text-xs text-gray-500 capitalize">{entity.entityType} · {entity.mentionCount} mention{entity.mentionCount !== 1 ? 's' : ''}</p>
        </div>
      </div>

      {/* Sections */}
      <div className="space-y-6">
        {sections.map((sec) => (
          <EntitySection key={sec.label} label={sec.label} value={sec.value} />
        ))}
        {sections.length === 0 && (
          <EntitySection label="Summary" value="" />
        )}
      </div>
    </div>
  )
}

function EntitySection({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-sm font-semibold text-white capitalize">{label}</h3>
        <div className="flex items-center gap-2">
          <button className="px-2 py-1 text-[10px] border border-[#333] rounded text-gray-500 hover:text-white transition-colors">
            Upload
          </button>
          <button className="px-2 py-1 text-[10px] border border-[#333] rounded text-gray-500 hover:text-white transition-colors">
            Generate
          </button>
        </div>
      </div>
      <div className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4">
        {value ? (
          <p className="text-sm text-gray-400 leading-relaxed">{value}</p>
        ) : (
          <p className="text-sm text-gray-600 italic">Run the pipeline to generate this field</p>
        )}
      </div>
    </div>
  )
}

/* ════════════════════════════════════
   World Entity View (world tab)
   ════════════════════════════════════ */
function WorldEntityView({
  worldContext,
  projectName,
  project,
  onProjectTypeChange,
  onMediaStyleChange,
}: {
  worldContext: WorldContext | null
  projectName: string
  project: Project | null
  onProjectTypeChange: (type: ProjectType) => void
  onMediaStyleChange: (style: string) => void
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
    <div className="flex gap-6 max-w-5xl">
      {/* ── Left: world context ── */}
      <div className="flex-1 min-w-0">
        <div className="flex items-start gap-6 mb-8">
          <div className="w-24 h-28 rounded-lg bg-[#1a1a1a] border border-[#2a2a2a] shrink-0 flex items-center justify-center overflow-hidden">
            {project?.coverImageUrl ? (
              <img src={project.coverImageUrl} alt={projectName} className="w-full h-full object-cover" />
            ) : (
              <span className="text-3xl text-gray-600">W</span>
            )}
          </div>
          <div className="flex-1">
            <div className="flex items-center justify-between mb-2">
              <h2 className="text-2xl font-bold text-white">{projectName}</h2>
              <span className={`px-3 py-1 rounded-md text-xs font-medium ${hasData ? 'bg-green-600 text-white' : 'bg-orange-700/80 text-orange-200'}`}>
                {hasData ? 'Saved' : 'Unfinished'}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button className="px-2 py-1 text-[10px] border border-[#333] rounded text-gray-500 hover:text-white transition-colors">Upload</button>
              <button className="px-2 py-1 text-[10px] border border-[#333] rounded text-gray-500 hover:text-white transition-colors">Generate</button>
            </div>
          </div>
        </div>

        <div className="space-y-6">
          {sections.map((section) => {
            const content = section.fields
              .filter((f) => f.val)
              .map((f) => `${f.key}: ${f.val}`)
              .join('\n')
            return <EntitySection key={section.label} label={section.label} value={content} />
          })}
        </div>
      </div>

      {/* ── Right: World Settings panel ── */}
      <WorldSettingsPanel
        project={project}
        onProjectTypeChange={onProjectTypeChange}
        onMediaStyleChange={onMediaStyleChange}
      />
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
}: {
  project: Project | null
  onProjectTypeChange: (type: ProjectType) => void
  onMediaStyleChange: (style: string) => void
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
    <div className="w-64 shrink-0 space-y-5">
      {/* Project Type */}
      <div className="bg-[#0f0f0f] border border-[#1a1a1a] rounded-lg p-4">
        <p className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider mb-3">Project Type</p>
        <div className="flex flex-wrap gap-1.5">
          {PROJECT_TYPE_OPTIONS.map((opt) => {
            const active = currentType === opt.value
            return (
              <button
                key={opt.value}
                onClick={() => onProjectTypeChange(opt.value)}
                className={`px-2.5 py-1 rounded-full border text-[11px] font-medium transition-all ${
                  active
                    ? 'border-green-500 text-green-400 bg-green-600/10 shadow-[0_0_8px_rgba(34,197,94,0.3)]'
                    : 'border-[#2a2a2a] text-gray-500 hover:border-gray-500 hover:text-gray-300'
                }`}
              >
                {opt.label}
              </button>
            )
          })}
        </div>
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
