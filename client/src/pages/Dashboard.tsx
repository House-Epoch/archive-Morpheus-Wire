import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Plus, X, Upload, Image, FileText, Trash2, AlertTriangle, Bell, Sparkles, BookOpen, Film, Pen } from 'lucide-react'
import { getProjects, createProject, deleteProject, analyzeImage as analyzeImageApi, getUnreadNewsCount, type Project, type ProjectType, type ImageAnalysis } from '../lib/api'
import * as pdfjsLib from 'pdfjs-dist'

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.mjs',
  import.meta.url,
).toString()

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
  const [pitchText, setPitchText] = useState('')
  const [fileContent, setFileContent] = useState('')
  const [fileName, setFileName] = useState('')
  const [fileNames, setFileNames] = useState<string[]>([])
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState('')
  const [imageFile, setImageFile] = useState<File | null>(null)
  const [imagePreview, setImagePreview] = useState<ImageAnalysis | null>(null)
  const [analyzingImage, setAnalyzingImage] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)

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

  const IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp']

  function isImageFileName(name: string): boolean {
    const ext = name.toLowerCase().slice(name.lastIndexOf('.'))
    return IMAGE_EXTENSIONS.includes(ext)
  }

  function isPdf(name: string): boolean {
    return name.toLowerCase().endsWith('.pdf')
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

  async function processFiles(files: File[]) {
    if (files.length === 0) return

    // Check if single image
    if (files.length === 1 && isImageFileName(files[0].name)) {
      setImageFile(files[0])
      setFileContent('')
      setFileName(files[0].name)
      setFileNames([files[0].name])
      setImagePreview(null)
      return
    }

    // Text/PDF files — read all and concatenate
    setImageFile(null)
    setImagePreview(null)

    const docFiles = files.filter(f => !isImageFileName(f.name))
    const names = docFiles.map(f => f.name)
    setFileNames(names)
    setFileName(names.length === 1 ? names[0] : `${names[0]} (+${names.length - 1} more)`)

    const segments: string[] = []

    for (const file of docFiles) {
      if (isPdf(file.name)) {
        const text = await extractPdfText(file)
        segments.push(text)
      } else {
        const text = await file.text()
        segments.push(text.replace(/\0/g, ''))
      }
    }

    const combined = segments.length === 1
      ? segments[0]
      : segments.map((t, idx) => `--- ${names[idx]} ---\n${t}`).join('\n\n')
    setFileContent(combined)
  }

  function handleFileSelect(e: React.ChangeEvent<HTMLInputElement>) {
    const files = e.target.files
    if (!files || files.length === 0) return
    processFiles(Array.from(files)).catch(err => {
      setCreateError(err instanceof Error ? err.message : 'Failed to process files')
    })
  }

  function resetModal() {
    setNewName('')
    setNewType('series')
    setPitchText('')
    setFileContent('')
    setFileName('')
    setFileNames([])
    setCreateError('')
    setImageFile(null)
    setImagePreview(null)
    setAnalyzingImage(false)
  }

  async function handleCreate() {
    if (!newName.trim()) return
    setCreating(true)
    setCreateError('')
    try {
      const result = await createProject({
        name: newName.trim(),
        projectType: newType,
        pitchText: pitchText.trim() || undefined,
        fileContent: fileContent || undefined,
        fileName: fileName || undefined,
      })

      const { project, source, job } = result

      // If an image was uploaded and we have a source, trigger image analysis
      if (imageFile && source) {
        setAnalyzingImage(true)
        try {
          const imageResult = await analyzeImageApi(source.id, imageFile)
          setImagePreview(imageResult.analysis)
        } catch {
          // Non-blocking — project was still created
        } finally {
          setAnalyzingImage(false)
        }
      }

      setShowNew(false)
      resetModal()

      if (job) {
        navigate(`/project/${project.id}/init`, { state: { jobId: job.id, projectName: project.name } })
      } else {
        navigate(`/project/${project.id}`)
      }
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
    <div className="min-h-screen bg-[#0a0a0a]">
      {/* Top Nav */}
      <nav className="flex items-center justify-between px-8 py-4 border-b border-[#1a1a1a]">
        <span className="text-lg font-light tracking-wide text-gray-300">
          Lucid Lines
        </span>

        <div className="flex items-center gap-8">
          {dashTabs.map((t) => (
            <button
              key={t.key}
              onClick={() => setActiveTab(t.key)}
              className={`text-base font-medium pb-1 transition-colors ${
                activeTab === t.key
                  ? 'text-green-500 border-b-2 border-green-500'
                  : 'text-gray-500 hover:text-gray-300'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-4">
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
            className="text-xs text-gray-500 hover:text-gray-300"
          >
            Sign out
          </button>
          <div className="w-9 h-9 rounded-full bg-gray-700 border-2 border-green-500" />
        </div>
      </nav>

      <main className="px-8 py-6">
        <div className="flex justify-end mb-6">
          <button
            onClick={() => { resetModal(); setShowNew(true) }}
            className="flex items-center gap-2 px-5 py-2.5 border border-green-500 text-green-500 rounded-lg text-sm font-medium hover:bg-green-500/10 transition-colors"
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
                    className="group relative w-[180px] h-[260px] rounded-lg overflow-hidden bg-gradient-to-b from-gray-800 to-gray-900 border border-[#2a2a2a] hover:border-gray-600 transition-all hover:scale-[1.03] cursor-pointer"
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
                    className="group relative w-[160px] h-[160px] rounded-lg bg-[#1a1a1a] border border-[#2a2a2a] hover:border-gray-600 transition-all flex flex-col items-center justify-center gap-3 cursor-pointer"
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
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
          <div className="bg-[#0f0f0f] border border-[#2a2a2a] rounded-2xl w-full max-w-md mx-4 shadow-2xl">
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
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm">
          <div className="bg-[#0f0f0f] border border-[#2a2a2a] rounded-2xl w-full max-w-xl mx-4 shadow-2xl">

            {/* Header */}
            <div className="flex items-center justify-between px-6 py-5 border-b border-[#1e1e1e]">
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

            <div className="px-6 py-5 space-y-5">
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

              {/* Pitch Idea */}
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-2 uppercase tracking-wider">
                  Pitch Idea
                </label>
                <textarea
                  value={pitchText}
                  onChange={(e) => setPitchText(e.target.value)}
                  rows={5}
                  className="w-full px-4 py-3 bg-[#0a0a0a] border border-[#2a2a2a] rounded-lg text-white placeholder-gray-600 focus:outline-none focus:border-green-500/60 transition-colors text-sm resize-none leading-relaxed"
                  placeholder="Describe your story, characters, world, tone… The more you share, the richer your world context will be."
                />
              </div>

              {/* Upload Source */}
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-2 uppercase tracking-wider">
                  Source Material <span className="text-gray-600 normal-case">(optional)</span>
                </label>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".txt,.md,.fountain,.fdx,.pdf,.png,.jpg,.jpeg,.webp"
                  onChange={handleFileSelect}
                  multiple
                  className="hidden"
                />
                <div
                  onClick={() => fileInputRef.current?.click()}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') fileInputRef.current?.click() }}
                  onDragOver={(e) => { e.preventDefault(); e.currentTarget.classList.add('border-green-500', 'bg-green-500/5') }}
                  onDragLeave={(e) => { e.currentTarget.classList.remove('border-green-500', 'bg-green-500/5') }}
                  onDrop={(e) => {
                    e.preventDefault()
                    e.currentTarget.classList.remove('border-green-500', 'bg-green-500/5')
                    const files = e.dataTransfer.files
                    if (files.length) processFiles(Array.from(files)).catch(err => {
                      setCreateError(err instanceof Error ? err.message : 'Failed to process files')
                    })
                  }}
                  className={`flex flex-col items-center gap-2 w-full px-4 py-5 border rounded-lg text-sm transition-colors cursor-pointer ${
                    fileName
                      ? 'border-green-500/40 bg-green-500/5 text-green-400'
                      : 'border-[#2a2a2a] border-dashed text-gray-500 hover:border-[#3a3a3a] hover:text-gray-400'
                  }`}
                >
                  {fileName ? (
                    <div className="flex items-center gap-3 w-full">
                      <FileText className="w-4 h-4 shrink-0" />
                      <div className="flex flex-col min-w-0">
                        <span className="truncate">{fileName}</span>
                        {fileNames.length > 1 && (
                          <span className="text-[10px] text-gray-500 mt-0.5">
                            {fileNames.join(', ')}
                          </span>
                        )}
                      </div>
                      <button
                        onClick={(e) => { e.stopPropagation(); setFileContent(''); setFileName(''); setFileNames([]); setImageFile(null); setImagePreview(null) }}
                        className="ml-auto text-gray-600 hover:text-gray-400"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ) : (
                    <>
                      <Upload className="w-5 h-5 shrink-0" />
                      <span>Drop files here or click to browse</span>
                      <span className="text-[11px] text-gray-600">Supports .txt, .md, .fountain, .fdx, .pdf — multiple files combined into one</span>
                    </>
                  )}
                </div>

                {/* Image indicator */}
                {imageFile && (
                  <div className="mt-2 flex items-center gap-2 text-xs text-amber-400">
                    <Image className="w-3.5 h-3.5" />
                    <span>Image detected — will be analyzed with AI vision after project creation</span>
                  </div>
                )}

                {/* Image analysis preview */}
                {imagePreview && (
                  <div className="mt-3 p-3 bg-[#0a0a0a] border border-green-500/30 rounded-lg text-xs space-y-2">
                    <p className="text-green-400 font-medium">Image Analysis Preview</p>
                    {imagePreview.characters.length > 0 && (
                      <p className="text-gray-400">
                        <span className="text-gray-500">Characters:</span>{' '}
                        {imagePreview.characters.map(c => c.description).join(', ')}
                      </p>
                    )}
                    <p className="text-gray-400">
                      <span className="text-gray-500">Setting:</span> {imagePreview.location.setting}
                    </p>
                    {imagePreview.action && (
                      <p className="text-gray-400">
                        <span className="text-gray-500">Action:</span> {imagePreview.action}
                      </p>
                    )}
                    <p className="text-gray-400">
                      <span className="text-gray-500">Mood:</span> {imagePreview.mood.tone}
                    </p>
                  </div>
                )}
              </div>

              {createError && (
                <p className="text-xs text-red-400">{createError}</p>
              )}
            </div>

            {/* Footer */}
            <div className="flex items-center justify-between px-6 py-4 border-t border-[#1e1e1e]">
              <p className="text-xs text-gray-600">
                {pitchText || fileContent
                  ? 'AI will analyze your content and build the world'
                  : 'Add a pitch or upload to enable AI initialization'}
              </p>
              <div className="flex items-center gap-3">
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
                  {analyzingImage ? 'Analyzing image…' : creating ? 'Initializing…' : 'Create'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
