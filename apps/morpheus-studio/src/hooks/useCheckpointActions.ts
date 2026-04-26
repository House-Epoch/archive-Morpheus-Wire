import { useMemo, useState } from 'react';
import { useMorpheusStore } from '../store';
import API from '../services/api';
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
  } = useMorpheusStore();
  const [checkpointError, setCheckpointError] = useState<string | null>(null);
  const [checkpointAction, setCheckpointAction] = useState<CheckpointAction | null>(null);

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
  };
}
