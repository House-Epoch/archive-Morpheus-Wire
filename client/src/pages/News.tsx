import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Pin } from 'lucide-react'
import { getNewsPosts, markNewsRead, markAllNewsRead, type NewsPost } from '../lib/api'

type FilterCategory = 'all' | 'update' | 'feature' | 'fix' | 'known_issue'

const CATEGORY_COLORS: Record<string, string> = {
  feature: 'bg-[#22c55e]/15 text-[#22c55e] border-[#22c55e]/30',
  update: 'bg-[#3b82f6]/15 text-[#3b82f6] border-[#3b82f6]/30',
  fix: 'bg-[#eab308]/15 text-[#eab308] border-[#eab308]/30',
  known_issue: 'bg-[#ef4444]/15 text-[#ef4444] border-[#ef4444]/30',
  note: 'bg-[#6b7280]/15 text-[#6b7280] border-[#6b7280]/30',
}

const CATEGORY_ACCENT: Record<string, string> = {
  feature: 'border-l-[#22c55e]',
  update: 'border-l-[#3b82f6]',
  fix: 'border-l-[#eab308]',
  known_issue: 'border-l-[#ef4444]',
  note: 'border-l-[#6b7280]',
}

const FILTER_PILLS: { key: FilterCategory; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'update', label: 'Updates' },
  { key: 'feature', label: 'Features' },
  { key: 'fix', label: 'Fixes' },
  { key: 'known_issue', label: 'Known Issues' },
]

function relativeTime(dateStr: string): string {
  const diff = Date.now() - new Date(dateStr).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins} minute${mins === 1 ? '' : 's'} ago`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours} hour${hours === 1 ? '' : 's'} ago`
  const days = Math.floor(hours / 24)
  if (days === 1) return 'yesterday'
  if (days < 7) return `${days} days ago`
  const weeks = Math.floor(days / 7)
  if (weeks < 5) return `${weeks} week${weeks === 1 ? '' : 's'} ago`
  const months = Math.floor(days / 30)
  return `${months} month${months === 1 ? '' : 's'} ago`
}

function PostCard({
  post,
  onRead,
}: {
  post: NewsPost
  onRead: (id: string) => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const markedRef = useRef(false)

  const triggerRead = useCallback(() => {
    if (!markedRef.current && !post.read) {
      markedRef.current = true
      onRead(post.id)
    }
  }, [post.id, post.read, onRead])

  useEffect(() => {
    const el = ref.current
    if (!el || post.read) return
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          triggerRead()
          observer.disconnect()
        }
      },
      { threshold: 0.6 },
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [post.read, triggerRead])

  const colorClass = CATEGORY_COLORS[post.category] ?? CATEGORY_COLORS.note
  const accentClass = post.read ? '' : (CATEGORY_ACCENT[post.category] ?? 'border-l-blue-500')
  const tags = post.tags ? post.tags.split(',').map((t) => t.trim()).filter(Boolean) : []
  const paragraphs = post.body.split('\n').filter(Boolean)

  return (
    <div
      ref={ref}
      onClick={triggerRead}
      className={`relative bg-[#0f0f0f] border border-[#1a1a1a] rounded-xl p-5 transition-all hover:border-[#2a2a2a] cursor-default
        ${!post.read ? 'border-l-4 ' + accentClass : ''}
        ${post.pinned ? 'ring-1 ring-[#2a2a2a] shadow-lg shadow-black/40' : ''}
      `}
    >
      {/* Unread dot */}
      {!post.read && (
        <span className="absolute top-4 left-[-10px] w-2.5 h-2.5 rounded-full bg-blue-500 border-2 border-[#0a0a0a]" />
      )}

      <div className="flex items-start justify-between gap-3 mb-3">
        <div className="flex items-center gap-2 flex-wrap">
          {/* Category badge */}
          <span className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${colorClass}`}>
            {post.category.replace('_', ' ')}
          </span>
          {/* Version tag */}
          {post.version && (
            <span className="text-[11px] font-mono text-gray-500 bg-[#1a1a1a] px-2 py-0.5 rounded-full">
              {post.version}
            </span>
          )}
          {/* Pin icon */}
          {post.pinned && (
            <Pin className="w-3 h-3 text-gray-500 shrink-0" />
          )}
        </div>
        <span className="text-[11px] text-gray-600 shrink-0 mt-0.5">{relativeTime(post.createdAt)}</span>
      </div>

      <h3 className="text-base font-semibold text-white mb-2 leading-snug">{post.title}</h3>

      <div className="space-y-1.5 mb-3">
        {paragraphs.map((p, i) => (
          <p key={i} className="text-sm text-gray-400 leading-relaxed">
            {p}
          </p>
        ))}
      </div>

      {tags.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mt-3">
          {tags.map((tag) => (
            <span key={tag} className="text-[11px] text-gray-600 bg-[#1a1a1a] px-2 py-0.5 rounded-full">
              {tag}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

export default function News() {
  const navigate = useNavigate()
  const [posts, setPosts] = useState<NewsPost[]>([])
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState<FilterCategory>('all')

  useEffect(() => {
    getNewsPosts()
      .then(setPosts)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const handleRead = useCallback((id: string) => {
    setPosts((prev) => prev.map((p) => (p.id === id ? { ...p, read: true } : p)))
    markNewsRead(id).catch(() => {})
  }, [])

  async function handleMarkAllRead() {
    setPosts((prev) => prev.map((p) => ({ ...p, read: true })))
    await markAllNewsRead().catch(() => {})
  }

  const filtered = posts
    .filter((p) => filter === 'all' || p.category === filter)
    .sort((a, b) => {
      if (a.pinned !== b.pinned) return a.pinned ? -1 : 1
      return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()
    })

  const unreadCount = posts.filter((p) => !p.read).length

  return (
    <div className="h-screen bg-[#0a0a0a] flex flex-col overflow-hidden">
      {/* Top nav */}
      <nav className="flex items-center justify-between px-4 sm:px-8 py-4 border-b border-[#1a1a1a] shrink-0">
        <button
          onClick={() => navigate('/dashboard')}
          className="text-lg font-light tracking-wide text-gray-300 hover:text-white transition-colors"
        >
          Lucid Lines
        </button>
        <span className="text-sm text-gray-500">Developer Notes</span>
        <div className="w-[120px]" />
      </nav>

      <main className="flex-1 overflow-y-auto max-w-2xl mx-auto w-full px-4 py-8">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-bold text-white">Developer Notes</h1>
            {unreadCount > 0 && (
              <p className="text-sm text-gray-500 mt-0.5">{unreadCount} unread</p>
            )}
          </div>
          {unreadCount > 0 && (
            <button
              onClick={handleMarkAllRead}
              className="text-xs text-blue-400 hover:text-blue-300 border border-blue-500/30 hover:border-blue-500/60 px-3 py-1.5 rounded-lg transition-colors"
            >
              Mark all read
            </button>
          )}
        </div>

        {/* Filter pills */}
        <div className="flex items-center gap-2 mb-6 flex-wrap">
          {FILTER_PILLS.map((pill) => (
            <button
              key={pill.key}
              onClick={() => setFilter(pill.key)}
              className={`text-xs px-3 py-1.5 rounded-full border transition-colors ${
                filter === pill.key
                  ? 'bg-white/10 text-white border-white/20'
                  : 'text-gray-500 border-[#2a2a2a] hover:text-gray-300 hover:border-[#3a3a3a]'
              }`}
            >
              {pill.label}
            </button>
          ))}
        </div>

        {/* Feed */}
        {loading ? (
          <div className="flex items-center justify-center py-32 text-gray-600 text-sm">
            Loading...
          </div>
        ) : filtered.length === 0 ? (
          <div className="flex items-center justify-center py-32 text-gray-600 text-sm">
            No posts yet
          </div>
        ) : (
          <div className="space-y-3 pl-3">
            {filtered.map((post) => (
              <PostCard key={post.id} post={post} onRead={handleRead} />
            ))}
          </div>
        )}
      </main>
    </div>
  )
}
