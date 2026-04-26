import { useState, useRef, useEffect } from 'react';
import { useMorpheusStore } from '../store';
import API from '../services/api';
import { Check, Film, PanelLeft, Pencil, RefreshCw } from 'lucide-react';
import type { AgentMessage } from '../types';
import { ChatVisualAttachments } from './ChatVisualAttachments';

type CheckpointAction = NonNullable<AgentMessage['checkpoint']>['actions'][number];

const CHECKPOINT_ACTION_LABEL: Record<CheckpointAction, string> = {
  new_seed: 'New Seed',
  edit: 'Edit',
  accept: 'Accept',
};

export function MobileAgentChat() {
  const { 
    messages, 
    addMessage, 
    setMessages,
    updateMessage,
    currentProject,
    hydrateWorkspace,
    focusedItem, 
    setFocusedItem,
    selectedItems,
    setMobileView,
    setIsTimelineTrayOpen,
    highlightedItem,
    setHighlightedItem,
  } = useMorpheusStore();

  const [inputValue, setInputValue] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const [checkpointError, setCheckpointError] = useState<string | null>(null);
  const [checkpointAction, setCheckpointAction] = useState<CheckpointAction | null>(null);
  const [chatMode, setChatMode] = useState<'suggest' | 'apply' | 'regenerate'>('suggest');
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const currentProjectId = currentProject?.id ?? null;

  // Check for injected draft from long press
  useEffect(() => {
    const draft = window.__chatDraft;
    if (draft) {
      setInputValue(draft);
      window.__chatDraft = null;
      inputRef.current?.focus();
    }
  }, [highlightedItem]);

  // Clear highlight after 3 seconds
  useEffect(() => {
    if (highlightedItem) {
      const timer = setTimeout(() => {
        setHighlightedItem(null);
      }, 3000);
      return () => clearTimeout(timer);
    }
  }, [highlightedItem, setHighlightedItem]);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const activeCheckpointGate =
    currentProject?.status === 'skeleton_review'
      ? 'skeleton'
      : currentProject?.status === 'entity_review'
        ? 'entity_review'
        : currentProject?.status === 'reference_review'
        ? 'references'
        : currentProject?.status === 'timeline_review'
          ? 'timeline'
          : null;
  const activeCheckpoint = [...messages]
    .reverse()
    .find(
      (message) =>
        message.role === 'system' &&
        message.checkpoint &&
        message.checkpoint.gate === activeCheckpointGate &&
        !message.checkpoint.resolved &&
        (!message.checkpoint.projectId || message.checkpoint.projectId === currentProjectId)
    );

  useEffect(() => {
    if (!currentProjectId) {
      return;
    }
    void API.chat.setFocus(currentProjectId, focusedItem).catch((error) => {
      console.error('Failed to sync mobile chat focus:', error);
    });
  }, [currentProjectId, focusedItem]);

  const handleCheckpointAction = async (message: AgentMessage, action: CheckpointAction) => {
    if (!currentProject || !message.checkpoint || checkpointAction) {
      return;
    }
    const feedback = inputValue.trim();
    if (action === 'edit' && !feedback) {
      setCheckpointError('Add a short change request before sending an edit.');
      return;
    }
    setCheckpointError(null);
    setCheckpointAction(action);
    try {
      if (action === 'new_seed') {
        await API.skeleton.generate(currentProject.id);
        const snapshot = await API.workspace.get(currentProject.id);
        hydrateWorkspace(snapshot);
      } else if (action === 'edit') {
        if (message.checkpoint.gate === 'skeleton') {
          await API.skeleton.requestEdit(currentProject.id, feedback);
        } else {
          await API.workflow.requestChanges(currentProject.id, message.checkpoint.gate, feedback);
        }
        const snapshot = await API.workspace.get(currentProject.id);
        hydrateWorkspace(snapshot);
        setInputValue('');
      } else if (action === 'accept') {
        const snapshot = await API.workflow.approve(currentProject.id, message.checkpoint.gate);
        hydrateWorkspace(snapshot);
        setInputValue('');
      }
      updateMessage(message.id, (current) => ({
        ...current,
        checkpoint: current.checkpoint ? { ...current.checkpoint, resolved: true } : current.checkpoint,
      }));
    } catch (error) {
      console.error(`Failed mobile checkpoint action ${action}:`, error);
      setCheckpointError(error instanceof Error ? error.message : 'Checkpoint action failed.');
    } finally {
      setCheckpointAction(null);
    }
  };

  const handleSend = async () => {
    if (activeCheckpoint) {
      await handleCheckpointAction(activeCheckpoint, 'edit');
      return;
    }
    if (isTyping) return;
    if (!inputValue.trim()) return;

    const content = inputValue.trim();
    const focusTarget = focusedItem
      ? {
          type: focusedItem.type as 'storyboard' | 'entity' | 'scene' | 'frame',
          id: focusedItem.id,
          name: focusedItem.name,
        }
      : undefined;
    const focusTargets = selectedItems.length
      ? selectedItems.map((item) => ({
          type: item.type,
          id: item.id,
          name: item.name,
        }))
      : undefined;

    addMessage({
      role: 'user',
      content,
      mode: chatMode,
      focusTarget,
    });

    setInputValue('');
    setFocusedItem(null);
    setIsTyping(true);

    if (!currentProject) {
      setIsTyping(false);
      return;
    }

    try {
      await API.chat.sendMessage(currentProject.id, { content, mode: chatMode, focusTarget, focusTargets });
      const [history, snapshot] = await Promise.all([
        API.chat.getHistory(currentProject.id),
        API.workspace.get(currentProject.id),
      ]);
      setMessages(history);
      hydrateWorkspace(snapshot);
    } catch (error) {
      console.error('Failed to send mobile Morpheus message:', error);
      addMessage({
        role: 'agent',
        content: 'I could not reach the Morpheus runtime. Check the deployment logs and try again.',
      });
    } finally {
      setIsTyping(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  const renderCheckpointActions = (message: AgentMessage) => {
    if (!message.checkpoint) return null;
    if (message.id !== activeCheckpoint?.id) return null;
    return (
      <div className="checkpoint-actions">
        {message.checkpoint.actions.map((action) => {
          const isBusy = checkpointAction === action;
          const disabled = Boolean(checkpointAction) || (action === 'edit' && !inputValue.trim());
          const Icon = action === 'accept' ? Check : action === 'new_seed' ? RefreshCw : Pencil;
          return (
            <button
              key={action}
              type="button"
              className={`checkpoint-action checkpoint-action-${action}`}
              onClick={() => void handleCheckpointAction(message, action)}
              disabled={disabled}
            >
              <Icon size={14} />
              {isBusy ? 'Working...' : CHECKPOINT_ACTION_LABEL[action]}
            </button>
          );
        })}
      </div>
    );
  };

  const checkpointLabel = (message: AgentMessage) => {
    if (!message.checkpoint) return '';
    if (message.checkpoint.gate === 'entity_review') return 'entity review';
    return `${message.checkpoint.gate} review`;
  };

  return (
    <div
      data-testid="mobile-agent-chat"
      style={{
      display: 'flex',
      flexDirection: 'column',
      height: '100%',
      background: 'var(--bg-primary)',
    }}
    >
      {/* Header */}
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '12px 16px',
        borderBottom: '1px solid var(--border-subtle)',
        background: 'var(--bg-secondary)',
      }}>
        <button 
          data-testid="mobile-chat-open-details"
          onClick={() => setMobileView('details')}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            background: 'none',
            border: 'none',
            color: 'var(--text-primary)',
            fontSize: '14px',
            padding: '8px',
          }}
        >
          <PanelLeft size={20} />
          <span>Details</span>
        </button>
        
        <span style={{ fontSize: '14px', fontWeight: 500 }}>Morpheus Wire</span>
        
        <button 
          data-testid="mobile-chat-open-timeline"
          onClick={() => setIsTimelineTrayOpen(true)}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            background: 'none',
            border: 'none',
            color: 'var(--text-primary)',
            fontSize: '14px',
            padding: '8px',
          }}
        >
          <Film size={20} />
          <span>Timeline</span>
        </button>
      </div>

      {/* Highlight Banner */}
      {highlightedItem && (
        <div style={{
          padding: '10px 16px',
          background: 'rgba(16, 185, 129, 0.15)',
          borderBottom: '1px solid var(--success)',
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
        }}>
          <div style={{
            width: '8px',
            height: '8px',
            borderRadius: '50%',
            background: 'var(--success)',
            animation: 'pulse 1s infinite',
          }} />
          <span style={{ fontSize: '13px', color: 'var(--success)' }}>
            Focusing on: <strong>{highlightedItem.name}</strong>
          </span>
        </div>
      )}

      {/* Messages */}
      <div style={{
        flex: 1,
        overflowY: 'auto',
        padding: '16px',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
      }}>
        {messages.length === 0 && (
          <div style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            height: '100%',
            gap: '16px',
            color: 'var(--text-muted)',
          }}>
            <p style={{ fontSize: '14px', textAlign: 'center' }}>
              Dream in plain language. Ask for a frame, scene, or reference change.
            </p>
          </div>
        )}
        
        {messages.map((message) => (
          message.role === 'system' && message.checkpoint ? (
            <div key={message.id} className="checkpoint-card checkpoint-card-mobile">
              <div className="checkpoint-card-kicker">{checkpointLabel(message)}</div>
              <div className="checkpoint-card-copy">{message.content}</div>
              {renderCheckpointActions(message)}
              <span className="chat-timestamp">
                {new Date(message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </span>
            </div>
          ) : (
            <div
              key={message.id}
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: message.role === 'user' ? 'flex-end' : 'flex-start',
                gap: '4px',
                animation: 'fadeIn 0.3s ease',
              }}
            >
              {message.focusTarget && message.role === 'user' && (
                <div style={{
                  padding: '4px 10px',
                  background: 'var(--accent-dim)',
                  borderRadius: '12px',
                  fontSize: '10px',
                  color: 'var(--accent)',
                }}>
                  Focusing on: {message.focusTarget.name}
                </div>
              )}
              <div style={{
                maxWidth: '85%',
                padding: '12px 16px',
                borderRadius: message.role === 'user' ? '18px 18px 4px 18px' : '18px 18px 18px 4px',
                background: message.role === 'user' ? 'var(--accent)' : 'var(--bg-secondary)',
                color: message.role === 'user' ? 'var(--bg-primary)' : 'var(--text-primary)',
                fontSize: '15px',
                lineHeight: 1.5,
              }}>
                {message.content}
              </div>
              {message.role === 'agent' && <ChatVisualAttachments attachments={message.attachments} />}
              <span style={{ fontSize: '10px', color: 'var(--text-muted)' }}>
                {new Date(message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </span>
            </div>
          )
        ))}
        
        {isTyping && (
          <div style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            padding: '12px 16px',
            background: 'var(--bg-secondary)',
            borderRadius: '18px',
            alignSelf: 'flex-start',
          }}>
            <div style={{ display: 'flex', gap: '4px' }}>
              <span style={{
                width: '6px',
                height: '6px',
                borderRadius: '50%',
                background: 'var(--text-muted)',
                animation: 'bounce 1.4s infinite ease-in-out both',
              }} />
              <span style={{
                width: '6px',
                height: '6px',
                borderRadius: '50%',
                background: 'var(--text-muted)',
                animation: 'bounce 1.4s infinite ease-in-out both',
                animationDelay: '0.16s',
              }} />
              <span style={{
                width: '6px',
                height: '6px',
                borderRadius: '50%',
                background: 'var(--text-muted)',
                animation: 'bounce 1.4s infinite ease-in-out both',
                animationDelay: '0.32s',
              }} />
            </div>
          </div>
        )}
        
        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <div style={{
        padding: '12px 16px',
        borderTop: '1px solid var(--border-subtle)',
        background: 'var(--bg-secondary)',
      }}>
        {!activeCheckpoint && (
          <div style={{ display: 'flex', gap: '6px', marginBottom: '10px', justifyContent: 'center' }}>
            {(['suggest', 'apply', 'regenerate'] as const).map((mode) => (
              <button
                key={mode}
                onClick={() => setChatMode(mode)}
                style={{
                  padding: '4px 10px',
                  borderRadius: '999px',
                  border: `1px solid ${chatMode === mode ? 'var(--accent)' : 'var(--border-subtle)'}`,
                  background: chatMode === mode ? 'var(--accent-dim)' : 'transparent',
                  color: chatMode === mode ? 'var(--accent)' : 'var(--text-secondary)',
                  fontSize: '10px',
                  textTransform: 'uppercase',
                }}
              >
                {mode}
              </button>
            ))}
          </div>
        )}
        <div style={{
          display: 'flex',
          alignItems: 'flex-end',
          gap: '10px',
          background: 'var(--bg-primary)',
          borderRadius: '24px',
          padding: '8px 16px',
          border: '1px solid var(--border-subtle)',
        }}>
          <textarea
            ref={inputRef}
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={activeCheckpoint ? 'Write a review change request...' : 'Prompt the film...'}
            rows={1}
            disabled={isTyping || Boolean(checkpointAction)}
            style={{
              flex: 1,
              background: 'transparent',
              border: 'none',
              color: 'var(--text-primary)',
              fontSize: '15px',
              resize: 'none',
              outline: 'none',
              padding: '8px 0',
              minHeight: '24px',
              maxHeight: '120px',
            }}
          />
          <button
            onClick={() => activeCheckpoint ? void handleCheckpointAction(activeCheckpoint, 'edit') : void handleSend()}
            disabled={!inputValue.trim() || isTyping || Boolean(checkpointAction)}
            aria-label={activeCheckpoint ? 'Send checkpoint edit request' : isTyping ? 'Sending message' : 'Send message'}
            style={{
              padding: '8px 16px',
              background: inputValue.trim() && !isTyping && !checkpointAction ? 'var(--accent)' : 'var(--bg-tertiary)',
              border: 'none',
              borderRadius: '16px',
              color: inputValue.trim() && !isTyping && !checkpointAction ? 'var(--bg-primary)' : 'var(--text-muted)',
              fontSize: '14px',
              fontWeight: 500,
              cursor: inputValue.trim() && !isTyping && !checkpointAction ? 'pointer' : 'not-allowed',
            }}
          >
            {checkpointAction === 'edit' || isTyping ? '...' : activeCheckpoint ? 'Edit' : 'Send'}
          </button>
        </div>
        {checkpointError && <p className="checkpoint-error">{checkpointError}</p>}
        <p style={{ 
          fontSize: '11px', 
          color: 'var(--text-muted)', 
          textAlign: 'center',
          marginTop: '8px' 
        }}>
          {activeCheckpoint
            ? 'Review gate active.'
            : 'Long press a visual target, then prompt Morpheus to suggest, apply, or regenerate.'}
        </p>
      </div>
    </div>
  );
}
