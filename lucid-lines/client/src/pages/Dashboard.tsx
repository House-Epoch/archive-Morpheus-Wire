import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Plus, X, Trash2, AlertTriangle, Bell, Sparkles, BookOpen, Film, Pen, Image } from 'lucide-react'
import { getProjects, createProject, deleteProject, getUnreadNewsCount, type Project, type ProjectType } from '../lib/api'

type DashTab = 'project' | 'gallery' | 'journeys'

const PROJECT_TYPES: { value: ProjectType; label: string; sub: string }[] = [
  { value: 'series', label: 'Series', sub: 'Series / Season / Episode' },
  { value: 'feature', label: 'Feature', sub: 'Feature / Act / Sequence' },
  { value: 'book', label: 'Book', sub: 'Book / Chapter / Panel' },
]

export default function Dashboard() {
  const navigate = useNavigate()
  const [projects, setProjects] = useState<Project[]>([])
  const [loading, setLoading] = useState(true)
  const [activeTab, setActiveTab] = useState<DashTab>('project')

  // Modal state
  const [showNew, setShowNew] = useState(false)
  const [newName, setNewName] = useState('')
  const [newType, setNewType] = useState<ProjectType>('series')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState('')

  // Delete modal state
  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null)
  const [deleting, setDeleting] = useState(false)

  const dashTabs: { key: DashTab; label: string }[] = [
    { key: 'project', label: 'Project' },
    { key: 'gallery', label: 'Gallery' },
    { key: 'journeys', label: 'Journeys' },
  ]

  useEffect(() => {
    loadProjects()
  }, [])

  async function loadProjects() {
    try {
      const p = await getProjects()
      setProjects(p)
    } catch {
      /* token may be invalid */
    } finally {
      setLoading(false)
    }
  }

  function resetModal() {
    setNewName('')
    setNewType('series')
    setCreateError('')
  }

  async function handleCreate() {
    if (!newName.trim()) return
    setCreating(true)
    setCreateError('')
    try {
      const result = await createProject({
        name: newName.trim(),
        projectType: newType,
      })

      const { project } = result

      setShowNew(false)
      resetModal()

      // Go straight to workspace — user uploads documents in World tab
      navigate(`/project/${project.id}`)
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : 'Failed to create project')
    } finally {
      setCreating(false)
    }
  }

  const [unreadNews, setUnreadNews] = useState(0)

  useEffect(() => {
    getUnreadNewsCount()
      .then(({ count }) => setUnreadNews(count))
      .catch(() => {})
  }, [])

  const [deleteError, setDeleteError] = useState<string | null>(null)

  async function handleDelete() {
    if (!deleteTarget) return
    setDeleting(true)
    setDeleteError(null)
    try {
      await deleteProject(deleteTarget.id)
      setProjects((prev) => prev.filter((p) => p.id !== deleteTarget.id))
      setDeleteTarget(null)
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Failed to delete project')
    } finally {
      setDeleting(false)
    }
  }

  function handleLogout() {
    localStorage.removeItem('token')
    navigate('/login')
  }

  return (
    <div className="h-screen flex flex-col bg-[#0a0a0a] overflow-hidden">
      {/* Top Nav */}
      <nav className="flex items-center justify-between px-4 sm:px-8 py-3 border-b border-[#1a1a1a] shrink-0 min-w-0">
        <span className="text-base sm:text-lg font-light tracking-wide text-gray-300 shrink-0">
          Lucid Lines
        </span>

        <div className="flex items-center gap-4 sm:gap-8 min-w-0">
          {dashTabs.map((t) => (
            <button
              key={t.key}
              onClick={() => setActiveTab(t.key)}
              className={`text-sm sm:text-base font-medium pb-1 transition-colors whitespace-nowrap ${
                activeTab === t.key
                  ? 'text-green-500 border-b-2 border-green-500'
                  : 'text-gray-500 hover:text-gray-300'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-3 sm:gap-4 shrink-0">
          <button
            onClick={() => navigate('/news')}
            className="relative text-gray-500 hover:text-gray-300 transition-colors"
            title="Developer Notes"
          >
            <Bell className="w-5 h-5" />
            {unreadNews > 0 && (
              <span className="absolute -top-1 -right-1 min-w-[16px] h-4 flex items-center justify-center rounded-full bg-blue-500 text-[10px] font-bold text-white px-0.5 leading-none">
                {unreadNews > 99 ? '99+' : unreadNews}
              </span>
            )}
          </button>
          <button
            onClick={handleLogout}
            className="text-xs text-gray-500 hover:text-gray-300 hidden sm:block"
          >
            Sign out
          </button>
          <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-full bg-gray-700 border-2 border-green-500 shrink-0" />
        </div>
      </nav>

      <main className="flex-1 overflow-y-auto px-4 sm:px-8 py-6">
        <div className="flex justify-end mb-4 sm:mb-6">
          <button
            onClick={() => { resetModal(); setShowNew(true) }}
            className="flex items-center gap-2 px-4 sm:px-5 py-2 sm:py-2.5 border border-green-500 text-green-500 rounded-lg text-sm font-medium hover:bg-green-500/10 transition-colors"
          >
            <Plus className="w-4 h-4" />
            New Project
          </button>
        </div>

        {loading ? (
          <div className="flex items-center justify-center py-32 text-gray-600">
            Loading...
          </div>
        ) : projects.length === 0 ? (
          /* ── Empty state: Onboarding ── */
          <div className="flex flex-col items-center justify-center py-20">
            <div className="w-16 h-16 rounded-2xl bg-green-500/10 border border-green-500/20 flex items-center justify-center mb-6">
              <Sparkles className="w-8 h-8 text-green-400" />
            </div>
            <h2 className="text-2xl font-bold text-white mb-2">Welcome to Lucid Lines</h2>
            <p className="text-sm text-gray-500 mb-8 max-w-md text-center">
              Build rich story worlds with AI-powered analysis. Upload a screenplay, pitch an idea, or start from scratch.
            </p>

            <button
              onClick={() => { resetModal(); setShowNew(true) }}
              className="flex items-center gap-2 px-6 py-3 bg-green-600 hover:bg-green-500 rounded-lg text-sm font-medium text-white transition-colors mb-12"
            >
              <Plus className="w-4 h-4" />
              Create Your First Project
            </button>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 max-w-2xl w-full">
              {[
                { icon: Film, title: 'Upload a Script', desc: 'Drop in a screenplay, pilot, or outline and let the engine extract your world.' },
                { icon: Pen, title: 'Pitch an Idea', desc: 'Describe your concept — characters, tone, setting — and watch it come to life.' },
                { icon: BookOpen, title: 'Explore the World', desc: 'Entities, continuity, timelines, and voice — all built from your story.' },
              ].map((card) => (
                <div key={card.title} className="flex flex-col items-center text-center p-5 rounded-xl border border-[#1e1e1e] bg-[#111]">
                  <card.icon className="w-6 h-6 text-gray-500 mb-3" />
                  <h3 className="text-sm font-medium text-gray-300 mb-1">{card.title}</h3>
                  <p className="text-[11px] text-gray-600 leading-relaxed">{card.desc}</p>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <>
            {/* Library */}
            <section className="mb-12">
              <h2 className="text-2xl font-bold text-white mb-5">Library</h2>
              <div className="scroll-row">
                {projects.map((p) => (
                  <div
                    key={p.id}
                    className="group relative w-[140px] sm:w-[180px] h-[200px] sm:h-[260px] rounded-lg overflow-hidden bg-gradient-to-b from-gray-800 to-gray-900 border border-[#2a2a2a] hover:border-gray-600 transition-all hover:scale-[1.03] cursor-pointer"
                    onClick={() => navigate(`/project/${p.id}`)}
                  >
                    {p.coverImageUrl && (
                      <img
                        src={p.coverImageUrl}
                        alt={p.name}
                        className="absolute inset-0 w-full h-full object-cover"
                      />
                    )}
                    <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-transparent" />
                    <div className="absolute bottom-0 left-0 right-0 p-3">
                      <p className="text-sm font-medium text-white truncate">{p.name}</p>
                    </div>
                    <div className="absolute top-2 right-2">
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded-full ${
                          p.status === 'active'
                            ? 'bg-green-500/20 text-green-400'
                            : p.status === 'bootstrap'
                            ? 'bg-amber-500/20 text-amber-400'
                            : 'bg-gray-500/20 text-gray-400'
                        }`}
                      >
                        {p.status}
                      </span>
                    </div>
                    <button
                      onClick={(e) => { e.stopPropagation(); setDeleteTarget(p) }}
                      className="absolute bottom-2 right-2 p-1.5 rounded-md text-gray-600 hover:text-red-400 hover:bg-black/40 opacity-0 group-hover:opacity-100 transition-all"
                      title="Delete project"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </section>

            {/* Recent */}
            <section>
              <h2 className="text-2xl font-bold text-white mb-5">Recent</h2>
              <div className="scroll-row">
                {projects.map((p) => (
                  <div
                    key={p.id}
                    onClick={() => navigate(`/project/${p.id}`)}
                    className="group relative w-[120px] sm:w-[160px] h-[120px] sm:h-[160px] rounded-lg bg-[#1a1a1a] border border-[#2a2a2a] hover:border-gray-600 transition-all flex flex-col items-center justify-center gap-2 sm:gap-3 cursor-pointer"
                  >
                    <Image className="w-8 h-8 text-gray-600" />
                    <p className="text-xs text-green-500 font-medium">{p.name}</p>
                    <button
                      onClick={(e) => { e.stopPropagation(); setDeleteTarget(p) }}
                      className="absolute top-1.5 right-1.5 p-1 rounded-md text-gray-600 hover:text-red-400 hover:bg-black/40 opacity-0 group-hover:opacity-100 transition-all"
                      title="Delete project"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            </section>
          </>
        )}
      </main>

      {/* Delete Confirmation Modal */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
          <div className="bg-[#0f0f0f] border border-[#2a2a2a] rounded-2xl w-full max-w-md shadow-2xl">
            <div className="px-6 py-6 flex flex-col items-center text-center gap-4">
              <div className="w-12 h-12 rounded-full bg-red-500/10 flex items-center justify-center">
                <AlertTriangle className="w-6 h-6 text-red-400" />
              </div>
              <div>
                <h2 className="text-lg font-semibold text-white">Delete Project</h2>
                <p className="text-sm text-gray-400 mt-2 leading-relaxed">
                  Are you sure you want to delete{' '}
                  <span className="text-white font-medium">{deleteTarget.name}</span>?{' '}
                  This will permanently remove all sources, entities, points, and analysis data. This action cannot be undone.
                </p>
              </div>
            </div>
            {deleteError && (
              <p className="text-sm text-red-400 px-6 py-2 border-t border-red-500/20 bg-red-500/5">{deleteError}</p>
            )}
            <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-[#1e1e1e]">
              <button
                onClick={() => { setDeleteTarget(null); setDeleteError(null) }}
                disabled={deleting}
                className="px-4 py-2 text-sm text-gray-400 border border-[#2a2a2a] rounded-lg hover:text-white hover:border-[#3a3a3a] transition-colors disabled:opacity-40"
              >
                Cancel
              </button>
              <button
                onClick={handleDelete}
                disabled={deleting}
                className="flex items-center gap-2 px-5 py-2 bg-red-600 hover:bg-red-500 disabled:opacity-40 disabled:cursor-not-allowed rounded-lg text-sm font-medium text-white transition-colors"
              >
                {deleting && (
                  <svg className="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4l3-3-3-3v4a8 8 0 00-8 8h4z" />
                  </svg>
                )}
                Delete Project
              </button>
            </div>
          </div>
        </div>
      )}

      {/* New Project Modal */}
      {showNew && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
          <div className="bg-[#0f0f0f] border border-[#2a2a2a] rounded-2xl w-full max-w-xl shadow-2xl max-h-[calc(100vh-2rem)] flex flex-col">

            {/* Header */}
            <div className="flex items-center justify-between px-4 sm:px-6 py-4 sm:py-5 border-b border-[#1e1e1e] shrink-0">
              <div>
                <h2 className="text-lg font-semibold text-white">Initialize Project</h2>
                <p className="text-xs text-gray-500 mt-0.5">Set the foundation for your story world</p>
              </div>
              <button
                onClick={() => setShowNew(false)}
                className="text-gray-600 hover:text-gray-300 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="px-4 sm:px-6 py-5 space-y-5 overflow-y-auto flex-1 min-h-0">
              {/* Project Name */}
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-2 uppercase tracking-wider">
                  Project Name
                </label>
                <input
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  autoFocus
                  className="w-full px-4 py-3 bg-[#0a0a0a] border border-[#2a2a2a] rounded-lg text-white placeholder-gray-600 focus:outline-none focus:border-green-500/60 transition-colors text-sm"
                  placeholder="My Screenplay"
                />
              </div>

              {/* Project Type */}
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-2 uppercase tracking-wider">
                  Project Type
                </label>
                <div className="grid grid-cols-3 gap-2">
                  {PROJECT_TYPES.map((pt) => (
                    <button
                      key={pt.value}
                      onClick={() => setNewType(pt.value)}
                      className={`py-2.5 px-3 rounded-lg border text-sm font-medium transition-all ${
                        newType === pt.value
                          ? 'border-green-500 bg-green-500/10 text-green-400'
                          : 'border-[#2a2a2a] text-gray-500 hover:border-[#3a3a3a] hover:text-gray-300'
                      }`}
                    >
                      <span className="block">{pt.label}</span>
                      <span className="block text-[10px] mt-0.5 opacity-60 font-normal">{pt.sub}</span>
                    </button>
                  ))}
                </div>
              </div>

              {/* Hint */}
              <p className="text-xs text-gray-600 leading-relaxed">
                Upload source documents and build your world from the <span className="text-green-500">World</span> tab after creating your project.
              </p>

              {createError && (
                <p className="text-xs text-red-400">{createError}</p>
              )}
            </div>

            {/* Footer */}
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 px-4 sm:px-6 py-4 border-t border-[#1e1e1e] shrink-0">
              <p className="text-xs text-gray-600 hidden sm:block">
                Start fresh — add source material in the World tab
              </p>
              <div className="flex items-center justify-end gap-3">
                <button
                  onClick={() => setShowNew(false)}
                  className="px-4 py-2 text-sm text-gray-400 hover:text-white transition-colors"
                >
                  Cancel
                </button>
                <button
                  onClick={handleCreate}
                  disabled={creating || !newName.trim()}
                  className="px-6 py-2 bg-green-600 hover:bg-green-500 disabled:opacity-40 disabled:cursor-not-allowed rounded-lg text-sm font-medium text-white transition-colors"
                >
                  {creating ? 'Creating…' : 'Create Project'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
