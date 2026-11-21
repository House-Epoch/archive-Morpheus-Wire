import { useState, useEffect } from 'react'
import { X, RotateCw, ChevronDown, ChevronRight, Loader2, Zap } from 'lucide-react'
import {
  morpheusGenerateCP2Outline,
  morpheusGenerateCP1Sequential,
  morpheusGenerateGP1Parallel,
  morpheusGenerateGP2Edit,
  getMorpheusContext,
  updatePoint,
  type MorpheusOutlineItem,
  type MorpheusContext,
} from '../lib/api'

type Strategy = 'cp2-outline' | 'cp1-sequential' | 'gp1-parallel' | 'gp2-edit'

interface MorpheusModalProps {
  pointId: string
  sourceId: string
  onInsert: (prose: string, summary?: string) => void
  onClose: () => void
}

type GenerationResult =
  | { type: 'outline'; items: MorpheusOutlineItem[] }
  | { type: 'gp2'; prose: string; summary: string }

const STRATEGY_LABELS: Record<Strategy, string> = {
  'cp2-outline': 'CP2 Outline',
  'cp1-sequential': 'CP1 Sequential',
  'gp1-parallel': 'GP1 Parallel',
  'gp2-edit': 'GP2 Edit',
}

const STRATEGY_DESCRIPTIONS: Record<Strategy, string> = {
  'cp2-outline': 'Generate arc outlines from the CP3 story overview + world context',
  'cp1-sequential': 'Generate episode/sequence outlines under the current CP2 container',
  'gp1-parallel': 'Generate scene headings under the current CP1 episode in parallel',
  'gp2-edit': 'Write or edit a beat with full breadcrumb + sibling context',
}

export default function MorpheusModal({ pointId, sourceId, onInsert, onClose }: MorpheusModalProps) {
  const [strategy, setStrategy] = useState<Strategy>('gp2-edit')
  const [instruction, setInstruction] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<GenerationResult | null>(null)
  const [context, setContext] = useState<MorpheusContext | null>(null)
  const [showContext, setShowContext] = useState(false)
  const [inserting, setInserting] = useState(false)

  useEffect(() => {
    getMorpheusContext(pointId)
      .then(setContext)
      .catch(() => {
        // context chain is for transparency display only — fail silently
      })
  }, [pointId])

  async function handleGenerate() {
    setLoading(true)
    setError(null)
    setResult(null)
    try {
      switch (strategy) {
        case 'cp2-outline': {
          const data = await morpheusGenerateCP2Outline(sourceId)
          setResult({ type: 'outline', items: data.outlines })
          break
        }
        case 'cp1-sequential': {
          const data = await morpheusGenerateCP1Sequential(pointId)
          setResult({ type: 'outline', items: data.outlines })
          break
        }
        case 'gp1-parallel': {
          const data = await morpheusGenerateGP1Parallel(pointId)
          setResult({ type: 'outline', items: data.outlines })
          break
        }
        case 'gp2-edit': {
          const data = await morpheusGenerateGP2Edit(
            pointId,
            instruction.trim() || 'Write this beat',
          )
          setResult({ type: 'gp2', prose: data.prose, summary: data.summary })
          break
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Generation failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleInsert() {
    if (!result) return
    setInserting(true)
    try {
      if (result.type === 'gp2') {
        await updatePoint(pointId, { prose: result.prose, summary: result.summary })
        onInsert(result.prose, result.summary)
      } else {
        const text = result.items.map((item, i) => `${i + 1}. ${item.summary}`).join('\n')
        onInsert(text)
      }
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Insert failed')
    } finally {
      setInserting(false)
    }
  }

  function handleRevise() {
    setResult(null)
    setError(null)
  }

  function handleStrategyChange(s: Strategy) {
    setStrategy(s)
    setResult(null)
    setError(null)
  }

  const levelLabel = (ancestor: MorpheusContext['ancestors'][number]) =>
    ancestor.pointClass === 'coarse'
      ? `CP${ancestor.coarseLevel}`
      : `GP${ancestor.grainLevel}`

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="bg-[#111] border border-[#2a2a2a] rounded-xl w-full max-w-2xl shadow-2xl flex flex-col max-h-[calc(100vh-2rem)]">

        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-[#2a2a2a] shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-purple-900/40 border border-purple-700/40 flex items-center justify-center">
              <Zap className="w-4 h-4 text-purple-400" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-white">Morpheus</h3>
              <p className="text-xs text-gray-500">Context-Aware Writer</p>
            </div>
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-gray-300 transition-colors">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Controls */}
        <div className="px-5 pt-4 pb-3 space-y-3 shrink-0">
          <div className="flex items-center gap-3">
            <label className="text-xs text-gray-500 w-16 shrink-0">Strategy</label>
            <select
              value={strategy}
              onChange={(e) => handleStrategyChange(e.target.value as Strategy)}
              className="flex-1 px-3 py-2 bg-[#1a1a1a] border border-[#333] rounded-lg text-sm text-white focus:outline-none focus:border-purple-500/50"
            >
              {(Object.entries(STRATEGY_LABELS) as [Strategy, string][]).map(([key, label]) => (
                <option key={key} value={key}>{label}</option>
              ))}
            </select>
          </div>

          <p className="text-xs text-gray-600 pl-[4.75rem]">{STRATEGY_DESCRIPTIONS[strategy]}</p>

          {strategy === 'gp2-edit' && (
            <textarea
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) handleGenerate()
              }}
              placeholder="e.g. Write the opening of this beat with tension building... (Cmd+Enter to generate)"
              rows={2}
              className="w-full px-3 py-2 bg-[#1a1a1a] border border-[#333] rounded-lg text-sm text-white placeholder-gray-600 focus:outline-none focus:border-purple-500/50 resize-none"
            />
          )}

          <button
            onClick={handleGenerate}
            disabled={loading}
            className="w-full py-2 bg-purple-700 hover:bg-purple-600 disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm font-medium rounded-lg transition-colors flex items-center justify-center gap-2"
          >
            {loading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                Generating via Grok...
              </>
            ) : (
              <>
                <Zap className="w-4 h-4" />
                Generate
              </>
            )}
          </button>
        </div>

        {/* Error */}
        {error && (
          <div className="mx-5 mb-3 px-4 py-3 bg-red-900/20 border border-red-700/30 rounded-lg text-sm text-red-400 shrink-0">
            {error}
          </div>
        )}

        {/* Results preview */}
        {result && (
          <div className="flex-1 overflow-y-auto px-5 pb-3 space-y-3 min-h-0">
            <div className="bg-[#161616] border border-[#2a2a2a] rounded-lg p-4">
              <p className="text-xs text-gray-600 mb-3 uppercase tracking-wide">
                {result.type === 'gp2'
                  ? 'Generated Beat'
                  : `${result.items.length} outline item${result.items.length !== 1 ? 's' : ''}`}
              </p>

              {result.type === 'gp2' ? (
                <div className="space-y-4">
                  <div>
                    <p className="text-xs text-purple-400/70 mb-1.5">Prose</p>
                    <p className="text-sm text-gray-200 leading-relaxed whitespace-pre-wrap">
                      {result.prose}
                    </p>
                  </div>
                  {result.summary && (
                    <div>
                      <p className="text-xs text-gray-600 mb-1">Summary</p>
                      <p className="text-sm text-gray-500 italic">{result.summary}</p>
                    </div>
                  )}
                </div>
              ) : (
                <ol className="space-y-2">
                  {result.items.map((item, i) => (
                    <li key={i} className="flex gap-3 text-sm">
                      <span className="text-gray-600 shrink-0 font-mono">{i + 1}.</span>
                      <span className="text-gray-300">{item.summary}</span>
                    </li>
                  ))}
                </ol>
              )}
            </div>

            {/* Action buttons */}
            <div className="flex items-center gap-2">
              <button
                onClick={handleInsert}
                disabled={inserting}
                className="px-4 py-2 text-xs font-medium bg-[#1a1a1a] border border-green-600/50 text-green-400 rounded-md hover:bg-green-600/10 disabled:opacity-50 transition-colors"
              >
                {inserting ? 'Inserting...' : 'Insert to Script'}
              </button>
              <button
                onClick={handleRevise}
                disabled={loading}
                className="flex items-center gap-1.5 px-4 py-2 text-xs font-medium bg-[#1a1a1a] border border-[#333] text-gray-400 rounded-md hover:text-white disabled:opacity-50 transition-colors"
              >
                <RotateCw className="w-3 h-3" />
                Revise
              </button>
              <button
                onClick={() => { setResult(null); setError(null); onClose() }}
                className="flex items-center gap-1.5 px-4 py-2 text-xs font-medium bg-[#1a1a1a] border border-[#333] text-gray-400 rounded-md hover:text-white transition-colors"
              >
                <X className="w-3 h-3" />
                Dismiss
              </button>
            </div>
          </div>
        )}

        {/* Context chain — collapsible, always at bottom */}
        <div className="px-5 pb-4 border-t border-[#2a2a2a] shrink-0">
          <button
            onClick={() => setShowContext(!showContext)}
            className="flex items-center gap-1.5 text-xs text-gray-600 hover:text-gray-400 transition-colors pt-3"
          >
            {showContext ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
            Context chain
            {context ? ` (${context.ancestors.length} nodes)` : ' — loading...'}
          </button>

          {showContext && context && (
            <div className="mt-2 space-y-1 max-h-36 overflow-y-auto">
              {context.ancestors.map((ancestor) => {
                const level = levelLabel(ancestor)
                return (
                  <div key={ancestor.id} className="flex items-baseline gap-2 text-xs">
                    <span className="text-purple-500/50 shrink-0 font-mono w-8">{level}</span>
                    <span className="text-gray-500 shrink-0">{ancestor.title ?? `[${level}]`}</span>
                    {ancestor.summary && (
                      <span className="text-gray-700 truncate">— {ancestor.summary}</span>
                    )}
                  </div>
                )
              })}
              {context.ancestors.length === 0 && (
                <p className="text-xs text-gray-700">No ancestor chain found for this point.</p>
              )}
            </div>
          )}
        </div>

      </div>
    </div>
  )
}
