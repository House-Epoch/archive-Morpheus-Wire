/**
 * Table Read View — Actor Read-Along with ElevenLabs Voice Synthesis
 * 
 * A clean, focused interface for table read sessions. Displays dialogue
 * in a script format with audio playback using character voices from
 * ElevenLabs. Supports auto-play read-through with visual highlighting
 * of current speaker.
 * 
 * Features:
 * - Clean script format optimized for reading
 * - Play/pause individual lines or entire scenes
 * - Auto-scroll to active line during playback
 * - Character voice generation and management
 * - Playback speed control
 */

import React, { useEffect, useRef, useState, useCallback } from 'react'
import {
  Play,
  Pause,
  Volume2,
  VolumeX,
  Loader2,
  AlertCircle,
  Mic,
  SkipForward,
  SkipBack,
  Repeat,
  Settings2,
  Users,
  ChevronDown,
  ChevronUp,
  Zap,
  CheckCircle2,
  XCircle,
  FileText,
} from 'lucide-react'
import { useLogger } from '../lib/logger'
import {
  getTableRead,
  getEntities,
  generateDialogueAudio,
  getEntityVoiceStatus,
  generateEntityVoice,
  generateSceneBatchAudio,
  type TableReadLine,
  type EntityVoiceStatus,
} from '../lib/api'

interface TableReadViewProps {
  sourceId: string | null
}

interface LineWithAudio extends TableReadLine {
  audioStatus?: 'none' | 'loading' | 'ready' | 'error'
  audioUrl?: string | null
}

interface CharacterVoiceState {
  entityId: string
  name: string
  hasVoice: boolean
  voiceDescription: string | null
  isGenerating: boolean
}

type VoiceTier = 'ready' | 'pending' | 'missing'

interface VoiceCastEntry {
  entityId: string
  name: string
  voiceDescription: string | null
  hasVoice: boolean
  isGenerating: boolean
  tier: VoiceTier
}

const PLAYBACK_SPEEDS = [0.75, 1, 1.25, 1.5]

export default function TableReadView({ sourceId }: TableReadViewProps) {
  const logger = useLogger('TableReadView')
  const [lines, setLines] = useState<LineWithAudio[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [characterVoices, setCharacterVoices] = useState<Map<string, CharacterVoiceState>>(new Map())
  const [playingLineId, setPlayingLineId] = useState<string | null>(null)
  const [autoPlay, setAutoPlay] = useState(false)
  const [playbackSpeed, setPlaybackSpeed] = useState(1)
  const [generatingScenes, setGeneratingScenes] = useState<Set<string>>(new Set())
  const [showSettings, setShowSettings] = useState(false)
  const [showVoiceCast, setShowVoiceCast] = useState(false)
  const [voiceCast, setVoiceCast] = useState<VoiceCastEntry[]>([])
  const [voiceCastLoading, setVoiceCastLoading] = useState(false)
  const [batchGenerating, setBatchGenerating] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const playQueueRef = useRef<string[]>([])
  const lineRefs = useRef<Map<string, HTMLDivElement>>(new Map())

  // Load dialogue lines and character voice status
  useEffect(() => {
    if (!sourceId) return
    
    logger.info('Loading table read data', { sourceId })
    setLoading(true)
    setError(null)
    
    getTableRead(sourceId)
      .then((tableLines) => {
        const dialogueLines = tableLines.filter(l => 
          l.componentType === 'dialogue' || l.componentType === 'action'
        )
        logger.info('Loaded table read lines', { count: dialogueLines.length })
        setLines(dialogueLines)
        
        // Collect unique character entities
        const characterMap = new Map<string, CharacterVoiceState>()
        dialogueLines.forEach(line => {
          if (line.speakerEntity?.id && !characterMap.has(line.speakerEntity.id)) {
            characterMap.set(line.speakerEntity.id, {
              entityId: line.speakerEntity.id,
              name: line.speakerEntity.name,
              hasVoice: false,
              voiceDescription: null,
              isGenerating: false,
            })
          }
        })
        
        // Check voice status for each character
        characterMap.forEach((char, entityId) => {
          getEntityVoiceStatus(entityId)
            .then(status => {
              setCharacterVoices(prev => {
                const next = new Map(prev)
                next.set(entityId, {
                  ...char,
                  hasVoice: status.hasVoice,
                  voiceDescription: status.voiceDescription,
                })
                return next
              })
            })
            .catch(err => {
              logger.error('Failed to get voice status', { entityId, error: err })
            })
        })
      })
      .catch((e) => {
        logger.error('Failed to load table read', { error: e })
        setError(e.message ?? 'Failed to load table read')
      })
      .finally(() => setLoading(false))
  }, [sourceId])

  // Load voice cast — all character entities for this source with voice status
  const loadVoiceCast = useCallback(async () => {
    if (!sourceId) return
    setVoiceCastLoading(true)
    try {
      const allEntities = await getEntities(sourceId)
      const characters = allEntities.filter(e => e.entityType === 'character')

      const entries: VoiceCastEntry[] = await Promise.all(
        characters.map(async (entity) => {
          try {
            const status = await getEntityVoiceStatus(entity.id)
            const hasDesc = !!status.voiceDescription?.trim()
            const tier: VoiceTier = status.hasVoice ? 'ready' : hasDesc ? 'pending' : 'missing'
            return {
              entityId: entity.id,
              name: entity.name,
              voiceDescription: status.voiceDescription,
              hasVoice: status.hasVoice,
              isGenerating: false,
              tier,
            }
          } catch {
            return {
              entityId: entity.id,
              name: entity.name,
              voiceDescription: null,
              hasVoice: false,
              isGenerating: false,
              tier: 'missing' as VoiceTier,
            }
          }
        }),
      )

      // Sort: pending first (actionable), then missing, then ready
      entries.sort((a, b) => {
        const order: Record<VoiceTier, number> = { pending: 0, missing: 1, ready: 2 }
        return order[a.tier] - order[b.tier] || a.name.localeCompare(b.name)
      })

      setVoiceCast(entries)
    } catch (err) {
      logger.error('Failed to load voice cast', { error: err })
    } finally {
      setVoiceCastLoading(false)
    }
  }, [sourceId, logger])

  // Load voice cast when panel opens
  useEffect(() => {
    if (showVoiceCast && voiceCast.length === 0) {
      loadVoiceCast()
    }
  }, [showVoiceCast])

  // Generate voice for a single cast member
  const generateCastVoice = useCallback(async (entityId: string) => {
    setVoiceCast(prev => prev.map(e =>
      e.entityId === entityId ? { ...e, isGenerating: true } : e
    ))
    try {
      await generateEntityVoice(entityId)
      // Refresh this entry's status
      const status = await getEntityVoiceStatus(entityId)
      setVoiceCast(prev => prev.map(e =>
        e.entityId === entityId
          ? { ...e, hasVoice: status.hasVoice, voiceDescription: status.voiceDescription, isGenerating: false, tier: 'ready' }
          : e
      ))
      // Also update characterVoices map used by playback
      setCharacterVoices(prev => {
        const next = new Map(prev)
        const existing = next.get(entityId)
        if (existing) {
          next.set(entityId, { ...existing, hasVoice: true, voiceDescription: status.voiceDescription })
        }
        return next
      })
    } catch (err) {
      logger.error('Cast voice generation failed', { entityId, error: err })
      setVoiceCast(prev => prev.map(e =>
        e.entityId === entityId ? { ...e, isGenerating: false } : e
      ))
    }
  }, [logger])

  // Batch generate all pending voices
  const batchGenerateVoices = useCallback(async () => {
    const pending = voiceCast.filter(e => e.tier === 'pending' && !e.isGenerating)
    if (pending.length === 0) return
    setBatchGenerating(true)
    for (const entry of pending) {
      await generateCastVoice(entry.entityId)
    }
    setBatchGenerating(false)
  }, [voiceCast, generateCastVoice])

  // Handle audio ended - auto-play next if enabled
  useEffect(() => {
    const audio = audioRef.current
    if (!audio) return

    const handleEnded = () => {
      setPlayingLineId(null)
      
      if (autoPlay && playQueueRef.current.length > 0) {
        const nextId = playQueueRef.current.shift()
        if (nextId) {
          // Small delay between lines for natural pacing
          setTimeout(() => playLine(nextId), 300)
        } else {
          setAutoPlay(false)
        }
      } else {
        setAutoPlay(false)
      }
    }

    audio.addEventListener('ended', handleEnded)
    return () => audio.removeEventListener('ended', handleEnded)
  }, [autoPlay])

  // Scroll to active line
  useEffect(() => {
    if (playingLineId) {
      const element = lineRefs.current.get(playingLineId)
      if (element) {
        element.scrollIntoView({ behavior: 'smooth', block: 'center' })
      }
    }
  }, [playingLineId])

  const playLine = useCallback(async (lineId: string) => {
    const line = lines.find(l => l.id === lineId)
    if (!line || line.componentType !== 'dialogue') return

    // Stop current audio
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current = null
    }

    setPlayingLineId(lineId)
    logger.debug('Playing line', { lineId, speaker: line.speakerEntity?.name })

    // Check if we already have audio for this line
    if (line.audioUrl) {
      const audio = new Audio(line.audioUrl)
      audio.playbackRate = playbackSpeed
      audioRef.current = audio
      audio.play().catch(err => {
        logger.error('Audio playback failed', { error: err })
        setPlayingLineId(null)
      })
      return
    }

    // Need to generate audio
    if (!line.speakerEntity?.id) {
      logger.warn('No speaker entity for line', { lineId })
      setPlayingLineId(null)
      return
    }

    // Check if character has voice
    const charVoice = characterVoices.get(line.speakerEntity.id)
    if (!charVoice?.hasVoice) {
      logger.warn('Character has no voice', { entityId: line.speakerEntity.id })
      setPlayingLineId(null)
      return
    }

    // Generate audio
    setLines(prev => prev.map(l => 
      l.id === lineId ? { ...l, audioStatus: 'loading' } : l
    ))

    try {
      const result = await generateDialogueAudio(
        line.id,
        line.speakerEntity.id,
        line.content
      )
      
      setLines(prev => prev.map(l => 
        l.id === lineId ? { ...l, audioStatus: 'ready', audioUrl: result.audioUrl } : l
      ))

      const audio = new Audio(result.audioUrl)
      audio.playbackRate = playbackSpeed
      audioRef.current = audio
      audio.play().catch(err => {
        logger.error('Audio playback failed', { error: err })
        setPlayingLineId(null)
      })
    } catch (err) {
      logger.error('Audio generation failed', { error: err })
      setLines(prev => prev.map(l => 
        l.id === lineId ? { ...l, audioStatus: 'error' } : l
      ))
      setPlayingLineId(null)
    }
  }, [lines, characterVoices, playbackSpeed, logger])

  const stopPlayback = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current = null
    }
    setPlayingLineId(null)
    setAutoPlay(false)
    playQueueRef.current = []
  }, [])

  const generateCharacterVoice = useCallback(async (entityId: string) => {
    const char = characterVoices.get(entityId)
    if (!char || char.isGenerating) return

    logger.info('Generating voice for character', { entityId, name: char.name })
    
    setCharacterVoices(prev => {
      const next = new Map(prev)
      const current = next.get(entityId)
      if (current) {
        next.set(entityId, { ...current, isGenerating: true })
      }
      return next
    })

    try {
      const result = await generateEntityVoice(entityId)
      setCharacterVoices(prev => {
        const next = new Map(prev)
        const current = next.get(entityId)
        if (current) {
          next.set(entityId, { 
            ...current, 
            hasVoice: true, 
            isGenerating: false,
          })
        }
        return next
      })
      logger.info('Voice generated', { entityId, voiceId: result.voiceId })
    } catch (err) {
      logger.error('Voice generation failed', { error: err })
      setCharacterVoices(prev => {
        const next = new Map(prev)
        const current = next.get(entityId)
        if (current) {
          next.set(entityId, { ...current, isGenerating: false })
        }
        return next
      })
    }
  }, [characterVoices, logger])

  const playFromLine = useCallback((startLineId: string) => {
    const startIndex = lines.findIndex(l => l.id === startLineId)
    if (startIndex === -1) return
    
    const dialogueLines = lines.slice(startIndex).filter(l => l.componentType === 'dialogue')
    if (dialogueLines.length === 0) return
    
    playQueueRef.current = dialogueLines.map(l => l.id)
    setAutoPlay(true)
    
    const first = playQueueRef.current.shift()
    if (first) playLine(first)
  }, [lines, playLine])

  const skipNext = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause()
    }
    setPlayingLineId(null)
    
    if (playQueueRef.current.length > 0) {
      const next = playQueueRef.current.shift()
      if (next) playLine(next)
    } else {
      setAutoPlay(false)
    }
  }, [playLine])

  // Generate all audio for a scene as a single batch
  const handleGenerateSceneAudio = useCallback(async (sceneId: string): Promise<boolean> => {
    if (sceneId === '__unassigned__') return false
    setGeneratingScenes(prev => new Set(prev).add(sceneId))
    try {
      const result = await generateSceneBatchAudio(sceneId)
      logger.info('Scene batch audio generated', {
        sceneId,
        groupId: result.groupId,
        segmentCount: result.segments.length,
        errorCount: result.errors.length,
      })

      // Update lines with audio URLs from batch results
      setLines(prev => prev.map(l => {
        const seg = result.segments.find(s => s.frameComponentId === l.id)
        if (seg) {
          return { ...l, audioStatus: 'ready', audioUrl: seg.audioUrl }
        }
        return l
      }))

      // Refresh voice status for entities that were implicitly generated
      const entityIds = [...new Set(result.segments.map(s => s.entityId))]
      for (const eid of entityIds) {
        getEntityVoiceStatus(eid)
          .then(status => {
            setCharacterVoices(prev => {
              const next = new Map(prev)
              const current = next.get(eid)
              if (current) {
                next.set(eid, { ...current, hasVoice: status.hasVoice, voiceDescription: status.voiceDescription })
              }
              return next
            })
          })
          .catch(() => {})
      }
      return true
    } catch (err) {
      logger.error('Scene batch generation failed', { error: err })
      return false
    } finally {
      setGeneratingScenes(prev => {
        const next = new Set(prev)
        next.delete(sceneId)
        return next
      })
    }
  }, [logger])

  // Keep a ref to lines so playScene always reads the latest state
  const linesRef = useRef<LineWithAudio[]>(lines)
  useEffect(() => { linesRef.current = lines }, [lines])

  // Play Scene — single button: generate if needed, then auto-play
  const playScene = useCallback(async (sceneId: string, dialogueLineIds: string[]) => {
    if (dialogueLineIds.length === 0) return

    // Check current lines state for missing audio
    const currentLines = linesRef.current
    const needsGeneration = dialogueLineIds.some(id => {
      const l = currentLines.find(cl => cl.id === id)
      return l && !l.audioUrl
    })

    if (needsGeneration) {
      const success = await handleGenerateSceneAudio(sceneId)
      if (!success) return
    }

    // Read fresh state after generation — setLines has been called by handleGenerateSceneAudio
    // Use a microtask to let React flush the state update before reading linesRef
    await new Promise(resolve => setTimeout(resolve, 0))
    const freshLines = linesRef.current

    // Only queue lines that actually have audio (some may have failed generation)
    const playableIds = dialogueLineIds.filter(id => {
      const l = freshLines.find(cl => cl.id === id)
      return l && l.audioUrl
    })
    if (playableIds.length === 0) return

    playQueueRef.current = [...playableIds]
    setAutoPlay(true)

    const first = playQueueRef.current.shift()
    if (first) playLine(first)
  }, [handleGenerateSceneAudio, playLine])

  // Group lines by scene
  const scenes = React.useMemo(() => {
    const grouped = new Map<string, { 
      sceneId: string
      sceneTitle: string | null
      sceneOrdinal: number | null
      lines: LineWithAudio[]
    }>()
    
    for (const line of lines) {
      const key = line.sceneId ?? '__unassigned__'
      if (!grouped.has(key)) {
        grouped.set(key, {
          sceneId: key,
          sceneTitle: line.sceneTitle,
          sceneOrdinal: line.sceneOrdinal,
          lines: [],
        })
      }
      grouped.get(key)!.lines.push(line)
    }
    
    return [...grouped.values()].sort((a, b) => 
      (a.sceneOrdinal ?? 999) - (b.sceneOrdinal ?? 999)
    )
  }, [lines])

  // Calculate progress
  const progress = React.useMemo(() => {
    if (!playingLineId) return 0
    const currentIndex = lines.findIndex(l => l.id === playingLineId)
    return Math.round((currentIndex / lines.length) * 100)
  }, [playingLineId, lines])

  if (!sourceId) {
    return (
      <div className="flex items-center justify-center h-full text-gray-500 text-sm">
        No source uploaded yet.
      </div>
    )
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <Loader2 className="w-5 h-5 text-green-400 animate-spin mr-2" />
        <span className="text-gray-500 text-sm">Loading table read...</span>
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex items-center justify-center h-full text-red-400 text-sm">
        <AlertCircle className="w-4 h-4 mr-2" />
        {error}
      </div>
    )
  }

  if (lines.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-center">
        <p className="text-gray-500 text-sm">No dialogue found.</p>
        <p className="text-gray-700 text-xs mt-1">
          Run the pipeline to extract script components.
        </p>
      </div>
    )
  }

  return (
    <div className="h-full flex flex-col bg-[#0a0a0a]">
      {/* Read-Along Toolbar */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-[#1a1a1a] bg-[#0d0d0d]">
        <div className="flex items-center gap-3">
          {playingLineId ? (
            <>
              <button
                onClick={stopPlayback}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-red-600/20 border border-red-600/40 rounded-lg text-xs text-red-400 hover:bg-red-600/30 transition-colors"
              >
                <VolumeX className="w-3.5 h-3.5" />
                Stop
              </button>
              
              <button
                onClick={skipNext}
                disabled={!autoPlay}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg text-xs text-gray-400 hover:text-white disabled:opacity-50 transition-colors"
              >
                <SkipForward className="w-3.5 h-3.5" />
                Skip
              </button>
              
              {autoPlay && (
                <span className="flex items-center gap-1.5 text-[10px] text-green-400">
                  <Repeat className="w-3 h-3 animate-spin" style={{ animationDuration: '3s' }} />
                  Auto-play on
                </span>
              )}
            </>
          ) : (
            <button
              onClick={() => playFromLine(lines[0]?.id)}
              className="flex items-center gap-1.5 px-4 py-2 bg-green-600/20 border border-green-600/40 rounded-lg text-xs text-green-400 hover:bg-green-600/30 transition-colors"
            >
              <Play className="w-3.5 h-3.5" />
              Start Read-Through
            </button>
          )}
        </div>

        {/* Progress */}
        {playingLineId && (
          <div className="flex items-center gap-3">
            <div className="w-32 h-1.5 bg-[#1a1a1a] rounded-full overflow-hidden">
              <div 
                className="h-full bg-green-500 transition-all duration-300"
                style={{ width: `${progress}%` }}
              />
            </div>
            <span className="text-[10px] text-gray-500">{progress}%</span>
          </div>
        )}

        {/* Settings */}
        <div className="flex items-center gap-2">
          <div className={`flex items-center gap-1 bg-[#1a1a1a] rounded-lg p-0.5 ${showSettings ? '' : 'hidden'}`}>
            {PLAYBACK_SPEEDS.map(speed => (
              <button
                key={speed}
                onClick={() => {
                  setPlaybackSpeed(speed)
                  if (audioRef.current) {
                    audioRef.current.playbackRate = speed
                  }
                }}
                className={`px-2 py-1 rounded text-[10px] transition-colors ${
                  playbackSpeed === speed
                    ? 'bg-green-600 text-white'
                    : 'text-gray-500 hover:text-gray-300'
                }`}
              >
                {speed}x
              </button>
            ))}
          </div>
          
          <button
            onClick={() => setShowSettings(!showSettings)}
            className={`p-2 rounded-lg transition-colors ${
              showSettings ? 'bg-green-600/20 text-green-400' : 'text-gray-500 hover:text-gray-300'
            }`}
          >
            <Settings2 className="w-4 h-4" />
          </button>

          <button
            onClick={() => setShowVoiceCast(!showVoiceCast)}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs transition-colors ${
              showVoiceCast
                ? 'bg-purple-600/20 border border-purple-600/40 text-purple-400'
                : 'bg-[#1a1a1a] border border-[#2a2a2a] text-gray-400 hover:text-white'
            }`}
          >
            <Users className="w-3.5 h-3.5" />
            Voice Cast
            {showVoiceCast ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
          </button>
        </div>
      </div>

      {/* Voice Cast Wizard Panel */}
      {showVoiceCast && (
        <VoiceCastPanel
          entries={voiceCast}
          loading={voiceCastLoading}
          batchGenerating={batchGenerating}
          onGenerate={generateCastVoice}
          onBatchGenerate={batchGenerateVoices}
          onRefresh={loadVoiceCast}
        />
      )}

      {/* Script Content - Clean Read-Along Format */}
      <div className="flex-1 overflow-y-auto">
        <div className="max-w-3xl mx-auto py-8 px-8">
          {/* Title Block */}
          <div className="text-center mb-12">
            <h1 className="text-2xl font-bold text-white mb-2">TABLE READ</h1>
            <p className="text-sm text-gray-500">{lines.length} lines • {characterVoices.size} characters</p>
          </div>

          {/* Scenes */}
          <div className="space-y-12">
            {scenes.map((scene) => (
              <section key={scene.sceneId}>
                {/* Scene Header */}
                <div className="mb-6">
                  <div className="flex items-center gap-4 mb-2">
                    <div className="flex-1 h-px bg-[#2a2a2a]" />
                    <span className="text-[10px] text-gray-600 uppercase tracking-[0.2em]">
                      Scene {scene.sceneOrdinal ?? '?'}
                    </span>
                    <div className="flex-1 h-px bg-[#2a2a2a]" />
                  </div>
                  <div className="flex items-center justify-center gap-3 mt-1">
                    {scene.sceneTitle && (
                      <p className="text-xs text-gray-500">{scene.sceneTitle}</p>
                    )}
                    {scene.sceneId !== '__unassigned__' && (() => {
                      const sceneDialogue = scene.lines.filter(l => l.componentType === 'dialogue')
                      const allReady = sceneDialogue.length > 0 && sceneDialogue.every(l => l.audioUrl)
                      const isGenerating = generatingScenes.has(scene.sceneId)
                      const isPlayingScene = sceneDialogue.some(l => l.id === playingLineId)

                      return (
                        <button
                          onClick={() => {
                            if (isPlayingScene) {
                              stopPlayback()
                            } else {
                              playScene(scene.sceneId, sceneDialogue.map(l => l.id))
                            }
                          }}
                          disabled={isGenerating}
                          className={`inline-flex items-center gap-1.5 px-3 py-1 text-[11px] rounded-lg border transition-colors disabled:opacity-50 ${
                            isPlayingScene
                              ? 'border-red-500/40 text-red-400 bg-red-500/10 hover:bg-red-500/20'
                              : isGenerating
                              ? 'border-amber-500/30 text-amber-400 bg-amber-500/10'
                              : allReady
                              ? 'border-green-500/30 text-green-400 bg-green-500/10 hover:bg-green-500/20'
                              : 'border-green-500/30 text-green-400 bg-green-500/10 hover:bg-green-500/20'
                          }`}
                        >
                          {isGenerating ? (
                            <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Generating Voices...</>
                          ) : isPlayingScene ? (
                            <><Pause className="w-3.5 h-3.5" /> Stop Scene</>
                          ) : allReady ? (
                            <><Play className="w-3.5 h-3.5" /> Play Scene</>
                          ) : (
                            <><Play className="w-3.5 h-3.5" /> Play Scene</>
                          )}
                        </button>
                      )
                    })()}
                  </div>
                </div>

                {/* Lines */}
                <div className="space-y-6">
                  {scene.lines.map((line) => (
                    <div 
                      key={line.id}
                      ref={el => { if (el) lineRefs.current.set(line.id, el) }}
                      className={`transition-all duration-300 ${
                        playingLineId === line.id 
                          ? 'bg-green-500/5 -mx-4 px-4 py-2 rounded-lg' 
                          : ''
                      }`}
                    >
                      {line.componentType === 'dialogue' ? (
                        <div className="flex gap-4">
                          {/* Play indicator */}
                          <div className="w-8 flex-shrink-0 pt-1">
                            {playingLineId === line.id ? (
                              <div className="w-6 h-6 rounded-full bg-green-500 flex items-center justify-center">
                                <Volume2 className="w-3 h-3 text-black" />
                              </div>
                            ) : line.audioStatus === 'loading' ? (
                              <div className="w-6 h-6 rounded-full bg-amber-500/20 flex items-center justify-center">
                                <Loader2 className="w-3 h-3 text-amber-400 animate-spin" />
                              </div>
                            ) : line.audioUrl ? (
                              <button
                                onClick={() => playLine(line.id)}
                                className="w-6 h-6 rounded-full bg-[#1a1a1a] flex items-center justify-center text-green-500/60 hover:text-green-400 hover:bg-green-500/10 transition-all"
                              >
                                <Play className="w-3 h-3 ml-0.5" />
                              </button>
                            ) : (
                              <div className="w-6 h-6 rounded-full bg-[#111] border border-[#222] flex items-center justify-center">
                                <span className="w-1.5 h-1.5 rounded-full bg-gray-700" />
                              </div>
                            )}
                          </div>

                          {/* Content Column */}
                          <div className="flex-1">
                            {/* Character Name */}
                            <div className="flex items-center gap-2 mb-1">
                              <span className={`inline-flex items-center gap-1 text-[11px] font-semibold tracking-wide uppercase px-2 py-0.5 rounded-md ${
                                playingLineId === line.id
                                  ? 'bg-green-500/20 text-green-400 border border-green-500/30'
                                  : 'bg-purple-500/15 text-purple-300 border border-purple-500/25'
                              }`}>
                                {line.speakerEntity?.name ?? line.speaker ?? 'UNKNOWN'}
                              </span>
                              {line.audioUrl && (
                                <span className="w-1.5 h-1.5 rounded-full bg-green-500/40" title="Audio ready" />
                              )}
                            </div>

                            {/* Dialogue Text */}
                            <p className={`text-[15px] leading-relaxed ${
                              playingLineId === line.id ? 'text-white' : 'text-gray-300'
                            }`}>
                              {line.content}
                            </p>
                          </div>
                        </div>
                      ) : (
                        /* Action Line */
                        <div className="flex gap-4">
                          <div className="w-8 flex-shrink-0" />
                          <div className="flex-1">
                            <p className="text-[13px] text-gray-500 italic leading-relaxed">
                              {line.content}
                            </p>
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            ))}
          </div>

          {/* End Marker */}
          <div className="mt-16 text-center">
            <div className="flex items-center gap-4">
              <div className="flex-1 h-px bg-[#2a2a2a]" />
              <span className="text-[10px] text-gray-600 uppercase tracking-[0.2em]">End of Script</span>
              <div className="flex-1 h-px bg-[#2a2a2a]" />
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

// Voice status badge component
function VoiceBadge({ 
  character, 
  onGenerate 
}: { 
  character?: CharacterVoiceState
  onGenerate: () => void 
}) {
  if (!character) return null
  
  if (character.isGenerating) {
    return (
      <span className="flex items-center gap-1 text-[9px] text-amber-400 bg-amber-500/10 px-2 py-0.5 rounded-full">
        <Loader2 className="w-3 h-3 animate-spin" />
        Generating voice...
      </span>
    )
  }
  
  if (character.hasVoice) {
    return (
      <span 
        className="flex items-center gap-1 text-[9px] text-green-400 bg-green-500/10 px-2 py-0.5 rounded-full cursor-help"
        title={character.voiceDescription ?? 'Voice generated'}
      >
        <Volume2 className="w-3 h-3" />
        Voice ready
      </span>
    )
  }
  
  return (
    <button
      onClick={onGenerate}
      className="flex items-center gap-1 text-[9px] text-gray-500 bg-gray-500/10 hover:bg-amber-500/10 hover:text-amber-400 px-2 py-0.5 rounded-full transition-colors"
      title={character.voiceDescription ?? 'Click to generate voice'}
    >
      <Mic className="w-3 h-3" />
      Generate voice
    </button>
  )
}

// ═══════════════════════════════════════════════════════════════════════
// Voice Cast Panel — wizard for managing character voices
// ═══════════════════════════════════════════════════════════════════════

function VoiceCastPanel({
  entries,
  loading,
  batchGenerating,
  onGenerate,
  onBatchGenerate,
  onRefresh,
}: {
  entries: VoiceCastEntry[]
  loading: boolean
  batchGenerating: boolean
  onGenerate: (entityId: string) => void
  onBatchGenerate: () => void
  onRefresh: () => void
}) {
  const ready = entries.filter(e => e.tier === 'ready')
  const pending = entries.filter(e => e.tier === 'pending')
  const missing = entries.filter(e => e.tier === 'missing')

  if (loading) {
    return (
      <div className="px-4 py-6 border-b border-[#1a1a1a] bg-[#0d0d0d]">
        <div className="flex items-center gap-2 text-gray-500 text-xs">
          <Loader2 className="w-4 h-4 animate-spin" />
          Loading voice cast...
        </div>
      </div>
    )
  }

  return (
    <div className="border-b border-[#1a1a1a] bg-[#0d0d0d]">
      {/* Summary bar */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-[#141414]">
        <div className="flex items-center gap-4 text-[11px]">
          <span className="text-green-400">{ready.length} ready</span>
          <span className="text-amber-400">{pending.length} need voice</span>
          <span className="text-red-400">{missing.length} no description</span>
        </div>
        <div className="flex items-center gap-2">
          {pending.length > 0 && (
            <button
              onClick={onBatchGenerate}
              disabled={batchGenerating}
              className="flex items-center gap-1.5 px-3 py-1 bg-amber-600/20 border border-amber-600/40 rounded text-[11px] text-amber-400 hover:bg-amber-600/30 transition-colors disabled:opacity-50"
            >
              {batchGenerating ? (
                <><Loader2 className="w-3 h-3 animate-spin" /> Generating...</>
              ) : (
                <><Zap className="w-3 h-3" /> Generate All ({pending.length})</>
              )}
            </button>
          )}
          <button
            onClick={onRefresh}
            className="text-[10px] text-gray-600 hover:text-gray-400 transition-colors px-2 py-1"
          >
            Refresh
          </button>
        </div>
      </div>

      {/* Cast grid */}
      <div className="px-4 py-3 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2 max-h-[220px] overflow-y-auto">
        {entries.map(entry => (
          <VoiceCastCard key={entry.entityId} entry={entry} onGenerate={onGenerate} />
        ))}
        {entries.length === 0 && (
          <p className="col-span-full text-center text-gray-600 text-xs py-4">
            No character entities found. Run the pipeline first.
          </p>
        )}
      </div>
    </div>
  )
}

function VoiceCastCard({
  entry,
  onGenerate,
}: {
  entry: VoiceCastEntry
  onGenerate: (entityId: string) => void
}) {
  const tierStyles: Record<VoiceTier, { border: string; icon: React.ReactNode; label: string; labelColor: string }> = {
    ready: {
      border: 'border-green-500/25',
      icon: <CheckCircle2 className="w-3.5 h-3.5 text-green-400" />,
      label: 'Voice Ready',
      labelColor: 'text-green-400',
    },
    pending: {
      border: 'border-amber-500/25',
      icon: <FileText className="w-3.5 h-3.5 text-amber-400" />,
      label: 'Has Description',
      labelColor: 'text-amber-400',
    },
    missing: {
      border: 'border-red-500/20',
      icon: <XCircle className="w-3.5 h-3.5 text-red-400/60" />,
      label: 'No Description',
      labelColor: 'text-red-400/60',
    },
  }

  const style = tierStyles[entry.tier]

  return (
    <div className={`flex flex-col gap-1.5 p-2.5 rounded-lg border bg-[#111] ${style.border}`}>
      {/* Name + status */}
      <div className="flex items-center justify-between">
        <span className="text-[12px] text-white font-medium truncate mr-2">{entry.name}</span>
        {style.icon}
      </div>

      {/* Description preview */}
      {entry.voiceDescription ? (
        <p className="text-[10px] text-gray-500 leading-snug line-clamp-2" title={entry.voiceDescription}>
          {entry.voiceDescription}
        </p>
      ) : (
        <p className="text-[10px] text-gray-700 italic">No voice description enriched</p>
      )}

      {/* Action */}
      <div className="mt-auto pt-1">
        {entry.isGenerating ? (
          <span className="flex items-center gap-1 text-[10px] text-amber-400">
            <Loader2 className="w-3 h-3 animate-spin" />
            Generating...
          </span>
        ) : entry.tier === 'pending' ? (
          <button
            onClick={() => onGenerate(entry.entityId)}
            className="flex items-center gap-1 text-[10px] text-amber-400 hover:text-amber-300 transition-colors"
          >
            <Mic className="w-3 h-3" />
            Generate Voice
          </button>
        ) : entry.tier === 'ready' ? (
          <span className={`text-[10px] ${style.labelColor}`}>{style.label}</span>
        ) : (
          <span className="text-[10px] text-gray-700">Enrich entity first</span>
        )}
      </div>
    </div>
  )
}
