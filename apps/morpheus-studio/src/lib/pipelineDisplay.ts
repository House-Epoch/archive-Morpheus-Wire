import type { ProjectStatus } from '../types';

export type WorkflowGate = 'skeleton' | 'entity_review' | 'references' | 'timeline' | 'video';

export const PROJECT_STATUS_LABELS: Record<ProjectStatus, string> = {
  draft: 'Draft',
  onboarding: 'Setup',
  skeleton_review: 'Context Review',
  generating_assets: 'Script Setup',
  entity_review: 'Reference Upload',
  generating_references: 'Reference Asset Generation',
  reference_review: 'Asset Review',
  generating_frames: 'Frame Generation',
  timeline_review: 'Frame Review',
  generating_video: 'Video Generation',
  complete: 'Complete',
};

export const GENERATING_PROJECT_STATUSES: readonly ProjectStatus[] = [
  'generating_assets',
  'generating_references',
  'generating_frames',
  'generating_video',
];

export const WORKFLOW_GATE_LABELS: Record<WorkflowGate, string> = {
  skeleton: 'Context Review',
  entity_review: 'Reference Upload',
  references: 'Asset Review',
  timeline: 'Frame Review',
  video: 'Video Review',
};

export const PIPELINE_WORKER_NAMES = {
  creativeOutline: 'Script Setup',
  creativeBuild: 'Script Setup',
  referencePopulate: 'Reference Asset Generation',
  frameGeneration: 'Frame Generation',
  videoGeneration: 'Video Generation',
} as const;

export function checkpointLabelForGate(gate: WorkflowGate | string): string {
  return WORKFLOW_GATE_LABELS[gate as WorkflowGate] ?? `${gate.replace(/_/g, ' ')} review`;
}

export function continueTitleForGate(gate: WorkflowGate): string {
  return `Continue from ${checkpointLabelForGate(gate).toLowerCase()}`;
}

export function continueButtonLabelForGate(gate: WorkflowGate): string {
  switch (gate) {
    case 'skeleton':
      return 'Create Script';
    case 'entity_review':
      return 'Generate References';
    case 'references':
      return 'Generate Frames';
    case 'timeline':
      return 'Generate Video';
    case 'video':
      return 'Finish Video';
    default:
      return 'Continue';
  }
}
