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

interface DirectorChatAttachment { name: string; path: string; kind: 'image' | 'audio' | 'video' | 'document' | 'file'; size?: number }
interface DirectorChatTarget { id: string; label: string; kind: string; path?: string; thumb?: string }
/** How a project's last pipeline stage ended in this app session. */
type LocalRunOutcome = { run_id: string; stage: string; outcome: 'succeeded' | 'failed' | 'cancelled'; at: string; error: string | null };

type DirectorChatAction =
  | { type: 'update_brief'; name?: string; premise?: string; synopsis?: string; notes?: string; scope?: string; media_style?: string; look?: string; aspect_ratio?: string }
  | { type: 'graph_node'; cid: string; node_type?: string; fields?: Record<string, unknown>; body?: string; edges?: { source?: string; target: string; type?: string }[]; saved?: boolean; error?: string }
  | { type: 'run_stage'; stage: 'story' | 'world' | 'scenes' | 'shots' | 'stitch' }
  | { type: 'launch_story_atom'; creative_freedom?: 'strict' | 'balanced' | 'creative'; expand_prompt?: boolean; dialogue_policy?: string }
  | { type: 'set_cut'; moments: string[] }
  | { type: 'set_master_audio'; path: string; track?: { track: string; name?: string; duration_sec?: number; blocks?: number } }
  // Older transcripts: the director now proposes cover art on a `cover` approval card.
  | { type: 'generate_cover'; force?: boolean; cover?: string; score?: number; skipped?: string }
  | { type: 'request_approval'; stage: 'moodboard' | 'references' | 'cover' | 'frames' | 'video' | 'voiceover' | 'clip_edit'; title: string; summary: string; script?: { text: string; voice?: string }[]; redo?: string[]; node_id?: string; edit_start_sec?: number; edit_end_sec?: number; prompt?: string; reference_images?: string[]; use_ingredients?: boolean; plan?: CoverPlan };
/** How a cover render is routed (pipeline/media/cover_art.py). */
interface CoverPlan {
  route: 'base' | 'edit'; model: string; modelName: string; fallback: string; fallbackName: string;
  ingredients: { id: string; kind: string; name: string }[]; styleReference: boolean;
}
interface DirectorChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'activity' | 'error';
  content: string;
  at: string;
  stage?: string;
  model?: string;
  effort?: string;
  attachments?: DirectorChatAttachment[];
  targets?: DirectorChatTarget[];
  actions?: DirectorChatAction[];
  replyTo?: string;
}
interface DirectorChatProvider {
  providerId: 'claude' | 'codex' | 'agy' | 'grok' | 'kimi';
  label: string;
  installed: boolean;
  path: string;
  tools: boolean;
  efforts: string[];
  models: { modelId: string; label: string }[];
}

interface StoryModelOption { providerId: string; modelId: string; reasoningEffort: string }
interface StoryModelConfig extends Partial<StoryModelOption> { configRevision?: number; options: StoryModelOption[] }

interface EngineStatus {
  engine: { ok: boolean; python: string; version: string | null; managed: boolean; error?: string };
  packaged: boolean;
  projectsDir: string;
  settingsPath: string;
}

// settings.json is free-form and versioned by the engine; readers check each field.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type StudioSettings = Record<string, any>;

/** The studio's bridge to this computer. Electron: electron/preload.cjs. Browser: src/main.tsx. */
interface ElectronAPI {
  graphOpen?: (projectDir: string) => Promise<import('./components/studio/navigatorData').NavigatorData>;
  videoRead?: (projectDir: string) => Promise<import('./video/types').Timeline>;
  videoSave?: (projectDir: string, timeline: import('./video/types').Timeline, expectedRevision: number) => Promise<import('./video/types').Timeline>;
  videoRender?: (projectDir: string) => Promise<{relativePath: string; path: string; bytes: number}>;
  videoTasks?: (projectDir: string) => Promise<{id: string; status: string; text?: string; prompt?: string}[]>;
  mediaCards?: (projectDir: string) => Promise<{ revision: number; cards: import('./components/studio/MediaApprovalCards').MediaApprovalCard[] }>;
  mediaConfirm?: (args: { projectDir: string; job_id: string; manifest_hash: string; expected_version: number; challenge: string }) => Promise<unknown>;
  isElectron: boolean;
  getPathForFile: (file: File) => string;
  selectFiles: () => Promise<string[]>;
  selectDirectory: () => Promise<string | null>;
  openInExplorer: (path: string) => Promise<boolean>;

  listLocalProjects: () => Promise<import('./types').WorkspaceSnapshot['project'][]>;
  readProject: (projectDir: string) => Promise<LocalProjectInspection>;
  getWorkspaceSnapshot: (projectDir: string) => Promise<import('./types').WorkspaceSnapshot>;
  initProject: (options: { targetDir?: string; name?: string; scope?: string; style?: string; prompt?: string }) => Promise<{ ok: boolean; targetDir: string; root: string; error?: string }>;

  chatModels: () => Promise<{ ok: boolean; providers: DirectorChatProvider[] }>;
  /** Make this the one model for everything: chat, Story Atom and the directors. */
  useModel: (selection: { provider: string; model: string; effort: string }) => Promise<unknown>;
  chatHistory: (projectDir: string) => Promise<{ ok: boolean; messages: DirectorChatMessage[] }>;
  chatOpen: (request: { projectDir: string; provider: string; model: string; effort: string }) => Promise<{ ok: boolean; error?: string; pickedUp?: boolean; messages: DirectorChatMessage[] }>;
  chatAttach: (projectDir: string, files: string[]) => Promise<{ ok: boolean; attachments?: DirectorChatAttachment[]; error?: string }>;
  chatUpload: (projectDir: string, items: { name: string; data: string }[]) => Promise<{ ok: boolean; attachments?: DirectorChatAttachment[]; error?: string }>;
  chatSetCover: (projectDir: string, path: string) => Promise<{ ok: boolean; cover?: string; source?: string; error?: string }>;
  /** Save what the next `cover` stage renders; returns how it will be routed. Free: rendering is `runStage('cover')`. */
  chatCoverRequest: (projectDir: string, request: { prompt: string; useIngredients: boolean }) => Promise<{ ok: boolean; plan?: CoverPlan; error?: string }>;
  chatRecord: (projectDir: string, content: string, role?: 'activity' | 'error', stage?: string) => Promise<{ ok: boolean; message?: DirectorChatMessage }>;
  chatSend: (request: {
    projectDir: string; provider: string; model: string; effort: string; text: string;
    attachments: DirectorChatAttachment[]; targets: DirectorChatTarget[]; continue?: boolean;
  }) => Promise<{ ok: boolean; error?: string; user?: DirectorChatMessage; message?: DirectorChatMessage; actions?: DirectorChatAction[] }>;

  /** Run one pipeline stage. Paid stages need `authorized`; `redo` re-renders existing frames or clips. */
  runStage: (request: { projectDir: string; stage: string; authorized?: boolean; redo?: string[]; provider?: string; model?: string; effort?: string }) => Promise<{ ok: boolean; run_id?: string; cancelled?: boolean }>;
  getLocalRunState: (projectDir: string) => Promise<{ project_id: string; phases: Record<string, { status: string; updated_at?: string | null; error?: string | null }>; active_run: { run_id: string; stage: string } | null; last_run: LocalRunOutcome | null }>;
  cancelStage: (runId: string) => Promise<{ ok: boolean; message?: string }>;
  onPipelineProgress: (callback: (data: { event: string; message: string; percent: number }) => void) => () => void;
  getStoryModel: () => Promise<StoryModelConfig>;
  setStoryModel: (selection: StoryModelOption & { expectedRevision: number }) => Promise<StoryModelConfig>;

  cliSetupRecipes: () => Promise<Record<string, { label: string; canInstall: boolean; canUpdate: boolean; canLogin: boolean; canToken?: boolean }>>;
  runCliSetup: (id: string, step: 'install' | 'update' | 'login' | 'token') => Promise<{ ok: boolean; id: string; step: string; exitCode?: number | null; timedOut?: boolean }>;
  testLLM: (engine: string) => Promise<{ ok: boolean; message: string; latency_ms?: number }>;
  getCliAuth: () => Promise<CliAuthStatus>;
  saveCliCredential: (key: string, value: string) => Promise<{ ok: boolean; key: string; store: string }>;
  forgetCliCredential: (key: string) => Promise<{ ok: boolean; key: string; store: string }>;
  getHiggsfieldCLIStatus: (live?: boolean) => Promise<HiggsfieldCLIStatus>;
  getHiggsfieldAccount: () => Promise<{ credits?: number; subscription_plan_type?: string | null }>;
  getHiggsfieldRoutes: () => Promise<Record<string, HiggsfieldRoute>>;
  authorizeHiggsfieldCLI: () => Promise<HiggsfieldLoginStatus>;
  cancelHiggsfieldCLILogin: (sessionId: string) => Promise<HiggsfieldLoginStatus>;

  getSettings: () => Promise<StudioSettings>;
  saveSettings: (settings: StudioSettings) => Promise<{ ok: boolean; path?: string }>;
  openSettingsFile: () => Promise<{ ok: boolean; path?: string; error?: string }>;
  getEngineStatus: () => Promise<EngineStatus>;
  setupEngine: () => Promise<{ ok: boolean; exitCode?: number | null }>;
  restartApp: () => Promise<void>;
  /** Copy the Harbor Light demo into the projects folder once; `installed` is true on that first copy. */
  ensureDemoProject: () => Promise<{ ok: boolean; path?: string; installed?: boolean; error?: string }>;
}

interface CliAuthStatus {
  store: string;
  clis: Record<string, { installed: boolean; signed_in: boolean | null; detail: string; saved: string[]; login: string }>;
}

interface HiggsfieldRoute {
  model: string;
  display_name: string;
  fallback?: string;
  fallback_display_name?: string;
  params?: Record<string, string | number>;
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
