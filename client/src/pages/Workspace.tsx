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
  Image,
  Camera,
} from 'lucide-react'
import {
  getSources,
  createSource,
  bootstrapSource,
  getJobStatus,
  getEntities,
  getEntity,
  getChronograph,
  getWorldContext,
  getPointsByScope,
  getProject,
  updateProjectType,
  getScopeLabels,
  updateSource,
  getSourceVersions,
  revertSource,
  analyzeImage as analyzeImageApi,
  type Source,
  type Entity,
  type ChronoThread,
  type Job,
  type SourceVersion,
  type WorldContext,
  type ScopePoint,
  type Project,
  type ProjectType,
  type ImageAnalysisResult,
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

type SidebarView = 'world' | 'writer' | 'boards'
type CenterTab = 'scripts' | 'chronograph' | 'prompts'
type WorldSubTab = 'world' | 'characters' | 'locations' | 'factions' | 'props' | 'technology' | 'events' | 'flora' | 'clocks'
type ScopeLevel = 'cp3' | 'cp2' | 'cp1'

interface ScopeState {
  level: ScopeLevel
  cp2Point?: ScopePoint  // selected Season/Act/Chapter
  cp1Point?: ScopePoint  // selected Episode/Sequence/Panel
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

  // Image analysis state
  const [imageAnalysisResult, setImageAnalysisResult] = useState<ImageAnalysisResult | null>(null)
  const [analyzingImage, setAnalyzingImage] = useState(false)
  const imageInputRef = useRef<HTMLInputElement>(null)

  // World view data
  const [worldContext, setWorldContext] = useState<WorldContext | null>(null)
  const [scenePoints, setScenePoints] = useState<ScopePoint[]>([])

  // Chronograph state (lifted from component so sidebar can share it)
  const [selectedNarratives, setSelectedNarratives] = useState<Set<string>>(new Set())
  const [playhead, setPlayhead] = useState(1)
  const [hoveredPosition, setHoveredPosition] = useState<number | null>(null)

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
      loadScopeGridPoints(sourceId, 2, undefined)
    } else if (scope.level === 'cp2' && scope.cp2Point) {
      loadScopeGridPoints(sourceId, 1, scope.cp2Point.id)
    }
  }, [scope, sources])

  // Seed selectedNarratives with placeholder threads until real data loads
  useEffect(() => {
    if (selectedNarratives.size === 0 && threads.length > 0) {
      setSelectedNarratives(new Set(threads.map((t) => t.name)))
    }
  }, [threads])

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

  async function loadScopeGridPoints(sourceId: string, coarseLevel: number, parentId?: string) {
    setLoadingScopePoints(true)
    try {
      const pts = await getPointsByScope(sourceId, 'coarse', coarseLevel, parentId)
      setScopePoints(pts)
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

  function drillIntoCP2(point: ScopePoint) {
    setScope({ level: 'cp2', cp2Point: point })
  }

  function drillIntoCP1(point: ScopePoint) {
    setScope((prev) => ({ level: 'cp1', cp2Point: prev.cp2Point, cp1Point: point }))
  }

  function navigateToCP3() {
    setScope({ level: 'cp3' })
  }

  function navigateToCP2() {
    setScope((prev) => ({ level: 'cp2', cp2Point: prev.cp2Point }))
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
      setSelectedNarratives(new Set(loaded.map((th) => th.name)))
    } catch {
      setThreads(placeholderThreads)
      setSelectedNarratives(new Set(placeholderThreads.map((th) => th.name)))
    }
  }

  function toggleNarrative(name: string) {
    setSelectedNarratives((prev) => {
      const next = new Set(prev)
      if (next.has(name)) {
        if (next.size === 1) return prev // keep at least one selected
        next.delete(name)
      } else {
        next.add(name)
      }
      return next
    })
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

  // Group entities by type
  const entityGroups = entities.reduce<Record<string, Entity[]>>((acc, e) => {
    ;(acc[e.entityType] = acc[e.entityType] || []).push(e)
    return acc
  }, {})

  const selectedEntity = selectedEntityDetail ?? entities.find((e) => e.id === selectedEntityId)

  async function handleImageAnalysis(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file || sources.length === 0) return
    setAnalyzingImage(true)
    try {
      const result = await analyzeImageApi(sources[0].id, file)
      setImageAnalysisResult(result)
      // Refresh entities since the analysis persists new ones
      const ents = await getEntities(sources[0].id)
      setEntities(ents)
    } catch (err) {
      console.error('Image analysis failed:', err)
    } finally {
      setAnalyzingImage(false)
      if (imageInputRef.current) imageInputRef.current.value = ''
    }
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

          {/* Image Analysis */}
          <div className="px-3 pb-2 border-b border-[#1a1a1a]">
            <input
              ref={imageInputRef}
              type="file"
              accept=".png,.jpg,.jpeg,.webp"
              onChange={handleImageAnalysis}
              className="hidden"
            />
            <button
              onClick={() => imageInputRef.current?.click()}
              disabled={analyzingImage || sources.length === 0}
              className="w-full flex items-center gap-2 py-2 px-3 rounded-lg text-xs font-medium text-amber-400 hover:bg-amber-500/10 border border-amber-500/30 hover:border-amber-500/50 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
            >
              {analyzingImage ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Camera className="w-3.5 h-3.5" />
              )}
              {analyzingImage ? 'Analyzing…' : 'Analyze Image'}
            </button>
            {imageAnalysisResult && (
              <div className="mt-2 p-2 bg-[#0a0a0a] border border-green-500/20 rounded text-[10px] text-gray-400 space-y-1">
                <p className="text-green-400 font-medium">
                  {imageAnalysisResult.entities.length} entities found
                </p>
                <p className="truncate">{imageAnalysisResult.analysis.location.setting}</p>
                {imageAnalysisResult.analysis.action && (
                  <p className="truncate">{imageAnalysisResult.analysis.action}</p>
                )}
              </div>
            )}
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
                  labels={labels}
                  onNavigateCP3={navigateToCP3}
                  onNavigateCP2={navigateToCP2}
                />
              </div>

              {/* Tab content */}
              <div className="flex-1 overflow-y-auto p-6">
                {centerTab === 'scripts' && scope.level === 'cp3' && (
                  <ScopeGridView
                    points={scopePoints}
                    loading={loadingScopePoints}
                    cardLabel={labels.cp2}
                    emptyLabel={`No ${labels.cp2.toLowerCase()}s yet`}
                    onDrillDown={drillIntoCP2}
                    onSkipToScript={() => drillIntoCP1({ id: '__manual__', title: null, summary: null, ordinal: 1, coarseLevel: 1, grainLevel: null, parentId: null, pointClass: 'coarse', pointType: null, breadcrumb: null })}
                  />
                )}
                {centerTab === 'scripts' && scope.level === 'cp2' && (
                  <ScopeGridView
                    points={scopePoints}
                    loading={loadingScopePoints}
                    cardLabel={labels.cp1}
                    emptyLabel={`No ${labels.cp1.toLowerCase()}s yet`}
                    onDrillDown={drillIntoCP1}
                    onSkipToScript={() => drillIntoCP1({ id: '__manual__', title: null, summary: null, ordinal: 1, coarseLevel: 1, grainLevel: null, parentId: null, pointClass: 'coarse', pointType: null, breadcrumb: null })}
                  />
                )}
                {centerTab === 'scripts' && scope.level === 'cp1' && (
                  <ScriptView
                    sources={sources}
                    sourceTitle={sourceTitle}
                    setSourceTitle={setSourceTitle}
                    sourceContent={sourceContent}
                    setSourceContent={setSourceContent}
                    uploading={uploading}
                    handleUploadSource={handleUploadSource}
                    handleBootstrap={handleBootstrap}
                    bootstrapping={bootstrapping}
                    job={job}
                    setJob={setJob}
                    hasSources={sources.length > 0}
                    onSourceUpdate={(updated) => setSources((prev) => prev.map((s) => s.id === updated.id ? { ...s, ...updated } : s))}
                  />
                )}
                {centerTab === 'chronograph' && (
                  <Chronograph
                    threads={threads}
                    scopePath={scopePath}
                    scopeLevel="beat"
                    selectedNarratives={selectedNarratives}
                    playhead={playhead}
                    onPlayheadChange={setPlayhead}
                    onPointHover={setHoveredPosition}
                    onDrillDown={(pos) => console.log('drill down to position', pos)}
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
              {/* Narratives — clickable toggles */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 mb-3">Narratives</h4>
                <div className="space-y-2">
                  {(threads.length > 0 ? threads : placeholderThreads).map((t) => {
                    const active = selectedNarratives.has(t.name)
                    return (
                      <button
                        key={t.name}
                        onClick={() => toggleNarrative(t.name)}
                        className="w-full px-3 py-2 rounded-lg border text-xs font-semibold text-center transition-all"
                        style={{
                          borderColor: t.color,
                          color: active ? '#0a0a0a' : t.color,
                          backgroundColor: active ? t.color : 'transparent',
                          opacity: active ? 1 : 0.45,
                          boxShadow: active ? `0 0 10px ${t.color}88` : 'none',
                        }}
                      >
                        {t.name}
                      </button>
                    )
                  })}
                </div>
              </div>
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
  const cp2Label = scope.cp2Point?.title ?? labels.cp2
  if (scope.level === 'cp2') return `${projectName} > ${cp2Label}`
  const cp1Label = scope.cp1Point?.title ?? labels.cp1
  return `${projectName} > ${cp2Label} > ${cp1Label} > Script`
}

/* ════════════════════════════════════
   Scope Breadcrumb
   ════════════════════════════════════ */
function ScopeBreadcrumb({
  scope,
  labels,
  onNavigateCP3,
  onNavigateCP2,
}: {
  scope: ScopeState
  labels: { cp3: string; cp2: string; cp1: string }
  onNavigateCP3: () => void
  onNavigateCP2: () => void
}) {
  return (
    <div className="flex items-center gap-1 text-sm font-bold flex-wrap">
      {scope.level === 'cp3' ? (
        <span className="text-white">{labels.cp3}</span>
      ) : (
        <button
          onClick={onNavigateCP3}
          className="text-green-400 hover:text-green-300 transition-colors"
        >
          {labels.cp3}
        </button>
      )}

      {(scope.level === 'cp2' || scope.level === 'cp1') && scope.cp2Point && (
        <>
          <ChevronRight className="w-3.5 h-3.5 text-gray-600 shrink-0" />
          {scope.level === 'cp2' ? (
            <span className="text-white">
              {scope.cp2Point.title ?? `${labels.cp2} ${scope.cp2Point.ordinal ?? ''}`}
            </span>
          ) : (
            <button
              onClick={onNavigateCP2}
              className="text-green-400 hover:text-green-300 transition-colors"
            >
              {scope.cp2Point.title ?? `${labels.cp2} ${scope.cp2Point.ordinal ?? ''}`}
            </button>
          )}
        </>
      )}

      {scope.level === 'cp1' && scope.cp1Point && (
        <>
          <ChevronRight className="w-3.5 h-3.5 text-gray-600 shrink-0" />
          <span className="text-white">
            {scope.cp1Point.title ?? `${labels.cp1} ${scope.cp1Point.ordinal ?? ''}`}
          </span>
          <ChevronRight className="w-3.5 h-3.5 text-gray-600 shrink-0" />
          <span className="text-white">Script</span>
        </>
      )}
    </div>
  )
}

/* ════════════════════════════════════
   Scope Grid View (CP3 → CP2 cards, CP2 → CP1 cards)
   ════════════════════════════════════ */
function ScopeGridView({
  points,
  loading,
  cardLabel,
  emptyLabel,
  onDrillDown,
  onSkipToScript,
}: {
  points: ScopePoint[]
  loading: boolean
  cardLabel: string
  emptyLabel: string
  onDrillDown: (point: ScopePoint) => void
  onSkipToScript: () => void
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
          onClick={onSkipToScript}
          className="mt-4 px-4 py-2 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg text-xs text-gray-400 hover:text-white hover:border-gray-500 transition-colors"
        >
          Skip to Script View
        </button>
      </div>
    )
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
      {points.map((pt, i) => (
        <button
          key={pt.id}
          onClick={() => onDrillDown(pt)}
          className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4 text-left hover:border-green-600/50 hover:bg-[#141414] transition-colors group"
        >
          <p className="text-xs text-gray-600 mb-1">
            {cardLabel} {pt.ordinal ?? i + 1}
          </p>
          <h4 className="font-medium text-white mb-2 group-hover:text-green-400 transition-colors">
            {pt.title ?? `Untitled ${cardLabel}`}
          </h4>
          {pt.summary && (
            <p className="text-xs text-gray-500 leading-relaxed line-clamp-3">{pt.summary}</p>
          )}
        </button>
      ))}
    </div>
  )
}

/* ════════════════════════════════════
   Script View (center panel)
   ════════════════════════════════════ */
function ScriptView({
  sources,
  sourceTitle,
  setSourceTitle,
  sourceContent,
  setSourceContent,
  uploading,
  handleUploadSource,
  handleBootstrap,
  bootstrapping,
  job,
  setJob,
  hasSources,
  onSourceUpdate,
}: {
  sources: Source[]
  sourceTitle: string
  setSourceTitle: (v: string) => void
  sourceContent: string
  setSourceContent: (v: string) => void
  uploading: boolean
  handleUploadSource: () => void
  handleBootstrap: () => void
  bootstrapping: boolean
  job: Job | null
  setJob: (j: Job | null) => void
  hasSources: boolean
  onSourceUpdate?: (src: Source) => void
}) {
  if (sources.length > 0) {
    return (
      <div className="flex gap-4 h-full">
        {/* Episode Summary */}
        <div className="w-[220px] shrink-0 flex flex-col gap-3">
          <div className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4">
            <p className="text-xs text-gray-500 mb-1 uppercase tracking-wider">Episode · Summary</p>
            <p className="text-sm font-semibold text-white mb-3 leading-snug">{sources[0].name}</p>
            <p className="text-xs text-gray-500 leading-relaxed">
              {sources[0].rawText?.slice(0, 280)}
              {(sources[0].rawText?.length || 0) > 280 ? '...' : ''}
            </p>
          </div>

          {!job && (
            <button
              onClick={handleBootstrap}
              disabled={bootstrapping}
              className="flex items-center gap-2 px-4 py-2 bg-green-600 hover:bg-green-500 disabled:opacity-50 rounded-lg text-sm font-medium text-white transition-colors w-full justify-center"
            >
              <Play className="w-4 h-4" />
              {bootstrapping ? 'Starting...' : 'Run Bootstrap'}
            </button>
          )}

          {job && (
            <div className="bg-[#111] border border-[#2a2a2a] rounded-lg p-3 space-y-2">
              <div className="flex items-center gap-2">
                {(job.status === 'pending' || job.status === 'running') && (
                  <Loader2 className="w-4 h-4 text-green-400 animate-spin" />
                )}
                {job.status === 'completed' && <CheckCircle2 className="w-4 h-4 text-green-400" />}
                {job.status === 'failed' && <XCircle className="w-4 h-4 text-red-400" />}
                <span className="text-xs capitalize text-gray-300">{job.status}</span>
                {job.stage && <span className="text-xs text-gray-600">· {job.stage}</span>}
              </div>
              <div className="h-1 bg-[#1a1a1a] rounded-full overflow-hidden">
                <div
                  className="h-full bg-green-500 rounded-full transition-all duration-500"
                  style={{ width: `${job.progress}%` }}
                />
              </div>
              {(job.status === 'completed' || job.status === 'failed') && (
                <button
                  onClick={() => { setJob(null); handleBootstrap() }}
                  className="text-xs text-green-500 hover:text-green-400"
                >
                  Run Again
                </button>
              )}
            </div>
          )}
        </div>

        {/* Writer Editor */}
        <WriterEditor source={sources[0]} onSourceUpdate={onSourceUpdate} />
      </div>
    )
  }

  // Upload form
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
          <WorldEntityView worldContext={worldContext} projectName={projectName} />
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
              {currentEntities.map((e) => (
                <button
                  key={e.id}
                  onClick={() => setSelectedEntityId(e.id)}
                  className="bg-[#111] border border-[#2a2a2a] rounded-lg p-4 text-left hover:border-gray-600 transition-colors"
                >
                  <h4 className="font-medium text-white mb-1">{e.name}</h4>
                  <span className={`text-xs capitalize ${entityTagColors[e.entityType]?.split(' ')[1] || 'text-gray-500'}`}>
                    {e.entityType}
                  </span>
                  <p className="text-xs text-gray-500 mt-1">
                    {e.mentionCount} mention{e.mentionCount !== 1 ? 's' : ''}
                  </p>
                </button>
              ))}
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
        {/* Avatar placeholder */}
        <div className="w-24 h-28 rounded-lg bg-[#1a1a1a] border border-[#2a2a2a] shrink-0 flex items-center justify-center">
          <span className="text-3xl text-gray-600">{entity.name[0]?.toUpperCase()}</span>
        </div>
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
function WorldEntityView({ worldContext, projectName }: { worldContext: WorldContext | null; projectName: string }) {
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
    <div className="max-w-3xl">
      <div className="flex items-start gap-6 mb-8">
        <div className="w-24 h-28 rounded-lg bg-[#1a1a1a] border border-[#2a2a2a] shrink-0 flex items-center justify-center">
          <span className="text-3xl text-gray-600">W</span>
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
            <select className="bg-[#111] border border-[#333] rounded text-[10px] text-gray-500 px-2 py-1 focus:outline-none">
              <option>Live Action</option>
              <option>Animation</option>
              <option>Comic</option>
            </select>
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
