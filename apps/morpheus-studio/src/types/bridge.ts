export interface BridgeProjectSummary {
  id: string;
  name: string;
  description: string;
  status: string;
  createdAt: string;
  updatedAt: string;
  lastOpenedAt?: string | null;
  creativityLevel: 'strict' | 'balanced' | 'creative' | 'unbounded';
  generationMode: 'guided' | 'assisted' | 'open';
  progress: number;
  coverImageUrl?: string | null;
  coverSummary?: string | null;
}

export interface BridgeCreateProjectRequest {
  name: string;
  description?: string;
  creativityLevel?: 'strict' | 'balanced' | 'creative' | 'unbounded';
  frameBudget?: string | number;
  mediaStyle?: string;
  seedFile?: string;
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
