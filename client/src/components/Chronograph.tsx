import { useState, useMemo, useEffect } from 'react'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts'
import type { ChronoThread, ScopePoint } from '../lib/api'
import { getSceneBeats } from '../lib/api'
import { Image, FileText, BarChart2, Loader2 } from 'lucide-react'

type ScopeLevel = 'beat' | 'episode' | 'season'
type ViewMode = 'chart' | 'document'
type ChronoScope = 'scene' | 'beat' | 'full'

interface ChronographProps {
  threads: ChronoThread[]
  scopePath?: string
  scopeLevel?: ScopeLevel
  playhead: number
  onPlayheadChange: (pos: number) => void
  onPointHover?: (position: number | null) => void
  onDrillDown?: (position: number) => void
  pointSummary?: { title: string; summary: string } | null
  sourceId?: string
  /** Controlled mode: which thread name is active (null = all visible). */
  activeThread?: string | null
  /** Controlled mode: called when user would change selection (pass null to deselect). */
  onActiveThreadChange?: (name: string | null) => void
}

const SCOPE_LABEL: Record<ScopeLevel, string> = {
  beat: 'Beat',
  episode: 'Episode',
  season: 'Season',
}

function CustomTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null
  const pos = Number(label)
  const isScene = Number.isInteger(pos)
  const visibleItems = payload.filter((item: any) => item.value != null)
  if (!visibleItems.length) return null

  return (
    <div
      style={{
        background: '#0d0d0d',
        border: '1px solid #2a2a2a',
        borderRadius: 10,
        padding: '10px 14px',
        minWidth: 160,
        boxShadow: '0 4px 20px rgba(0,0,0,0.8)',
      }}
    >
      <p style={{ color: '#555', fontSize: 11, marginBottom: 6 }}>
        {isScene ? `Scene ${pos}` : `Beat ${pos}`}
      </p>
      {visibleItems.map((item: any) => {
        const pointLabel = item.payload?.[`${item.name}_label`]
        return (
          <div key={item.name} style={{ marginBottom: 4 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <div
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: '50%',
                  background: item.color,
                  boxShadow: `0 0 4px ${item.color}`,
                }}
              />
              <span style={{ color: item.color, fontWeight: 700, fontSize: 12 }}>
                {item.name}
              </span>
            </div>
            {pointLabel && (
              <p style={{ color: '#bbb', fontSize: 11, marginTop: 2, marginLeft: 14 }}>
                {pointLabel}
              </p>
            )}
            <p style={{ color: '#555', fontSize: 11, marginLeft: 14 }}>
              intensity {Number(item.value).toFixed(2)}
            </p>
          </div>
        )
      })}
    </div>
  )
}

function makeDotRenderer(
  thread: ChronoThread,
  activeThread: string | null,
  playhead: number,
) {
  const isFaded = activeThread !== null && activeThread !== thread.name

  return function DotRenderer(props: any) {
    const { cx, cy, payload } = props
    if (cx == null || cy == null) return null

    if (isFaded) {
      return <circle cx={cx} cy={cy} r={1.5} fill={thread.color} opacity={0.05} />
    }

    const isPlayhead = payload?.position === playhead

    if (isPlayhead) {
      return (
        <g>
          <circle cx={cx} cy={cy} r={17} fill="#facc15" opacity={0.4} />
          <circle
            cx={cx}
            cy={cy}
            r={10}
            fill={thread.color}
            stroke="#111"
            strokeWidth={2}
            style={{ filter: `drop-shadow(0 0 10px ${thread.color})` }}
          />
        </g>
      )
    }

    if (activeThread !== null) {
      // This thread is the active one — glowing dot
      return (
        <circle
          cx={cx}
          cy={cy}
          r={8}
          fill={thread.color}
          stroke="#111"
          strokeWidth={2}
          style={{ filter: `drop-shadow(0 0 6px ${thread.color})` }}
        />
      )
    }

    // No selection — medium dot
    return <circle cx={cx} cy={cy} r={4} fill={thread.color} opacity={0.5} />
  }
}

function makeActiveDotRenderer(thread: ChronoThread, activeThread: string | null) {
  const isActive = activeThread === null || activeThread === thread.name
  return function ActiveDotRenderer(props: any) {
    const { cx, cy } = props
    if (cx == null || cy == null || !isActive) return null
    return (
      <circle
        cx={cx}
        cy={cy}
        r={12}
        fill={thread.color}
        stroke="#fff"
        strokeWidth={2}
        style={{ filter: `drop-shadow(0 0 12px ${thread.color})` }}
      />
    )
  }
}

// ─── Document View ───
function DocumentView({ sourceId }: { sourceId: string }) {
  const [sceneBeats, setSceneBeats] = useState<{ scene: ScopePoint; beats: ScopePoint[] }[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    getSceneBeats(sourceId)
      .then(setSceneBeats)
      .catch(() => setSceneBeats([]))
      .finally(() => setLoading(false))
  }, [sourceId])

  if (loading) {
    return (
      <div className="flex items-center justify-center h-80 text-gray-500">
        <Loader2 className="w-5 h-5 animate-spin mr-2" />
        Loading document...
      </div>
    )
  }

  if (sceneBeats.length === 0) {
    return (
      <div className="flex items-center justify-center h-80 text-gray-500">
        No scene/beat data available. Run the pipeline first.
      </div>
    )
  }

  let beatIndex = 0

  return (
    <div
      className="overflow-y-auto rounded-xl border border-[#2a2a2a]"
      style={{ maxHeight: 'calc(100vh - 260px)' }}
    >
      {sceneBeats.map((group, si) => (
        <div key={group.scene.id}>
          {si > 0 && (
            <div className="flex items-center gap-3 px-8 py-3">
              <div className="flex-1 h-px bg-gradient-to-r from-transparent via-[#2a2a2a] to-transparent" />
              <span className="text-[11px] text-gray-600 font-medium tracking-wide uppercase">
                {group.scene.title ?? `Scene ${si + 1}`}
              </span>
              <div className="flex-1 h-px bg-gradient-to-r from-transparent via-[#2a2a2a] to-transparent" />
            </div>
          )}
          {si === 0 && (
            <div className="px-8 pt-5 pb-2">
              <span className="text-[11px] text-gray-600 font-medium tracking-wide uppercase">
                {group.scene.title ?? 'Scene 1'}
              </span>
            </div>
          )}
          {group.beats.map((beat) => {
            const idx = beatIndex++
            const isEven = idx % 2 === 0
            return (
              <div
                key={beat.id}
                style={{
                  backgroundColor: isEven ? '#0a0f0a' : '#0a0a0a',
                  padding: '20px 32px',
                  lineHeight: '1.75',
                }}
              >
                {beat.title && (
                  <h5
                    style={{
                      fontSize: 13,
                      fontWeight: 600,
                      color: '#555',
                      marginBottom: 6,
                      fontFamily:
                        'ui-monospace, "Cascadia Code", "Source Code Pro", Menlo, monospace',
                      letterSpacing: '0.02em',
                    }}
                  >
                    {beat.title}
                  </h5>
                )}
                <p
                  style={{
                    fontSize: 14,
                    color: '#b0b0b0',
                    fontFamily:
                      'ui-monospace, "Cascadia Code", "Source Code Pro", Menlo, monospace',
                    margin: 0,
                  }}
                >
                  {beat.summary || '(No summary)'}
                </p>
              </div>
            )
          })}
          {group.beats.length === 0 && (
            <div
              style={{
                backgroundColor: beatIndex++ % 2 === 0 ? '#0a0f0a' : '#0a0a0a',
                padding: '20px 32px',
                lineHeight: '1.75',
              }}
            >
              <p
                style={{
                  fontSize: 14,
                  color: '#b0b0b0',
                  fontFamily:
                    'ui-monospace, "Cascadia Code", "Source Code Pro", Menlo, monospace',
                  margin: 0,
                }}
              >
                {group.scene.summary || '(No content for this scene)'}
              </p>
            </div>
          )}
        </div>
      ))}
    </div>
  )
}

export default function Chronograph({
  threads,
  scopePath,
  scopeLevel = 'beat',
  playhead,
  onPlayheadChange,
  onPointHover,
  onDrillDown,
  pointSummary,
  sourceId,
  activeThread: activeThreadProp,
  onActiveThreadChange,
}: ChronographProps) {
  const [viewMode, setViewMode] = useState<ViewMode>('chart')
  const [scope, setScope] = useState<ChronoScope>('beat')
  const [internalActiveThread, setInternalActiveThread] = useState<string | null>(null)

  // Controlled vs uncontrolled: if prop is provided, use it; otherwise use internal state
  const isControlled = activeThreadProp !== undefined
  const activeThread = isControlled ? activeThreadProp : internalActiveThread
  function setActiveThread(name: string | null) {
    if (isControlled) {
      onActiveThreadChange?.(name)
    } else {
      setInternalActiveThread(name)
    }
  }

  // Per-thread lookup maps: threadName → (position → ChronoPoint)
  const threadMaps = useMemo(
    () =>
      new Map(
        threads.map((t) => [t.name, new Map(t.data.map((p) => [p.position, p]))]),
      ),
    [threads],
  )

  // All unique positions across every thread
  const allPositions = useMemo(() => {
    const set = new Set<number>()
    threads.forEach((t) => t.data.forEach((d) => set.add(d.position)))
    return Array.from(set).sort((a, b) => a - b)
  }, [threads])

  // Scope-filtered positions
  const scopedPositions = useMemo(() => {
    if (scope === 'scene') return allPositions.filter((p) => Number.isInteger(p))
    return allPositions
  }, [allPositions, scope])

  // Integer positions only — used as XAxis ticks
  const integerPositions = useMemo(
    () => scopedPositions.filter((p) => Number.isInteger(p)),
    [scopedPositions],
  )

  // Chart data: just position + label fields (intensities come from per-thread dataKey functions)
  const chartData = useMemo(
    () =>
      scopedPositions.map((pos) => {
        const row: Record<string, any> = { position: pos }
        threads.forEach((t) => {
          const point = threadMaps.get(t.name)?.get(pos)
          if (point?.label) row[`${t.name}_label`] = point.label
        })
        return row
      }),
    [scopedPositions, threads, threadMaps],
  )

  // Details panel text at playhead
  const activeForDetails = activeThread
    ? threads.filter((t) => t.name === activeThread)
    : threads

  const playheadRow = chartData.find((d) => d.position === playhead)
  const detailsText = playheadRow
    ? activeForDetails
        .map((t) => {
          const point = threadMaps.get(t.name)?.get(playhead)
          if (!point) return null
          const label = playheadRow[`${t.name}_label`]
          return label ? `${t.name}: ${label}` : `${t.name}: intensity ${point.intensity}`
        })
        .filter(Boolean)
        .join('\n')
    : ''

  if (threads.length === 0 && viewMode === 'chart') {
    return (
      <div className="flex items-center justify-center h-80 text-gray-500">
        No chronograph data yet. Run the pipeline to generate threads.
      </div>
    )
  }

  return (
    <div className="space-y-0">
      {/* Top bar: breadcrumb | scope controls | view toggle */}
      <div className="flex items-center justify-between mb-3">
        {scopePath ? (
          <p className="text-sm font-semibold text-green-500">{scopePath}</p>
        ) : (
          <div />
        )}

        <div className="flex items-center gap-2">
          {/* Scope toggle */}
          <div className="flex items-center gap-1 bg-[#111] rounded-lg border border-[#2a2a2a] p-0.5">
            {(['scene', 'beat', 'full'] as ChronoScope[]).map((s) => (
              <button
                key={s}
                onClick={() => setScope(s)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium capitalize transition-colors ${
                  scope === s
                    ? 'bg-green-500/15 text-green-400'
                    : 'text-gray-500 hover:text-gray-300'
                }`}
              >
                {s.charAt(0).toUpperCase() + s.slice(1)}
              </button>
            ))}
          </div>

          {/* View toggle */}
          <div className="flex items-center gap-1 bg-[#111] rounded-lg border border-[#2a2a2a] p-0.5">
            <button
              onClick={() => setViewMode('chart')}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                viewMode === 'chart'
                  ? 'bg-green-500/15 text-green-400'
                  : 'text-gray-500 hover:text-gray-300'
              }`}
            >
              <BarChart2 className="w-3.5 h-3.5" />
              Chart
            </button>
            <button
              onClick={() => setViewMode('document')}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                viewMode === 'document'
                  ? 'bg-green-500/15 text-green-400'
                  : 'text-gray-500 hover:text-gray-300'
              }`}
            >
              <FileText className="w-3.5 h-3.5" />
              Document
            </button>
          </div>
        </div>
      </div>

      {viewMode === 'document' ? (
        sourceId ? (
          <DocumentView sourceId={sourceId} />
        ) : (
          <div className="flex items-center justify-center h-80 text-gray-500">
            No source loaded for document view.
          </div>
        )
      ) : (
        <>
          {/* Chart area with gradient background */}
          <div className="chrono-bg rounded-xl p-4 relative">
            {/* Warm-to-cool gradient bar on left edge */}
            <div className="absolute left-0 top-0 bottom-0 w-2 rounded-l-xl bg-gradient-to-b from-orange-500 via-yellow-500 to-teal-500" />

            <div className="w-full h-[360px] pl-2">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={chartData}
                  margin={{ top: 20, right: 20, left: 4, bottom: 10 }}
                  onClick={(e: any) => {
                    if (e?.activeLabel != null) {
                      const pos = Number(e.activeLabel)
                      onPlayheadChange(pos)
                      onDrillDown?.(pos)
                    }
                  }}
                  onMouseMove={(e: any) => {
                    if (e?.activeLabel != null) onPointHover?.(Number(e.activeLabel))
                  }}
                  onMouseLeave={() => onPointHover?.(null)}
                >
                  <XAxis
                    dataKey="position"
                    stroke="#444"
                    tick={{ fill: '#666', fontSize: 12 }}
                    ticks={integerPositions}
                    tickFormatter={(v) => String(v)}
                    axisLine={{ stroke: '#333' }}
                    tickLine={{ stroke: '#333' }}
                  />
                  <YAxis
                    domain={[0.1, 1.5]}
                    ticks={[0.25, 0.5, 0.75, 1.0]}
                    stroke="#333"
                    tick={{ fill: '#555', fontSize: 11 }}
                    axisLine={{ stroke: '#333' }}
                    tickLine={{ stroke: '#333' }}
                    tickFormatter={(v) => v.toFixed(2)}
                    width={40}
                  />
                  <Tooltip content={<CustomTooltip />} />
                  {/* White playhead */}
                  <ReferenceLine
                    x={playhead}
                    stroke="#ffffff"
                    strokeWidth={2}
                    strokeOpacity={0.55}
                  />
                  {threads.map((thread) => {
                    const tMap = threadMaps.get(thread.name)!
                    const isFaded =
                      activeThread !== null && activeThread !== thread.name

                    return (
                      <Line
                        key={thread.name}
                        type="monotone"
                        // Each thread independently looks up its own data — no null gaps
                        dataKey={(d: any) => {
                          const pt = tMap.get(d.position)
                          return pt ? pt.intensity : null
                        }}
                        name={thread.name}
                        stroke={thread.color}
                        strokeWidth={isFaded ? 0.5 : activeThread !== null ? 3 : 2.5}
                        strokeOpacity={isFaded ? 0.04 : activeThread !== null ? 1 : 0.7}
                        connectNulls
                        dot={makeDotRenderer(thread, activeThread, playhead)}
                        activeDot={makeActiveDotRenderer(thread, activeThread)}
                        isAnimationActive={false}
                      />
                    )
                  })}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Drag handle */}
          <div className="flex justify-center py-2">
            <div className="w-12 h-1 rounded-full bg-gray-700" />
          </div>

          {/* Details panel */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <h4 className="text-sm font-semibold text-green-500 mb-2">
                Details &gt; {scopePath || 'Season 1 > Episode 1'}
              </h4>
              {pointSummary ? (
                <div className="w-full h-[140px] bg-[#111] border border-[#2a2a2a] rounded-lg p-3 overflow-y-auto">
                  <p className="text-sm font-medium text-white mb-1">{pointSummary.title}</p>
                  <p className="text-xs text-gray-400 leading-relaxed">
                    {pointSummary.summary}
                  </p>
                  {detailsText && (
                    <p className="text-xs text-gray-600 mt-2 pt-2 border-t border-[#2a2a2a] whitespace-pre-wrap">
                      {detailsText}
                    </p>
                  )}
                </div>
              ) : (
                <textarea
                  key={playhead}
                  className="w-full h-[140px] bg-[#111] border border-[#2a2a2a] rounded-lg p-3 text-sm text-gray-300 placeholder-gray-600 resize-none focus:outline-none focus:border-green-500/30"
                  placeholder="(Type or paste here .....)"
                  defaultValue={detailsText}
                />
              )}
            </div>
            <div>
              <h4 className="text-sm font-semibold text-white mb-2">Board Image</h4>
              <div className="w-full h-[140px] bg-[#111] border border-[#2a2a2a] border-dashed rounded-lg flex items-center justify-center">
                <Image className="w-10 h-10 text-gray-700" />
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
