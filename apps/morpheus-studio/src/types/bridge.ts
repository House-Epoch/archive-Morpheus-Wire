import type { ExecutionState } from './index';

export interface BridgeProjectSummary {
  id: string;
  name: string;
  description: string;
  status: string;
  createdAt: string;
  updatedAt: string;
  lastOpenedAt?: string | null;
  creativityLevel: 'strict' | 'balanced' | 'creative';
  projectScope?: 'film' | 'short_story' | 'comic' | 'trailer';
  projectScopes?: ('film' | 'short_story' | 'comic' | 'trailer')[];
  beatBudget?: 'auto' | number;
  generationMode: 'guided' | 'assisted' | 'open';
  progress: number;
  pipelineJob?: {
    key: string;
    status: string;
    progress: number;
    message?: string | null;
    cancelRequested?: boolean;
    updatedAt?: string | null;
    execution?: ExecutionState | null;
  } | null;
  coverImageUrl?: string | null;
  coverSummary?: string | null;
  coverGenerationStatus?: string | null;
}

export interface BridgeCreateProjectRequest {
  name: string;
  description?: string;
  creativityLevel?: 'strict' | 'balanced' | 'creative';
  // Legacy single-scope mirror; projectScopes wins on the backend when present.
  projectScope?: 'film' | 'short_story' | 'comic' | 'trailer';
  projectScopes?: ('film' | 'short_story' | 'comic' | 'trailer')[];
  beatBudget?: 'auto' | number;
  mediaStyle?: string;
  seedFile?: string;
  creationRequestId?: string;
}

export interface BridgeBackendState {
  currentProjectId: string | null;
  apiBaseUrl: string;
  running: boolean;
}

declare global {
  interface Window {
    __chatDraft?: string | null;
  }
}

export {};
