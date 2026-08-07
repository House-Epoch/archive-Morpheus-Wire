import { useState, useRef, useEffect, useCallback } from 'react';
import { toast } from 'sonner';
import { useMorpheusStore } from '../store';
import API from '../services/api';
import { Check, ChevronDown, Focus, MessageSquarePlus, Pencil, RefreshCw, RotateCcw, SendHorizontal, Sparkles, Trash2, XCircle } from 'lucide-react';
import type { AgentEditCost, AgentMessage } from '../types';
import { ChatVisualAttachments } from './ChatVisualAttachments';
import { useCheckpointActions, type CheckpointAction } from '../hooks/useCheckpointActions';
import { gateLabelForScopes } from '../lib/pipelineDisplay';

const ACTIVE_CONV_STORAGE_PREFIX = 'morpheus:active-conv:';

function activeConvStorageKey(projectId: string): string {
  return `${ACTIVE_CONV_STORAGE_PREFIX}${projectId}`;
}

function readPersistedActiveConv(projectId: string): string | null {
  try {
    return window.localStorage.getItem(activeConvStorageKey(projectId));
  } catch {
    return null;
  }
}

function writePersistedActiveConv(projectId: string, conversationId: string | null) {
  try {
    if (conversationId) {
      window.localStorage.setItem(activeConvStorageKey(projectId), conversationId);
    } else {
      window.localStorage.removeItem(activeConvStorageKey(projectId));
    }
  } catch {
    /* localStorage may be unavailable in private/incognito modes — ignore. */
  }
}

function formatRelative(timestamp: string | undefined | null): string {
  if (!timestamp) return '';
  const t = Date.parse(timestamp);
  if (Number.isNaN(t)) return '';
  const diff = Date.now() - t;
  const minutes = Math.round(diff / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d`;
  return new Date(t).toLocaleDateString();
}

const CHECKPOINT_ACTION_LABEL: Record<CheckpointAction, string> = {
  new_seed: 'New Seed',
  edit: 'Edit',
  accept: 'Accept',
};

function isProjectStillOpen(projectId: string): boolean {
  return useMorpheusStore.getState().currentProject?.id === projectId;
}

function isConversationStillOpen(projectId: string, conversationId: string | null): boolean {
  const state = useMorpheusStore.getState();
  if (state.currentProject?.id !== projectId) return false;
  if (!conversationId) return true;
  return state.currentConversationId === conversationId;
}

function focusSummaryForMessage(message: AgentMessage): string {
  if (message.focusTargets?.length) {
    return `Focus: ${message.focusTargets.map((item) => item.name).join(', ')}`;
  }
  if (message.focusTarget?.name) {
    return `Focus: ${message.focusTarget.name}`;
  }
  return '';
}

export function AgentChat() {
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
    conversations,
    setConversations,
    upsertConversation,
    removeConversation,
    currentConversationId,
    setCurrentConversationId,
    schemaUpdate,
    isObserver,
  } = useMorpheusStore();
  const [isRefreshingSchema, setIsRefreshingSchema] = useState(false);
  // Session-scoped suppression: once the user has clicked Update for a
  // given project, don't re-render the banner for that project even if
  // a subsequent workspace poll briefly re-asserts schemaUpdate.stale
  // (worker race, Supabase upload delay, etc.). Cleared on full reload.
  const [schemaRefreshedFor, setSchemaRefreshedFor] = useState<string | null>(null);

  const [inputValue, setInputValue] = useState('');
  const [isSending, setIsSending] = useState(false);
  // Single permission-gated Morpheus mode. The backend asks for confirmation
  // before any write/regeneration, so the composer no longer needs a
  // conversate/execute switch.
  const wireMode = 'suggest' as const;
  const [conversationsOpen, setConversationsOpen] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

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
  } = useCheckpointActions(inputValue, setInputValue);

  useEffect(() => {
    if (!currentProject) {
      return;
    }
    const controller = new AbortController();
    void API.chat.setFocus(currentProject.id, focusedItem, controller.signal).catch((error) => {
      if (!controller.signal.aborted) {
        console.error('Failed to sync chat focus:', error);
      }
    });
    return () => controller.abort();
  }, [currentProject, focusedItem]);

  // Hydrate the conversation list whenever the project changes. The
  // backend auto-migrates the legacy single-history file into a single
  // "Initial conversation" the first time this hits, so existing users
  // don't lose any context. Pick the persisted active id (per-project
  // localStorage) when present, otherwise the most-recently-updated.
  const projectId = currentProject?.id ?? null;
  useEffect(() => {
    if (!projectId) {
      setConversations([]);
      setCurrentConversationId(null);
      setMessages([]);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const requestProjectId = projectId;
        const list = await API.chat.listConversations(requestProjectId);
        if (cancelled || !isProjectStillOpen(requestProjectId)) return;
        setConversations(list);
        const persisted = readPersistedActiveConv(requestProjectId);
        const pick =
          (persisted && list.find((c) => c.id === persisted)?.id) ||
          list[0]?.id ||
          null;
        setCurrentConversationId(pick);
        if (pick) {
          const { messages: msgs } = await API.chat.getHistory(requestProjectId, pick);
          if (!cancelled && isConversationStillOpen(requestProjectId, pick)) setMessages(msgs);
        } else {
          if (!cancelled && isProjectStillOpen(requestProjectId)) setMessages([]);
        }
      } catch (error) {
        console.error('[AgentChat] failed to hydrate conversations:', error);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId, setConversations, setCurrentConversationId, setMessages]);

  // Persist the active conversation id whenever it changes.
  useEffect(() => {
    if (projectId) writePersistedActiveConv(projectId, currentConversationId);
  }, [projectId, currentConversationId]);

  // Outside-click closes the conversations dropdown.
  useEffect(() => {
    if (!conversationsOpen) return;
    const handler = (event: MouseEvent) => {
      if (!dropdownRef.current) return;
      if (!(event.target instanceof Node)) return;
      if (!dropdownRef.current.contains(event.target)) {
        setConversationsOpen(false);
        setRenamingId(null);
      }
    };
    window.addEventListener('mousedown', handler);
    return () => window.removeEventListener('mousedown', handler);
  }, [conversationsOpen]);

  const switchConversation = useCallback(
    async (conversationId: string) => {
      if (!projectId || conversationId === currentConversationId) {
        setConversationsOpen(false);
        return;
      }
      setCurrentConversationId(conversationId);
      setConversationsOpen(false);
      try {
        const requestProjectId = projectId;
        const { messages: msgs } = await API.chat.getHistory(requestProjectId, conversationId);
        if (!isConversationStillOpen(requestProjectId, conversationId)) return;
        setMessages(msgs);
      } catch (error) {
        if (!isProjectStillOpen(projectId)) return;
        console.error('[AgentChat] failed to switch conversation:', error);
        toast.error('Could not load that conversation.');
      }
    },
    [projectId, currentConversationId, setCurrentConversationId, setMessages],
  );

  const handleNewConversation = useCallback(async () => {
    if (!projectId) return;
    try {
      const requestProjectId = projectId;
      const created = await API.chat.createConversation(requestProjectId);
      if (!isProjectStillOpen(requestProjectId)) return;
      upsertConversation(created);
      setCurrentConversationId(created.id);
      setMessages([]);
      setConversationsOpen(false);
      setInputValue('');
      setFocusedItem(null);
    } catch (error) {
      if (!isProjectStillOpen(projectId)) return;
      console.error('[AgentChat] failed to create conversation:', error);
      toast.error('Could not start a new conversation.');
    }
  }, [projectId, upsertConversation, setCurrentConversationId, setMessages, setFocusedItem]);

  const handleRenameSubmit = useCallback(
    async (conversationId: string) => {
      if (!projectId) return;
      const title = renameDraft.trim();
      if (!title) {
        setRenamingId(null);
        return;
      }
      try {
        const requestProjectId = projectId;
        const updated = await API.chat.renameConversation(requestProjectId, conversationId, title);
        if (!isProjectStillOpen(requestProjectId)) return;
        upsertConversation(updated);
        setRenamingId(null);
      } catch (error) {
        if (!isProjectStillOpen(projectId)) return;
        console.error('[AgentChat] rename failed:', error);
        toast.error('Could not rename that conversation.');
      }
    },
    [projectId, renameDraft, upsertConversation],
  );

  const handleDeleteConversation = useCallback(
    async (conversationId: string) => {
      if (!projectId) return;
      // Guard the destructive action: a stray click on the trash
      // icon (icon buttons are tiny ~12px targets) would otherwise
      // permanently lose conversation history with no undo. Native
      // confirm() is fine here — modal style would be nicer but the
      // browser's primitive is enough for an alpha-tester guard.
      const conv = conversations.find((c) => c.id === conversationId);
      const label = conv?.title || 'this conversation';
      if (typeof window !== 'undefined') {
        const proceed = window.confirm(
          `Delete "${label}"? This permanently removes its message history.`,
        );
        if (!proceed) return;
      }
      try {
        const requestProjectId = projectId;
        await API.chat.deleteConversation(requestProjectId, conversationId);
        if (!isProjectStillOpen(requestProjectId)) return;
        removeConversation(conversationId);
        if (currentConversationId === conversationId) {
          // Refresh list and pick the new top.
          const list = await API.chat.listConversations(requestProjectId);
          if (!isProjectStillOpen(requestProjectId)) return;
          setConversations(list);
          const next = list[0]?.id || null;
          setCurrentConversationId(next);
          if (next) {
            const { messages: msgs } = await API.chat.getHistory(requestProjectId, next);
            if (!isConversationStillOpen(requestProjectId, next)) return;
            setMessages(msgs);
          } else {
            setMessages([]);
          }
        }
      } catch (error) {
        if (!isProjectStillOpen(projectId)) return;
        console.error('[AgentChat] delete failed:', error);
        toast.error('Could not delete that conversation.');
      }
    },
    [projectId, conversations, currentConversationId, removeConversation, setConversations, setCurrentConversationId, setMessages],
  );

  const currentConversation = conversations.find((c) => c.id === currentConversationId) || null;
  const conversationLabel = currentConversation?.title || 'Conversations';

  const handleSend = async (overrideContent?: string) => {
    // Re-entry guard FIRST so a stuck isSending=true (from a prior throw
    // that escaped finally) cannot silently swallow a fresh send.
    if (isSending) {
      console.warn('[AgentChat] send blocked: previous request still in flight');
      toast.warning('Hold on — Morpheus is still processing the previous message.');
      return;
    }
    const draftContent = typeof overrideContent === 'string' ? overrideContent : inputValue;
    if (!draftContent.trim()) return;
    const sentAt = Date.now();

    // Checkpoint flow. If we're at a review gate, the chat surface routes
    // through the checkpoint API instead of the morpheus chat. We only
    // reach this branch when a non-empty input + active checkpoint coincide.
    if (activeCheckpoint && typeof overrideContent !== 'string') {
      await handleCheckpointAction(activeCheckpoint, 'edit');
      return;
    }

    if (!currentProject) {
      console.error('[AgentChat] send blocked: no current project bound');
      toast.error('No project is open. Open a project before chatting.');
      return;
    }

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
    // selectedItems may carry transient UI-only fields; project to a tight
    // shape so JSON.stringify can never throw on a circular ref leaking in
    // from store hydration.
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

    setIsSending(true);
    const requestProjectId = currentProject.id;
    const requestConversationId = currentConversationId;
    try {
      const { conversationId: serverConvId } = await API.chat.sendMessage(requestProjectId, {
        content,
        mode: wireMode,
        focusTarget,
        focusTargets,
        conversationId: requestConversationId || undefined,
      });
      if (!isProjectStillOpen(requestProjectId)) return;
      if (requestConversationId && !isConversationStillOpen(requestProjectId, requestConversationId)) return;
      // Server may have seeded a conversation if we sent without one
      // (first message in a freshly-opened project) — sync up.
      const activeConvId = serverConvId || requestConversationId;
      if (serverConvId && serverConvId !== requestConversationId) {
        setCurrentConversationId(serverConvId);
      }
      const [history, snapshot, convList] = await Promise.all([
        API.chat.getHistory(requestProjectId, activeConvId || undefined),
        API.workspace.get(requestProjectId),
        API.chat.listConversations(requestProjectId),
      ]);
      if (!isProjectStillOpen(requestProjectId)) return;
      if (activeConvId && !isConversationStillOpen(requestProjectId, activeConvId)) return;
      hydrateWorkspace(snapshot);
      const hasUserEcho = history.messages.some(
        (message) => message.role === 'user' && message.content.trim() === content,
      );
      if (hasUserEcho) {
        setMessages(history.messages);
      } else {
        const optimisticUser =
          useMorpheusStore.getState().messages.find(
            (message) =>
              message.role === 'user' &&
              message.content.trim() === content &&
              Math.abs(new Date(message.timestamp).getTime() - sentAt) < 15000,
          ) || {
            id: `local-user-${sentAt}`,
            role: 'user' as const,
            content,
            timestamp: new Date(sentAt),
            mode: wireMode,
            focusTarget,
            focusTargets,
          };
        const firstReplyIndex = history.messages.findIndex(
          (message) => message.role === 'agent' && new Date(message.timestamp).getTime() >= sentAt - 5000,
        );
        const merged = [...history.messages];
        merged.splice(firstReplyIndex >= 0 ? firstReplyIndex : merged.length, 0, optimisticUser);
        setMessages(merged);
      }
      setConversations(convList);
    } catch (error) {
      if (!isConversationStillOpen(requestProjectId, requestConversationId)) return;
      console.error('[AgentChat] send failed:', error);
      const message =
        error instanceof Error ? error.message : 'Unknown error sending message.';
      addMessage({
        role: 'agent',
        content: `I could not reach the Morpheus runtime: ${message}`,
      });
      toast.error('Message not sent', { description: message });
    } finally {
      // Belt-and-suspenders: ensure isSending is always cleared. If a
      // synchronous throw escaped the try block (impossible by spec but
      // defensive against future edits), this still runs.
      setIsSending(false);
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
          // Accept advances the same gate as the nav approve button, so it
          // takes the same lock while background reference uploads land.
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
      // Must match the backend's _DECLINE_RE (keyword at end-of-string) and
      // avoid _ACTION_VERB_PATTERN words like "changes", or the agent routes
      // the decline into another approval plan instead of the decline branch.
      void handleSend('decline');
      return;
    }
    setInputValue(`Revise the plan: ${plan.task || ''}`.trim() + ' ');
    window.setTimeout(() => inputRef.current?.focus(), 0);
  };

  // What the edit will actually cost, straight from `estimate_edit_cost`.
  // Rendered as "N credits" plus the work it covers, because the number only
  // means something next to the count it was derived from — approving "12
  // credits" is guesswork until you know it is 12 credits for 4 frames.
  const renderApprovalCost = (cost?: AgentEditCost) => {
    if (!cost) {
      return (
        <div className="morpheus-approval-cost is-unpriced">
          <span className="morpheus-approval-cost-note">
            No price yet — Morpheus could not resolve which items this affects.
          </span>
        </div>
      );
    }
    const credits = cost.credits_billed ?? cost.credits_exact;
    const affected = cost.affected || {};
    const parts: string[] = [];
    const push = (items: string[] | undefined, one: string, many: string) => {
      const count = items?.length || 0;
      if (count > 0) parts.push(`${count} ${count === 1 ? one : many}`);
    };
    push(affected.frames, 'frame', 'frames');
    push(affected.entities, 'reference', 'references');
    push(affected.clips, 'clip', 'clips');
    push(affected.pages, 'page', 'pages');
    const deferred = affected.deferred_frames?.length || 0;
    return (
      <div className="morpheus-approval-cost">
        <span className="morpheus-approval-cost-amount">
          {typeof credits === 'number' ? `${credits} credits` : 'Price unavailable'}
        </span>
        {parts.length > 0 && (
          <span className="morpheus-approval-cost-scope">for {parts.join(', ')}</span>
        )}
        {deferred > 0 && (
          <span className="morpheus-approval-cost-note">
            {deferred} more beyond this batch — re-run to cover them.
          </span>
        )}
      </div>
    );
  };

  const renderApprovalPlan = (message: AgentMessage) => {
    const plan = message.approvalPlan;
    if (!plan) return null;
    const steps = Array.isArray(plan.steps) ? plan.steps.filter(Boolean).slice(0, 6) : [];
    return (
      <div className="morpheus-approval-card">
        <div className="morpheus-approval-kicker">Approval required</div>
        <div className="morpheus-approval-title">{plan.title || 'Review execution plan'}</div>
        {plan.summary && <p className="morpheus-approval-summary">{plan.summary}</p>}
        <div className="morpheus-approval-task">{plan.task}</div>
        {renderApprovalCost(plan.cost)}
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
            disabled={isSending}
          >
            <Check size={14} />
            {plan.acceptLabel || 'Accept plan'}
          </button>
          <button
            type="button"
            className="morpheus-approval-action decline"
            onClick={() => handleApprovalAction('decline', message)}
            disabled={isSending}
          >
            <XCircle size={14} />
            {plan.declineLabel || 'Decline'}
          </button>
          <button
            type="button"
            className="morpheus-approval-action reinstruct"
            onClick={() => handleApprovalAction('reinstruct', message)}
            disabled={isSending}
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

  // AUDIT-2 follow-up: when schemaUpdate.stale, the user has opened a
  // project whose narrative_graph.json pre-dates the world-lock fields.
  // The Update button hits the refresh endpoint server-side, then the
  // workspace snapshot is re-fetched so the banner self-clears. The user
  // has no shell access — this is the only path to lift legacy graphs.
  const handleSchemaRefresh = useCallback(async () => {
    if (!currentProject || isRefreshingSchema) return;
    const requestProjectId = currentProject.id;
    setIsRefreshingSchema(true);
    try {
      const result = await API.workspace.refreshSchema(requestProjectId);
      if (!isProjectStillOpen(requestProjectId)) return;
      if (result.applied) {
        const total = result.total ?? 0;
        toast.success(`Updated ${total} entit${total === 1 ? 'y' : 'ies'} with world grounding.`);
      } else {
        toast(`Nothing to update — ${result.reason || 'already on the latest schema'}.`);
      }
      // Mark this project as refreshed for the session BEFORE re-fetching
      // so any race where the backend's polling-driven snapshot still
      // carries stale=true (worker overwriting graph mid-flight, etc.)
      // can't bring the banner back. The user has explicitly resolved
      // this prompt — re-asking would feel broken.
      setSchemaRefreshedFor(requestProjectId);
      const fresh = await API.workspace.get(requestProjectId);
      if (!isProjectStillOpen(requestProjectId)) return;
      hydrateWorkspace(fresh);
    } catch (error) {
      if (!isProjectStillOpen(requestProjectId)) return;
      console.error('[AgentChat] schema refresh failed:', error);
      toast.error('Could not update schema. Try again or check the diagnostics tab.');
    } finally {
      setIsRefreshingSchema(false);
    }
  }, [currentProject, isRefreshingSchema, hydrateWorkspace]);

  return (
    <div className="agent-panel" data-testid="agent-panel" data-tour="agent-panel">
      <div className="agent-header">
        <div className="agent-header-copy">
          <span className="agent-header-title">Morpheus Agent</span>
        </div>
        <div className="agent-conversations-anchor" ref={dropdownRef}>
          <button
            type="button"
            className={`agent-conversations-trigger ${conversationsOpen ? 'is-open' : ''}`.trim()}
            data-tour="conversations-trigger"
            onClick={() => setConversationsOpen((open) => !open)}
            disabled={!projectId}
            aria-haspopup="listbox"
            aria-expanded={conversationsOpen}
            aria-label="Conversations"
            title={conversationLabel}
          >
            <span className="agent-conversations-trigger-label">{conversationLabel}</span>
            <ChevronDown size={14} className={`agent-conversations-chevron ${conversationsOpen ? 'is-open' : ''}`.trim()} />
          </button>
          {conversationsOpen && (
            <div className="agent-conversations-dropdown" role="listbox">
              <button
                type="button"
                className="agent-conversations-new"
                onClick={() => void handleNewConversation()}
              >
                <MessageSquarePlus size={14} />
                <span>New conversation</span>
              </button>
              <div className="agent-conversations-list">
                {conversations.length === 0 ? (
                  <div className="agent-conversations-empty">No conversations yet.</div>
                ) : (
                  conversations.map((conv) => {
                    const isActive = conv.id === currentConversationId;
                    const isRenaming = renamingId === conv.id;
                    return (
                      <div
                        key={conv.id}
                        className={`agent-conversations-row ${isActive ? 'is-active' : ''}`.trim()}
                      >
                        {isRenaming ? (
                          <input
                            className="agent-conversations-rename-input"
                            value={renameDraft}
                            onChange={(e) => setRenameDraft(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') {
                                e.preventDefault();
                                void handleRenameSubmit(conv.id);
                              } else if (e.key === 'Escape') {
                                setRenamingId(null);
                              }
                            }}
                            onBlur={() => void handleRenameSubmit(conv.id)}
                            autoFocus
                          />
                        ) : (
                          <button
                            type="button"
                            className="agent-conversations-row-main"
                            onClick={() => void switchConversation(conv.id)}
                            role="option"
                            aria-selected={isActive}
                          >
                            <span className="agent-conversations-row-title">{conv.title || 'Untitled'}</span>
                            {conv.preview && (
                              <span className="agent-conversations-row-preview">{conv.preview}</span>
                            )}
                            <span className="agent-conversations-row-meta">
                              <span>{conv.message_count} msg</span>
                              <span aria-hidden="true">·</span>
                              <span>{formatRelative(conv.updated_at)}</span>
                            </span>
                          </button>
                        )}
                        {!isRenaming && (
                          <div className="agent-conversations-row-actions">
                            <button
                              type="button"
                              className="agent-conversations-row-action"
                              aria-label="Rename conversation"
                              title="Rename"
                              onClick={(e) => {
                                e.stopPropagation();
                                setRenamingId(conv.id);
                                setRenameDraft(conv.title || '');
                              }}
                            >
                              <Pencil size={12} />
                            </button>
                            <button
                              type="button"
                              className="agent-conversations-row-action danger"
                              aria-label="Delete conversation"
                              title="Delete"
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleDeleteConversation(conv.id);
                              }}
                            >
                              <Trash2 size={12} />
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="agent-messages">
        {schemaUpdate?.stale && schemaRefreshedFor !== currentProject?.id && (
          <div
            className="schema-update-card"
            role="status"
            data-testid="schema-update-banner"
          >
            <div className="schema-update-card-header">
              <Sparkles size={14} />
              <span>Schema update available</span>
            </div>
            <div className="schema-update-card-copy">
              {schemaUpdate.summary || 'New world-grounding fields are ready to lift onto this project.'}
            </div>
            <div className="schema-update-card-actions">
              <button
                type="button"
                className="schema-update-card-button"
                onClick={() => void handleSchemaRefresh()}
                disabled={isRefreshingSchema}
              >
                <RefreshCw size={12} className={isRefreshingSchema ? 'is-spinning' : ''} />
                {isRefreshingSchema ? 'Updating…' : 'Update'}
              </button>
            </div>
          </div>
        )}
        {/* Empty-state preamble — rendered as the first item in the
            scrollable message stack (not a centered overlay) so it
            naturally scrolls away as soon as real messages append.
            User asked for it to "dissipate or scroll away like a
            message" on first interaction. */}
        {messages.length === 0 && (
          <div className="agent-empty-state agent-empty-state-inline">
            <span className="agent-empty-kicker">Dream in plain language</span>
            <h3>Ask Morpheus to revise the cut, regenerate a visual, or follow a reference.</h3>
            <p>
              Focus scenes, frames, cast, props, or locations. The engine works inside that context.
            </p>
          </div>
        )}
        {messages.map((message) => {
          if (message.role === 'system' && message.checkpoint && message.id !== activeCheckpoint?.id) {
            return null;
          }
          return message.role === 'system' && message.checkpoint ? (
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
              <div
                className={`chat-bubble ${
                  message.role === 'user'
                    ? `chat-bubble-user ${message.mode === 'apply' ? 'chat-bubble-user-execute' : 'chat-bubble-user-conversate'}`
                    : 'chat-bubble-agent'
                }`}
              >
                <span className="chat-bubble-text">{message.content}</span>
                {message.role === 'user' && focusSummaryForMessage(message) && (
                  <span className="chat-bubble-focus">
                    <Focus size={10} />
                    {focusSummaryForMessage(message)}
                  </span>
                )}
              </div>
              {message.role === 'agent' && <ChatVisualAttachments attachments={message.attachments} />}
              {message.role === 'agent' && renderApprovalPlan(message)}
              <span className="chat-timestamp">
                {new Date(message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </span>
            </div>
          )
        })}
        {isSending && !activeCheckpoint && (
          <div className="chat-thread chat-thread-agent chat-thread-pending" aria-live="polite">
            <div className="chat-bubble chat-bubble-agent chat-bubble-thinking">
              <span className="chat-typing-dots" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
              <span>Thinking</span>
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {(selectedItems.length > 0 || focusedItem) && (
        <div className="agent-focus-bar">
          <div className="agent-focus-copy">
            <Focus size={10} style={{ color: 'var(--accent)' }} />
            {selectedItems.length > 0 ? (
              <span>
                Focused on <strong>{selectedItems.length} selected</strong>
                <span className="agent-focus-list">
                  {selectedItems.map((item) => item.name).join(', ')}
                </span>
              </span>
            ) : (
              <span>Focused on: <strong>{focusedItem?.name}</strong></span>
            )}
          </div>
          <button
            type="button"
            onClick={clearSelection}
            className="agent-focus-clear"
          >
            Clear
          </button>
        </div>
      )}

      {isObserver ? (
        <div className="agent-input-container">
          <p className="agent-helper-copy agent-observer-note">
            Read-only shared view — chat, reviews, and edits are disabled.
          </p>
        </div>
      ) : (
      <div className="agent-input-container">
        <div className="agent-input-wrapper">
          <textarea
            ref={inputRef}
            className="agent-input"
            placeholder={activeCheckpoint ? 'Write a change request for the current review gate...' : 'Prompt a scene, revise a frame, or ask for a script-to-visual change...'}
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onKeyDown={handleComposerKeyDown}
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
            : 'Tip: shift-click anything in the workspace, then prompt Morpheus to conversate or execute.'}
        </p>
      </div>
      )}
    </div>
  );
}
