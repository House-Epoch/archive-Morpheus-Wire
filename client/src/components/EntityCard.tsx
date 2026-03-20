import { useState } from 'react'
import { ChevronDown, ChevronUp, User, MapPin, Users, Box } from 'lucide-react'
import type { Entity } from '../lib/api'

const typeConfig: Record<string, { icon: typeof User; color: string; border: string }> = {
  character: { icon: User, color: 'text-green-400', border: 'border-green-500/30' },
  location: { icon: MapPin, color: 'text-orange-400', border: 'border-orange-500/30' },
  faction: { icon: Users, color: 'text-purple-400', border: 'border-purple-500/30' },
  prop: { icon: Box, color: 'text-yellow-400', border: 'border-yellow-500/30' },
}

export default function EntityCard({ entity }: { entity: Entity }) {
  const [expanded, setExpanded] = useState(false)
  const config = typeConfig[entity.entityType] || typeConfig.prop
  const Icon = config.icon
  const fieldEntries = Object.entries(entity.fields || {})

  return (
    <div className={`bg-[#111] border ${config.border} rounded-xl p-4 transition-all hover:border-gray-600`}>
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center justify-between text-left"
      >
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-[#1a1a1a]">
            <Icon className={`w-4 h-4 ${config.color}`} />
          </div>
          <div>
            <h4 className="font-medium text-white">{entity.name}</h4>
            <div className="flex items-center gap-2 mt-0.5">
              <span className={`text-xs px-2 py-0.5 rounded-full bg-[#1a1a1a] ${config.color}`}>
                {entity.entityType}
              </span>
              {entity.fields?.age && (
                <span className="text-xs text-gray-500">{entity.fields.age}</span>
              )}
              {entity.fields?.gender && (
                <span className="text-xs text-gray-500">{entity.fields.gender}</span>
              )}
              <span className="text-xs text-gray-600">
                {entity.mentionCount} mention{entity.mentionCount !== 1 ? 's' : ''}
              </span>
            </div>
          </div>
        </div>
        {fieldEntries.length > 0 && (
          expanded
            ? <ChevronUp className="w-4 h-4 text-gray-600" />
            : <ChevronDown className="w-4 h-4 text-gray-600" />
        )}
      </button>

      {expanded && fieldEntries.length > 0 && (
        <div className="mt-3 pt-3 border-t border-[#2a2a2a] space-y-2">
          {fieldEntries.map(([key, value]) => (
            <div key={key} className="flex gap-2 text-sm">
              <span className="text-gray-600 capitalize min-w-[80px]">{key}:</span>
              <span className="text-gray-400">{value}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
