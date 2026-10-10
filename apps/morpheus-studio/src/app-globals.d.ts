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
  runPipelineStage: (projectDir: string, stage: string, runId?: string, testModelOverride?: { providerId: string; modelId: string; reasoningEffort: string }) => Promise<any>;
  getGlobalModelConfig: () => Promise<any>;
  getOutlineRunState: (projectDir: string) => Promise<any>;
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
  onPipelineProgress: (callback: (data: { event: string; message: string; percent: number }) => void) => () => void;
}

interface Window {
  electronAPI?: ElectronAPI;
}
