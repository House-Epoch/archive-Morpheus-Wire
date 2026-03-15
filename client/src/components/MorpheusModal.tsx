import { useState } from 'react'
import { X, ArrowRight, RotateCw, Image } from 'lucide-react'

interface Message {
  role: 'user' | 'thoughts' | 'suggests'
  text: string
}

interface MorpheusModalProps {
  open: boolean
  onClose: () => void
  projectName: string
  scopePath: string
}

export default function MorpheusModal({ open, onClose, projectName, scopePath }: MorpheusModalProps) {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')

  if (!open) return null

  function handleSend() {
    if (!input.trim()) return
    const userMsg: Message = { role: 'user', text: input }
    setMessages((prev) => [
      ...prev,
      userMsg,
      {
        role: 'thoughts',
        text: 'Considering the narrative context and how this connects to the broader story arc...',
      },
      {
        role: 'suggests',
        text: 'Based on the current scene context, here is a suggestion that maintains narrative consistency while advancing the plot threads you have in motion.',
      },
    ])
    setInput('')
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="bg-[#111] border border-[#2a2a2a] rounded-xl w-full max-w-xl mx-4 shadow-2xl flex flex-col max-h-[80vh]">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-[#2a2a2a]">
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 rounded-lg bg-[#1a1a1a] border border-[#2a2a2a] flex items-center justify-center">
              <Image className="w-6 h-6 text-gray-500" />
            </div>
            <div>
              <h3 className="text-lg font-semibold text-white">Morpheus</h3>
              <p className="text-xs text-gray-500">Context Aware Assistant</p>
            </div>
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-gray-300">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Scope breadcrumb */}
        <div className="px-5 py-2 text-center">
          <span className="text-xs text-gray-500">
            {projectName} -- {scopePath}
          </span>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-5 py-3 space-y-3">
          {messages.length === 0 && (
            <p className="text-center text-gray-600 text-sm py-8">
              Ask Morpheus anything about your narrative...
            </p>
          )}
          {messages.map((msg, i) => {
            if (msg.role === 'user') {
              return (
                <div key={i} className="bg-[#5a5a00]/40 border border-[#7a7a00]/30 rounded-lg px-4 py-3 text-sm text-yellow-200">
                  {msg.text}
                </div>
              )
            }
            if (msg.role === 'thoughts') {
              return (
                <div key={i} className="bg-[#4a5a00]/30 border border-[#6a7a00]/30 rounded-lg px-4 py-3">
                  <span className="text-sm font-semibold text-yellow-300">Morpheus </span>
                  <span className="text-xs text-yellow-500/70">thoughts...</span>
                  <p className="text-sm text-yellow-200/80 mt-1">{msg.text}</p>
                </div>
              )
            }
            return (
              <div key={i} className="bg-green-900/30 border border-green-700/30 rounded-lg px-4 py-3">
                <span className="text-sm font-semibold text-green-300">Morpheus </span>
                <span className="text-xs text-green-500/70">suggests...</span>
                <p className="text-sm text-green-200/80 mt-1">{msg.text}</p>
              </div>
            )
          })}
        </div>

        {/* Action buttons (show when there are suggestions) */}
        {messages.some((m) => m.role === 'suggests') && (
          <div className="flex items-center gap-2 px-5 py-2">
            <button className="px-3 py-1.5 text-xs font-medium bg-[#1a1a1a] border border-green-600/50 text-green-400 rounded-md hover:bg-green-600/10">
              Insert to Script
            </button>
            <button className="flex items-center gap-1 px-3 py-1.5 text-xs font-medium bg-[#1a1a1a] border border-[#333] text-gray-400 rounded-md hover:text-white">
              <RotateCw className="w-3 h-3" />
              Revise
            </button>
            <button
              onClick={() => setMessages([])}
              className="flex items-center gap-1 px-3 py-1.5 text-xs font-medium bg-[#1a1a1a] border border-[#333] text-gray-400 rounded-md hover:text-white"
            >
              <X className="w-3 h-3" />
              Dismiss
            </button>
          </div>
        )}

        {/* Input */}
        <div className="flex items-center gap-3 px-5 py-4 border-t border-[#2a2a2a]">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSend()}
            className="flex-1 px-4 py-3 bg-[#1a1a1a] border border-[#333] rounded-lg text-white placeholder-gray-600 focus:outline-none focus:border-green-500/50 text-sm"
            placeholder="Ask Morpheus Anything"
          />
          <button
            onClick={handleSend}
            className="w-11 h-11 bg-green-600 hover:bg-green-500 rounded-lg flex items-center justify-center transition-colors"
          >
            <ArrowRight className="w-5 h-5 text-white" />
          </button>
        </div>
      </div>
    </div>
  )
}
