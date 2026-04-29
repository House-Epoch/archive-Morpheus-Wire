import type { ProjectStatus } from '../types';

export type WorkflowGate = 'skeleton' | 'entity_review' | 'references' | 'timeline' | 'video';

export const PROJECT_STATUS_LABELS: Record<ProjectStatus, string> = {
  draft: 'Draft',
  onboarding: 'Setup',
  skeleton_review: 'Creative Outline Review',
  generating_assets: 'Creative Writing + Graphing',
  entity_review: 'Graph Review',
  generating_references: 'Reference Image Populate',
  reference_review: 'Reference Image Review',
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
  skeleton: 'Creative Outline Review',
  entity_review: 'Graph Review',
  references: 'Reference Image Review',
  timeline: 'Frame Review',
  video: 'Video Review',
};

export const PIPELINE_WORKER_NAMES = {
  creativeOutline: 'Creative Outline',
  creativeBuild: 'Creative Writing + Graphing',
  referencePopulate: 'Reference Image Populate',
  frameGeneration: 'Frame Generation',
  videoGeneration: 'Video Generation',
} as const;

export function checkpointLabelForGate(gate: WorkflowGate | string): string {
  return WORKFLOW_GATE_LABELS[gate as WorkflowGate] ?? `${gate.replace(/_/g, ' ')} review`;
}

export function continueTitleForGate(gate: WorkflowGate): string {
  return `Continue from ${checkpointLabelForGate(gate).toLowerCase()}`;
}
