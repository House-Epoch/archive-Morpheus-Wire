import { useState, useRef, useEffect } from 'react';
import { useMorpheusStore } from '../store';
import API, { wsService } from '../services/api';
import { Check, Focus, Pencil, RefreshCw, SendHorizontal } from 'lucide-react';
import type { AgentMessage } from '../types';
import { ChatVisualAttachments } from './ChatVisualAttachments';

type CheckpointAction = NonNullable<AgentMessage['checkpoint']>['actions'][number];

const CHECKPOINT_ACTION_LABEL: Record<CheckpointAction, string> = {
  new_seed: 'New Seed',
  edit: 'Edit',
  accept: 'Accept',
};

export function AgentChat() {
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
  } = useMorpheusStore();

  const [inputValue, setInputValue] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [checkpointError, setCheckpointError] = useState<string | null>(null);
  const [checkpointAction, setCheckpointAction] = useState<CheckpointAction | null>(null);
  const [chatMode, setChatMode] = useState<'suggest' | 'apply' | 'regenerate'>('suggest');
  // Drive the header connection indicator from the project websocket events.
  // Starts as false; flips true when the backend's /ws/projects/{id} channel
  // is open, and back to false on disconnect. Replaces the static Sparkles
  // icon with a semantic green/grey dot.
  const [isAgentConnected, setIsAgentConnected] = useState(false);
  useEffect(() => {
    if (!currentProject?.id) {
      setIsAgentConnected(false);
      return;
    }
    const offConnected = wsService.on('connected', () => setIsAgentConnected(true));
    const offDisconnected = wsService.on('disconnected', () => setIsAgentConnected(false));
    // If the ws is already open when the component mounts, the 'connected'
    // event has already fired; mirror the live socket state immediately.
    if ((wsService as unknown as { ws?: WebSocket | null }).ws?.readyState === WebSocket.OPEN) {
      setIsAgentConnected(true);
    }
    return () => {
      offConnected();
      offDisconnected();
    };
  }, [currentProject?.id]);
  const messagesEndRef = useRef<HTMLDivElement>(null);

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
        (!message.checkpoint.projectId || message.checkpoint.projectId === currentProject?.id)
    );

  useEffect(() => {
    if (!currentProject) {
      return;
    }
    void API.chat.setFocus(currentProject.id, focusedItem).catch((error) => {
      console.error('Failed to sync chat focus:', error);
    });
  }, [currentProject, focusedItem]);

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
      console.error(`Failed checkpoint action ${action}:`, error);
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
    // Guard against re-entry. The button is also `disabled={isSending}`,
    // but the textarea's Enter handler and unmount/remount races can
    // still trigger a second call before React repaints.
    if (isSending) return;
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

    if (!currentProject) {
      return;
    }

    setIsSending(true);
    try {
      await API.chat.sendMessage(currentProject.id, { content, mode: chatMode, focusTarget, focusTargets });
      const [history, snapshot] = await Promise.all([
        API.chat.getHistory(currentProject.id),
        API.workspace.get(currentProject.id),
      ]);
      setMessages(history);
      hydrateWorkspace(snapshot);
    } catch (error) {
      console.error('Failed to send Morpheus message:', error);
      addMessage({
        role: 'agent',
        content: 'I could not reach the Morpheus runtime. Check the deployment logs and try again.',
      });
    } finally {
      setIsSending(false);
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
    <div className="agent-panel" data-testid="agent-panel">
      <div className="agent-header">
        <span
          className={`agent-status-dot ${isAgentConnected ? 'is-online' : 'is-offline'}`}
          aria-label={isAgentConnected ? 'Agent connected' : 'Agent offline'}
          title={isAgentConnected ? 'Connected to Morpheus' : 'Agent offline'}
        />
        <div className="agent-header-copy">
          <span className="agent-header-kicker">Prompt the production</span>
          <span className="agent-header-title">Morpheus Wire</span>
        </div>
        <div className="agent-header-status">{isAgentConnected ? 'Live' : 'Offline'}</div>
      </div>

      <div className="agent-messages">
        {messages.length === 0 && (
          <div className="agent-empty-state">
            <span className="agent-empty-kicker">Dream in plain language</span>
            <h3>Ask Morpheus to revise the cut, regenerate a visual, or follow a reference.</h3>
            <p>
              Focus scenes, frames, cast, props, or locations. The engine works inside that context.
            </p>
          </div>
        )}
        {messages.map((message) => (
          message.role === 'system' && message.checkpoint ? (
            <div key={message.id} className="checkpoint-card">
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
              className={`chat-thread ${message.role === 'user' ? 'chat-thread-user' : 'chat-thread-agent'}`}
            >
              {message.focusTarget && message.role === 'user' && (
                <div className="chat-focus-chip">
                  <Focus size={10} />
                  Focusing on: {message.focusTarget.name}
                </div>
              )}
              <div className={`chat-bubble ${message.role === 'user' ? 'chat-bubble-user' : 'chat-bubble-agent'}`}>
                <span>{message.content}</span>
              </div>
              {message.role === 'agent' && <ChatVisualAttachments attachments={message.attachments} />}
              <span className="chat-timestamp">
                {new Date(message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </span>
            </div>
          )
        ))}
        <div ref={messagesEndRef} />
      </div>

      {focusedItem && (
        <div className="agent-focus-bar">
          <div className="agent-focus-copy">
            <Focus size={10} style={{ color: 'var(--accent)' }} />
            <span>Focused on: <strong>{focusedItem.name}</strong></span>
          </div>
          <button
            type="button"
            onClick={() => setFocusedItem(null)}
            className="agent-focus-clear"
          >
            Clear
          </button>
        </div>
      )}

      <div className="agent-input-container">
        {!activeCheckpoint && (
          <div className="agent-mode-toggle">
            {(['suggest', 'apply', 'regenerate'] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setChatMode(mode)}
                className={`agent-mode-pill ${chatMode === mode ? 'active' : ''}`}
              >
                {mode}
              </button>
            ))}
          </div>
        )}
        <div className="agent-input-wrapper">
          <textarea
            className="agent-input"
            placeholder={activeCheckpoint ? 'Write a change request for the current review gate...' : 'Prompt a scene, revise a frame, or ask for a script-to-visual change...'}
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={1}
            disabled={isSending || Boolean(checkpointAction)}
          />
          {activeCheckpoint ? (
            <button
              type="button"
              className="agent-send-btn checkpoint-edit-send"
              onClick={() => void handleCheckpointAction(activeCheckpoint, 'edit')}
              disabled={!inputValue.trim() || Boolean(checkpointAction)}
              aria-label="Send checkpoint edit request"
            >
              {checkpointAction === 'edit' ? '...' : <Pencil size={16} />}
            </button>
          ) : (
            <button
              type="button"
              className="agent-send-btn"
              onClick={() => void handleSend()}
              disabled={!inputValue.trim() || isSending}
              aria-label={isSending ? 'Sending message' : 'Send message'}
            >
              {isSending ? '...' : <SendHorizontal size={16} />}
            </button>
          )}
        </div>
        {checkpointError && <p className="checkpoint-error">{checkpointError}</p>}
        <p className="agent-helper-copy">
          {activeCheckpoint
            ? 'Review gate active.'
            : 'Tip: shift-click anything in the workspace, then prompt Morpheus to suggest, apply, or regenerate.'}
        </p>
      </div>
    </div>
  );
}
