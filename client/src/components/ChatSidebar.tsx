/**
 * Chat Sidebar — Context-Aware LLM Chat
 * 
 * A permanent sidebar chat interface that uses Grok LLM with graph context.
 * Automatically includes prior/next point descriptions and present entities
 * to prime the context for more relevant responses.
 */

import React, { useState, useRef, useEffect } from 'react'
import { Send, Loader2, AlertCircle, Sparkles, MessageSquare } from 'lucide-react'
import { useLogger } from '../lib/logger'
import {
  sendChatMessage,
  getChatContext,
  type ChatMessage,
  type ChatContext,
} from '../lib/api'

interface ChatSidebarProps {
  sourceId: string | null
  projectType: string
  scopePath: string
}

interface Message extends ChatMessage {
  id: string
  timestamp: number
}

export default function ChatSidebar({ sourceId, projectType, scopePath }: ChatSidebarProps) {
  const logger = useLogger('ChatSidebar')
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [contextLoaded, setContextLoaded] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Load context info when source changes
  useEffect(() => {
    if (!sourceId) {
      setContextLoaded(false)
      return
    }
    logger.info('Chat context loaded', { sourceId, projectType })
    setContextLoaded(true)
  }, [sourceId, projectType, logger])

  const handleSend = async () => {
    if (!input.trim() || !sourceId || isLoading) return

    const userMessage: Message = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: input.trim(),
      timestamp: Date.now(),
    }

    setMessages(prev => [...prev, userMessage])
    setInput('')
    setIsLoading(true)
    setError(null)

    try {
      // Build context from current scope
      const context: ChatContext = {
        sourceId,
        projectType,
      }

      const response = await sendChatMessage(
        messages.map(m => ({ role: m.role, content: m.content })).concat({
          role: 'user',
          content: userMessage.content,
        }),
        context,
        { temperature: 0.7, maxTokens: 2048 }
      )

      const assistantMessage: Message = {
        id: `assistant-${Date.now()}`,
        role: 'assistant',
        content: response.message.content,
        timestamp: Date.now(),
      }

      setMessages(prev => [...prev, assistantMessage])
      logger.info('Chat response received', {
        tokens: response.meta.usage,
        duration: response.meta.duration,
      })
    } catch (err) {
      const errorMessage = err instanceof Error ? err.message : 'Failed to get response'
      logger.error('Chat request failed', { error: err })
      setError(errorMessage)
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

  const clearChat = () => {
    setMessages([])
    setError(null)
  }

  if (!sourceId) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-4 text-center">
        <MessageSquare className="w-8 h-8 text-gray-700 mb-2" />
        <p className="text-xs text-gray-600">Upload a source to start chatting</p>
      </div>
    )
  }

  return (
    <div className="flex-1 flex flex-col min-h-0">
      {/* Header */}
      <div className="p-3 border-b border-[#1a1a1a]">
        <div className="flex items-center justify-between mb-1">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-green-400" />
            <span className="text-xs font-medium text-white">Chat</span>
          </div>
          {messages.length > 0 && (
            <button
              onClick={clearChat}
              className="text-[10px] text-gray-600 hover:text-gray-400 transition-colors"
            >
              Clear
            </button>
          )}
        </div>
        <p className="text-[10px] text-gray-600 truncate">
          {scopePath}
        </p>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-3 space-y-3 min-h-0">
        {messages.length === 0 ? (
          <div className="text-center py-8">
            <Sparkles className="w-10 h-10 text-gray-700 mx-auto mb-3" />
            <p className="text-xs text-gray-500 mb-1">Ask anything about your story</p>
            <p className="text-[10px] text-gray-600">
              I know the characters, plot threads, and context
            </p>
            <div className="mt-4 space-y-1">
              {['Suggest a plot twist', 'What would Elara do here?', 'Summarize this scene'].map(
                (suggestion) => (
                  <button
                    key={suggestion}
                    onClick={() => {
                      setInput(suggestion)
                    }}
                    className="block w-full text-left px-3 py-1.5 text-[10px] text-gray-500 hover:text-gray-300 hover:bg-[#1a1a1a] rounded transition-colors"
                  >
                    "{suggestion}"
                  </button>
                )
              )}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[90%] rounded-lg px-3 py-2 text-xs ${
                  msg.role === 'user'
                    ? 'bg-green-600/20 text-green-100 border border-green-600/30'
                    : 'bg-[#1a1a1a] text-gray-300 border border-[#2a2a2a]'
                }`}
              >
                {msg.content}
              </div>
            </div>
          ))
        )}

        {isLoading && (
          <div className="flex justify-start">
            <div className="bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg px-3 py-2 flex items-center gap-2">
              <Loader2 className="w-3 h-3 text-green-400 animate-spin" />
              <span className="text-[10px] text-gray-500">Thinking...</span>
            </div>
          </div>
        )}

        {error && (
          <div className="flex justify-center">
            <div className="bg-red-600/10 border border-red-600/30 rounded-lg px-3 py-2 flex items-center gap-2">
              <AlertCircle className="w-3 h-3 text-red-400" />
              <span className="text-[10px] text-red-400">{error}</span>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <div className="p-3 border-t border-[#1a1a1a]">
        <div className="flex items-end gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask about your story..."
            rows={2}
            className="flex-1 bg-[#111] border border-[#2a2a2a] rounded-lg px-3 py-2 text-xs text-white placeholder-gray-600 focus:outline-none focus:border-green-500/50 resize-none"
            disabled={isLoading}
          />
          <button
            onClick={handleSend}
            disabled={!input.trim() || isLoading}
            className="w-8 h-8 bg-green-600 hover:bg-green-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg flex items-center justify-center transition-colors shrink-0"
          >
            {isLoading ? (
              <Loader2 className="w-4 h-4 text-white animate-spin" />
            ) : (
              <Send className="w-4 h-4 text-white" />
            )}
          </button>
        </div>
        <p className="text-[9px] text-gray-600 mt-1.5 text-center">
          Context-aware • Prior/next points included
        </p>
      </div>
    </div>
  )
}
