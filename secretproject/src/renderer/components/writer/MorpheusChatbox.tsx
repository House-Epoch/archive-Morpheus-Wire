/**
 * MorpheusChatbox — CLR-012 Chronograph chatbox AI assistant.
 * Freeform Q&A powered by the Input Judge context resolution.
 */
import { useState, useRef, useEffect } from 'react';
import { useMorpheusStore } from '../../stores/morpheus-store';
import { api } from '../../ipc/renderer-api';
import { cn } from '../../lib/utils';

export function MorpheusChatbox() {
  const { chatMessages, chatLoading, chatPointId, addChatMessage, setChatLoading, clearChat } = useMorpheusStore();
  const [input, setInput] = useState('');
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [chatMessages]);

  const handleSend = async () => {
    const query = input.trim();
    if (!query || chatLoading) return;

    setInput('');
    addChatMessage({ role: 'user', content: query, timestamp: Date.now() });
    setChatLoading(true);

    try {
      const result = await api.context.resolve(query, {
        pointId: chatPointId ?? undefined,
        maxResponseTokens: 1024,
      });
      addChatMessage({ role: 'assistant', content: result.response, timestamp: Date.now() });
    } catch {
      addChatMessage({
        role: 'assistant',
        content: 'Error: Could not get a response. Check your LLM connection.',
        timestamp: Date.now(),
      });
    }
    setChatLoading(false);
  };

  return (
    <div className="border border-border rounded-xl bg-bg-secondary flex flex-col h-80">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-border">
        <span className="text-xs font-semibold text-text-primary flex items-center gap-1.5">
          <span className="text-purple-400">&#9672;</span> Morpheus
        </span>
        {chatMessages.length > 0 && (
          <button onClick={clearChat} className="text-[10px] text-text-muted hover:text-text-secondary">
            Clear
          </button>
        )}
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-3 py-2 space-y-2">
        {chatMessages.length === 0 && !chatLoading && (
          <p className="text-xs text-text-muted text-center py-6">
            Ask Morpheus about your story, characters, or plot structure.
          </p>
        )}
        {chatMessages.map((msg, i) => (
          <div
            key={i}
            className={cn(
              'text-xs rounded-lg px-3 py-2 max-w-[85%]',
              msg.role === 'user'
                ? 'ml-auto bg-accent/10 text-text-primary'
                : 'bg-bg-tertiary text-text-secondary',
            )}
          >
            <div className="whitespace-pre-wrap">{msg.content}</div>
          </div>
        ))}
        {chatLoading && (
          <div className="text-xs text-text-muted animate-pulse px-3 py-2">
            Morpheus is thinking...
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <div className="px-3 py-2 border-t border-border flex gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSend()}
          placeholder="Ask about your story..."
          className="flex-1 bg-bg-tertiary text-xs text-text-primary rounded-lg px-3 py-1.5 focus:outline-none focus:ring-1 focus:ring-accent placeholder:text-text-muted"
          disabled={chatLoading}
        />
        <button
          onClick={handleSend}
          disabled={chatLoading || !input.trim()}
          className="px-3 py-1.5 text-xs bg-accent text-white rounded-lg hover:bg-accent/90 disabled:opacity-50 transition-colors"
        >
          Send
        </button>
      </div>
    </div>
  );
}
