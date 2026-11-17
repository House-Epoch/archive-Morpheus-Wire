import type { ProjectLens, ProjectLocation, RouteDestination } from './resolveProjectLocation.mjs';

export type InvolvementMode = 'hands_on' | 'collaborate' | 'delegate';

export type SwitchPrompt = {
  requestedMethod: string;
  requiredMedium: string | null;
  currentOutputWorkspaceId: string | null;
  candidateOutputs: Array<{ id: string; name: string; output: string }>;
};

export type ProjectLocationState = {
  location: ProjectLocation;
  involvement: InvolvementMode;
  activityOpen: boolean;
  detailsOpen: boolean;
  pendingSwitchPrompt: SwitchPrompt | null;
};

export type ProjectLocationAction =
  | { type: 'HYDRATE_LOCATION'; location: Partial<ProjectLocation> & { projectId: string } }
  | { type: 'SELECT_DESTINATION'; destination: RouteDestination }
  | { type: 'SELECT_OUTPUT_WORKSPACE'; outputWorkspaceId: string | null; shotId?: string | null; destination?: RouteDestination }
  | { type: 'SELECT_CONVERSATION'; conversationId: string | null }
  | { type: 'SELECT_LENS'; lens: ProjectLens | null }
  | { type: 'SELECT_RANGE'; range: [number, number] | null }
  | { type: 'SELECT_SCENE'; storySceneId: string | null; destination?: RouteDestination }
  | { type: 'SELECT_SHOT'; shotId: string | null; outputWorkspaceId?: string | null; destination?: RouteDestination }
  | { type: 'SELECT_ENTITY'; entityId: string | null; destination?: RouteDestination }
  | { type: 'SELECT_ASSET'; assetId: string | null; destination?: RouteDestination }
  | { type: 'SELECT_RUN'; runId: string | null }
  | {
      type: 'INCOMPATIBLE_OUTPUT_METHOD';
      requestedMethod: string;
      requiredMedium?: string | null;
      candidateOutputs?: Array<{ id: string; name: string; output: string }>;
    }
  | { type: 'DISMISS_SWITCH_PROMPT' }
  | { type: 'SET_INVOLVEMENT'; involvement: InvolvementMode }
  | { type: 'TOGGLE_ACTIVITY'; open?: boolean }
  | { type: 'TOGGLE_DETAILS'; open?: boolean };

export function createInitialProjectLocationState(
  projectId: string,
  initial?: Partial<ProjectLocation> & {
    involvement?: InvolvementMode;
    activityOpen?: boolean;
    detailsOpen?: boolean;
  },
): ProjectLocationState;

export function projectLocationReducer(state: ProjectLocationState, action: ProjectLocationAction): ProjectLocationState;

export type LocationRequestTicket = {
  generation: number;
  signal: AbortSignal;
  isCurrent: () => boolean;
  abort: () => void;
};

export type LocationRequestGuard = {
  syncLocation: (loc: Partial<ProjectLocation>) => void;
  begin: (scopeKey: string, expectedLocation?: Partial<ProjectLocation>) => LocationRequestTicket;
  isCurrent: (scopeKey: string, generation: number, snapshot?: Partial<ProjectLocation>) => boolean;
  abortAll: () => void;
};

export function createLocationRequestGuard(): LocationRequestGuard;
