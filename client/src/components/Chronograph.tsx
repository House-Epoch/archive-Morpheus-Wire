import React, { useState, useMemo, useEffect } from 'react'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts'
import type { ChronoThread, CP2Container, ScopePoint, BeatShot } from '../lib/api'
import { getSceneBeats, getBeatShots, generateBeatShot } from '../lib/api'
import { Camera, Image, Loader2, AlignJustify } from 'lucide-react'
import type { ProjectType } from '../lib/scope-labels'
import { getScopeLabels } from '../lib/scope-labels'

type ScopeLevel = 'beat' | 'episode' | 'season'
type ChronoScope = 'scene' | 'beat' | 'full'
type ViewMode = 'chart' | 'document' | 'analytics' | 'swimlane'

// Maps scope button index (0–3) to the internal ChronoScope filter
// 0=cp3/Series: integer scene positions (flat)
// 1=cp2/Season: integer scene positions (CP2-grouped)
// 2=cp1/Episode: integer scene positions (episode-level grain)
// 3=gp1/Scene: beat positions scoped to active scene (Math.floor(p) === Math.floor(playhead))
const SCOPE_IDX_TO_CHRONO: ChronoScope[] = ['scene', 'scene', 'scene', 'beat']

interface ChronographProps {
  threads: ChronoThread[]
  /** CP2 volume containers (Seasons / Acts / Issues) — outermost grouping. */
  cp2Containers?: CP2Container[]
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
  /** Medium-polymorphic project type (e.g. 'series', 'feature'). */
  projectType?: ProjectType
  /** Override scope button labels derived from SCOPE_LABELS. */
  labels?: { cp3: string; cp2: string; cp1: string; gp1: string }
  /** Called when the user clicks the Script View button (optional — defaults to in-component document view). */
  onScriptView?: () => void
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

// ─── Bounce Analytics Panel — ◈BOUNCE + ◈CONV ───
// Computes and visualises bounce health, convergence peaks, and episode boundary suggestions.
function BounceAnalyticsPanel({
  threads,
  allPositions,
  cp2Containers,
}: {
  threads: ChronoThread[]
  allPositions: number[]
  cp2Containers?: CP2Container[]
}) {
  // Scene-level positions only (integer)
  const scenePositions = allPositions.filter((p) => Number.isInteger(p)).sort((a, b) => a - b)
  if (scenePositions.length === 0) {
    return <div className="text-gray-600 text-sm text-center py-8">No scene data for analytics.</div>
  }

  const INTENSITY_THRESHOLD = 0.3
  const PEAK_THRESHOLD = 0.6

  // ── Thread Activity ── which threads are globally active/silent
  const threadActivity = threads.map((t) => {
    const sceneData = t.data.filter((d) => Number.isInteger(d.position))
    const avg = sceneData.length > 0 ? sceneData.reduce((s, d) => s + d.intensity, 0) / sceneData.length : 0
    const maxI = sceneData.length > 0 ? Math.max(...sceneData.map((d) => d.intensity)) : 0
    const active = sceneData.length > 0 && avg > INTENSITY_THRESHOLD
    return { name: t.name, color: t.color, avg, maxIntensity: maxI, active, sceneCount: sceneData.length }
  })
  const silentThreads = threadActivity.filter((t) => !t.active)
  const activeCount = threadActivity.filter((t) => t.active).length

  // ── Convergence Map ── per scene: how many threads are active (have a point)
  const convergenceByScene = scenePositions.map((pos) => {
    const active = threads.filter((t) => {
      const pt = t.data.find((d) => d.position === pos)
      return pt && pt.intensity > INTENSITY_THRESHOLD
    })
    const isPeak = active.filter((t) => {
      const pt = t.data.find((d) => d.position === pos)
      return pt && pt.intensity >= PEAK_THRESHOLD
    })
    return { pos, activeCount: active.length, peakCount: isPeak.length, threads: active.map((t) => t.name) }
  })

  const maxConv = Math.max(...convergenceByScene.map((c) => c.activeCount), 1)
  const simultaneousPeaks = convergenceByScene.filter((c) => c.peakCount >= 2)

  // ── Convergence-based episode suggestions (◈CONV) ──
  // Kernel-smooth convergence density, then find local maxima as episode centres.
  // Suggest N episodes based on smoothed density peaks with minimum spacing.
  const WINDOW = 3
  const smoothed = convergenceByScene.map((c, i) => {
    const slice = convergenceByScene.slice(Math.max(0, i - WINDOW), Math.min(convergenceByScene.length, i + WINDOW + 1))
    const avg = slice.reduce((s, x) => s + x.activeCount, 0) / slice.length
    return { pos: c.pos, smoothed: avg }
  })

  const MIN_SPACING = Math.max(3, Math.floor(scenePositions.length / 8))
  const episodeSuggestions: number[] = []
  for (let i = 1; i < smoothed.length - 1; i++) {
    const isLocalMax = smoothed[i].smoothed >= smoothed[i - 1].smoothed && smoothed[i].smoothed >= smoothed[i + 1].smoothed
    if (isLocalMax && smoothed[i].smoothed >= (maxConv * 0.45)) {
      const tooClose = episodeSuggestions.some((s) => Math.abs(s - smoothed[i].pos) < MIN_SPACING)
      if (!tooClose) episodeSuggestions.push(smoothed[i].pos)
    }
  }

  // ── Overcrowded sections: positions where >60% of threads are simultaneously active
  const overcrowded = convergenceByScene.filter((c) => c.activeCount > Math.ceil(activeCount * 0.6) && activeCount > 1)

  return (
    <div className="space-y-6 text-sm">
      {/* ── Thread Health ── */}
      <section>
        <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-widest mb-3">Thread Health</h4>
        <div className="space-y-2">
          {threadActivity.map((t) => (
            <div key={t.name} className="flex items-center gap-3">
              <div className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: t.color }} />
              <span className="text-gray-400 w-32 truncate text-xs">{t.name}</span>
              <div className="flex-1 h-1.5 bg-[#1a1a1a] rounded-full overflow-hidden">
                <div
                  className="h-full rounded-full"
                  style={{ width: `${Math.min(100, t.avg * 100)}%`, backgroundColor: t.active ? t.color : '#333' }}
                />
              </div>
              <span className="text-xs w-10 text-right" style={{ color: t.active ? t.color : '#444' }}>
                {t.active ? `${(t.avg * 100).toFixed(0)}%` : 'silent'}
              </span>
            </div>
          ))}
        </div>
        {silentThreads.length > 0 && (
          <p className="text-[11px] text-amber-600 mt-2">
            ⚠ {silentThreads.length} silent thread{silentThreads.length > 1 ? 's' : ''}: {silentThreads.map((t) => t.name).join(', ')}
          </p>
        )}
      </section>

      {/* ── Convergence Density Bar ── */}
      <section>
        <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-widest mb-3">
          Convergence Density
          <span className="ml-2 text-gray-600 font-normal normal-case">how many threads intersect per scene</span>
        </h4>
        <div className="flex items-end gap-px h-16 w-full">
          {convergenceByScene.map((c) => {
            const height = maxConv > 0 ? (c.activeCount / maxConv) * 100 : 0
            const isEpisodeSuggestion = episodeSuggestions.includes(c.pos)
            const isOvercrowded = c.activeCount > Math.ceil(activeCount * 0.6) && activeCount > 1
            return (
              <div
                key={c.pos}
                className="flex-1 relative"
                style={{ height: `${height}%`, minHeight: 2 }}
                title={`Scene ${c.pos}: ${c.activeCount} threads`}
              >
                <div
                  className="w-full h-full rounded-sm"
                  style={{
                    backgroundColor: isOvercrowded ? '#f59e0b' : isEpisodeSuggestion ? '#22c55e' : '#2a4a2a',
                    opacity: 0.7 + (height / 100) * 0.3,
                  }}
                />
                {isEpisodeSuggestion && (
                  <div className="absolute -top-1 left-1/2 -translate-x-1/2 w-0.5 h-2 bg-green-400" />
                )}
              </div>
            )
          })}
        </div>
        <div className="flex justify-between text-[10px] text-gray-700 mt-1">
          <span>Scene {scenePositions[0]}</span>
          <span className="flex items-center gap-3">
            <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-green-700 inline-block" /> episode peak</span>
            <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-amber-500 inline-block" /> overcrowded</span>
          </span>
          <span>Scene {scenePositions[scenePositions.length - 1]}</span>
        </div>
      </section>

      {/* ── Simultaneous Peaks ── */}
      {simultaneousPeaks.length > 0 && (
        <section>
          <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-widest mb-2">Simultaneous Peaks</h4>
          <div className="flex flex-wrap gap-2">
            {simultaneousPeaks.slice(0, 12).map((c) => (
              <div key={c.pos} className="px-2 py-1 rounded bg-[#1a1a1a] border border-[#2a2a2a] text-xs">
                <span className="text-green-400 font-mono">S{c.pos}</span>
                <span className="text-gray-600 ml-1">{c.peakCount} peaks</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* ── CONV: Episode Boundary Suggestions ── */}
      {episodeSuggestions.length > 0 && (
        <section>
          <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-widest mb-2">
            Convergence Episodes
            <span className="ml-2 text-gray-600 font-normal normal-case">suggested episode centres by thread density</span>
          </h4>
          <div className="flex flex-wrap gap-2">
            {episodeSuggestions.map((pos, i) => {
              const container = cp2Containers?.find((c) => pos >= c.startPosition && pos <= c.endPosition)
              return (
                <div key={pos} className="px-3 py-1.5 rounded-lg bg-green-600/10 border border-green-700/30 text-xs">
                  <span className="text-green-400 font-semibold">Ep {i + 1}</span>
                  <span className="text-gray-500 ml-1.5">~Scene {pos}</span>
                  {container && <span className="text-gray-700 ml-1.5">({container.label})</span>}
                </div>
              )
            })}
          </div>
          <p className="text-[11px] text-gray-700 mt-2">
            These scenes have the highest cross-thread convergence and are natural episode climax points.
          </p>
        </section>
      )}
    </div>
  )
}

// ─── Document View ───
function DocumentView({ sourceId }: { sourceId: string }) {
  const [sceneBeats, setSceneBeats] = useState<{ scene: ScopePoint; beats: ScopePoint[] }[]>([])
  const [loading, setLoading] = useState(true)
  const [sceneBeatError, setSceneBeatError] = useState<string | null>(null)
  // beatShots: beatId → array of image URLs fetched on mount
  const [beatShots, setBeatShots] = useState<Record<string, string[]>>({})
  // generating: beatId → true while POST is in-flight
  const [generating, setGenerating] = useState<Record<string, boolean>>({})

  useEffect(() => {
    setLoading(true)
    setSceneBeatError(null)
    getSceneBeats(sourceId)
      .then((data) => {
        setSceneBeatError(null)
        setSceneBeats(data)
        // Fetch existing beat shots for all beats (read-only, user-triggered generation is separate)
        const allBeats = data.flatMap((g) => g.beats)
        Promise.all(
          allBeats.map((beat) =>
            getBeatShots(beat.id)
              .then((shots) => ({
                beatId: beat.id,
                urls: shots
                  .filter((s) => s.status === 'complete' && s.imageUrl)
                  .map((s) => s.imageUrl as string),
              }))
              .catch(() => ({ beatId: beat.id, urls: [] })),
          ),
        ).then((results) => {
          const map: Record<string, string[]> = {}
          results.forEach(({ beatId, urls }) => {
            if (urls.length > 0) map[beatId] = urls
          })
          setBeatShots(map)
        })
      })
      .catch((err) => {
        console.error('[ScriptView] getSceneBeats failed:', err)
        setSceneBeatError(err?.message ?? 'Failed to load scenes')
        setSceneBeats([])
      })
      .finally(() => setLoading(false))
  }, [sourceId])

  function handleGenerateBeatShot(beat: ScopePoint) {
    const beatId = beat.id
    if (generating[beatId]) return
    // Auto-compose prompt from beat title + summary (strictly user-triggered — ◈SBD-BS)
    const prompt = [beat.title, beat.summary].filter(Boolean).join('. ') || 'cinematic film still'
    setGenerating((prev) => ({ ...prev, [beatId]: true }))
    generateBeatShot(sourceId, beatId, prompt)
      .then((shot: BeatShot) => {
        if (shot.imageUrl) {
          setBeatShots((prev) => ({
            ...prev,
            [beatId]: [...(prev[beatId] ?? []), shot.imageUrl as string],
          }))
        }
      })
      .catch(() => {
        // silently clear spinner on error — user can retry
      })
      .finally(() => {
        setGenerating((prev) => ({ ...prev, [beatId]: false }))
      })
  }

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
      <div className="flex flex-col items-center justify-center h-80 gap-2 text-gray-500">
        {sceneBeatError ? (
          <>
            <span className="text-sm font-medium text-red-400">Could not load script. Try refreshing.</span>
            <span className="text-xs text-red-700 max-w-xs text-center break-words">{sceneBeatError}</span>
          </>
        ) : (
          <>
            <span className="text-sm font-medium text-gray-400">No scenes found.</span>
            <span className="text-xs text-gray-600">Run <span className="text-gray-400 font-semibold">Update Project</span> to re-extract your script. Your script has not been lost.</span>
          </>
        )}
      </div>
    )
  }

  let beatIndex = 0

  return (
    <div
      className="overflow-y-auto rounded-xl border border-[#2a2a2a]"
      style={{ maxHeight: 'calc(100vh - 260px)' }}
    >
      {sceneBeats.map((group, si) => {
        const groupIdx = beatIndex++
        const isGroupEven = groupIdx % 2 === 0
        return (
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
            const isEven = isGroupEven
            const isGenerating = !!generating[beat.id]
            const shots = beatShots[beat.id] ?? []
            return (
              <div
                key={beat.id}
                style={{
                  backgroundColor: isEven ? '#0a0f0a' : '#0a0a0a',
                  padding: '20px 32px',
                  lineHeight: '1.75',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
                  <div style={{ flex: 1 }}>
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
                  {/* Generate Beat Shot button — user-triggered only (◈SBD-BS) */}
                  <button
                    onClick={() => handleGenerateBeatShot(beat)}
                    disabled={isGenerating}
                    title="Generate Beat Shot"
                    style={{
                      flexShrink: 0,
                      display: 'flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: '4px 8px',
                      borderRadius: 6,
                      border: '1px solid #2a2a2a',
                      backgroundColor: 'transparent',
                      color: isGenerating ? '#444' : '#666',
                      cursor: isGenerating ? 'default' : 'pointer',
                      fontSize: 11,
                      fontFamily: 'ui-monospace, "Cascadia Code", "Source Code Pro", Menlo, monospace',
                      transition: 'color 0.15s, border-color 0.15s',
                    }}
                    onMouseEnter={(e) => {
                      if (!isGenerating) (e.currentTarget as HTMLButtonElement).style.color = '#aaa'
                    }}
                    onMouseLeave={(e) => {
                      if (!isGenerating) (e.currentTarget as HTMLButtonElement).style.color = '#666'
                    }}
                  >
                    {isGenerating ? (
                      <Loader2 style={{ width: 13, height: 13 }} className="animate-spin" />
                    ) : (
                      <Camera style={{ width: 13, height: 13 }} />
                    )}
                  </button>
                </div>
                {/* Beat shot thumbnails — populated after generation or on mount if shots exist */}
                {shots.length > 0 && (
                  <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
                    {shots.map((url, i) => (
                      <img
                        key={i}
                        src={url}
                        alt={`Beat shot ${i + 1}`}
                        style={{
                          width: 120,
                          height: 68,
                          objectFit: 'cover',
                          borderRadius: 4,
                          border: '1px solid #2a2a2a',
                        }}
                      />
                    ))}
                  </div>
                )}
              </div>
            )
          })}
          {group.beats.length === 0 && (
            <div
              style={{
                backgroundColor: isGroupEven ? '#0a0f0a' : '#0a0a0a',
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
        )
      })}
    </div>
  )
}

export default function Chronograph({
  threads,
  cp2Containers,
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
  projectType,
  labels,
  onScriptView,
}: ChronographProps) {
  const [viewMode, setViewMode] = useState<ViewMode>('chart')
  // activeScopeIdx: 0=cp3, 1=cp2, 2=cp1, 3=gp1
  const [activeScopeIdx, setActiveScopeIdx] = useState(2)
  const scope: ChronoScope = SCOPE_IDX_TO_CHRONO[activeScopeIdx] ?? 'beat'

  // Resolved scope button labels (fallback to generic names if labels not provided)
  const effectiveLabels = labels ?? (projectType ? getScopeLabels(projectType) : { cp3: 'Series', cp2: 'Season', cp1: 'Episode', gp1: 'Scene', gp2: 'Beat', gp3: 'Event Point' })
  const scopeButtonLabels = [effectiveLabels.cp3, effectiveLabels.cp2, effectiveLabels.cp1, effectiveLabels.gp1, 'Script View']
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
    if (scope === 'beat') {
      // Scene scope (gp1): show beat-level detail scoped to the active scene's position range.
      // Beats belong to scene N when Math.floor(beat.position) === N.
      const activeScene = Math.floor(playhead)
      return allPositions.filter((p) => Math.floor(p) === activeScene)
    }
    return allPositions
  }, [allPositions, scope, playhead])

  // Integer positions only — used as XAxis ticks at scene-level scopes
  const integerPositions = useMemo(
    () => scopedPositions.filter((p) => Number.isInteger(p)),
    [scopedPositions],
  )

  // Beat scope shows all positions as ticks so fractional beat labels are visible on the axis.
  // Other scopes show integer-only ticks.
  const xAxisTicks = useMemo(
    () => (scope === 'beat' ? scopedPositions : integerPositions),
    [scope, scopedPositions, integerPositions],
  )

  // ◈OUI-21: Which scope button indices have populated data
  const availableScopeIndices = useMemo(() => {
    const avail = new Set<number>()
    // idx 0 (cp3): any integer scene positions exist
    if (allPositions.some((p) => Number.isInteger(p))) avail.add(0)
    // idx 1 (cp2): CP2 containers are present
    if (cp2Containers && cp2Containers.length > 0) avail.add(1)
    // idx 2 (cp1/Episode): scene-level (integer) positions exist
    if (allPositions.some((p) => Number.isInteger(p))) avail.add(2)
    // idx 3 (gp1/Scene): beat-level (non-integer) positions exist — fractal zoom
    if (allPositions.some((p) => !Number.isInteger(p))) avail.add(3)
    // Script View (last button) always available
    avail.add(scopeButtonLabels.length - 1)
    return avail
  }, [allPositions, cp2Containers, scopeButtonLabels.length])

  // Auto-correct activeScopeIdx when current selection has no data
  useEffect(() => {
    if (!availableScopeIndices.has(activeScopeIdx)) {
      const fallback = [3, 2, 1, 0].find((i) => availableScopeIndices.has(i))
      if (fallback !== undefined) setActiveScopeIdx(fallback)
    }
  }, [availableScopeIndices, activeScopeIdx])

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
      <div className="flex flex-col items-center justify-center h-80 gap-3 text-center">
        <span className="text-4xl">📜</span>
        <p className="text-gray-400 text-sm font-medium">No narrative threads yet</p>
        <p className="text-gray-600 text-xs max-w-xs">
          Upload a source and run the pipeline to extract story structure, character arcs, and plot threads.
        </p>
        <p className="text-gray-700 text-[11px]">
          Switch to Timeline view above to manually chart your story's events.
        </p>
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
          {/* Scope toggle — medium-polymorphic labels */}
          <div className="flex items-center gap-1 bg-[#111] rounded-lg border border-[#2a2a2a] p-0.5">
            {scopeButtonLabels.map((label, idx) => {
              if (!availableScopeIndices.has(idx)) return null
              const isScriptView = idx === scopeButtonLabels.length - 1
              const isActive = isScriptView
                ? viewMode === 'document'
                : activeScopeIdx === idx && viewMode === 'chart'
              return (
                <button
                  key={label}
                  onClick={() => {
                    if (isScriptView) {
                      if (onScriptView) {
                        onScriptView()
                      } else {
                        setViewMode('document')
                      }
                    } else {
                      setActiveScopeIdx(idx)
                      setViewMode('chart')
                    }
                  }}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                    isActive
                      ? 'bg-green-500/15 text-green-400'
                      : 'text-gray-500 hover:text-gray-300'
                  }`}
                >
                  {label}
                </button>
              )
            })}
          </div>

          {/* Swim Lane View toggle */}
          <button
            onClick={() => setViewMode((v) => v === 'swimlane' ? 'chart' : 'swimlane')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors border ${
              viewMode === 'swimlane'
                ? 'bg-cyan-500/15 text-cyan-400 border-cyan-700/40'
                : 'text-gray-600 hover:text-gray-300 border-[#2a2a2a] bg-[#111]'
            }`}
          >
            <AlignJustify className="h-3 w-3" />
            Swim Lane
          </button>

          {/* Bounce Analytics toggle (◈BOUNCE + ◈CONV) */}
          <button
            onClick={() => setViewMode((v) => v === 'analytics' ? 'chart' : 'analytics')}
            className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors border ${
              viewMode === 'analytics'
                ? 'bg-amber-500/15 text-amber-400 border-amber-700/40'
                : 'text-gray-600 hover:text-gray-300 border-[#2a2a2a] bg-[#111]'
            }`}
          >
            Bounce
          </button>
        </div>
      </div>

      {viewMode === 'analytics' ? (
        <BounceAnalyticsPanel
          threads={threads}
          allPositions={allPositions}
          cp2Containers={cp2Containers}
        />
      ) : viewMode === 'document' ? (
        sourceId ? (
          <DocumentView sourceId={sourceId} />
        ) : (
          <div className="flex items-center justify-center h-80 text-gray-500">
            No source loaded for document view.
          </div>
        )
      ) : viewMode === 'swimlane' ? (
        <SwimlanePanel threads={threads} cp2Containers={cp2Containers ?? []} />
      ) : (
        <>
          {/* Single unified chart — all threads on one graph */}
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
                    ticks={xAxisTicks}
                    tickFormatter={(v) => Number.isInteger(Number(v)) ? String(v) : Number(v).toFixed(1)}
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
                  {/* CP2 container boundary markers (Seasons/Acts/Issues) */}
                  {cp2Containers?.map((container) => (
                    <ReferenceLine
                      key={`cp2-${container.id}`}
                      x={container.startPosition}
                      stroke="#86efac"
                      strokeWidth={1}
                      strokeOpacity={0.25}
                      strokeDasharray="4 4"
                      label={{
                        value: container.label,
                        position: 'top',
                        fill: '#86efac',
                        fontSize: 10,
                        fontWeight: 600,
                        opacity: 0.6,
                      }}
                    />
                  ))}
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
              <div className="w-full h-[140px] bg-[#111] border border-[#2a2a2a] rounded-lg p-3 overflow-y-auto">
                {pointSummary ? (
                  <>
                    <p className="text-sm font-medium text-white mb-1">{pointSummary.title}</p>
                    {pointSummary.summary ? (
                      <p className="text-xs text-gray-400 leading-relaxed">{pointSummary.summary}</p>
                    ) : (
                      <p className="text-xs text-gray-600 italic">(summary not yet available — run pipeline to generate)</p>
                    )}
                    {detailsText && (
                      <p className="text-xs text-gray-600 mt-2 pt-2 border-t border-[#2a2a2a] whitespace-pre-wrap">
                        {detailsText}
                      </p>
                    )}
                  </>
                ) : (
                  <>
                    {detailsText ? (
                      <p className="text-xs text-gray-600 whitespace-pre-wrap">{detailsText}</p>
                    ) : null}
                    <p className="text-xs text-gray-600 italic mt-1">(summary not yet available — run pipeline to generate)</p>
                  </>
                )}
              </div>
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

// ── Swim Lane Panel (embedded in Chronograph) ─────────────────────────────

function SwimlanePanel({
  threads,
  cp2Containers,
}: {
  threads: ChronoThread[]
  cp2Containers: CP2Container[]
}) {
  const [hoveredPoint, setHoveredPoint] = React.useState<{
    threadName: string; label: string; intensity: number; position: number
  } | null>(null)

  const activeThreads = threads.filter((t) => t.data.length > 0)

  if (activeThreads.length === 0) {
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
