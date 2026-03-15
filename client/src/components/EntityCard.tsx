import { useState } from 'react'
import { ChevronDown, ChevronUp, User, MapPin, Users, Box } from 'lucide-react'
import type { Entity } from '../lib/api'

const typeConfig: Record<string, { icon: typeof User; color: string; bg: string }> = {
  character: { icon: User, color: 'text-indigo-400', bg: 'bg-indigo-500/20' },
  location: { icon: MapPin, color: 'text-emerald-400', bg: 'bg-emerald-500/20' },
  faction: { icon: Users, color: 'text-amber-400', bg: 'bg-amber-500/20' },
  prop: { icon: Box, color: 'text-rose-400', bg: 'bg-rose-500/20' },
}

export default function EntityCard({ entity }: { entity: Entity }) {
  const [expanded, setExpanded] = useState(false)
  const config = typeConfig[entity.type] || typeConfig.prop
  const Icon = config.icon
  const fieldEntries = Object.entries(entity.fields || {})

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-4 transition-all hover:border-gray-700">
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center justify-between text-left"
      >
        <div className="flex items-center gap-3">
          <div className={`p-2 rounded-lg ${config.bg}`}>
            <Icon className={`w-4 h-4 ${config.color}`} />
          </div>
          <div>
            <h4 className="font-medium text-gray-100">{entity.name}</h4>
            <div className="flex items-center gap-2 mt-0.5">
              <span className={`text-xs px-2 py-0.5 rounded-full ${config.bg} ${config.color}`}>
                {entity.type}
              </span>
              <span className="text-xs text-gray-500">
                {entity.mentions} mention{entity.mentions !== 1 ? 's' : ''}
              </span>
            </div>
          </div>
        </div>
        {fieldEntries.length > 0 && (
          expanded
            ? <ChevronUp className="w-4 h-4 text-gray-500" />
            : <ChevronDown className="w-4 h-4 text-gray-500" />
        )}
      </button>

      {expanded && fieldEntries.length > 0 && (
        <div className="mt-3 pt-3 border-t border-gray-800 space-y-2">
          {fieldEntries.map(([key, value]) => (
            <div key={key} className="flex gap-2 text-sm">
              <span className="text-gray-500 capitalize min-w-[80px]">{key}:</span>
              <span className="text-gray-300">{value}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
