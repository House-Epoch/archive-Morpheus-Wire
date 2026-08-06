import { useMemo, useState } from 'react';
import { useMorpheusStore } from '../store';
import API from '../services/api';
import { pendingUploadsForProject, referenceUploadLockTitle } from '../lib/referenceUploads';
import type { AgentMessage } from '../types';

export type CheckpointAction = NonNullable<AgentMessage['checkpoint']>['actions'][number];

export function useCheckpointActions(
  inputValue: string,
  setInputValue: (value: string) => void,
  logLabel = 'checkpoint',
) {
  const {
    messages,
    currentProject,
    hydrateWorkspace,
    resolveCheckpoint,
    setMessages,
    currentConversationId,
    referenceUploads,
  } = useMorpheusStore();
  // The chat checkpoint approves the same gate the nav button does, so it
  // takes the same reference-upload lock. Leaving this one open would make the
  // nav lock decorative — the pipeline would still be one click from rendering
  // over a photograph that is mid-flight.
  const uploadsInFlight = pendingUploadsForProject(referenceUploads, currentProject?.id);
  const [checkpointError, setCheckpointError] = useState<string | null>(null);
  const [checkpointAction, setCheckpointAction] = useState<CheckpointAction | null>(null);

  const activeCheckpointGate =
    currentProject?.status === 'skeleton_review'
      ? 'skeleton'
      : currentProject?.status === 'entity_review'
        ? 'entity_review'
        : currentProject?.status === 'reference_review'
          ? 'references'
          : currentProject?.status === 'script_review'
            ? 'script'
            : currentProject?.status === 'timeline_review'
              ? 'timeline'
              : currentProject?.status === 'video_review'
                ? 'video'
                : null;

  const activeCheckpoint = useMemo(
    () =>
      [...messages]
        .reverse()
        .find(
          (message) =>
            message.role === 'system' &&
            message.checkpoint &&
            message.checkpoint.gate === activeCheckpointGate &&
            !message.checkpoint.resolved &&
            (!message.checkpoint.projectId || message.checkpoint.projectId === currentProject?.id)
        ),
    [activeCheckpointGate, currentProject?.id, messages],
  );

  const handleCheckpointAction = async (message: AgentMessage, action: CheckpointAction) => {
    if (!currentProject || !message.checkpoint || checkpointAction) {
      return;
    }
    const feedback = inputValue.trim();
    if (action === 'edit' && !feedback) {
      setCheckpointError('Add a short change request before sending an edit.');
      return;
    }
    if (action === 'accept' && uploadsInFlight.length > 0) {
      setCheckpointError(referenceUploadLockTitle(uploadsInFlight));
      return;
    }
    setCheckpointError(null);
    setCheckpointAction(action);
    let succeeded = false;
    try {
      if (action === 'new_seed') {
        await API.skeleton.generate(currentProject.id);
        const snapshot = await API.workspace.get(currentProject.id);
        hydrateWorkspace(snapshot);
        succeeded = true;
      } else if (action === 'edit') {
        const snapshot =
          message.checkpoint.gate === 'skeleton'
            ? await API.skeleton.requestEdit(currentProject.id, feedback).then(() => API.workspace.get(currentProject.id))
            : await API.workflow.requestChanges(currentProject.id, message.checkpoint.gate, feedback);
        hydrateWorkspace(snapshot);
        // The backend executes the change request through the Morpheus agent
        // and records the exchange in the active conversation — pull the
        // refreshed history so the user sees what was actually done (or an
        // honest failure report) instead of a silently-resolved card.
        try {
          const history = await API.chat.getHistory(currentProject.id, currentConversationId || undefined);
          setMessages(history.messages);
        } catch (historyError) {
          console.warn(`[${logLabel}] chat refresh after edit failed:`, historyError);
        }
        setInputValue('');
        succeeded = true;
      } else if (action === 'accept') {
        const snapshot = await API.workflow.approve(currentProject.id, message.checkpoint.gate);
        hydrateWorkspace(snapshot);
        setInputValue('');
        succeeded = true;
      }
    } catch (error) {
      console.error(`Failed ${logLabel} action ${action}:`, error);
      setCheckpointError(error instanceof Error ? error.message : 'Checkpoint action failed.');
    } finally {
      if (succeeded) {
        resolveCheckpoint(message.id);
      }
      setCheckpointAction(null);
    }
  };

  return {
    activeCheckpointGate,
    activeCheckpoint,
    checkpointError,
    checkpointAction,
    handleCheckpointAction,
    /** Non-null while background reference uploads hold the accept action. */
    referenceUploadLock:
      uploadsInFlight.length > 0
        ? { count: uploadsInFlight.length, title: referenceUploadLockTitle(uploadsInFlight) }
        : null,
  };
}
