// Build-time defines surfaced via vite.config.ts -> `define`.
// CONCURRENCY_ROADMAP E3.
declare const __APP_COMMIT__: string;

type LocalProjectInspection =
  | {
      outcome: 'ok';
      path: string;
      identity: { projectId: string; legacyProjectId: string | null; format: 'project_manifest' | 'project_json' };
      display: { name: string };
      manifestFile: string;
      manifest: Record<string, unknown>;
      onboarding: Record<string, unknown> | null;
    }
  | { outcome: 'missing' | 'invalid' | 'conflict'; path: string; error: string; file?: string };

interface ElectronAPI {
  isElectron: boolean;
  selectDirectory: () => Promise<string | null>;
  openInExplorer: (path: string) => Promise<boolean>;
  readProject: (projectDir: string) => Promise<LocalProjectInspection>;
  getWorkspaceSnapshot: (projectDir: string) => Promise<import('./types').WorkspaceSnapshot>;
  initProject: (options: { targetDir?: string; name?: string; scope?: string; style?: string; prompt?: string }) => Promise<any>;
  runPipelineStage: (projectDir: string, stage: string, runId?: string, testModelOverride?: { providerId: string; modelId: string; reasoningEffort: string }, mediaAuthorized?: boolean) => Promise<any>;
  getGlobalModelConfig: () => Promise<any>;
  getOutlineRunState: (projectDir: string) => Promise<any>;
  getLocalRunState: (projectDir: string) => Promise<{ project_id: string; phases: Record<string, {status: string; updated_at?: string | null; error?: string | null; details?: {run_id?: string}}>; active_run: {run_id: string; stage: string} | null }>;
  setGlobalModelConfig: (selection: { expectedRevision: number; providerId: string; modelId: string; reasoningEffort: string }) => Promise<any>;
  onGlobalModelConfigChanged: (callback: (config: any) => void) => () => void;
  cancelOutlineRun: (runId: string) => Promise<any>;
  getCredentials: () => Promise<Record<string, string>>;
  saveCredentials: (creds: Record<string, string>) => Promise<{ ok: boolean; path: string }>;
  listLocalProjects: () => Promise<any[]>;
  getAdaptersStatus: (live?: boolean) => Promise<any>;
  setPreferredLLM: (engine: string) => Promise<{ ok: boolean; preferred_engine?: string }>;
  testLLM: (engine: string) => Promise<{ ok: boolean; message: string; latency_ms?: number; [key: string]: any }>;
  configHiggsfieldMCP: (options: {
    enabled?: boolean;
    transport?: string;
    command?: string;
    endpoint?: string;
    imageTool?: string;
    videoTool?: string;
  }) => Promise<{ ok: boolean; config: any }>;
  testHiggsfieldMCP: () => Promise<{ connected: boolean; message: string; latency_ms?: number; tools?: string[] }>;
  getHiggsfieldCLIStatus: (live?: boolean) => Promise<HiggsfieldCLIStatus>;
  getHiggsfieldAccount: () => Promise<{ credits: number; subscription_plan_type?: string | null }>;
  getHiggsfieldCost: (route?: string) => Promise<{ model: string; credits: number; approximate: boolean }>;
  getHiggsfieldRoutes: () => Promise<Record<string, any>>;
  authorizeHiggsfieldCLI: () => Promise<HiggsfieldLoginStatus>;
  cancelHiggsfieldCLILogin: (sessionId: string) => Promise<HiggsfieldLoginStatus>;
  onPipelineProgress: (callback: (data: { event: string; message: string; percent: number }) => void) => () => void;
}

interface HiggsfieldLoginStatus {
  session_id?: string;
  state: 'missing' | 'unsupported' | 'unchecked' | 'probe_failed' | 'awaiting_browser' | 'completed' | 'failed' | 'cancelled' | 'timed_out';
  message: string;
  exit_code?: number | null;
}

interface HiggsfieldCLIStatus {
  installed: boolean;
  authenticated: boolean | null;
  state: 'missing' | 'unsupported' | 'unchecked' | 'authenticated' | 'workspace_required' | 'connection_failed' | 'auth_required' | 'probe_failed' | 'timed_out';
  message: string;
  version: string | null;
  paid_generation_verified: false;
  request_id?: string;
  checked_at?: string;
  login?: HiggsfieldLoginStatus | null;
}

interface Window {
  electronAPI?: ElectronAPI;
}
