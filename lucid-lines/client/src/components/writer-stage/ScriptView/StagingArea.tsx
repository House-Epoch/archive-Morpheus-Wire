/**
 * Staging Area
 * 
 * Displays LLM-generated prose before it's committed to the document.
 * User can accept, reject, or edit the generated text.
 * Styled with distinct background to differentiate from user-written prose.
 */

import React, { useState, useRef, useEffect } from 'react'
import { Check, X, RefreshCw, Edit2, Sparkles } from 'lucide-react'

interface StagingAreaProps {
  content: string
  onAccept: () => void
  onReject: () => void
  onEdit: (content: string) => void
}

export default function StagingArea({
  content,
  onAccept,
  onReject,
  onEdit,
}: StagingAreaProps) {
  const [isEditing, setIsEditing] = useState(false)
  const [editedContent, setEditedContent] = useState(content)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  // Focus textarea when entering edit mode
  useEffect(() => {
    if (isEditing && textareaRef.current) {
      textareaRef.current.focus()
    }
  }, [isEditing])

  // Update edited content when prop changes
  useEffect(() => {
    setEditedContent(content)
  }, [content])

  const handleSaveEdit = () => {
    onEdit(editedContent)
    setIsEditing(false)
  }

  return (
    <div className="absolute bottom-4 left-4 right-4 bg-purple-900/20 border border-purple-500/30 rounded-lg overflow-hidden shadow-xl">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-2 bg-purple-900/30 border-b border-purple-500/20">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-purple-400" />
          <span className="text-sm font-medium text-purple-300">
            Generated Prose
          </span>
          <span className="text-xs text-purple-400/60">
            Review before accepting
          </span>
        </div>
        <div className="flex items-center gap-1">
          <button
            onClick={() => setIsEditing(!isEditing)}
            className={`p-1.5 rounded transition-colors ${
              isEditing
                ? 'bg-purple-500/30 text-purple-300'
                : 'text-purple-400 hover:text-purple-300 hover:bg-purple-500/20'
            }`}
            title={isEditing ? 'Save edits' : 'Edit'}
          >
            {isEditing ? <Check className="w-4 h-4" /> : <Edit2 className="w-4 h-4" />}
          </button>
          <button
            onClick={() => {
              // Regenerate would go here
            }}
            className="p-1.5 rounded text-purple-400 hover:text-purple-300 hover:bg-purple-500/20 transition-colors"
            title="Regenerate"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="p-4">
        {isEditing ? (
          <textarea
            ref={textareaRef}
            value={editedContent}
            onChange={(e) => setEditedContent(e.target.value)}
            className="w-full h-32 bg-[#0a0a0a] border border-purple-500/30 rounded p-3 text-gray-300 text-sm resize-none focus:outline-none focus:border-purple-500/50"
            onBlur={handleSaveEdit}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && e.metaKey) {
                handleSaveEdit()
              }
            }}
          />
        ) : (
          <div className="text-gray-300 text-sm leading-relaxed whitespace-pre-wrap">
            {content}
          </div>
        )}
      </div>

      {/* Action footer */}
      <div className="flex items-center justify-end gap-2 px-4 py-3 bg-purple-900/10 border-t border-purple-500/20">
        <button
          onClick={onReject}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm text-gray-400 hover:text-gray-300 hover:bg-[#2a2a2a] transition-colors"
        >
          <X className="w-4 h-4" />
          Reject
        </button>
        <button
          onClick={onAccept}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm bg-purple-600 hover:bg-purple-500 text-white transition-colors"
        >
          <Check className="w-4 h-4" />
          Accept
        </button>
      </div>
    </div>
  )
}
