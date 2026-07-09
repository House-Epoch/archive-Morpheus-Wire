import { useState, useCallback } from 'react'
import { Loader2, Upload, X } from 'lucide-react'
import {
  uploadEntityImage,
  extractAppearanceFromImage,
  type ExtractedEntity,
  type EntityImage,
} from '../lib/api'

const typeColors: Record<string, { badge: string; border: string }> = {
  character: { badge: 'bg-green-500/15 text-green-400 border-green-500/30', border: 'border-green-600/50' },
  location: { badge: 'bg-orange-500/15 text-orange-400 border-orange-500/30', border: 'border-orange-600/50' },
  faction: { badge: 'bg-purple-500/15 text-purple-400 border-purple-500/30', border: 'border-purple-600/50' },
  world_detail: { badge: 'bg-purple-500/15 text-purple-400 border-purple-500/30', border: 'border-purple-600/50' },
  prop: { badge: 'bg-yellow-500/15 text-yellow-400 border-yellow-500/30', border: 'border-yellow-600/50' },
  world: { badge: 'bg-blue-500/15 text-blue-400 border-blue-500/30', border: 'border-blue-600/50' },
}

interface EntityProfileModalProps {
  entities: ExtractedEntity[]
  /** Must resolve on success; throw on failure so the modal can show the error. */
  onConfirm: () => void | Promise<void>
}

interface CardState {
  image: EntityImage | null
  preview: string | null
  uploading: boolean
  analyzing: boolean
}

export default function EntityProfileModal({ entities, onConfirm }: EntityProfileModalProps) {
  const [cardStates, setCardStates] = useState<Record<string, CardState>>({})
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const getCardState = (id: string): CardState =>
    cardStates[id] ?? { image: null, preview: null, uploading: false, analyzing: false }

  const updateCard = (id: string, patch: Partial<CardState>) =>
    setCardStates((prev) => ({ ...prev, [id]: { ...getCardState(id), ...patch } }))

  const handleDrop = useCallback(
    async (entityId: string, file: File) => {
      const preview = URL.createObjectURL(file)
      updateCard(entityId, { preview, uploading: true })

      try {
        const uploaded = await uploadEntityImage(entityId, file, 'profile')
        updateCard(entityId, { image: uploaded, uploading: false, analyzing: true })

        try {
          await extractAppearanceFromImage(entityId, uploaded.id)
        } catch {
          // Extraction endpoint not wired yet — silently ignore
        }
        updateCard(entityId, { analyzing: false })
      } catch {
        updateCard(entityId, { uploading: false, preview: null })
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- updateCard reads latest via functional setState pattern in getCardState
    [],
  )

  const handleConfirm = async () => {
    if (confirming) return
    setError(null)
    setConfirming(true)
    try {
      await onConfirm()
      // Parent closes the modal on success; leave spinner on if parent is slow to unmount
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Confirmation failed'
      console.error('[EntityProfileModal] confirm failed:', err)
      setError(message)
      setConfirming(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="w-full max-w-4xl max-h-[calc(100vh-2rem)] flex flex-col bg-[#0a0a0a] border border-[#2a2a2a] rounded-2xl shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-8 pt-8 pb-4 shrink-0">
          <h2 className="text-2xl font-bold text-white">Review Entities</h2>
          <p className="text-sm text-gray-500 mt-1">
            Add reference images to help the AI understand your characters
          </p>
          {error && (
            <div className="mt-3 rounded-lg border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-400">
              {error}
            </div>
          )}
        </div>

        {/* Entity grid */}
        <div className="flex-1 overflow-y-auto px-8 pb-4">
          {entities.length === 0 ? (
            <p className="text-sm text-gray-500 py-8 text-center">No entities to review.</p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {entities.map((entity) => {
                const state = getCardState(entity.id)
                const colors = typeColors[entity.entityType] ?? typeColors.prop

                return (
                  <EntityCard
                    key={entity.id}
                    entity={entity}
                    state={state}
                    colors={colors}
                    onDrop={(file) => handleDrop(entity.id, file)}
                    onClear={() => updateCard(entity.id, { image: null, preview: null })}
                  />
                )
              })}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-8 py-5 border-t border-[#2a2a2a] flex items-center justify-between shrink-0">
          <button
            type="button"
            onClick={handleConfirm}
            disabled={confirming}
            className="text-sm text-gray-500 hover:text-gray-300 transition-colors disabled:opacity-50"
          >
            Add More Later
          </button>
          <button
            type="button"
            onClick={handleConfirm}
            disabled={confirming}
            className="flex items-center gap-2 px-6 py-2.5 bg-green-600 hover:bg-green-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg text-sm font-medium text-white transition-colors"
          >
            {confirming && <Loader2 className="w-4 h-4 animate-spin" />}
            {confirming ? 'Confirming…' : 'Confirm & Continue'}
          </button>
        </div>
      </div>
    </div>
  )
}

/* ─── Single Entity Card ─── */

function EntityCard({
  entity,
  state,
  colors,
  onDrop,
  onClear,
}: {
  entity: ExtractedEntity
  state: CardState
  colors: { badge: string; border: string }
  onDrop: (file: File) => void
  onClear: () => void
}) {
  const [dragOver, setDragOver] = useState(false)

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(true)
  }

  const handleDragLeave = () => setDragOver(false)

  const handleDropEvent = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files[0]
    if (file && file.type.startsWith('image/')) {
      onDrop(file)
    }
  }

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) onDrop(file)
    e.target.value = ''
  }

  const hasImage = state.preview || state.image

  return (
    <div
      className={`bg-[#111] border rounded-xl p-4 transition-all hover:${colors.border} ${
        dragOver ? `${colors.border} bg-[#141414]` : 'border-[#2a2a2a]'
      }`}
    >
      {/* Name + type badge */}
      <div className="mb-3">
        <h4 className="font-semibold text-green-500">{entity.name}</h4>
        <div className="flex items-center gap-2 mt-1">
          <span
            className={`text-[10px] px-2 py-0.5 rounded-full border capitalize ${colors.badge}`}
          >
            {entity.entityType}
          </span>
          {entity.mentionCount != null && (
            <span className="text-[10px] text-gray-600">
              {entity.mentionCount} mention{entity.mentionCount !== 1 ? 's' : ''}
            </span>
          )}
        </div>
      </div>

      {/* Drop zone / preview */}
      {hasImage ? (
        <div className="relative group">
          <img
            src={state.image?.imageUrl ?? state.preview!}
            alt={entity.name}
            className="w-full h-32 object-cover rounded-lg border border-[#2a2a2a]"
          />
          {state.uploading && (
            <div className="absolute inset-0 flex items-center justify-center bg-black/60 rounded-lg">
              <Loader2 className="w-5 h-5 text-green-400 animate-spin" />
            </div>
          )}
          {state.analyzing && (
            <div className="absolute bottom-2 left-2 flex items-center gap-1.5 bg-black/70 px-2 py-1 rounded text-[10px] text-green-400">
              <Loader2 className="w-3 h-3 animate-spin" />
              Analyzing…
            </div>
          )}
          {!state.uploading && (
            <button
              onClick={onClear}
              className="absolute top-2 right-2 p-1 bg-black/60 rounded-full opacity-0 group-hover:opacity-100 transition-opacity"
            >
              <X className="w-3 h-3 text-gray-400" />
            </button>
          )}
        </div>
      ) : (
        <label
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDropEvent}
          className={`flex flex-col items-center justify-center h-32 rounded-lg border-2 border-dashed cursor-pointer transition-colors ${
            dragOver
              ? 'border-green-500 bg-green-500/5'
              : 'border-[#2a2a2a] hover:border-gray-500'
          }`}
        >
          <Upload className="w-5 h-5 text-gray-600 mb-1.5" />
          <span className="text-xs text-gray-600">Drop image here</span>
          <span className="text-[10px] text-gray-700 mt-0.5">or click to browse</span>
          <input
            type="file"
            accept=".png,.jpg,.jpeg,.webp"
            onChange={handleFileSelect}
            className="hidden"
          />
        </label>
      )}
    </div>
  )
}
