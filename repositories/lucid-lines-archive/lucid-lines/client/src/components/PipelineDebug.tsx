import { useEffect, useRef, useState, useCallback } from 'react'
import { getJobLogs, type PipelineLogEntry } from '../lib/api'

// Only renders in dev mode
if (!import.meta.env.DEV) {
  // Stub export for production builds — component returns null
}

interface Props {
  jobId: string | undefined
}

type LevelFilter = 'all' | 'info' | 'warn' | 'error' | 'debug'

const LEVEL_COLORS: Record<PipelineLogEntry['level'], string> = {
  info: 'text-blue-400',
  warn: 'text-yellow-400',
  error: 'text-red-400',
  debug: 'text-gray-500',
}

const LEVEL_BG: Record<PipelineLogEntry['level'], string> = {
  info: 'bg-blue-500/10',
  warn: 'bg-yellow-500/10',
  error: 'bg-red-500/10 border-l-2 border-red-500/60',
  debug: '',
}

function formatTime(iso: string): string {
  try {
    const d = new Date(iso)
    return d.toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' })
  } catch {
    return iso.slice(11, 19)
  }
}

export default function PipelineDebug({ jobId }: Props) {
  if (!import.meta.env.DEV) return null

  const [entries, setEntries] = useState<PipelineLogEntry[]>([])
  const [open, setOpen] = useState(true)
  const [levelFilter, setLevelFilter] = useState<LevelFilter>('all')
  const [expandedIdx, setExpandedIdx] = useState<number | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const fetchLogs = useCallback(async () => {
    if (!jobId) return
    try {
      const logs = await getJobLogs(jobId)
      setEntries(logs)
    } catch {
      // silently ignore — don't pollute console during pipeline
    }
  }, [jobId])

  useEffect(() => {
    if (!jobId) return
    fetchLogs()
    intervalRef.current = setInterval(fetchLogs, 2000)
    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current)
    }
  }, [jobId, fetchLogs])

  // Auto-scroll to bottom when new entries arrive
  useEffect(() => {
    if (scrollRef.current && open) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [entries.length, open])

  const filtered = levelFilter === 'all'
    ? entries
    : entries.filter((e) => e.level === levelFilter)

  const copyAll = () => {
    const text = entries
      .map((e) => `[${formatTime(e.timestamp)}] [${e.level.toUpperCase()}] [${e.stage}] ${e.message}${e.data ? ' ' + JSON.stringify(e.data) : ''}`)
      .join('\n')
    navigator.clipboard.writeText(text).catch(() => {})
  }

  const errorCount = entries.filter((e) => e.level === 'error').length
  const warnCount = entries.filter((e) => e.level === 'warn').length

  return (
    <div className="fixed bottom-16 right-4 z-[98] w-[480px] select-none">
      {/* Header bar — always visible */}
      <div
        className="flex items-center justify-between px-3 py-2 bg-[#0d0d0d]/90 backdrop-blur-sm border border-[#2a2a2a] rounded-t-lg cursor-pointer"
        onClick={() => setOpen((o) => !o)}
      >
        <div className="flex items-center gap-2">
          <span className="text-[10px] font-mono font-bold text-green-500/80 uppercase tracking-widest">
            Pipeline Debug
          </span>
          {jobId && (
            <span className="text-[9px] font-mono text-gray-600">
              {jobId.slice(-8)}
            </span>
          )}
          <span className="text-[10px] font-mono text-gray-600">{entries.length} entries</span>
          {errorCount > 0 && (
            <span className="text-[10px] font-mono text-red-400 font-bold">{errorCount} ERR</span>
          )}
          {warnCount > 0 && (
            <span className="text-[10px] font-mono text-yellow-400">{warnCount} WARN</span>
          )}
        </div>
        <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
          <button
            onClick={copyAll}
            className="text-[10px] text-gray-600 hover:text-gray-300 font-mono transition-colors px-1"
            title="Copy all logs"
          >
            copy
          </button>
          <span
            className="text-gray-600 text-sm cursor-pointer hover:text-gray-300"
            onClick={() => setOpen((o) => !o)}
          >
            {open ? '▼' : '▲'}
          </span>
        </div>
      </div>

      {open && (
        <div className="bg-[#080808]/95 backdrop-blur-sm border border-t-0 border-[#2a2a2a] rounded-b-lg flex flex-col">
          {/* Level filter tabs */}
          <div className="flex items-center gap-1 px-2 py-1.5 border-b border-[#1a1a1a]">
            {(['all', 'info', 'warn', 'error', 'debug'] as LevelFilter[]).map((lvl) => (
              <button
                key={lvl}
                onClick={() => setLevelFilter(lvl)}
                className={`px-2 py-0.5 rounded text-[10px] font-mono uppercase tracking-wider transition-colors ${
                  levelFilter === lvl
                    ? 'bg-green-500/20 text-green-400'
                    : 'text-gray-600 hover:text-gray-400'
                }`}
              >
                {lvl}
                {lvl !== 'all' && (
                  <span className="ml-1 text-[9px] opacity-60">
                    {entries.filter((e) => e.level === lvl).length}
                  </span>
                )}
              </button>
            ))}
          </div>

          {/* Log entries */}
          <div
            ref={scrollRef}
            className="overflow-y-auto max-h-[360px] font-mono"
          >
            {filtered.length === 0 ? (
              <p className="text-[11px] text-gray-700 p-3">
                {entries.length === 0
                  ? jobId ? 'Waiting for pipeline to start...' : 'No job active'
                  : 'No entries match filter'}
              </p>
            ) : (
              <div className="divide-y divide-[#111]">
                {filtered.map((entry, i) => {
                  const isExpanded = expandedIdx === i
                  const hasData = entry.data && Object.keys(entry.data).length > 0

                  return (
                    <div
                      key={i}
                      className={`px-2 py-1 ${LEVEL_BG[entry.level]} ${hasData ? 'cursor-pointer hover:bg-white/5' : ''}`}
                      onClick={() => hasData && setExpandedIdx(isExpanded ? null : i)}
                    >
                      <div className="flex items-start gap-2 text-[11px] leading-relaxed">
                        {/* Time */}
                        <span className="text-gray-700 shrink-0 w-16">{formatTime(entry.timestamp)}</span>

                        {/* Level badge */}
                        <span className={`shrink-0 w-10 font-bold ${LEVEL_COLORS[entry.level]}`}>
                          {entry.level.slice(0, 4).toUpperCase()}
                        </span>

                        {/* Stage */}
                        <span className="text-purple-400/70 shrink-0 w-24 truncate">{entry.stage}</span>

                        {/* Message */}
                        <span className={`flex-1 break-all ${entry.level === 'error' ? 'text-red-300' : 'text-gray-300'}`}>
                          {entry.message}
                          {entry.durationMs !== undefined && (
                            <span className="ml-2 text-gray-600 text-[10px]">{entry.durationMs}ms</span>
                          )}
                          {hasData && !isExpanded && (
                            <span className="ml-1 text-gray-700 text-[9px]">▶</span>
                          )}
                        </span>
                      </div>

                      {/* Expanded data */}
                      {isExpanded && hasData && (
                        <div className="mt-1 ml-[7.5rem] text-[10px] text-gray-400 bg-[#111] rounded p-2 break-all whitespace-pre-wrap">
                          {JSON.stringify(entry.data, null, 2)}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
