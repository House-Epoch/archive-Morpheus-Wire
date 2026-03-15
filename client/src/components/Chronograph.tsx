import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts'
import type { ChronoThread } from '../lib/api'

interface ChronographProps {
  threads: ChronoThread[]
}

export default function Chronograph({ threads }: ChronographProps) {
  // Merge all thread data into unified position-indexed rows
  const positionSet = new Set<number>()
  threads.forEach((t) => t.data.forEach((d) => positionSet.add(d.position)))
  const positions = Array.from(positionSet).sort((a, b) => a - b)

  const chartData = positions.map((pos) => {
    const row: Record<string, number | string | undefined> = { position: pos }
    threads.forEach((t) => {
      const point = t.data.find((d) => d.position === pos)
      row[t.name] = point?.intensity ?? undefined
      if (point?.label) {
        row[`${t.name}_label`] = point.label
      }
    })
    return row
  })

  if (threads.length === 0) {
    return (
      <div className="flex items-center justify-center h-80 text-gray-500">
        No chronograph data yet. Run the pipeline to generate threads.
      </div>
    )
  }

  return (
    <div className="w-full h-[480px]">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={chartData} margin={{ top: 20, right: 30, left: 10, bottom: 10 }}>
          <defs>
            <linearGradient id="intensityGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#818cf8" stopOpacity={0.3} />
              <stop offset="100%" stopColor="#818cf8" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
          <XAxis
            dataKey="position"
            stroke="#6b7280"
            label={{ value: 'Position', position: 'insideBottom', offset: -5, fill: '#9ca3af' }}
          />
          <YAxis
            domain={[0, 100]}
            stroke="#6b7280"
            label={{ value: 'Intensity', angle: -90, position: 'insideLeft', fill: '#9ca3af' }}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#111827',
              border: '1px solid #374151',
              borderRadius: '8px',
              color: '#f3f4f6',
            }}
          />
          <Legend
            wrapperStyle={{ color: '#d1d5db', paddingTop: '12px' }}
          />
          {threads.map((thread) => (
            <Line
              key={thread.name}
              type="monotone"
              dataKey={thread.name}
              stroke={thread.color}
              strokeWidth={2}
              dot={{ r: 5, fill: thread.color, stroke: '#111827', strokeWidth: 2, cursor: 'pointer' }}
              activeDot={{ r: 7, fill: thread.color, stroke: '#fff', strokeWidth: 2 }}
              connectNulls
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
