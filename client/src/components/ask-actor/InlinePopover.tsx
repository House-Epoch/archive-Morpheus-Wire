/**
 * Ask Actor Inline Popover
 * 
 * Non-modal popover that appears when user highlights text and selects "Ask Actor".
 * Character provides unfiltered internal reaction to the highlighted events.
 * Can pin to margin if user keeps typing.
 */

import React, { useState, useEffect } from 'react'
import { 
  X, 
  MessageSquare, 
  PanelRight, 
  Loader2,
  Quote,
  User,
} from 'lucide-react'
import type { InlineOpinionResponse } from '../../lib/types/new-operations'

interface InlinePopoverProps {
  characterId: string
  characterName: string
  highlightedText: string
  beatIds: string[]
  position: { x: number; y: number }
  isPinned: boolean
  onClose: () => void
  onPin: () => void
  onMoveToSidebar: () => void
  onInsertToDraft: (text: string) => void
}

export default function InlinePopover({
  characterId,
  characterName,
  highlightedText,
  beatIds,
  position,
  isPinned,
  onClose,
  onPin,
  onMoveToSidebar,
  onInsertToDraft,
}: InlinePopoverProps) {
  const [response, setResponse] = useState<InlineOpinionResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Fetch opinion on mount
  useEffect(() => {
    fetchOpinion()
  }, [characterId, highlightedText, beatIds])

  const fetchOpinion = async () => {
    setIsLoading(true)
    setError(null)

    try {
      // In real implementation, call API
      // const result = await getInlineOpinion({
      //   characterId,
      //   beatIds,
      //   highlightedProse: highlightedText,
      //   previousBeats: [],
      // })

      // Mock response
      await new Promise(resolve => setTimeout(resolve, 1500))
      setResponse({
        reaction: `*${characterName} feels a tightening in their chest as they read this.*

"So this is what they think of me..." A bitter smile crosses their face. The words cut deeper than expected, but they can't show weakness. Not now. Not ever.

They read it again, slower this time, searching for the hidden meaning behind each phrase. Is this a threat? A warning? Or simply the truth they've been avoiding?`,
        characterState: {
          outfit: 'Formal attire, slightly disheveled',
          mood: 'Conflicted, defensive',
          injuries: ['Fresh bruise on left wrist'],
        },
        suggestedDialogue: `"You didn't have to put it so... plainly."`,
      })
    } catch (err) {
      setError('Failed to get character reaction')
    } finally {
      setIsLoading(false)
    }
  }

  // If pinned, render as margin panel
  if (isPinned) {
    return (
      <div className="fixed right-4 top-1/4 w-80 bg-[#111] border border-[#2a2a2a] rounded-lg shadow-2xl z-50">
        <PinnedContent
          characterName={characterName}
          response={response}
          isLoading={isLoading}
          error={error}
          onClose={onClose}
          onInsertToDraft={onInsertToDraft}
          onMoveToSidebar={onMoveToSidebar}
        />
      </div>
    )
  }

  // Floating popover
  return (
    <div
      className="fixed z-50 w-96"
      style={{
        left: Math.min(position.x, window.innerWidth - 400),
        top: Math.max(position.y - 100, 10),
      }}
    >
      <div className="bg-[#111] border border-[#2a2a2a] rounded-lg shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-3 py-2 bg-[#1a1a1a] border-b border-[#2a2a2a]">
          <div className="flex items-center gap-2">
            <div className="w-6 h-6 rounded-full bg-amber-500/20 flex items-center justify-center">
              <User className="w-3 h-3 text-amber-400" />
            </div>
            <div>
              <span className="text-sm font-medium text-gray-200">
                {characterName}
              </span>
              {response?.characterState && (
                <span className="text-xs text-gray-500 ml-2">
                  ({response.characterState.mood})
                </span>
              )}
            </div>
          </div>
          <div className="flex items-center gap-1">
            <button
              onClick={onPin}
              className="p-1.5 rounded hover:bg-[#2a2a2a] text-gray-500 hover:text-gray-300 transition-colors"
              title="Pin to margin"
            >
              <PanelRight className="w-4 h-4" />
            </button>
            <button
              onClick={onClose}
              className="p-1.5 rounded hover:bg-[#2a2a2a] text-gray-500 hover:text-gray-300 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="p-4">
          {/* Highlighted text context */}
          <div className="mb-3 p-2 bg-[#0a0a0a] border border-[#2a2a2a] rounded">
            <div className="flex items-center gap-1.5 text-xs text-gray-500 mb-1">
              <Quote className="w-3 h-3" />
              <span>Selected text</span>
            </div>
            <p className="text-xs text-gray-400 italic line-clamp-2">
              "{highlightedText}"
            </p>
          </div>

          {/* Loading state */}
          {isLoading && (
            <div className="flex items-center justify-center py-8">
              <Loader2 className="w-5 h-5 text-amber-500 animate-spin" />
              <span className="ml-2 text-sm text-gray-500">
                {characterName} is thinking...
              </span>
            </div>
          )}

          {/* Error state */}
          {error && (
            <div className="py-4 text-center">
              <p className="text-sm text-red-400">{error}</p>
              <button
                onClick={fetchOpinion}
                className="mt-2 text-xs text-gray-500 hover:text-gray-300 underline"
              >
                Retry
              </button>
            </div>
          )}

          {/* Response */}
          {response && !isLoading && !error && (
            <>
              <div className="text-sm text-gray-300 leading-relaxed whitespace-pre-wrap">
                {response.reaction}
              </div>

              {/* Suggested dialogue */}
              {response.suggestedDialogue && (
                <div className="mt-4 p-3 bg-amber-500/10 border border-amber-500/20 rounded">
                  <p className="text-xs text-amber-400/70 mb-1">Suggested dialogue:</p>
                  <p className="text-sm text-amber-300 italic">
                    {response.suggestedDialogue}
                  </p>
                </div>
              )}

              {/* Character state indicators */}
              {response.characterState && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {response.characterState.outfit && (
                    <span className="px-2 py-0.5 bg-[#2a2a2a] rounded text-[10px] text-gray-500">
                      👕 {response.characterState.outfit}
                    </span>
                  )}
                  {response.characterState.injuries?.map((injury, i) => (
                    <span key={i} className="px-2 py-0.5 bg-red-500/10 rounded text-[10px] text-red-400">
                      🩹 {injury}
                    </span>
                  ))}
                </div>
              )}
            </>
          )}
        </div>

        {/* Action footer */}
        {response && !isLoading && !error && (
          <div className="flex items-center gap-2 px-3 py-2 bg-[#1a1a1a] border-t border-[#2a2a2a]">
            <button
              onClick={() => onInsertToDraft(response.reaction)}
              className="flex-1 px-3 py-1.5 bg-green-600/20 hover:bg-green-600/30 text-green-400 border border-green-600/30 rounded text-sm transition-colors"
            >
              Insert to Draft
            </button>
            <button
              onClick={onMoveToSidebar}
              className="flex-1 px-3 py-1.5 bg-[#2a2a2a] hover:bg-[#333] text-gray-300 rounded text-sm transition-colors"
            >
              Move to Sidebar
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

// Pinned panel content (shared between pinned and inline states)
function PinnedContent({
  characterName,
  response,
  isLoading,
  error,
  onClose,
  onInsertToDraft,
  onMoveToSidebar,
}: {
  characterName: string
  response: InlineOpinionResponse | null
  isLoading: boolean
  error: string | null
  onClose: () => void
  onInsertToDraft: (text: string) => void
  onMoveToSidebar: () => void
}) {
  return (
    <>
      <div className="flex items-center justify-between px-3 py-2 bg-[#1a1a1a] border-b border-[#2a2a2a]">
        <div className="flex items-center gap-2">
          <User className="w-4 h-4 text-amber-400" />
          <span className="text-sm font-medium text-gray-200">
            {characterName} (pinned)
          </span>
        </div>
        <button
          onClick={onClose}
          className="p-1.5 rounded hover:bg-[#2a2a2a] text-gray-500 hover:text-gray-300"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="p-4 max-h-96 overflow-y-auto">
        {isLoading && (
          <div className="flex items-center justify-center py-8">
            <Loader2 className="w-5 h-5 text-amber-500 animate-spin" />
            <span className="ml-2 text-sm text-gray-500">Thinking...</span>
          </div>
        )}

        {error && (
          <p className="text-sm text-red-400 text-center py-4">{error}</p>
        )}

        {response && (
          <>
            <div className="text-sm text-gray-300 leading-relaxed whitespace-pre-wrap">
              {response.reaction}
            </div>

            <div className="mt-4 flex items-center gap-2">
              <button
                onClick={() => onInsertToDraft(response.reaction)}
                className="flex-1 px-3 py-1.5 bg-green-600/20 text-green-400 border border-green-600/30 rounded text-sm"
              >
                Insert
              </button>
              <button
                onClick={onMoveToSidebar}
                className="flex-1 px-3 py-1.5 bg-[#2a2a2a] text-gray-300 rounded text-sm"
              >
                To Sidebar
              </button>
            </div>
          </>
        )}
      </div>
    </>
  )
}
