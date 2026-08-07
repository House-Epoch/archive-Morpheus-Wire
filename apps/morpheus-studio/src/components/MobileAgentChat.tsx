import { useState, useRef, useEffect } from 'react';
import { useMorpheusStore } from '../store';
import API from '../services/api';
import { Check, Film, PanelLeft, Pencil, RefreshCw, RotateCcw, XCircle } from 'lucide-react';
import type { AgentMessage } from '../types';
import { ChatVisualAttachments } from './ChatVisualAttachments';
import { useCheckpointActions, type CheckpointAction } from '../hooks/useCheckpointActions';
import { gateLabelForScopes } from '../lib/pipelineDisplay';

const CHECKPOINT_ACTION_LABEL: Record<CheckpointAction, string> = {
  new_seed: 'New Seed',
  edit: 'Edit',
  accept: 'Accept',
};

function isProjectStillOpen(projectId: string): boolean {
  return useMorpheusStore.getState().currentProject?.id === projectId;
}

export function MobileAgentChat() {
  const { 
    messages, 
    addMessage, 
    setMessages,
    currentProject,
    hydrateWorkspace,
    focusedItem, 
    setFocusedItem,
    selectedItems,
    clearSelection,
    setMobileView,
    setIsTimelineTrayOpen,
    highlightedItem,
    setHighlightedItem,
    isObserver,
  } = useMorpheusStore();

  const [inputValue, setInputValue] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const wireMode = 'suggest' as const;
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

  const {
    activeCheckpoint,
    checkpointError,
    checkpointAction,
    handleCheckpointAction,
    referenceUploadLock,
  } = useCheckpointActions(inputValue, setInputValue, 'mobile checkpoint');

  useEffect(() => {
    if (!currentProjectId) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const { messages: history } = await API.chat.getHistory(currentProjectId);
        if (!cancelled && isProjectStillOpen(currentProjectId)) {
          setMessages(history);
        }
      } catch (error) {
        if (!cancelled) {
          console.error('Failed to hydrate mobile chat history:', error);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [currentProjectId, setMessages]);

  useEffect(() => {
    if (!currentProjectId) {
      return;
    }
    const controller = new AbortController();
    void API.chat.setFocus(currentProjectId, focusedItem, controller.signal).catch((error) => {
      if (!controller.signal.aborted) {
        console.error('Failed to sync mobile chat focus:', error);
      }
    });
    return () => controller.abort();
  }, [currentProjectId, focusedItem]);

  const handleSend = async (overrideContent?: string) => {
    if (activeCheckpoint && typeof overrideContent !== 'string') {
      await handleCheckpointAction(activeCheckpoint, 'edit');
      return;
    }
    if (isTyping) return;
    const draftContent = typeof overrideContent === 'string' ? overrideContent : inputValue;
    if (!draftContent.trim()) return;

    const content = draftContent.trim();
    const focusTarget = focusedItem
      ? {
          type: String(focusedItem.type),
          id: focusedItem.id,
          name: focusedItem.name,
          context: focusedItem.context,
          editSectionType: focusedItem.editSectionType,
          editEntityId: focusedItem.editEntityId,
        }
      : undefined;
    const focusTargets = selectedItems.length
      ? selectedItems.map((item) => ({
          type: String(item.type),
          id: String(item.id),
          name: String(item.name),
          context: 'context' in item ? String(item.context || '') : undefined,
          editSectionType: 'editSectionType' in item ? String(item.editSectionType || '') : undefined,
          editEntityId: 'editEntityId' in item ? String(item.editEntityId || '') : undefined,
        }))
      : undefined;

    // Bail BEFORE the optimistic message + input clear: with no project
    // bound, the old order silently ate the user's typed prompt (bubble
    // appeared, composer cleared, no reply, no explanation).
    if (!currentProject) {
      addMessage({
        role: 'agent',
        content: 'No project is open right now — pick a project first, then resend your message.',
      });
      return;
    }

    addMessage({
      role: 'user',
      content,
      mode: wireMode,
      focusTarget,
      focusTargets,
    });

    if (typeof overrideContent !== 'string') {
      setInputValue('');
    }
    setFocusedItem(null);
    clearSelection();
    setIsTyping(true);

    const requestProjectId = currentProject.id;
    try {
      await API.chat.sendMessage(requestProjectId, { content, mode: wireMode, focusTarget, focusTargets });
      if (!isProjectStillOpen(requestProjectId)) return;
      const [history, snapshot] = await Promise.all([
        API.chat.getHistory(requestProjectId),
        API.workspace.get(requestProjectId),
      ]);
      if (!isProjectStillOpen(requestProjectId)) return;
      hydrateWorkspace(snapshot);
      setMessages(history.messages);
    } catch (error) {
      if (!isProjectStillOpen(requestProjectId)) return;
      console.error('Failed to send mobile Morpheus message:', error);
      // Surface the real cause (402 insufficient credits, 413 too long, …)
      // like the desktop composer does, instead of a generic deploy hint.
      const detail = error instanceof Error && error.message ? ` (${error.message})` : '';
      addMessage({
        role: 'agent',
        content: `I could not reach the Morpheus runtime${detail}. Try again in a moment.`,
      });
    } finally {
      setIsTyping(false);
    }
  };

  const handleComposerKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    const nativeEvent = e.nativeEvent as KeyboardEvent & { isComposing?: boolean };
    const isEnter = e.key === 'Enter' || e.code === 'Enter' || e.code === 'NumpadEnter';
    if (isEnter && !e.shiftKey && !nativeEvent.isComposing) {
      e.preventDefault();
      e.stopPropagation();
      if (activeCheckpoint) {
        void handleCheckpointAction(activeCheckpoint, 'edit');
      } else {
        void handleSend();
      }
    }
  };

  const renderCheckpointActions = (message: AgentMessage) => {
    if (isObserver) return null;
    if (!message.checkpoint) return null;
    if (message.id !== activeCheckpoint?.id) return null;
    return (
      <div className="checkpoint-actions">
        {message.checkpoint.actions.map((action) => {
          const isBusy = checkpointAction === action;
          // Same gate as the nav approve button, so the same upload lock.
          const uploadLocked = action === 'accept' && Boolean(referenceUploadLock);
          const disabled =
            Boolean(checkpointAction) ||
            uploadLocked ||
            (action === 'edit' && !inputValue.trim());
          const Icon = action === 'accept' ? Check : action === 'new_seed' ? RefreshCw : Pencil;
          return (
            <button
              key={action}
              type="button"
              className={`checkpoint-action checkpoint-action-${action}`}
              onClick={() => void handleCheckpointAction(message, action)}
              disabled={disabled}
              title={uploadLocked ? referenceUploadLock?.title : undefined}
            >
              <Icon size={14} />
              {uploadLocked
                ? 'Uploading...'
                : isBusy
                  ? 'Working...'
                  : CHECKPOINT_ACTION_LABEL[action]}
            </button>
          );
        })}
      </div>
    );
  };

  const handleApprovalAction = (action: 'accept' | 'decline' | 'reinstruct', message: AgentMessage) => {
    const plan = message.approvalPlan;
    if (!plan) return;
    if (action === 'accept') {
      void handleSend('yes do it');
      return;
    }
    if (action === 'decline') {
      void handleSend('Decline this plan. Do not make changes.');
      return;
    }
    setInputValue(`Revise the plan: ${plan.task || ''}`.trim() + ' ');
    window.setTimeout(() => inputRef.current?.focus(), 0);
  };

  const renderApprovalPlan = (message: AgentMessage) => {
    const plan = message.approvalPlan;
    if (!plan) return null;
    const steps = Array.isArray(plan.steps) ? plan.steps.filter(Boolean).slice(0, 6) : [];
    return (
      <div className="morpheus-approval-card morpheus-approval-card-mobile">
        <div className="morpheus-approval-kicker">Approval required</div>
        <div className="morpheus-approval-title">{plan.title || 'Review execution plan'}</div>
        {plan.summary && <p className="morpheus-approval-summary">{plan.summary}</p>}
        <div className="morpheus-approval-task">{plan.task}</div>
        {/* Same computed price as the desktop card — a mobile approval must
            not be the cheap-looking one. */}
        {plan.cost ? (
          <div className="morpheus-approval-cost">
            <span className="morpheus-approval-cost-amount">
              {typeof (plan.cost.credits_billed ?? plan.cost.credits_exact) === 'number'
                ? `${plan.cost.credits_billed ?? plan.cost.credits_exact} credits`
                : 'Price unavailable'}
            </span>
            {(plan.cost.affected?.frames?.length || 0) > 0 && (
              <span className="morpheus-approval-cost-scope">
                for {plan.cost.affected?.frames?.length} frame
                {(plan.cost.affected?.frames?.length || 0) === 1 ? '' : 's'}
              </span>
            )}
          </div>
        ) : (
          <div className="morpheus-approval-cost is-unpriced">
            <span className="morpheus-approval-cost-note">
              No price yet — Morpheus could not resolve which items this affects.
            </span>
          </div>
        )}
        {steps.length > 0 && (
          <ol className="morpheus-approval-steps">
            {steps.map((step, index) => (
              <li key={`${message.id}-step-${index}`}>{step}</li>
            ))}
          </ol>
        )}
        <div className="morpheus-approval-actions">
          <button
            type="button"
            className="morpheus-approval-action accept"
            onClick={() => handleApprovalAction('accept', message)}
            disabled={isTyping}
          >
            <Check size={14} />
            {plan.acceptLabel || 'Accept plan'}
          </button>
          <button
            type="button"
            className="morpheus-approval-action decline"
            onClick={() => handleApprovalAction('decline', message)}
            disabled={isTyping}
          >
            <XCircle size={14} />
            {plan.declineLabel || 'Decline'}
          </button>
          <button
            type="button"
            className="morpheus-approval-action reinstruct"
            onClick={() => handleApprovalAction('reinstruct', message)}
            disabled={isTyping}
          >
            <RotateCcw size={14} />
            {plan.reinstructLabel || 'Reinstruct'}
          </button>
        </div>
      </div>
    );
  };

  const checkpointLabel = (message: AgentMessage) => {
    if (!message.checkpoint) return '';
    return gateLabelForScopes(message.checkpoint.gate, currentProject?.projectScopes);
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
        
        {messages.map((message) => {
          if (message.role === 'system' && message.checkpoint && message.id !== activeCheckpoint?.id) {
            return null;
          }
          return message.role === 'system' && message.checkpoint ? (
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
              {message.role === 'user' && (message.focusTargets?.length || message.focusTarget) && (
                <div style={{
                  padding: '4px 10px',
                  background: 'var(--accent-dim)',
                  borderRadius: '12px',
                  fontSize: '10px',
                  color: 'var(--accent)',
                }}>
                  {message.focusTargets?.length
                    ? `Focusing on ${message.focusTargets.length}: ${message.focusTargets.map((item) => item.name).join(', ')}`
                    : `Focusing on: ${message.focusTarget?.name}`}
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
              {message.role === 'agent' && renderApprovalPlan(message)}
              <span style={{ fontSize: '10px', color: 'var(--text-muted)' }}>
                {new Date(message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </span>
            </div>
          )
        })}
        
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
      {isObserver ? (
        <div style={{
          padding: '12px 16px',
          borderTop: '1px solid var(--border-subtle)',
          background: 'var(--bg-secondary)',
        }}>
          <p style={{
            fontSize: '12px',
            color: 'var(--text-muted)',
            textAlign: 'center',
            margin: 0,
          }}>
            Read-only shared view — chat, reviews, and edits are disabled.
          </p>
        </div>
      ) : (
      <div style={{
        padding: '12px 16px',
        borderTop: '1px solid var(--border-subtle)',
        background: 'var(--bg-secondary)',
      }}>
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
            onKeyDownCapture={handleComposerKeyDown}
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
      )}
    </div>
  );
}
