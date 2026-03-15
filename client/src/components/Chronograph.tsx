import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts'
import type { ChronoThread } from '../lib/api'
import { Image } from 'lucide-react'

type ScopeLevel = 'beat' | 'episode' | 'season'

interface ChronographProps {
  threads: ChronoThread[]
  scopePath?: string
  scopeLevel?: ScopeLevel
  selectedNarratives: Set<string>
  playhead: number
  onPlayheadChange: (pos: number) => void
  onPointHover?: (position: number | null) => void
  onDrillDown?: (position: number) => void
}

const SCOPE_LABEL: Record<ScopeLevel, string> = {
  beat: 'Beat',
  episode: 'Episode',
  season: 'Season',
}

function CustomTooltip({ active, payload, label, scopeLabel }: any) {
  if (!active || !payload?.length) return null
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
      <p style={{ color: '#666', fontSize: 11, marginBottom: 6 }}>
        {scopeLabel} {label}
      </p>
      {payload.map((item: any) => {
        const pointLabel = item.payload?.[`${item.dataKey}_label`]
        return (
          <div key={item.dataKey} style={{ marginBottom: 6 }}>
            <span style={{ color: item.color, fontWeight: 700, fontSize: 12 }}>
              {item.dataKey}
            </span>
            {pointLabel && (
              <p style={{ color: '#ccc', fontSize: 12, marginTop: 2 }}>{pointLabel}</p>
            )}
            <p style={{ color: '#555', fontSize: 11 }}>intensity {item.value}</p>
          </div>
        )
      })}
    </div>
  )
}

// Render dot for each data point — glowing when selected, muted when not
function makeDotRenderer(thread: ChronoThread, isSelected: boolean, playhead: number) {
  return function DotRenderer(props: any) {
    const { cx, cy, payload } = props
    if (cx == null || cy == null) return null
    const isPlayhead = payload?.position === playhead

    if (!isSelected) {
      return <circle cx={cx} cy={cy} r={3} fill={thread.color} opacity={0.2} />
    }

    if (isPlayhead) {
      return (
        <g>
          <circle cx={cx} cy={cy} r={17} fill="#facc15" opacity={0.45} />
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
}

function makeActiveDotRenderer(thread: ChronoThread, isSelected: boolean) {
  return function ActiveDotRenderer(props: any) {
    const { cx, cy } = props
    if (cx == null || cy == null || !isSelected) return null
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

export default function Chronograph({
  threads,
  scopePath,
  scopeLevel = 'beat',
  selectedNarratives,
  playhead,
  onPlayheadChange,
  onPointHover,
  onDrillDown,
}: ChronographProps) {
  // Merge all thread data into unified position-indexed rows
  const positionSet = new Set<number>()
  threads.forEach((t) => t.data.forEach((d) => positionSet.add(d.position)))
  const positions = Array.from(positionSet).sort((a, b) => a - b)

  const chartData = positions.map((pos) => {
    const row: Record<string, number | string | undefined> = { position: pos }
    threads.forEach((t) => {
      const point = t.data.find((d) => d.position === pos)
      row[t.name] = point?.intensity ?? undefined
      if (point?.label) row[`${t.name}_label`] = point.label
    })
    return row
  })

  // Details panel text at playhead
  const playheadRow = chartData.find((d) => d.position === playhead)
  const detailsText = playheadRow
    ? threads
        .filter((t) => selectedNarratives.has(t.name))
        .map((t) => {
          const pointLabel = playheadRow[`${t.name}_label`]
          const intensity = playheadRow[t.name]
          if (intensity == null) return null
          return pointLabel
            ? `${t.name}: ${pointLabel}`
            : `${t.name}: intensity ${intensity}`
        })
        .filter(Boolean)
        .join('\n')
    : ''

  const axisLabel = SCOPE_LABEL[scopeLevel]

  if (threads.length === 0) {
    return (
      <div className="flex items-center justify-center h-80 text-gray-500">
        No chronograph data yet. Run the pipeline to generate threads.
      </div>
    )
  }

  return (
    <div className="space-y-0">
      {/* Scope breadcrumb */}
      {scopePath && (
        <p className="text-sm font-semibold text-green-500 mb-3">{scopePath}</p>
      )}

      {/* Chart area with gradient background */}
      <div className="chrono-bg rounded-xl p-4 relative">
        {/* Warm-to-cool gradient bar on left edge */}
        <div className="absolute left-0 top-0 bottom-0 w-2 rounded-l-xl bg-gradient-to-b from-orange-500 via-yellow-500 to-teal-500" />

        <div className="w-full h-[360px] pl-2">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={chartData}
              margin={{ top: 20, right: 20, left: 10, bottom: 10 }}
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
                stroke="#555"
                tick={{ fill: '#888', fontSize: 13 }}
                tickFormatter={(v) => String(v)}
                axisLine={{ stroke: '#333' }}
              />
              <YAxis domain={[0, 100]} hide />
              <Tooltip
                content={<CustomTooltip scopeLabel={axisLabel} />}
              />
              {/* Playhead vertical line */}
              <ReferenceLine x={playhead} stroke="#ef4444" strokeWidth={2} />
              {threads.map((thread) => {
                const isSelected = selectedNarratives.has(thread.name)
                return (
                  <Line
                    key={thread.name}
                    type="monotone"
                    dataKey={thread.name}
                    stroke={thread.color}
                    strokeWidth={isSelected ? 2.5 : 1}
                    strokeOpacity={isSelected ? 1 : 0.15}
                    dot={makeDotRenderer(thread, isSelected, playhead)}
                    activeDot={makeActiveDotRenderer(thread, isSelected)}
                    connectNulls
                  />
                )
              })}
            </LineChart>
          </ResponsiveContainer>
        </div>

        {/* Scope label + clickable position buttons */}
        <div className="flex items-center justify-between px-12 mt-1">
          <span className="text-sm text-gray-500 font-medium">{axisLabel}</span>
          {positions.map((p) => (
            <button
              key={p}
              onClick={() => {
                onPlayheadChange(p)
                onDrillDown?.(p)
              }}
              className={`text-sm font-medium w-8 text-center transition-colors ${
                p === playhead
                  ? 'text-red-400'
                  : 'text-gray-500 hover:text-gray-300'
              }`}
            >
              {p}
            </button>
          ))}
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
          <textarea
            key={playhead}
            className="w-full h-[140px] bg-[#111] border border-[#2a2a2a] rounded-lg p-3 text-sm text-gray-300 placeholder-gray-600 resize-none focus:outline-none focus:border-green-500/30"
            placeholder="(Type or paste here .....)"
            defaultValue={detailsText}
          />
        </div>
        <div>
          <h4 className="text-sm font-semibold text-white mb-2">Board Image</h4>
          <div className="w-full h-[140px] bg-[#111] border border-[#2a2a2a] border-dashed rounded-lg flex items-center justify-center">
            <Image className="w-10 h-10 text-gray-700" />
          </div>
        </div>
      </div>
    </div>
  )
}
