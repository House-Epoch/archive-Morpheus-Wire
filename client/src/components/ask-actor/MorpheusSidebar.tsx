/**
 * Morpheus Sidebar - Ask Actor Chat Interface
 * 
 * Conversational roleplay mode with selected character.
 * Full chat history with context-aware responses.
 */

import React, { useState, useRef, useEffect } from 'react'
import { Send, User, Bot, X, Minimize, Maximize, Sparkles } from 'lucide-react'
import type { AskActorMessage } from '../../lib/types/new-operations'

interface MorpheusSidebarProps {
  characterId: string | null
  characterName?: string
  isOpen: boolean
  onClose: () => void
  onPin: () => void
  isPinned: boolean
  sourceId: string | null
  currentSceneId?: string
}

export default function MorpheusSidebar({
  characterId,
  characterName,
  isOpen,
  onClose,
  onPin,
  isPinned,
  sourceId,
  currentSceneId,
}: MorpheusSidebarProps) {
  const [messages, setMessages] = useState<AskActorMessage[]>([])
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isMinimized, setIsMinimized] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Focus input when opened
  useEffect(() => {
    if (isOpen && !isMinimized) {
      inputRef.current?.focus()
    }
  }, [isOpen, isMinimized])

  // Reset messages when character changes
  useEffect(() => {
    setMessages([])
  }, [characterId])

  const handleSend = async () => {
    if (!input.trim() || !characterId || !sourceId) return

    const userMessage: AskActorMessage = {
      id: Date.now().toString(),
      role: 'user',
      content: input,
      timestamp: new Date().toISOString(),
    }

    setMessages(prev => [...prev, userMessage])
    setInput('')
    setIsLoading(true)

    try {
      // In real implementation, call API
      // const response = await sendAskActorMessage(characterId, [...messages, userMessage], {
      //   currentSceneId,
      // })

      // Mock response
      await new Promise(resolve => setTimeout(resolve, 1000))
      const assistantMessage: AskActorMessage = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: `[As ${characterName || 'Character'}]: I understand your question. Let me think about this from my perspective...`,
        timestamp: new Date().toISOString(),
      }

      setMessages(prev => [...prev, assistantMessage])
    } catch (error) {
      console.error('Ask Actor error:', error)
    } finally {
      setIsLoading(false)
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  if (!isOpen) return null

  return (
    <div
      className={`fixed right-0 top-16 bottom-0 bg-[#0f0f0f] border-l border-[#1a1a1a] shadow-2xl transition-all duration-200 z-40 ${
        isMinimized ? 'w-12' : 'w-80'
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-[#1a1a1a]">
        {!isMinimized && (
          <>
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-full bg-amber-500/20 flex items-center justify-center">
                <Bot className="w-4 h-4 text-amber-400" />
              </div>
              <div>
                <p className="text-sm font-medium text-gray-200">
                  {characterName || 'Ask Actor'}
                </p>
                <p className="text-xs text-gray-500">
                  {isLoading ? 'Thinking...' : 'In character'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-1">
              <button
                onClick={onPin}
                className={`p-1.5 rounded hover:bg-[#2a2a2a] transition-colors ${
                  isPinned ? 'text-amber-400' : 'text-gray-500'
                }`}
                title={isPinned ? 'Unpin' : 'Pin to margin'}
              >
                {isPinned ? <Maximize className="w-4 h-4" /> : <Minimize className="w-4 h-4" />}
              </button>
              <button
                onClick={() => setIsMinimized(true)}
                className="p-1.5 rounded hover:bg-[#2a2a2a] text-gray-500 hover:text-gray-300 transition-colors"
              >
                <Minimize className="w-4 h-4" />
              </button>
              <button
                onClick={onClose}
                className="p-1.5 rounded hover:bg-[#2a2a2a] text-gray-500 hover:text-gray-300 transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </>
        )}
        {isMinimized && (
          <button
            onClick={() => setIsMinimized(false)}
            className="w-full flex justify-center py-2 text-gray-500 hover:text-gray-300"
          >
            <Bot className="w-5 h-5" />
          </button>
        )}
      </div>

      {!isMinimized && (
        <>
          {/* Messages */}
          <div className="h-[calc(100%-8rem)] overflow-y-auto p-3 space-y-3">
            {messages.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center p-4">
                <Sparkles className="w-8 h-8 text-amber-500/50 mb-2" />
                <p className="text-sm text-gray-500">
                  Ask {characterName || 'the character'} anything about the scene...
                </p>
                <p className="text-xs text-gray-600 mt-1">
                  They'll respond in character with their knowledge up to this point.
                </p>
              </div>
            ) : (
              messages.map((message) => (
                <div
                  key={message.id}
                  className={`flex gap-2 ${
                    message.role === 'user' ? 'flex-row-reverse' : ''
                  }`}
                >
                  <div
                    className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${
                      message.role === 'user'
                        ? 'bg-gray-700'
                        : 'bg-amber-500/20'
                    }`}
                  >
                    {message.role === 'user' ? (
                      <User className="w-3.5 h-3.5 text-gray-400" />
                    ) : (
                      <Bot className="w-3.5 h-3.5 text-amber-400" />
                    )}
                  </div>
                  <div
                    className={`max-w-[80%] px-3 py-2 rounded-lg text-sm ${
                      message.role === 'user'
                        ? 'bg-gray-700 text-gray-200'
                        : 'bg-[#1a1a1a] text-gray-300 border border-[#2a2a2a]'
                    }`}
                  >
                    {message.content}
                  </div>
                </div>
              ))
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Input */}
          <div className="absolute bottom-0 left-0 right-0 p-3 bg-[#0f0f0f] border-t border-[#1a1a1a]">
            <div className="flex items-end gap-2">
              <textarea
                ref={inputRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={`Ask ${characterName || 'character'}...`}
                className="flex-1 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg px-3 py-2 text-sm text-gray-300 placeholder-gray-600 resize-none focus:outline-none focus:border-gray-500"
                rows={2}
              />
              <button
                onClick={handleSend}
                disabled={!input.trim() || isLoading}
                className="p-2 bg-amber-600 hover:bg-amber-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg text-white transition-colors"
              >
                <Send className="w-4 h-4" />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
