import type { ProjectStatus } from '../types';

export type WorkflowGate = 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video';

export const PROJECT_STATUS_LABELS: Record<ProjectStatus, string> = {
  draft: 'Draft',
  onboarding: 'Project Setup',
  skeleton_review: 'Outline Approval',
  generating_assets: 'Outline & Spatial Scene Plan',
  entity_review: 'Entity Approval',
  generating_references: 'Rendering Entity References',
  reference_review: 'Reference Approval',
  generating_script: 'Writing Script',
  script_review: 'Script Approval',
  generating_frames: 'Generating Spatial Camera Frames',
  timeline_review: 'Timeline Approval',
  generating_video: 'Rendering Film Clips',
  complete: 'Complete',
};

export const GENERATING_PROJECT_STATUSES: readonly ProjectStatus[] = [
  'generating_assets',
  'generating_references',
  'generating_script',
  'generating_frames',
  'generating_video',
];

export const WORKFLOW_GATE_LABELS: Record<WorkflowGate, string> = {
  skeleton: 'Outline Approval',
  entity_review: 'Entity Approval',
  references: 'Reference Approval',
  script: 'Script Approval',
  timeline: 'Timeline Approval',
  video: 'Film Review',
};

export const PIPELINE_WORKER_NAMES = {
  creativeOutline: 'Outline Generation',
  creativeBuild: 'Spatial Scene Plan',
  referencePopulate: 'Entity Reference Rendering',
  scriptAuthoring: 'Script Authoring',
  frameGeneration: 'Spatial Camera Frames',
  videoGeneration: 'Film Render',
} as const;

/**
 * Queued jobs can outlive a deploy, so their persisted status text may still
 * use retired pipeline terminology. Keep the shell on the current operation
 * vocabulary while those jobs finish; new worker messages already use it.
 */
export function pipelineOperationCopy(value: string | null | undefined): string {
  const text = String(value ?? '').trim();
  if (!text) return '';
  return text
    .replace(/Stage 2 frame authoring/gi, 'Building spatial scene plan')
    .replace(/Stage 2 node-REP scene construction/gi, 'Building spatial scene plan')
    .replace(/Stage 2 node-REP scene writers/gi, 'Building spatial scene plan')
    .replace(/Stage 2 specialist cast\/prop bundles/gi, 'Completing entity placement')
    .replace(/Stage 2 assembling creative output/gi, 'Finalizing spatial scene plan')
    .replace(/Stage 2 frame contracts?/gi, 'spatial scene plan')
    .replace(/node-REP frame contracts?/gi, 'spatial scene plan')
    .replace(/Running spatial scene plan/gi, 'Building spatial scene plan')
    .replace(/Running Stage 2/gi, 'Building the spatial scene plan')
    .replace(/Building the shot list/gi, 'Solving the spatial scene graph')
    .replace(/Drafting the story outline/gi, 'Drafting the scene outline')
    .replace(/Reference Image Populate/g, 'Entity Reference Rendering')
    .replace(/reference image populate/gi, 'entity reference rendering')
    .replace(/Frame Generation/g, 'Spatial Camera Frames')
    .replace(/frame generation/gi, 'spatial camera frame generation')
    .replace(/Video Generation/g, 'Film Render')
    .replace(/video generation/gi, 'film rendering');
}

export function checkpointLabelForGate(gate: WorkflowGate | string): string {
  return WORKFLOW_GATE_LABELS[gate as WorkflowGate] ?? `${gate.replace(/_/g, ' ')} review`;
}

export function continueTitleForGate(gate: WorkflowGate): string {
  return `Continue from ${checkpointLabelForGate(gate).toLowerCase()}`;
}

export function continueButtonLabelForGate(gate: WorkflowGate): string {
  switch (gate) {
    case 'skeleton':
      return 'Build Spatial Scene Plan';
    case 'entity_review':
      return 'Render Entity References';
    case 'references':
      return 'Write Script';
    case 'script':
      return 'Generate Spatial Camera Frames';
    case 'timeline':
      return 'Render Film';
    case 'video':
      return 'Export Film';
    default:
      return 'Continue';
  }
}
