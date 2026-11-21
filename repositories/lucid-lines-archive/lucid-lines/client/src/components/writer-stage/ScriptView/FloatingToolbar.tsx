/**
 * Floating Toolbar
 * 
 * Appears when text is selected in Script View.
 * Provides formatting actions and Ask Actor trigger.
 * Uses Floating UI for positioning.
 */

import React, { useState, useRef, useEffect } from 'react'
import { 
  Bold, 
  Italic, 
  MessageCircle, 
  ChevronDown,
  User,
  Bot,
} from 'lucide-react'
import { useFloating, offset, flip, shift, autoUpdate } from '@floating-ui/react'

interface FloatingToolbarProps {
  position: {
    from: number
    to: number
    text: string
    beatIds: string[]
  }
  characters: string[]
  onAskActor: (characterId: string) => void
  onBold: () => void
  onItalic: () => void
}

export default function FloatingToolbar({
  position,
  characters,
  onAskActor,
  onBold,
  onItalic,
}: FloatingToolbarProps) {
  const [isOpen, setIsOpen] = useState(false)
  const [showCharacterMenu, setShowCharacterMenu] = useState(false)
  const referenceRef = useRef<HTMLDivElement>(null)

  const { refs, floatingStyles, update } = useFloating({
    placement: 'top',
    middleware: [
      offset(8),
      flip(),
      shift({ padding: 8 }),
    ],
    whileElementsMounted: autoUpdate,
  })

  // Position the toolbar at selection
  useEffect(() => {
    const selection = window.getSelection()
    if (selection && selection.rangeCount > 0) {
      const range = selection.getRangeAt(0)
      const rect = range.getBoundingClientRect()
      
      // Create a virtual reference element at selection position
      const virtualEl = {
        getBoundingClientRect: () => ({
          x: rect.x,
          y: rect.y,
          top: rect.top,
          left: rect.left,
          bottom: rect.bottom,
          right: rect.right,
          width: rect.width,
          height: rect.height,
        }),
        contextElement: selection.anchorNode?.parentElement || undefined,
      }
      
      refs.setReference(virtualEl)
      update()
    }
  }, [position, refs, update])

  // Close on click outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (
        floatingRefs.floating.current &&
        !floatingRefs.floating.current.contains(e.target as Node)
      ) {
        setIsOpen(false)
        setShowCharacterMenu(false)
      }
    }

    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const floatingRefs = refs

  return (
    <div
      ref={floatingRefs.setFloating}
      style={floatingStyles}
      className="z-50"
    >
      <div className="flex items-center gap-1 px-2 py-1.5 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg shadow-xl">
        {/* Formatting buttons */}
        <button
          onMouseDown={(e) => { e.preventDefault(); onBold() }}
          className="p-1.5 rounded hover:bg-[#2a2a2a] text-gray-400 hover:text-white transition-colors"
          title="Bold"
        >
          <Bold className="w-4 h-4" />
        </button>
        <button
          onMouseDown={(e) => { e.preventDefault(); onItalic() }}
          className="p-1.5 rounded hover:bg-[#2a2a2a] text-gray-400 hover:text-white transition-colors"
          title="Italic"
        >
          <Italic className="w-4 h-4" />
        </button>

        <div className="w-px h-4 bg-[#2a2a2a] mx-1" />

        {/* Ask Actor button */}
        <div className="relative">
          <button
            onClick={() => setShowCharacterMenu(!showCharacterMenu)}
            className="flex items-center gap-1.5 px-2 py-1.5 rounded hover:bg-[#2a2a2a] text-amber-400 hover:text-amber-300 transition-colors"
            title="Ask Actor"
          >
            <Bot className="w-4 h-4" />
            <span className="text-xs font-medium">Ask Actor</span>
            <ChevronDown className="w-3 h-3" />
          </button>

          {/* Character selection dropdown */}
          {showCharacterMenu && (
            <div className="absolute top-full left-0 mt-1 w-48 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg shadow-xl py-1 z-50">
              <div className="px-3 py-1.5 text-xs text-gray-500 border-b border-[#2a2a2a]">
                Select character
              </div>
              {characters.length > 0 ? (
                characters.map((charId) => (
                  <button
                    key={charId}
                    onClick={() => {
                      onAskActor(charId)
                      setShowCharacterMenu(false)
                    }}
                    className="w-full flex items-center gap-2 px-3 py-2 text-sm text-gray-300 hover:text-white hover:bg-[#2a2a2a] transition-colors text-left"
                  >
                    <User className="w-4 h-4 text-gray-500" />
                    <span className="truncate">{charId.slice(0, 8)}...</span>
                  </button>
                ))
              ) : (
                <div className="px-3 py-2 text-sm text-gray-500">
                  No characters in scene
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
