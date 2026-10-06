// Build-time defines surfaced via vite.config.ts -> `define`.
// CONCURRENCY_ROADMAP E3.
declare const __APP_COMMIT__: string;

interface ElectronAPI {
  isElectron: boolean;
  selectDirectory: () => Promise<string | null>;
  openInExplorer: (path: string) => Promise<boolean>;
  readProject: (projectDir: string) => Promise<{ exists: boolean; path: string; manifest?: any; error?: string }>;
  getWorkspaceSnapshot: (projectDir: string) => Promise<any>;
  initProject: (options: { targetDir: string; name?: string; scope?: string; style?: string; prompt?: string }) => Promise<any>;
  runPipelineStage: (projectDir: string, stage: string) => Promise<any>;
  getCredentials: () => Promise<Record<string, string>>;
  saveCredentials: (creds: Record<string, string>) => Promise<{ ok: boolean; path: string }>;
  listLocalProjects: () => Promise<any[]>;
  onPipelineProgress: (callback: (data: { event: string; message: string; percent: number }) => void) => () => void;
}

interface Window {
  electronAPI?: ElectronAPI;
}
