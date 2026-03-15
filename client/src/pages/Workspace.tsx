import { useEffect, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  FileText,
  BarChart3,
  Globe,
  Workflow,
  Upload,
  Play,
  Loader2,
  CheckCircle2,
  XCircle,
  Sparkles,
} from 'lucide-react'
import {
  getSources,
  createSource,
  bootstrapSource,
  getJobStatus,
  getEntities,
  getChronograph,
  type Source,
  type Entity,
  type ChronoThread,
  type Job,
} from '../lib/api'
import Chronograph from '../components/Chronograph'
import EntityCard from '../components/EntityCard'

type Tab = 'script' | 'chronograph' | 'world' | 'pipeline'

const tabs: { key: Tab; label: string; icon: typeof FileText }[] = [
  { key: 'script', label: 'Script', icon: FileText },
  { key: 'chronograph', label: 'Chronograph', icon: BarChart3 },
  { key: 'world', label: 'World', icon: Globe },
  { key: 'pipeline', label: 'Pipeline', icon: Workflow },
]

// Placeholder threads for demo
const placeholderThreads: ChronoThread[] = [
  {
    name: 'Tension',
    color: '#818cf8',
    data: [
      { position: 1, intensity: 20 },
      { position: 2, intensity: 35 },
      { position: 3, intensity: 60 },
      { position: 4, intensity: 45 },
      { position: 5, intensity: 80 },
      { position: 6, intensity: 95 },
      { position: 7, intensity: 70 },
    ],
  },
  {
    name: 'Romance',
    color: '#f472b6',
    data: [
      { position: 1, intensity: 10 },
      { position: 2, intensity: 30 },
      { position: 3, intensity: 50 },
      { position: 4, intensity: 70 },
      { position: 5, intensity: 40 },
      { position: 6, intensity: 25 },
      { position: 7, intensity: 55 },
    ],
  },
  {
    name: 'Mystery',
    color: '#34d399',
    data: [
      { position: 1, intensity: 40 },
      { position: 2, intensity: 55 },
      { position: 3, intensity: 30 },
      { position: 4, intensity: 65 },
      { position: 5, intensity: 75 },
      { position: 6, intensity: 50 },
      { position: 7, intensity: 85 },
    ],
  },
]

export default function Workspace() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState<Tab>('script')

  // Script state
  const [sources, setSources] = useState<Source[]>([])
  const [sourceTitle, setSourceTitle] = useState('')
  const [sourceContent, setSourceContent] = useState('')
  const [uploading, setUploading] = useState(false)

  // World state
  const [entities, setEntities] = useState<Entity[]>([])

  // Chronograph state
  const [threads, setThreads] = useState<ChronoThread[]>([])

  // Pipeline state
  const [job, setJob] = useState<Job | null>(null)
  const [bootstrapping, setBootstrapping] = useState(false)

  useEffect(() => {
    if (!id) return
    loadSources()
    loadEntities()
    loadChronograph()
  }, [id])

  // Poll job status
  useEffect(() => {
    if (!job || !id || job.status === 'complete' || job.status === 'failed') return
    const interval = setInterval(async () => {
      try {
        const updated = await getJobStatus(id, job.id)
        setJob(updated)
        if (updated.status === 'complete') {
          loadEntities()
          loadChronograph()
        }
      } catch {
        // ignore
      }
    }, 2000)
    return () => clearInterval(interval)
  }, [job, id])

  async function loadSources() {
    try {
      const res = await getSources(id!)
      setSources(res.sources)
    } catch {
      // no sources yet
    }
  }

  async function loadEntities() {
    try {
      const res = await getEntities(id!)
      setEntities(res.entities)
    } catch {
      // no entities yet
    }
  }

  async function loadChronograph() {
    try {
      const res = await getChronograph(id!)
      setThreads(res.threads.length > 0 ? res.threads : placeholderThreads)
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
      // handle error
    } finally {
      setUploading(false)
    }
  }

  async function handleBootstrap() {
    if (!sources.length) return
    setBootstrapping(true)
    try {
      const res = await bootstrapSource(id!, sources[0].id)
      setJob({ id: res.jobId, status: 'queued', progress: 0 })
      setActiveTab('pipeline')
    } catch {
      // handle error
    } finally {
      setBootstrapping(false)
    }
  }

  // Group entities by type
  const entityGroups = entities.reduce<Record<string, Entity[]>>((acc, e) => {
    ;(acc[e.type] = acc[e.type] || []).push(e)
    return acc
  }, {})

  const typeOrder = ['character', 'location', 'faction', 'prop']

  return (
    <div className="min-h-screen flex flex-col">
      {/* Header */}
      <header className="flex items-center gap-4 px-6 py-4 border-b border-gray-800/50">
        <button
          onClick={() => navigate('/dashboard')}
          className="p-2 text-gray-400 hover:text-gray-200 hover:bg-gray-800 rounded-lg transition-colors"
        >
          <ArrowLeft className="w-5 h-5" />
        </button>
        <div className="flex items-center gap-2">
          <Sparkles className="w-5 h-5 text-indigo-400" />
          <span className="font-semibold">Project Workspace</span>
        </div>
      </header>

      {/* Tabs */}
      <div className="flex border-b border-gray-800/50 px-6">
        {tabs.map((tab) => {
          const Icon = tab.icon
          const active = activeTab === tab.key
          return (
            <button
              key={tab.key}
              onClick={() => setActiveTab(tab.key)}
              className={`flex items-center gap-2 px-4 py-3 text-sm font-medium border-b-2 transition-colors ${
                active
                  ? 'border-indigo-500 text-indigo-400'
                  : 'border-transparent text-gray-500 hover:text-gray-300'
              }`}
            >
              <Icon className="w-4 h-4" />
              {tab.label}
            </button>
          )
        })}
      </div>

      {/* Tab Content */}
      <main className="flex-1 p-6 max-w-6xl mx-auto w-full">
        {/* Script Tab */}
        {activeTab === 'script' && (
          <div>
            {sources.length > 0 ? (
              <div className="space-y-4">
                {sources.map((src) => (
                  <div key={src.id} className="bg-gray-900 border border-gray-800 rounded-xl p-5">
                    <h3 className="font-semibold mb-3 text-gray-100">{src.title}</h3>
                    <pre className="text-sm text-gray-400 whitespace-pre-wrap font-mono leading-relaxed max-h-[500px] overflow-y-auto">
                      {src.content}
                    </pre>
                  </div>
                ))}
              </div>
            ) : (
              <div className="bg-gray-900 border border-gray-800 rounded-xl p-6">
                <h3 className="text-lg font-semibold mb-4 flex items-center gap-2">
                  <Upload className="w-5 h-5 text-indigo-400" />
                  Upload Source Text
                </h3>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-400 mb-1.5">Title</label>
                    <input
                      type="text"
                      value={sourceTitle}
                      onChange={(e) => setSourceTitle(e.target.value)}
                      className="w-full px-4 py-2.5 bg-gray-800 border border-gray-700 rounded-lg text-gray-100 placeholder-gray-500 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
                      placeholder="e.g. Act 1 - The Setup"
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-400 mb-1.5">Content</label>
                    <textarea
                      value={sourceContent}
                      onChange={(e) => setSourceContent(e.target.value)}
                      rows={14}
                      className="w-full px-4 py-3 bg-gray-800 border border-gray-700 rounded-lg text-gray-100 placeholder-gray-500 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 font-mono text-sm resize-none leading-relaxed"
                      placeholder="Paste your script, manuscript, or prose here..."
                    />
                  </div>
                  <button
                    onClick={handleUploadSource}
                    disabled={uploading || !sourceTitle.trim() || !sourceContent.trim()}
                    className="flex items-center gap-2 px-5 py-2.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 rounded-lg text-sm font-medium transition-colors"
                  >
                    <Upload className="w-4 h-4" />
                    {uploading ? 'Uploading...' : 'Upload Source'}
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Chronograph Tab */}
        {activeTab === 'chronograph' && (
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-6">
            <h3 className="text-lg font-semibold mb-4 flex items-center gap-2">
              <BarChart3 className="w-5 h-5 text-indigo-400" />
              Narrative Chronograph
            </h3>
            <p className="text-sm text-gray-500 mb-6">
              Thread intensity across story positions. Each line represents a narrative thread.
            </p>
            <Chronograph threads={threads} />
          </div>
        )}

        {/* World Tab */}
        {activeTab === 'world' && (
          <div>
            <h3 className="text-lg font-semibold mb-6 flex items-center gap-2">
              <Globe className="w-5 h-5 text-indigo-400" />
              Entity Browser
            </h3>
            {entities.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-20 text-center bg-gray-900 border border-gray-800 rounded-xl">
                <Globe className="w-12 h-12 text-gray-700 mb-4" />
                <p className="text-gray-400 mb-2">No entities extracted yet</p>
                <p className="text-gray-600 text-sm">Upload a source and run the pipeline to extract entities</p>
              </div>
            ) : (
              <div className="space-y-8">
                {typeOrder.map((type) => {
                  const group = entityGroups[type]
                  if (!group?.length) return null
                  return (
                    <div key={type}>
                      <h4 className="text-sm font-medium text-gray-500 uppercase tracking-wider mb-3">
                        {type}s ({group.length})
                      </h4>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        {group.map((entity) => (
                          <EntityCard key={entity.id} entity={entity} />
                        ))}
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )}

        {/* Pipeline Tab */}
        {activeTab === 'pipeline' && (
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-6">
            <h3 className="text-lg font-semibold mb-4 flex items-center gap-2">
              <Workflow className="w-5 h-5 text-indigo-400" />
              Processing Pipeline
            </h3>

            {!job ? (
              <div className="space-y-4">
                <p className="text-gray-400 text-sm">
                  Bootstrap processes your source text through the AI pipeline: entity extraction,
                  thread detection, and chronograph generation.
                </p>
                <div className="flex items-center gap-3">
                  <button
                    onClick={handleBootstrap}
                    disabled={bootstrapping || sources.length === 0}
                    className="flex items-center gap-2 px-5 py-2.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 rounded-lg text-sm font-medium transition-colors"
                  >
                    <Play className="w-4 h-4" />
                    {bootstrapping ? 'Starting...' : 'Run Bootstrap'}
                  </button>
                  {sources.length === 0 && (
                    <span className="text-sm text-gray-500">Upload a source first</span>
                  )}
                </div>
              </div>
            ) : (
              <div className="space-y-6">
                {/* Status */}
                <div className="flex items-center gap-3">
                  {job.status === 'queued' && <Loader2 className="w-5 h-5 text-gray-400 animate-spin" />}
                  {job.status === 'running' && <Loader2 className="w-5 h-5 text-indigo-400 animate-spin" />}
                  {job.status === 'complete' && <CheckCircle2 className="w-5 h-5 text-emerald-400" />}
                  {job.status === 'failed' && <XCircle className="w-5 h-5 text-red-400" />}
                  <span className="font-medium capitalize">{job.status}</span>
                  {job.stage && <span className="text-sm text-gray-500">- {job.stage}</span>}
                </div>

                {/* Progress bar */}
                <div>
                  <div className="flex items-center justify-between text-sm mb-2">
                    <span className="text-gray-400">Progress</span>
                    <span className="text-gray-300 font-medium">{Math.round(job.progress)}%</span>
                  </div>
                  <div className="h-3 bg-gray-800 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-indigo-600 to-purple-500 rounded-full transition-all duration-500"
                      style={{ width: `${job.progress}%` }}
                    />
                  </div>
                </div>

                {/* Error */}
                {job.error && (
                  <div className="bg-red-500/10 border border-red-500/30 text-red-400 text-sm rounded-lg px-4 py-3">
                    {job.error}
                  </div>
                )}

                {/* Complete */}
                {job.status === 'complete' && (
                  <div className="bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-sm rounded-lg px-4 py-3">
                    Pipeline complete. Check the World and Chronograph tabs for results.
                  </div>
                )}

                {/* Retry */}
                {(job.status === 'complete' || job.status === 'failed') && (
                  <button
                    onClick={() => { setJob(null); handleBootstrap() }}
                    className="flex items-center gap-2 px-4 py-2 bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg text-sm transition-colors"
                  >
                    <Play className="w-4 h-4" />
                    Run Again
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
