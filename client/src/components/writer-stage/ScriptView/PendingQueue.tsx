/**
 * Pending Review Queue
 * 
 * Shows low-confidence beats that need user confirmation.
 * User can confirm, edit, or dismiss each beat.
 * Prevents "constant correction fatigue" by batching uncertain detections.
 */

import React, { useState } from 'react'
import { 
  Check, 
  X, 
  Edit2, 
  AlertTriangle,
  ChevronRight,
  ChevronDown,
  User,
  MapPin,
  Box,
  Building,
} from 'lucide-react'
import type { Beat, BeatType, ControlledVerb } from '../../../lib/types/new-operations'

interface PendingQueueProps {
  beats: Beat[]
  onConfirm: (beatId: string) => void
  onEdit: (beatId: string, updates: Partial<Beat>) => void
  onDismiss: (beatId: string) => void
  onReassign: (beatId: string) => void
  onNavigate: (beatId: string) => void
}

const BEAT_TYPE_CONFIG: Record<BeatType, { label: string; color: string; icon: React.ReactNode }> = {
  action: { 
    label: 'Action', 
    color: 'text-blue-400 bg-blue-500/10 border-blue-500/30',
    icon: <span className="text-blue-400">→</span>
  },
  dialogue: { 
    label: 'Dialogue', 
    color: 'text-yellow-400 bg-yellow-500/10 border-yellow-500/30',
    icon: <span className="text-yellow-400">◈</span>
  },
  setting: { 
    label: 'Setting', 
    color: 'text-green-400 bg-green-500/10 border-green-500/30',
    icon: <span className="text-green-400">◆</span>
  },
  relation: { 
    label: 'Relation', 
    color: 'text-purple-400 bg-purple-500/10 border-purple-500/30',
    icon: <span className="text-purple-400">⊕</span>
  },
  state: { 
    label: 'State', 
    color: 'text-orange-400 bg-orange-500/10 border-orange-500/30',
    icon: <span className="text-orange-400">∅</span>
  },
}

const VERB_OPTIONS: ControlledVerb[] = [
  'MOVE', 'TAKE', 'GIVE', 'USE', 'ATTACK', 'DEFEND', 'CREATE', 'DESTROY',
  'OBSERVE', 'ENTER', 'EXIT', 'REVEAL', 'CONCEAL', 'PURSUE', 'FLEE',
  'TOUCH', 'BREAK', 'BUILD', 'SEARCH', 'WAIT', 'EXPRESS', 'LOSE',
  'SAY', 'ASK', 'COMMAND', 'WHISPER', 'SHOUT', 'PLEAD', 'THREATEN',
  'CONFESS', 'LIE', 'NARRATE',
  'FEEL', 'REALIZE', 'DECIDE', 'REMEMBER', 'FORGET', 'TRANSFORM',
  'DOUBT', 'RESOLVE', 'ENDURE',
]

export default function PendingQueue({
  beats,
  onConfirm,
  onEdit,
  onDismiss,
  onReassign,
  onNavigate,
}: PendingQueueProps) {
  const [expandedBeatId, setExpandedBeatId] = useState<string | null>(null)
  const [editingBeatId, setEditingBeatId] = useState<string | null>(null)
  const [editForm, setEditForm] = useState<Partial<Beat>>({})

  const startEditing = (beat: Beat) => {
    setEditingBeatId(beat.id)
    setEditForm({
      type: beat.type,
      verb: beat.verb,
    })
  }

  const saveEdit = (beatId: string) => {
    onEdit(beatId, editForm)
    setEditingBeatId(null)
    setEditForm({})
  }

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-[#1a1a1a]">
        <div className="flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-yellow-500" />
          <span className="text-sm font-medium text-gray-300">
            Pending Review
          </span>
          <span className="px-2 py-0.5 bg-yellow-500/20 text-yellow-500 text-xs rounded-full">
            {beats.length}
          </span>
        </div>
      </div>

      {/* Beat list */}
      <div className="flex-1 overflow-y-auto p-2 space-y-2">
        {beats.map((beat) => {
          const isExpanded = expandedBeatId === beat.id
          const isEditing = editingBeatId === beat.id
          const config = BEAT_TYPE_CONFIG[beat.type]
          const confidencePercent = Math.round(beat.confidence * 100)

          return (
            <div
              key={beat.id}
              className="bg-[#111] border border-[#2a2a2a] rounded-lg overflow-hidden"
            >
              {/* Summary row */}
              <button
                onClick={() => setExpandedBeatId(isExpanded ? null : beat.id)}
                className="w-full flex items-center gap-3 px-3 py-2 hover:bg-[#1a1a1a] transition-colors"
              >
                {isExpanded ? (
                  <ChevronDown className="w-4 h-4 text-gray-500" />
                ) : (
                  <ChevronRight className="w-4 h-4 text-gray-500" />
                )}
                
                <span className={`px-2 py-0.5 rounded text-xs border ${config.color}`}>
                  {config.icon} {config.label}
                </span>

                <span className="flex-1 text-sm text-gray-400 truncate text-left">
                  {beat.item.name}
                </span>

                <span 
                  className={`text-xs ${
                    beat.confidence > 0.5 ? 'text-yellow-500' : 'text-red-500'
                  }`}
                  title={`Confidence: ${confidencePercent}%`}
                >
                  {confidencePercent}%
                </span>
              </button>

              {/* Expanded details */}
              {isExpanded && (
                <div className="px-3 pb-3 border-t border-[#1a1a1a]">
                  {/* Raw prose */}
                  <div className="py-2 text-sm text-gray-300 italic">
                    "{beat.rawProse}"
                  </div>

                  {isEditing ? (
                    /* Edit form */
                    <div className="space-y-2 py-2">
                      <div>
                        <label className="text-xs text-gray-500">Type</label>
                        <select
                          value={editForm.type || beat.type}
                          onChange={(e) => setEditForm(prev => ({ 
                            ...prev, 
                            type: e.target.value as BeatType 
                          }))}
                          className="w-full mt-1 bg-[#0a0a0a] border border-[#2a2a2a] rounded px-2 py-1 text-sm text-gray-300"
                        >
                          {Object.entries(BEAT_TYPE_CONFIG).map(([type, cfg]) => (
                            <option key={type} value={type}>
                              {cfg.label}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="text-xs text-gray-500">Verb</label>
                        <select
                          value={editForm.verb?.canonical || beat.verb.canonical}
                          onChange={(e) => setEditForm(prev => ({ 
                            ...prev, 
                            verb: { 
                              ...beat.verb,
                              canonical: e.target.value as ControlledVerb 
                            }
                          }))}
                          className="w-full mt-1 bg-[#0a0a0a] border border-[#2a2a2a] rounded px-2 py-1 text-sm text-gray-300"
                        >
                          {VERB_OPTIONS.map(verb => (
                            <option key={verb} value={verb}>
                              {verb}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div className="flex items-center gap-2 pt-2">
                        <button
                          onClick={() => saveEdit(beat.id)}
                          className="flex-1 flex items-center justify-center gap-1.5 px-3 py-1.5 bg-green-600 hover:bg-green-500 rounded text-sm text-white transition-colors"
                        >
                          <Check className="w-3.5 h-3.5" />
                          Save
                        </button>
                        <button
                          onClick={() => setEditingBeatId(null)}
                          className="flex-1 flex items-center justify-center gap-1.5 px-3 py-1.5 bg-[#2a2a2a] hover:bg-[#333] rounded text-sm text-gray-300 transition-colors"
                        >
                          <X className="w-3.5 h-3.5" />
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    /* Details display */
                    <>
                      <div className="py-2 space-y-1">
                        <div className="flex items-center gap-2 text-sm">
                          <User className="w-3.5 h-3.5 text-gray-500" />
                          <span className="text-gray-400">Subject:</span>
                          <span className="text-gray-300">{beat.item.name}</span>
                          {beat.item.confidence < 0.7 && (
                            <span className="text-xs text-yellow-500">(uncertain)</span>
                          )}
                        </div>

                        <div className="flex items-center gap-2 text-sm">
                          <span className="w-3.5 text-center text-gray-500">V</span>
                          <span className="text-gray-400">Verb:</span>
                          <span className="text-gray-300 font-mono text-xs">
                            {beat.verb.original} → {beat.verb.canonical}
                          </span>
                        </div>

                        {beat.object && (
                          <div className="flex items-center gap-2 text-sm">
                            <Box className="w-3.5 h-3.5 text-gray-500" />
                            <span className="text-gray-400">Object:</span>
                            <span className="text-gray-300">
                              {beat.object.entityName || beat.object.text}
                            </span>
                            {beat.object.confidence < 0.7 && (
                              <span className="text-xs text-yellow-500">(uncertain)</span>
                            )}
                          </div>
                        )}

                        {beat.attempted && (
                          <div className="flex items-center gap-2 text-sm text-orange-400">
                            <AlertTriangle className="w-3.5 h-3.5" />
                            <span>Attempted (failed)</span>
                          </div>
                        )}
                      </div>

                      {/* Actions */}
                      <div className="flex items-center gap-2 pt-2">
                        <button
                          onClick={() => onNavigate(beat.id)}
                          className="flex items-center justify-center gap-1 px-2 py-1.5 bg-[#2a2a2a] hover:bg-[#333] text-gray-400 hover:text-gray-300 rounded text-xs transition-colors"
                          title="Navigate to beat"
                        >
                          <ChevronRight className="w-3 h-3" />
                          Go
                        </button>
                        <button
                          onClick={() => onReassign(beat.id)}
                          className="flex items-center justify-center gap-1 px-2 py-1.5 bg-[#2a2a2a] hover:bg-[#333] text-gray-400 hover:text-gray-300 rounded text-xs transition-colors"
                          title="Reassign entity"
                        >
                          <User className="w-3 h-3" />
                          Reassign
                        </button>
                        <button
                          onClick={() => onConfirm(beat.id)}
                          className="flex-1 flex items-center justify-center gap-1.5 px-3 py-1.5 bg-green-600/20 hover:bg-green-600/30 text-green-400 border border-green-600/30 rounded text-sm transition-colors"
                        >
                          <Check className="w-3.5 h-3.5" />
                          Confirm
                        </button>
                        <button
                          onClick={() => startEditing(beat)}
                          className="flex items-center justify-center px-2 py-1.5 bg-[#2a2a2a] hover:bg-[#333] text-gray-300 rounded text-xs transition-colors"
                          title="Edit"
                        >
                          <Edit2 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={() => onDismiss(beat.id)}
                          className="px-2 py-1.5 bg-red-600/20 hover:bg-red-600/30 text-red-400 border border-red-600/30 rounded text-xs transition-colors"
                          title="Dismiss"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </div>

      {/* Bulk actions */}
      {beats.length > 1 && (
        <div className="px-4 py-3 border-t border-[#1a1a1a] flex items-center gap-2">
          <button
            onClick={() => beats.forEach(b => onConfirm(b.id))}
            className="flex-1 px-3 py-1.5 bg-green-600/20 hover:bg-green-600/30 text-green-400 border border-green-600/30 rounded text-sm transition-colors"
          >
            Confirm All
          </button>
          <button
            onClick={() => beats.forEach(b => onDismiss(b.id))}
            className="flex-1 px-3 py-1.5 bg-red-600/20 hover:bg-red-600/30 text-red-400 border border-red-600/30 rounded text-sm transition-colors"
          >
            Dismiss All
          </button>
        </div>
      )}
    </div>
  )
}
